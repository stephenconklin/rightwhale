#!/usr/bin/env bash
# server_bootstrap.sh: idempotent setup of the rightwhale OCI server
# (Ubuntu 24.04 aarch64 on VM.Standard.A1.Flex). Safe to rerun at any time.
#
# What it does:
#   1. apt packages + upgrades, automatic security updates
#   2. Docker Engine + Compose from Docker's apt repo; ubuntu in the docker group
#   3. opens TCP 80, TCP 443, UDP 443 in Oracle's iptables rules (above REJECT), saved
#   4. finds the data volume (ext4 label rightwhale-data), mounts it at /srv/rightwhale
#      via /etc/fstab (UUID, defaults,_netdev,nofail); formats a blank disk only with --format-new
#   5. moves Docker data-root AND containerd's root (Docker 29 keeps images there)
#      onto /srv/rightwhale, with systemd RequiresMountsFor drop-ins for both
#
# Usage on the server:   sudo bash server_bootstrap.sh [--format-new] [--base-only]
# Usage from the Mac (repo root): ssh ubuntu@129.159.176.123 'sudo bash -s -- [--format-new]' < infra/oci/server_bootstrap.sh
#   --format-new  format a blank, unformatted data disk (>100 GB) as rightwhale-data. ERASES that disk.
#   --base-only   steps 1-3 only (no data volume yet)
set -euo pipefail

DATA_LABEL=rightwhale-data
MNT=/srv/rightwhale
APP_USER=ubuntu
FORMAT_NEW=0
BASE_ONLY=0
for a in "$@"; do
  case "$a" in
    --format-new) FORMAT_NEW=1 ;;
    --base-only)  BASE_ONLY=1 ;;
    *) echo "unknown option: $a" >&2; exit 2 ;;
  esac
done
[[ $EUID -eq 0 ]] || { echo "Run as root: sudo bash $0" >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive
log() { echo "==> $*"; }

# ---- 1. packages -------------------------------------------------------------
log "packages"
echo iptables-persistent iptables-persistent/autosave_v4 boolean true | debconf-set-selections
echo iptables-persistent iptables-persistent/autosave_v6 boolean true | debconf-set-selections
apt-get update -q
apt-get install -y -q ca-certificates curl gnupg nano less rsync unattended-upgrades iptables-persistent
apt-get upgrade -y -q
dpkg-reconfigure -f noninteractive unattended-upgrades

# ---- 2. Docker ---------------------------------------------------------------
if ! command -v docker >/dev/null 2>&1; then
  log "Docker Engine + Compose"
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -q
  apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
usermod -aG docker "$APP_USER"

# ---- 3. VM firewall ----------------------------------------------------------
log "iptables: 80/tcp, 443/tcp, 443/udp"
for rule in "tcp 80" "tcp 443" "udp 443"; do
  set -- $rule
  if ! iptables -C INPUT -p "$1" --dport "$2" -m state --state NEW -j ACCEPT 2>/dev/null; then
    pos=$(iptables -L INPUT --line-numbers | awk '/REJECT/{print $1; exit}')
    iptables -I INPUT "${pos:-1}" -p "$1" --dport "$2" -m state --state NEW -j ACCEPT
  fi
done
netfilter-persistent save

if [[ $BASE_ONLY -eq 1 ]]; then
  log "base setup done (--base-only). Attach the data volume, then rerun without --base-only."
  exit 0
fi

# ---- 4. data volume ----------------------------------------------------------
log "data volume ($DATA_LABEL -> $MNT)"
DEV=$(blkid -L "$DATA_LABEL" 2>/dev/null || true)
if [[ -z "$DEV" ]]; then
  ROOTDISK=$(lsblk -no PKNAME "$(findmnt -no SOURCE /)")
  BLANK=""
  for d in $(lsblk -dnpo NAME,TYPE | awk '$2=="disk"{print $1}'); do
    [[ "$d" == "/dev/$ROOTDISK" ]] && continue
    fs=$(lsblk -no FSTYPE "$d" | tr -d '[:space:]')
    parts=$(lsblk -no NAME "$d" | wc -l)
    size=$(lsblk -dnbo SIZE "$d")
    if [[ -z "$fs" && "$parts" -eq 1 && "$size" -gt 100000000000 ]]; then BLANK=$d; fi
  done
  if [[ -n "$BLANK" && $FORMAT_NEW -eq 1 ]]; then
    log "formatting blank disk $BLANK as ext4 label $DATA_LABEL"
    mkfs.ext4 -q -L "$DATA_LABEL" "$BLANK"
    DEV=$BLANK
  elif [[ -n "$BLANK" ]]; then
    echo "Blank disk $BLANK found. Rerun with --format-new to format it (erases it)." >&2; exit 1
  else
    echo "No disk labelled $DATA_LABEL and no blank disk found. Attach the volume (Paravirtualized) and rerun." >&2; exit 1
  fi
fi
UUID=$(blkid -s UUID -o value "$DEV")
mkdir -p "$MNT"
grep -q "UUID=$UUID" /etc/fstab || echo "UUID=$UUID $MNT ext4 defaults,_netdev,nofail 0 2" >> /etc/fstab
systemctl daemon-reload
mountpoint -q "$MNT" || mount "$MNT"
chown "$APP_USER:$APP_USER" "$MNT"

# ---- 5. Docker + containerd storage on the volume ----------------------------
log "Docker data-root and containerd root on $MNT"
for svc in docker containerd; do
  mkdir -p "/etc/systemd/system/$svc.service.d"
  printf '[Unit]\nRequiresMountsFor=%s\n' "$MNT" > "/etc/systemd/system/$svc.service.d/override.conf"
done
WANT_DAEMON="{ \"data-root\": \"$MNT/docker\", \"log-driver\": \"local\" }"
NEED=0
[[ "$(cat /etc/docker/daemon.json 2>/dev/null)" == "$WANT_DAEMON" ]] || NEED=1
grep -q "^root = \"$MNT/containerd\"" /etc/containerd/config.toml 2>/dev/null || NEED=1
if [[ $NEED -eq 1 ]]; then
  systemctl stop docker docker.socket containerd 2>/dev/null || true
  mkdir -p /etc/docker "$MNT/docker" "$MNT/containerd"
  echo "$WANT_DAEMON" > /etc/docker/daemon.json
  if [[ -d /var/lib/containerd && -z "$(ls -A "$MNT/containerd")" ]]; then
    rsync -aHAX /var/lib/containerd/ "$MNT/containerd/"
  fi
  [[ -f /etc/containerd/config.toml.bak ]] || cp /etc/containerd/config.toml /etc/containerd/config.toml.bak
  sed -i '/^root *=/d' /etc/containerd/config.toml
  sed -i "1i root = \"$MNT/containerd\"" /etc/containerd/config.toml
fi
systemctl daemon-reload
systemctl enable --now containerd docker

# ---- checks ------------------------------------------------------------------
log "checks"
df -h / "$MNT"
docker info --format 'Docker root: {{.DockerRootDir}}'
containerd config dump 2>/dev/null | grep -E '^root' || true
iptables -L INPUT -n --line-numbers | sed -n '1,12p'
[[ -d /var/lib/containerd ]] && echo "Note: old /var/lib/containerd still exists; once images work, remove it with: sudo rm -rf /var/lib/containerd"
log "done. Log out and back in once so '$APP_USER' can run docker without sudo."
