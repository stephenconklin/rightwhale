#!/usr/bin/env bash
# oci_provision.sh: recreate the rightwhale OCI Always Free setup with the OCI CLI.
#   network (VCN, internet gateway, route, security rules, public subnet)
#   -> reserved public IP -> A1 instance (retries ADs on "Out of host capacity")
#   -> 150 GB data volume (paravirtualized) -> reserved IP on the instance
# Everything is looked up by display name first and reused if it exists, so the
# script is safe to rerun (for example after a capacity failure). It never deletes.
#
# Where to run: OCI Cloud Shell (console > Developer tools > Cloud Shell; the CLI is
# already signed in). Upload this file and your SSH PUBLIC key (id_ed25519.pub).
#   chmod +x oci_provision.sh
#   SSH_PUBKEY_FILE=~/id_ed25519.pub ./oci_provision.sh
# Optional settings (environment variables):
#   SSH_SOURCE_CIDR=1.2.3.4/32  restrict SSH (default 0.0.0.0/0)
#   RETRY_ROUNDS=12 RETRY_WAIT=300  keep retrying all ADs (12 x 5 min = 1 hour)
# Then run infra/oci/server_bootstrap.sh on the server (the last lines print the command).
set -euo pipefail

# ---- settings (match the 2026-12-07 build) -----------------------------------
COMPARTMENT_ID="${COMPARTMENT_ID:-ocid1.tenancy.oc1..aaaaaaaalhhtnbsjzg2fbg3acjgyfrzodra425r7qaqyufpkkqnev7whjv4a}"  # conklingeo (root)
export OCI_CLI_REGION="${OCI_CLI_REGION:-us-ashburn-1}"
VCN_NAME=rightwhale-vcn;        VCN_CIDR=10.0.0.0/16;    VCN_DNS=vcn12061841
SUBNET_NAME=rightwhale-public;  SUBNET_CIDR=10.0.0.0/24; SUBNET_DNS=subnet12061842
IGW_NAME="Internet Gateway rightwhale-vcn"
INSTANCE_NAME=rightwhale; SHAPE=VM.Standard.A1.Flex; OCPUS=2; MEM_GB=12
IMAGE_OS="Canonical Ubuntu"; IMAGE_OS_VERSION=24.04   # newest non-Minimal aarch64 build
RESERVED_IP_NAME=rightwhale-ip
VOLUME_NAME=rightwhale-data; VOLUME_GB=150; VOLUME_VPUS=10
SSH_PUBKEY_FILE="${SSH_PUBKEY_FILE:-$HOME/.ssh/id_ed25519.pub}"
SSH_SOURCE_CIDR="${SSH_SOURCE_CIDR:-0.0.0.0/0}"
RETRY_ROUNDS="${RETRY_ROUNDS:-1}"
RETRY_WAIT="${RETRY_WAIT:-300}"

C="$COMPARTMENT_ID"
log() { echo "==> $*" >&2; }
has() { [[ "${1:-}" == ocid1.* ]]; }   # every value tested is an OCID
command -v oci >/dev/null || { echo "oci CLI not found" >&2; exit 1; }
command -v jq  >/dev/null || { echo "jq not found" >&2; exit 1; }
[[ -f "$SSH_PUBKEY_FILE" ]] || { echo "SSH public key not found: $SSH_PUBKEY_FILE" >&2; exit 1; }
grep -q '^ssh-' "$SSH_PUBKEY_FILE" || { echo "$SSH_PUBKEY_FILE is not an ssh public key" >&2; exit 1; }
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT

# ---- VCN ---------------------------------------------------------------------
VCN_ID=$(oci network vcn list --compartment-id "$C" --display-name "$VCN_NAME" --lifecycle-state AVAILABLE \
  --query 'data[0].id' --raw-output 2>/dev/null || true)
if has "$VCN_ID"; then log "VCN exists: $VCN_ID"; else
  log "creating VCN $VCN_NAME"
  VCN_ID=$(oci network vcn create --compartment-id "$C" --cidr-blocks "[\"$VCN_CIDR\"]" \
    --display-name "$VCN_NAME" --dns-label "$VCN_DNS" --wait-for-state AVAILABLE --query data.id --raw-output)
fi
RT_ID=$(oci network vcn get --vcn-id "$VCN_ID" --query 'data."default-route-table-id"' --raw-output)
SL_ID=$(oci network vcn get --vcn-id "$VCN_ID" --query 'data."default-security-list-id"' --raw-output)

# ---- internet gateway + default route ----------------------------------------
IGW_ID=$(oci network internet-gateway list --compartment-id "$C" --vcn-id "$VCN_ID" \
  --query 'data[0].id' --raw-output 2>/dev/null || true)
if has "$IGW_ID"; then log "internet gateway exists: $IGW_ID"; else
  log "creating internet gateway"
  IGW_ID=$(oci network internet-gateway create --compartment-id "$C" --vcn-id "$VCN_ID" --is-enabled true \
    --display-name "$IGW_NAME" --wait-for-state AVAILABLE --query data.id --raw-output)
fi
log "default route table: 0.0.0.0/0 -> internet gateway"
oci network route-table update --rt-id "$RT_ID" --force \
  --route-rules "[{\"destination\":\"0.0.0.0/0\",\"destinationType\":\"CIDR_BLOCK\",\"networkEntityId\":\"$IGW_ID\"}]" >/dev/null

# ---- security list (replaces the rule set with exactly this) -----------------
log "default security list: SSH from $SSH_SOURCE_CIDR, ICMP, TCP 80/443, UDP 443"
INGRESS=$(jq -nc --arg ssh "$SSH_SOURCE_CIDR" --arg vcn "$VCN_CIDR" '[
  {source:$ssh,      sourceType:"CIDR_BLOCK", protocol:"6",  isStateless:false, description:"SSH",
   tcpOptions:{destinationPortRange:{min:22,max:22}}},
  {source:"0.0.0.0/0", sourceType:"CIDR_BLOCK", protocol:"1", isStateless:false, icmpOptions:{type:3,code:4}},
  {source:$vcn,      sourceType:"CIDR_BLOCK", protocol:"1",  isStateless:false, icmpOptions:{type:3}},
  {source:"0.0.0.0/0", sourceType:"CIDR_BLOCK", protocol:"6",  isStateless:false, description:"HTTP (Caddy)",
   tcpOptions:{destinationPortRange:{min:80,max:80}}},
  {source:"0.0.0.0/0", sourceType:"CIDR_BLOCK", protocol:"6",  isStateless:false, description:"HTTPS (Caddy)",
   tcpOptions:{destinationPortRange:{min:443,max:443}}},
  {source:"0.0.0.0/0", sourceType:"CIDR_BLOCK", protocol:"17", isStateless:false, description:"HTTP/3 (Caddy)",
   udpOptions:{destinationPortRange:{min:443,max:443}}}
]')
EGRESS='[{"destination":"0.0.0.0/0","destinationType":"CIDR_BLOCK","protocol":"all","isStateless":false}]'
oci network security-list update --security-list-id "$SL_ID" --force \
  --ingress-security-rules "$INGRESS" --egress-security-rules "$EGRESS" >/dev/null

# ---- public subnet -----------------------------------------------------------
SUBNET_ID=$(oci network subnet list --compartment-id "$C" --vcn-id "$VCN_ID" --display-name "$SUBNET_NAME" \
  --query 'data[0].id' --raw-output 2>/dev/null || true)
if has "$SUBNET_ID"; then log "subnet exists: $SUBNET_ID"; else
  log "creating public subnet $SUBNET_NAME"
  SUBNET_ID=$(oci network subnet create --compartment-id "$C" --vcn-id "$VCN_ID" --cidr-block "$SUBNET_CIDR" \
    --display-name "$SUBNET_NAME" --dns-label "$SUBNET_DNS" --prohibit-public-ip-on-vnic false \
    --route-table-id "$RT_ID" --security-list-ids "[\"$SL_ID\"]" --wait-for-state AVAILABLE --query data.id --raw-output)
fi

# ---- existing data volume pins the availability domain -----------------------
VOL_ID=$(oci bv volume list --compartment-id "$C" --display-name "$VOLUME_NAME" \
  --query "data[?\"lifecycle-state\"=='AVAILABLE'] | [0].id" --raw-output 2>/dev/null || true)
VOL_AD=""
if has "$VOL_ID"; then
  VOL_AD=$(oci bv volume get --volume-id "$VOL_ID" --query 'data."availability-domain"' --raw-output)
  log "data volume exists: $VOL_ID in $VOL_AD (instance must use this AD)"
fi

# ---- instance ----------------------------------------------------------------
INST_ID=$(oci compute instance list --compartment-id "$C" --display-name "$INSTANCE_NAME" \
  --query "data[?\"lifecycle-state\"!='TERMINATED' && \"lifecycle-state\"!='TERMINATING'] | [0].id" --raw-output 2>/dev/null || true)
if has "$INST_ID"; then log "instance exists: $INST_ID"; else
  IMG_ID=$(oci compute image list --compartment-id "$C" --operating-system "$IMAGE_OS" \
    --operating-system-version "$IMAGE_OS_VERSION" --shape "$SHAPE" --sort-by TIMECREATED --sort-order DESC \
    --query "data[?!contains(\"display-name\", 'Minimal')] | [0].id" --raw-output)
  has "$IMG_ID" || { echo "no $IMAGE_OS $IMAGE_OS_VERSION image found for $SHAPE" >&2; exit 1; }
  log "image: $(oci compute image get --image-id "$IMG_ID" --query 'data."display-name"' --raw-output)"
  if [[ -n "$VOL_AD" ]]; then ADS=("$VOL_AD"); else
    mapfile -t ADS < <(oci iam availability-domain list --compartment-id "$C" --query 'data[].name' | jq -r '.[]')
  fi
  AGENT='{"isMonitoringDisabled":false,"isManagementDisabled":false,"pluginsConfig":[
    {"name":"Compute Instance Monitoring","desiredState":"ENABLED"},
    {"name":"Compute Instance Run Command","desiredState":"ENABLED"},
    {"name":"Block Volume Management","desiredState":"ENABLED"},
    {"name":"Bastion","desiredState":"DISABLED"},
    {"name":"Vulnerability Scanning","desiredState":"DISABLED"},
    {"name":"Custom Logs Monitoring","desiredState":"DISABLED"},
    {"name":"Cloud Guard Workload Protection","desiredState":"DISABLED"},
    {"name":"OS Management Hub Agent","desiredState":"DISABLED"},
    {"name":"Management Agent","desiredState":"DISABLED"}]}'
  for round in $(seq 1 "$RETRY_ROUNDS"); do
    for AD in "${ADS[@]}"; do
      log "launching $INSTANCE_NAME in $AD (round $round/$RETRY_ROUNDS)"
      if INST_ID=$(oci compute instance launch --compartment-id "$C" --availability-domain "$AD" \
          --display-name "$INSTANCE_NAME" --hostname-label "$INSTANCE_NAME" \
          --shape "$SHAPE" --shape-config "{\"ocpus\":$OCPUS,\"memoryInGBs\":$MEM_GB}" \
          --image-id "$IMG_ID" --subnet-id "$SUBNET_ID" --assign-public-ip false \
          --ssh-authorized-keys-file "$SSH_PUBKEY_FILE" \
          --instance-options '{"areLegacyImdsEndpointsDisabled":true}' \
          --is-pv-encryption-in-transit-enabled true --agent-config "$AGENT" \
          --wait-for-state RUNNING --query data.id --raw-output 2>"$TMP/err"); then
        break 2
      fi
      INST_ID=""
      if grep -qiE "out of (host )?capacity|OutOfCapacity|OutOfHostCapacity" "$TMP/err"; then
        log "  out of capacity in $AD"
      else
        cat "$TMP/err" >&2; exit 1
      fi
    done
    if [[ $round -lt $RETRY_ROUNDS ]]; then log "all ADs full; waiting ${RETRY_WAIT}s"; sleep "$RETRY_WAIT"; fi
  done
  has "$INST_ID" || { echo "No capacity after $RETRY_ROUNDS round(s). Rerun later (it reuses everything above)." >&2; exit 3; }
  log "instance running: $INST_ID"
fi
INST_AD=$(oci compute instance get --instance-id "$INST_ID" --query 'data."availability-domain"' --raw-output)

# ---- data volume -------------------------------------------------------------
if ! has "$VOL_ID"; then
  log "creating data volume $VOLUME_NAME (${VOLUME_GB} GB, ${VOLUME_VPUS} VPUs/GB) in $INST_AD"
  VOL_ID=$(oci bv volume create --compartment-id "$C" --availability-domain "$INST_AD" \
    --display-name "$VOLUME_NAME" --size-in-gbs "$VOLUME_GB" --vpus-per-gb "$VOLUME_VPUS" \
    --wait-for-state AVAILABLE --query data.id --raw-output)
  NEW_VOLUME=1
else
  NEW_VOLUME=0
  [[ "$VOL_AD" == "$INST_AD" ]] || { echo "Volume is in $VOL_AD but instance is in $INST_AD; they must match." >&2; exit 1; }
fi
ATT_ID=$(oci compute volume-attachment list --compartment-id "$C" --instance-id "$INST_ID" --volume-id "$VOL_ID" \
  --query "data[?\"lifecycle-state\"=='ATTACHED'] | [0].id" --raw-output 2>/dev/null || true)
if has "$ATT_ID"; then log "volume already attached"; else
  log "attaching volume (paravirtualized, read/write)"
  oci compute volume-attachment attach-paravirtualized-volume --instance-id "$INST_ID" --volume-id "$VOL_ID" \
    --is-pv-encryption-in-transit-enabled true --wait-for-state ATTACHED >/dev/null
fi

# ---- reserved public IP ------------------------------------------------------
PIP_ID=$(oci network public-ip list --compartment-id "$C" --scope REGION --lifetime RESERVED \
  --query "data[?\"display-name\"=='$RESERVED_IP_NAME'] | [0].id" --raw-output 2>/dev/null || true)
if has "$PIP_ID"; then log "reserved IP exists: $PIP_ID"; else
  log "creating reserved IP $RESERVED_IP_NAME"
  PIP_ID=$(oci network public-ip create --compartment-id "$C" --lifetime RESERVED \
    --display-name "$RESERVED_IP_NAME" --query data.id --raw-output)
fi
VNIC_ID=$(oci compute vnic-attachment list --compartment-id "$C" --instance-id "$INST_ID" \
  --query 'data[0]."vnic-id"' --raw-output)
PRIV_ID=$(oci network private-ip list --vnic-id "$VNIC_ID" --query 'data[0].id' --raw-output)
CUR=$(oci network public-ip get --public-ip-id "$PIP_ID" --query 'data."assigned-entity-id"' --raw-output 2>/dev/null || true)
if [[ "$CUR" != "$PRIV_ID" ]]; then
  log "assigning reserved IP to the instance"
  oci network public-ip update --public-ip-id "$PIP_ID" --private-ip-id "$PRIV_ID" --wait-for-state ASSIGNED >/dev/null
fi
IP=$(oci network public-ip get --public-ip-id "$PIP_ID" --query 'data."ip-address"' --raw-output)

# ---- summary -----------------------------------------------------------------
cat <<EOF

Done.
  VCN            $VCN_ID
  subnet         $SUBNET_ID
  instance       $INST_ID  ($INST_AD)
  data volume    $VOL_ID  (new: $NEW_VOLUME)
  reserved IP    $IP  ($PIP_ID)

Next, from the Mac, in the RightWhale repo root:
  ssh ubuntu@$IP 'sudo bash -s -- $( [[ $NEW_VOLUME -eq 1 ]] && echo --format-new )' < infra/oci/server_bootstrap.sh
EOF
