# Oracle Cloud (OCI) hosting: Right Whale Exposure Explorer

Master copy (repo). Last verified **2026-12-07**. Goal: run the dashboard stack (PostGIS + Martin + TiTiler + FastAPI + Caddy, one Docker Compose file) on one OCI Always Free Arm VM. Alternatives: Jetstream2, or the Mac (OrbStack) with ngrok.

Rebuild scripts live in **`infra/oci/`**, next to the Compose stack (`infra/docker-compose.yml`):
| Script | Runs where | What it does |
|---|---|---|
| `oci_provision.sh` | OCI Cloud Shell | creates or reuses (by name) the VCN, gateway, route, security rules, subnet, A1 instance (retries ADs on capacity errors), 150 GB data volume, paravirtualized attachment and reserved IP. Never deletes. |
| `server_bootstrap.sh` | on the server, via SSH | packages, Docker + Compose, VM firewall, data volume mount, Docker and containerd storage on the volume. Idempotent. |
| `oci_inventory.sh` | OCI Cloud Shell | read-only Markdown inventory of every resource and OCID, for section 1. |

---

## 1. Current inventory (2026-12-07)

**Account:** tenancy `conklingeo`, compartment `conklingeo (root)` = tenancy OCID `ocid1.tenancy.oc1..aaaaaaaalhhtnbsjzg2fbg3acjgyfrzodra425r7qaqyufpkkqnev7whjv4a`. Home region **us-ashburn-1** (permanent). Free Trial period as of 2026-12-07 (stay on Always Free-eligible resources). Console: `https://cloud.oracle.com/?tenant=conklingeo&region=us-ashburn-1`.

| Resource | Name | Key facts | OCID |
|---|---|---|---|
| VCN | `rightwhale-vcn` | 10.0.0.0/16, DNS `vcn12061841`, created 2026-12-07 01:41:59 UTC | `ocid1.vcn.oc1.iad.amaaaaaa3ojr5yaa7z4sgmzee3g4phfxb2wbmegtcdygptartmnmsisalvpq` |
| Subnet | `rightwhale-public` | 10.0.0.0/24, public (regional), DNS `subnet12061842` | run `oci_inventory.sh` |
| Internet gateway | `Internet Gateway rightwhale-vcn` | enabled | run `oci_inventory.sh` |
| Route table | `Default Route Table for rightwhale-vcn` | 0.0.0.0/0 → internet gateway | run `oci_inventory.sh` |
| Security list | `Default Security List for rightwhale-vcn` | see section 3 | run `oci_inventory.sh` |
| Instance | `rightwhale` | launched 2026-12-07 17:39:47 UTC, `CPHV:US-ASHBURN-AD-3`, FD-2, VM.Standard.A1.Flex 2 OCPU / 12 GB, 2 Gbps | `ocid1.instance.oc1.iad.anuwcljt3ojr5yaciqz7tnd2pyhxb3bmyvgvgak7yj6p62eox6qeejzzoxea` |
| Image | `Canonical-Ubuntu-24.04-aarch64-2026.11.05-0` | | `ocid1.image.oc1.iad.aaaaaaaao7fql25wdxf7vjryp7zerzwi4kpe3fefcsw62k4rhuqsbdovguoq` |
| Boot volume | (instance boot) | 47 GB (46.6 GiB), Balanced, in-transit encryption on | run `oci_inventory.sh` |
| VNIC | `rightwhale` (primary) | private **10.0.0.118**, FQDN `rightwhale.subnet12061842.vcn12061841.oraclevcn.com`, MAC 02:00:17:05:2B:69 | run `oci_inventory.sh` |
| Reserved public IP | `rightwhale-ip` | **129.159.176.123**, on 10.0.0.118 (replaced ephemeral 129.159.170.209) | run `oci_inventory.sh` |
| Block volume | `rightwhale-data` | 150 GB, AD-3, Balanced 10 VPUs/GB, auto-tune off, no backup policy, no replication, Oracle-managed key, created 2026-12-07 17:47:35 UTC | `ocid1.volume.oc1.iad.abuwcljtxlpybhdethw2egcg5ydlth7y62wnbmvg6ijq6wj4c74qiya7nicq` |
| Volume attachment | | **Paravirtualized**, read/write, in-transit encryption on, appears as `/dev/sdb` | run `oci_inventory.sh` |
| RM stack (unused) | `rightwhale-data` | saved from the volume form, never run; safe to delete | |

Storage use: 47 + 150 = **197 / 200 GB** free allowance. VCNs: **1 / 2**.

**SSH:** `ssh ubuntu@129.159.176.123` with `~/.ssh/id_ed25519.pub` (ed25519) on the Mac. Postgres only through a tunnel: `ssh -L 5432:localhost:5432 ubuntu@129.159.176.123`.

### Server state (inside the VM)
| Item | Setting |
|---|---|
| OS | Ubuntu 24.04 aarch64, packages upgraded 2026-12-07, unattended-upgrades on |
| Data disk | ext4, label `rightwhale-data`, UUID `12a5c0be-09dc-4b4c-ab41-f8647386f239`, mounted at **`/srv/rightwhale`** (owner `ubuntu`) |
| `/etc/fstab` | `UUID=12a5c0be-09dc-4b4c-ab41-f8647386f239 /srv/rightwhale ext4 defaults,_netdev,nofail 0 2` |
| Docker | Docker Engine 29.10.1, Compose v5.8.1 (Docker apt repo, arm64); `ubuntu` in group `docker` |
| `/etc/docker/daemon.json` | `{ "data-root": "/srv/rightwhale/docker", "log-driver": "local" }` |
| `/etc/containerd/config.toml` | first line `root = "/srv/rightwhale/containerd"` (backup `config.toml.bak`). Needed because Docker 29 stores **images** in containerd's snapshotter (`driver-type: io.containerd.snapshotter.v1`), not in data-root. Old `/var/lib/containerd` removed. |
| systemd drop-ins | `/etc/systemd/system/docker.service.d/override.conf` and `.../containerd.service.d/override.conf`: `[Unit] RequiresMountsFor=/srv/rightwhale` |
| VM firewall (iptables) | ACCEPT TCP 22, TCP 80, TCP 443, UDP 443 above Oracle's REJECT rule; saved with `netfilter-persistent` |
| Dashboard | deployed 2026-12-07 by `infra/oci/deploy.sh` (section 8): repo at `/srv/rightwhale/app` (read-only deploy key `~/.ssh/rightwhale_deploy`), server-only `infra/.env` (own passwords, mode 600), COGs in `app/Data/cogs`, database dumps in `/srv/rightwhale/dumps`; live at **https://rightwhale.conklingeospatial.com/** (Let's Encrypt certificate, renewed by Caddy) |
| Verified | reboot test passed (volume and Docker storage come back); http://129.159.176.123 reached an nginx test container |

Checks: `df -h / /srv/rightwhale`, `docker info | grep "Docker Root Dir"`, `sudo containerd config dump | grep ^root`, `sudo iptables -L INPUT -n --line-numbers`.

### To do
- Run `oci_inventory.sh` once and paste the missing OCIDs into the table above.
- Optional: restrict SSH (TCP 22) to the home IP; delete the unused `rightwhale-data` stack.
- The site is reachable by anyone with the address: finish section 7 (license check first) before sharing it.
- After a reboot test with the stack running, confirm the containers come back (`restart: unless-stopped`).

---

## 2. Rebuild from scratch

### Scripted (recommended)
1. **Cloud Shell:** console → Developer tools (monitor icon) → **Cloud Shell**. Upload (Cloud Shell menu → Upload) `infra/oci/oci_provision.sh`, `infra/oci/oci_inventory.sh` and the Mac's `~/.ssh/id_ed25519.pub`.
2. Run:
   ```bash
   chmod +x oci_*.sh
   SSH_PUBKEY_FILE=~/id_ed25519.pub ./oci_provision.sh
   # keep retrying for an hour if A1 capacity is short:
   SSH_PUBKEY_FILE=~/id_ed25519.pub RETRY_ROUNDS=12 RETRY_WAIT=300 ./oci_provision.sh
   ```
   - Reuses anything that already exists by name (VCN, subnet, gateway, volume, reserved IP, instance), so rerun it after a capacity failure.
   - If `rightwhale-data` still exists, the instance is launched in **that volume's AD** (volumes only attach within their AD) and the data is kept.
   - It **sets the default security list to exactly** the rules in section 3 (add `SSH_SOURCE_CIDR=x.x.x.x/32` to restrict SSH).
   - The last lines print the bootstrap command and the reserved IP.
3. **Bootstrap the server** from the Mac, in the repo root:
   ```bash
   ssh ubuntu@129.159.176.123 'sudo bash -s' < infra/oci/server_bootstrap.sh                # existing data volume
   ssh ubuntu@129.159.176.123 'sudo bash -s -- --format-new' < infra/oci/server_bootstrap.sh # brand-new, blank volume
   ```
   `--format-new` formats only a disk that has no filesystem and is larger than 100 GB; without it the script stops and says so.
4. Log out and back in, then `docker run --rm hello-world`.
5. Run `./oci_inventory.sh > inventory.md` in Cloud Shell and update section 1.

**Untested caveat:** the scripts reproduce the 2026-12-07 build but were written afterwards and have not been run end to end. On first use, watch the output; `oci_provision.sh` stops at the first error and is safe to rerun.

### Console only (manual)
Same settings as section 3, in this order: VCN with internet connectivity (or reuse) → Create instance (existing VCN/subnet, public IPv4 on, SSH key pasted as the `ssh-ed25519 AAAA…` line) → Create block volume in the **instance's AD** → Attach **Paravirtualized** → VNIC → IP administration → Edit → **No public IP** → Update → Edit → **Reserved public IP** (create or select `rightwhale-ip`) → security list ingress rules → run `server_bootstrap.sh` over SSH.

---

## 3. Specification (what the scripts and the manual steps set)

**Network**
- VCN `rightwhale-vcn` 10.0.0.0/16 (DNS label `vcn12061841`); public subnet `rightwhale-public` 10.0.0.0/24 (DNS `subnet12061842`), uses the VCN's default route table and default security list.
- Internet gateway; default route `0.0.0.0/0 → internet gateway`.
- Default security list, ingress (all stateful):

  | Source | Protocol | Port | Purpose |
  |---|---|---|---|
  | 0.0.0.0/0 (or home IP /32) | TCP | 22 | SSH |
  | 0.0.0.0/0 | ICMP | type 3 code 4 | path MTU |
  | 10.0.0.0/16 | ICMP | type 3 | VCN |
  | 0.0.0.0/0 | TCP | 80 | HTTP (Caddy) |
  | 0.0.0.0/0 | TCP | 443 | HTTPS (Caddy) |
  | 0.0.0.0/0 | UDP | 443 | HTTP/3 (Caddy) |

  Egress: all protocols to 0.0.0.0/0. Never open 5432 or container ports.

**Instance**
- Name/hostname `rightwhale`; VM.Standard.A1.Flex, **2 OCPU / 12 GB** (Always Free); Canonical Ubuntu **24.04** non-Minimal aarch64 (newest build).
- IMDSv2 only (legacy endpoints disabled); in-transit encryption on; Shielded instance and confidential computing off (shielded would block resizing).
- Boot volume default ~47 GB, Balanced 10 VPUs/GB.
- Oracle Cloud Agent plugins **on**: Compute Instance Monitoring, Compute Instance Run Command, Block Volume Management. **Off**: Bastion (turn on if using OCI Bastion), Vulnerability Scanning (turn on before going public), Custom Logs Monitoring, Cloud Guard Workload Protection, OS Management Hub Agent, Management Agent, all RDMA/GPU/HPC.
- No cloud-init: setup is done by `server_bootstrap.sh` over SSH (see lesson 3).

**Storage**
- Block volume `rightwhale-data`: 150 GB, Balanced 10 VPUs/GB, performance auto-tune off, detached auto-tune off, no backup policy, no replication, Oracle-managed key, **same AD as the instance**.
- Attachment: **Paravirtualized**, read/write, in-transit encryption on.

**Public IP:** reserved `rightwhale-ip` (129.159.176.123) on the primary private IP. Free while attached to a running instance; survives instance stop/start and termination; delete only under Networking → IP management → Reserved public IPs.

**Server:** section 1, "Server state".

---

## 4. Always Free services: use / skip

| Service | Free allowance (Oracle page, Dec 2026) | Use |
|---|---|---|
| Arm Compute (A1) | 1,500 OCPU h + 9,000 GB h per month ≈ 2 OCPU / 12 GB all month (docs page still says 3,000 / 18,000) | the server |
| Block Volume | 200 GB total (boot + block), 5 backups | 47 boot + 150 data |
| VCN | 2 | 1 used |
| Outbound data transfer | 10 TB/month | tiles, API |
| Object Storage | 20 GB, 50,000 API requests/month | optional `pg_dump` backups only; never serve COGs from it (TiTiler range requests use up the requests) |
| Monitoring + Notifications | free tiers | optional alarm when the VM stops or the disk fills |
| Bastion | 5 | optional SSH without open port 22 |

Skip: Autonomous Database, HeatWave, NoSQL (not PostGIS); AMD micro VMs (1 GB); Load Balancers (Caddy/Cloudflare); Certificates (Caddy uses Let's Encrypt); Vault; APEX; Email Delivery.

---

## 5. Lessons and gotchas (2026-12-06/07)

1. **A1 capacity:** "Out of host capacity" in all three Ashburn ADs on the evening of 2026-12-06; the launch succeeded the next morning (AD-3). Retry off-peak, rotate ADs, or upgrade to Pay As You Go (still $0 within limits, gets capacity first, stops idle reclamation; set a $1 budget alert first).
2. **Idle reclamation:** Always Free instances judged idle for 7 days can be stopped. PAYG prevents it.
3. **cloud-init did not run its commands:** the instance reported `cloud-init status: done` with no errors, but Docker and the iptables rules were missing; they were applied by hand. The rebuild therefore skips cloud-init and runs `server_bootstrap.sh` over SSH.
4. **Docker 29 + containerd image store:** `data-root` alone leaves images in `/var/lib/containerd` on the boot disk. Move containerd's `root` too (done by the bootstrap).
5. **First volume attachment came up as iSCSI** with no device path, so the disk was invisible. Detached and reattached as **Paravirtualized**; the disk appeared as `/dev/sdb` immediately.
6. **Ephemeral → reserved IP** needs two edits: set **No public IP**, update, then **Reserved public IP**. The address changes.
7. **Failed launches leave networks behind:** "Create new VCN" on the form and a Resource Manager Apply each created a `rightwhale-vcn`; the duplicate (`…f6vzonq`) was deleted. Always select the existing VCN. To delete a VCN: remove its route rule to the internet gateway first (otherwise 409), then Delete → scan → Delete All. VCNs can only be renamed in Cloud Shell (`oci network vcn update --vcn-id … --display-name …`).
8. **Resource Manager "Destroy" is grayed out** after a failed first Apply; delete resources by hand.
9. **SSH key box:** paste the `ssh-ed25519 AAAA…` line (`pbcopy < ~/.ssh/id_ed25519.pub`), not the fingerprint (`256 SHA256:…`, error `Invalid ssh public key type "256"`).
10. **ARM images:** the server is arm64. `postgis/postgis` has long been amd64-only (docker-postgis issue #216); the Compose file already uses multi-arch `imresamu/postgis`. Check any new image with `docker buildx imagetools inspect <image>` for `linux/arm64`; a digest pin must point at a multi-arch index or an arm64 manifest.
11. **Oracle's Ubuntu firewall** rejects everything but SSH; ports must be opened in **both** the security list and iptables.
12. **Cost estimate** on the create page (e.g. $2/month boot volume) is list price; Always Free usage bills $0. Check Billing → Cost Analysis.
13. **First deploy (2026-12-07):** the first real run of `deploy.sh` stopped at its first line because `LOG=…$([[ $DRY -eq 1 ]] && echo _dryrun)` returns 1 under `set -e` when not a dry run (dry runs never hit it); fixed in c8ecad6. The second run deployed everything in about 6 minutes: dump 160 MB (2.7 GB database), restore 45 s, all checks passed.

---

## 6. Day-to-day

- Storage check: Storage → Block Storage (block + boot volumes) or Governance → Limits, Quotas and Usage → Block Volume.
- Cost check: Billing → Cost Analysis should show $0.00.
- Recover without SSH: instance → **Run Command** (agent plugin enabled).

## 7. Before going public (ROADMAP phase 6.4)
Rate limits, HTTPS (Caddy), no admin ports exposed, license check (iNaturalist per-record licenses, Duke model terms, Copernicus attribution), Cloudflare in front, monitoring alarm, `pg_dump` backups to Object Storage, Vulnerability Scanning on, SSH restricted.

## 8. Deploy and update: `infra/oci/deploy.sh`
One script for the first deploy and every update, run on the Mac from the repo:
```bash
infra/oci/deploy.sh --dry-run   # read-only: checks the Mac, the server, GitHub and the registries; prints the plan
infra/oci/deploy.sh             # deploy / update
```
- **Code:** the server pulls from GitHub with a **read-only deploy key** (`~/.ssh/rightwhale_deploy` on the server, registered by the script with `gh`; GitHub's host keys pinned from `gh api meta`). It deploys `origin/main`, into `/srv/rightwhale/app`. It refuses if HEAD is not pushed, if `infra/` or `sql/` have uncommitted changes (other files only get a note), or if tracked files were edited on the server; `--force` overrides with a warning.
- **Server-only files:** `infra/.env`, generated on the server on the first run (its own passwords) with `RW_SITE`, `COMPOSE_FILE=docker-compose.yml:docker-compose.server.yml` and `COMPOSE_PROFILES=dashboard`, so a plain `docker compose …` in `infra/` there uses the server overrides. `infra/docker-compose.server.yml`: Caddy on 80/443(+udp) with certificates in the `caddy_data` volume; db without the init scripts and the Data mount. The `Caddyfile` site address is `{$RW_SITE::8080}`: `:8080` on the Mac, the domain on the server.
- **Images:** each pinned image is checked for linux/arm64 (`docker buildx imagetools inspect`, all five pass 2026-12-07), then pulled and the API built on the server.
- **Data:** `Data/cogs` (TiTiler's mount, also served for download at `/cogs/` and mounted read-only in the API for the area ZIP's clipped COGs; 360 COGs, 1.1 GB, plus 304 Web Mercator display copies for the map in `Data/cogs/_display/<vintage>/`, 0.7 GB, step s31b) and `Data/public` (STAC, PMTiles, GeoParquet served by Caddy at `/stac/`, `/pmtiles/`, `/parquet/`; CLOUD_NATIVE_PLAN.md workstream 0), by rsync, incremental; server files are deleted only with `--delete-data`. The PMTiles archive the new code names (`infra/api/pmtiles.json`, written by s37; workstream C) must be in `Data/public/pmtiles` on the Mac, and on the server when `--no-data` is used, or the deploy stops before the code goes live. Step 8 creates the mount folders first, because Docker would create a missing bind-mount folder owned by root and a later rsync would fail.
- **Database:** restored only when it changed (fingerprint: last ok run in `catalog.runs`, latest `results.area_catalog.computed_at`, grid layer count) or with `--db`; `--no-db` skips it. `pg_dump -Fc` on the Mac → `/srv/rightwhale/dumps/` (newest two kept) → stop api+martin → drop and recreate the database from template0 → create/alter `rw_reader` with the server password and `default_transaction_read_only = on` (roles are not in a dump) → `pg_restore --exit-on-error` → `REVOKE TEMPORARY`, `ANALYZE` → fingerprint, SRIDs 910001/910002 and the reader role checked. The site is down for the few minutes of a restore. The custom SRIDs are in the dump (PostGIS dumps `spatial_ref_sys` rows outside the EPSG ranges).
- **Caddyfile changes:** when `infra/Caddyfile` differs from the deployed commit, the new file is checked with `caddy validate` in a throwaway container, then `web` is restarted (a few seconds). Neither `up -d` nor `caddy reload` would apply it: the running container keeps the old file. If the new file does not validate, Caddy is left running the previous config and the deploy stops.
- **Checks:** over HTTPS from the Mac, pinned to the server IP: `/api/health` vintage = the Mac's, page, report, a Martin tile, a TiTiler tile, `/tiles/catalog` 404, `/cog/info` 403, a COG Range request on `/cogs/…` 206, a Range request on the PMTiles archive `/api/health` names 206, a Range request on the vintage's GeoParquet grid file 206 with a day's cache, no listing at `/parquet/<vintage>/` (404), a TiTiler tile with the COG version (`v=` from `/api/health`) cached a year, `/api/health` naming the hillshade's display copy and a tile from it cached a year (when the Mac has copies), TiTiler running 2 workers, no listing at `/cogs/` and `/stac/` (404), HTTP→HTTPS 308; ports 5432, 5433, 8080 closed from outside; DNS.
- **Log:** every run writes `Data/_deploy/deploy_<time>.log`.
- **Cloudflare proxied (later):** add Cloudflare's IP ranges to `trusted_proxies` in the Caddyfile first, or every visitor counts as a few Cloudflare addresses for the per-client rate limit.
