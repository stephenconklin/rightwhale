#!/usr/bin/env bash
# deploy.sh: deploy (first run) or update (every later run) the dashboard stack on the Oracle Cloud server.
# Run on the Mac from anywhere inside the repo:
#   infra/oci/deploy.sh --dry-run     # read-only: checks everything, changes nothing on the Mac or the server
#   infra/oci/deploy.sh               # deploy / update
#
# Steps (HOSTING_OCI.md section 8):
#   0. Mac checks: refuses uncommitted changes under infra/ or sql/ (the stack's inputs; other files only warn) and a
#      HEAD that is not origin/main (push first). The server deploys origin/main, which must equal HEAD.
#   1. Server checks (read-only): data volume, Docker, deployed commit, database state, free space.
#   2. GitHub deploy key: first run makes ~/.ssh/rightwhale_deploy on the server and registers it as a READ-ONLY
#      deploy key with `gh`; GitHub's SSH host keys are pinned from `gh api meta` (no trust-on-first-use).
#   3. Code: git clone (first run) or fetch + reset --hard to that exact commit in /srv/rightwhale/app.
#      Refuses if files tracked by git were edited on the server.
#   4. infra/.env on the server: generated there on the first run (own passwords; the Mac's .env never leaves the
#      Mac), plus RW_SITE, COMPOSE_FILE and COMPOSE_PROFILES so a plain `docker compose` uses the server overrides.
#   5. Images: every pinned image is checked for a linux/arm64 build (from the Mac), then pulled and the API built
#      on the server.
#   6. Data: rsync Data/cogs (TiTiler's /cogs mount, also served for download at /cogs/) and Data/public (STAC,
#      PMTiles, GeoParquet served by Caddy at /stac/, /pmtiles/, /parquet/). Incremental; nothing is deleted on the
#      server unless --delete-data. The PMTiles archive the new code names (infra/api/pmtiles.json) must be in
#      Data/public/pmtiles, and on the server too with --no-data, or the deploy stops.
#   7. Database, only when it changed (fingerprint: last ok load in catalog.runs, area catalog time, grid layer
#      count) or with --db: pg_dump -Fc on the Mac, rsync, then on the server stop api+martin, recreate the
#      database (template0), create/alter the reader role (roles are not in a dump), pg_restore, re-apply
#      REVOKE TEMPORARY, ANALYZE, and compare the fingerprint. The site is down for the few minutes of the restore.
#   8. Creates the Caddy mount folders (Data/cogs, Data/public/*) if missing (Docker would make them root-owned),
#      then docker compose up -d (all services). If infra/Caddyfile changed since the deployed commit, the new file is
#      validated in a throwaway container and web (Caddy) is restarted: a single-file bind mount keeps showing the
#      old file to a running container after git replaces it, so neither up -d nor `caddy reload` would apply it.
#   9. Checks over HTTPS from the Mac (pinned to the server IP, so they work before DNS points there).
#
# Options: --dry-run  --db (force restore)  --no-db  --no-data  --delete-data  --force (deploy despite the checks
# in step 0/3, with a warning)  --host user@ip  --site domain
set -euo pipefail

HOST=${RW_HOST:-ubuntu@129.159.176.123}
SITE=${RW_SITE:-rightwhale.conklingeospatial.com}
GH_REPO=stephenconklin/rightwhale
BRANCH=main
SRV=/srv/rightwhale
APP=$SRV/app
KEYNAME=rightwhale_deploy                      # ~/.ssh/<KEYNAME> on the server
DRY=0; DB=auto; DATA=1; DELETE_DATA=0; FORCE=0
usage() { sed -n '2,/^set -euo/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit "${1:-0}"; }
while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY=1 ;;  --db) DB=force ;;  --no-db) DB=skip ;;  --no-data) DATA=0 ;;
    --delete-data) DELETE_DATA=1 ;;  --force) FORCE=1 ;;
    --host) HOST=$2; shift ;;  --site) SITE=$2; shift ;;
    -h|--help) usage 0 ;;  *) echo "unknown option: $1" >&2; usage 2 ;;
  esac; shift
done
IP=${HOST#*@}

ROOT=$(git rev-parse --show-toplevel); cd "$ROOT"
mkdir -p Data/_deploy
SUFFIX=""; [[ $DRY -eq 1 ]] && SUFFIX=_dryrun
LOG=Data/_deploy/deploy_$(date +%Y%m%d_%H%M%S)$SUFFIX.log
exec > >(tee -a "$LOG") 2>&1

BLOCKERS=(); WARNINGS=()
say()   { printf '\n==> %s\n' "$*"; }
note()  { printf '    %s\n' "$*"; }
warn()  { printf '    WARNING: %s\n' "$*"; WARNINGS+=("$*"); }
would() { printf '    [dry run] would %s\n' "$*"; }
die()   { printf '\nERROR: %s\n' "$*"; exit 1; }
# a check that stops a real deploy; in a dry run it is collected and reported at the end; --force downgrades it
block() { if [[ $FORCE -eq 1 ]]; then warn "$* (--force: continuing)"
          elif [[ $DRY -eq 1 ]]; then printf '    BLOCKER: %s\n' "$*"; BLOCKERS+=("$*")
          else die "$* (use --force to override)"; fi; }
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=15 -o ServerAliveInterval=30 "$HOST")
# run a bash script on the server; the script travels as an argument, so stdin stays free (default /dev/null)
rrun() { local s=$1; shift; "${SSH[@]}" "bash -c $(printf %q "set -euo pipefail; $s") rrun $(printf '%q ' "$@")"; }
lcompose() { (cd "$ROOT/infra" && docker compose "$@"); }
# SQL on stdin -> psql in the Mac's db container, as the owner role (credentials stay in the container's env)
lpsql() { lcompose exec -T db sh -c 'psql -X -q -At -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'; }
FINGERPRINT_SQL="SELECT (SELECT coalesce(max(run_id),0) FROM catalog.runs WHERE status='ok') || '|' ||
  (SELECT coalesce(to_char(max(computed_at) AT TIME ZONE 'UTC','YYYY-MM-DD\"T\"HH24:MI:SS'),'-') FROM results.area_catalog) || '|' ||
  (SELECT count(*) FROM grid.layer);"

echo "deploy.sh $(date '+%Y-%m-%d %H:%M:%S %Z')  host=$HOST site=$SITE  dry_run=$DRY db=$DB data=$DATA delete_data=$DELETE_DATA force=$FORCE"
echo "log: $LOG"

# ---- 0. Mac checks ---------------------------------------------------------------------------------------------------
say "0. Mac: tools and git state"
for t in git gh docker rsync ssh curl; do command -v "$t" >/dev/null || die "missing tool on the Mac: $t"; done
gh auth status >/dev/null 2>&1 || die "gh is not logged in (gh auth login)"
git fetch -q origin "$BRANCH"
HEAD_SHA=$(git rev-parse HEAD); SHA=$(git rev-parse "origin/$BRANCH")
note "HEAD $(git log -1 --format='%h %s' HEAD)"
note "origin/$BRANCH $(git log -1 --format='%h %s' "$SHA")"
if [[ "$HEAD_SHA" != "$SHA" ]]; then
  ahead=$(git rev-list --count "$SHA..HEAD"); behind=$(git rev-list --count "HEAD..$SHA")
  block "HEAD is not origin/$BRANCH ($ahead commit(s) not pushed, $behind not pulled); the server can only deploy what is on GitHub"
fi
STACK_DIRTY=$(git status --porcelain -- infra sql)
OTHER_DIRTY=$(git status --porcelain | grep -vE '^.. "?(infra|sql)/' || true)
[[ -n "$STACK_DIRTY" ]] && { echo "$STACK_DIRTY" | sed 's/^/      /'; block "uncommitted changes in infra/ or sql/ would NOT be deployed; commit and push them"; }
[[ -n "$OTHER_DIRTY" ]] && note "uncommitted changes outside the stack (not deployed, not needed): $(echo "$OTHER_DIRTY" | wc -l | tr -d ' ') file(s)"
note "will deploy $(git log -1 --format='%h' "$SHA")"

# ---- 1. server state (read-only) -------------------------------------------------------------------------------------
say "1. Server: state"
"${SSH[@]}" true </dev/null || die "cannot SSH to $HOST"
STATE=$(rrun '
  APP=$1; KEY=$2
  mountpoint -q /srv/rightwhale && echo mount=1 || echo mount=0
  docker info >/dev/null 2>&1 && echo docker=1 || echo docker=0
  echo free_gb=$(df -BG --output=avail /srv/rightwhale | tail -1 | tr -dc 0-9)
  [[ -f ~/.ssh/$KEY ]] && echo key=1 || echo key=0
  if [[ -d $APP/.git ]]; then echo app=1; echo sha=$(git -C "$APP" rev-parse HEAD)
    echo dirty=$(git -C "$APP" status --porcelain --untracked-files=no | wc -l)
  else echo app=0; echo sha=none; echo dirty=0; fi
  [[ -f $APP/infra/.env ]] && echo env=1 || echo env=0
  [[ -d $APP/Data/cogs ]] && echo cogs=$(find "$APP/Data/cogs" -type f | wc -l) || echo cogs=0
  if [[ -f $APP/infra/.env ]] && cd "$APP/infra" && [[ -n $(docker compose ps -q --status running db 2>/dev/null) ]]; then
    echo dbup=1
    fp=$(docker compose exec -T db sh -c "psql -X -q -At -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\"" <<<"$3" 2>/dev/null | tail -1) || true
    echo "dbfp=${fp:-none}"
  else echo dbup=0; echo dbfp=none; fi
  echo running=$( [[ -f '"$APP"'/infra/.env ]] && cd '"$APP"'/infra && docker compose ps --services --status running 2>/dev/null | tr "\n" " " )
' "$APP" "$KEYNAME" "$FINGERPRINT_SQL" </dev/null)
sv() { echo "$STATE" | sed -n "s/^$1=//p" | head -1; }
S_MOUNT=$(sv mount); S_DOCKER=$(sv docker); S_FREE=$(sv free_gb); S_KEY=$(sv key); S_APP=$(sv app); S_SHA=$(sv sha)
S_DIRTY=$(sv dirty); S_ENV=$(sv env); S_COGS=$(sv cogs); S_DBUP=$(sv dbup); S_DBFP=$(sv dbfp); S_RUNNING=$(sv running)
note "data volume mounted: $S_MOUNT   docker: $S_DOCKER   free on /srv/rightwhale: ${S_FREE} GB"
note "deploy key: $S_KEY   repo: $S_APP (commit ${S_SHA:0:7})   .env: $S_ENV   COG files: $S_COGS"
note "db running: $S_DBUP   db fingerprint: $S_DBFP   services running: ${S_RUNNING:-none}"
[[ "$S_MOUNT" == 1 ]] || die "/srv/rightwhale is not mounted on the server (HOSTING_OCI.md section 1)"
[[ "$S_DOCKER" == 1 ]] || die "docker does not work for $HOST (is the user in the docker group?)"
[[ "${S_FREE:-0}" -ge 10 ]] || die "less than 10 GB free on /srv/rightwhale"
[[ "$S_DIRTY" == 0 ]] || block "$S_DIRTY tracked file(s) edited on the server in $APP; a deploy resets them"
if [[ "$S_APP" == 1 && "$S_SHA" != "$SHA" ]]; then
  if git cat-file -e "$S_SHA^{commit}" 2>/dev/null; then
    note "changes since the deployed commit: $(git rev-list --count "$S_SHA..$SHA") commit(s); stack files:"
    git diff --stat "$S_SHA" "$SHA" -- infra sql | sed 's/^/      /'
  fi
elif [[ "$S_APP" == 1 ]]; then note "server already at this commit"; fi
CADDY_CHANGED=0
if [[ "$S_APP" == 1 && "$S_SHA" != "$SHA" ]]; then
  if ! git cat-file -e "$S_SHA^{commit}" 2>/dev/null || ! git diff --quiet "$S_SHA" "$SHA" -- infra/Caddyfile; then
    CADDY_CHANGED=1; note "infra/Caddyfile changed: Caddy will be validated and restarted in step 8"
  fi
fi

# ---- 2. deploy key -------------------------------------------------------------------------------------------------
say "2. GitHub deploy key (read-only)"
GH_HOSTKEYS=$(gh api meta --jq '.ssh_keys[] | "github.com " + .')
[[ -n "$GH_HOSTKEYS" ]] || die "could not read GitHub's SSH host keys from gh api meta"
if [[ "$S_KEY" == 0 ]]; then
  if [[ $DRY -eq 1 ]]; then would "create ~/.ssh/$KEYNAME on the server and add it to $GH_REPO as a read-only deploy key"
  else
    rrun 'ssh-keygen -q -t ed25519 -N "" -C "rightwhale-oci-deploy" -f ~/.ssh/$1' "$KEYNAME" </dev/null
    PUB=$(rrun 'cat ~/.ssh/$1.pub' "$KEYNAME" </dev/null)
    printf '%s\n' "$PUB" | gh repo deploy-key add - -R "$GH_REPO" -t "rightwhale-oci-server ($(date +%F))"
    note "deploy key created and registered (read-only)"
  fi
else
  PUB=$(rrun 'cat ~/.ssh/$1.pub' "$KEYNAME" </dev/null | awk '{print $1" "$2}')
  # gh 2.97 returns the REST field read_only even for --json readOnly; older gh returns readOnly
  REG=$(gh repo deploy-key list -R "$GH_REPO" --json key,readOnly,title --jq ".[] | select(.key == \"$PUB\") | \"\(.title) readOnly=\(if has(\"read_only\") then .read_only else .readOnly end)\"")
  if [[ -z "$REG" ]]; then block "the server's key ~/.ssh/$KEYNAME is not a deploy key of $GH_REPO (add it: gh repo deploy-key add)"
  elif [[ "$REG" != *readOnly=true* ]]; then warn "deploy key has write access: $REG (remove it and rerun to make a read-only one)"
  else note "registered: $REG"; fi
fi
GIT_SSH="ssh -i ~/.ssh/$KEYNAME -o IdentitiesOnly=yes -o UserKnownHostsFile=~/.ssh/known_hosts_github -o StrictHostKeyChecking=yes"
if [[ $DRY -eq 1 ]]; then
  would "pin GitHub's host keys in ~/.ssh/known_hosts_github on the server"
  if [[ "$S_KEY" == 1 ]]; then
    printf '%s\n' "$GH_HOSTKEYS" > Data/_deploy/.gh_hostkeys
    rrun 'tmp=$(mktemp); cat > "$tmp"; GIT_SSH_COMMAND="ssh -i ~/.ssh/$1 -o IdentitiesOnly=yes -o UserKnownHostsFile=$tmp -o StrictHostKeyChecking=yes" \
          git ls-remote "git@github.com:$2.git" "refs/heads/$3" | cut -c1-7 | sed "s/^/    server can read GitHub: $3 = /"; rm -f "$tmp"' \
          "$KEYNAME" "$GH_REPO" "$BRANCH" < Data/_deploy/.gh_hostkeys || block "the server cannot read $GH_REPO with its deploy key"
    rm -f Data/_deploy/.gh_hostkeys
  fi
else
  printf '%s\n' "$GH_HOSTKEYS" | rrun 'umask 077; cat > ~/.ssh/known_hosts_github'
fi

# ---- 3. code -------------------------------------------------------------------------------------------------------
say "3. Code -> $APP"
if [[ $DRY -eq 1 ]]; then
  if [[ "$S_APP" == 0 ]]; then would "git clone $GH_REPO into $APP and check out ${SHA:0:7}"
  elif [[ "$S_SHA" == "$SHA" ]]; then note "already at ${SHA:0:7}"
  else would "fetch and reset --hard $APP from ${S_SHA:0:7} to ${SHA:0:7}"; fi
else
  rrun '
    APP=$1; SHA=$2; BRANCH=$3; REPO=$4; GIT_SSH=$5
    if [[ ! -d $APP/.git ]]; then
      GIT_SSH_COMMAND="$GIT_SSH" git clone -q --branch "$BRANCH" "git@github.com:$REPO.git" "$APP"
    fi
    cd "$APP"
    git config core.sshCommand "$GIT_SSH"
    git fetch -q origin "$BRANCH"
    git reset -q --hard "$SHA"
    echo "    now at $(git log -1 --format="%h %s")"
  ' "$APP" "$SHA" "$BRANCH" "$GH_REPO" "$GIT_SSH" </dev/null
fi

# ---- 4. server .env --------------------------------------------------------------------------------------------------
say "4. Server infra/.env"
if [[ $DRY -eq 1 ]]; then
  [[ "$S_ENV" == 0 ]] && would "generate infra/.env on the server (new random passwords, mode 600)" || note "exists (kept)"
  would "set RW_SITE=$SITE, COMPOSE_FILE=docker-compose.yml:docker-compose.server.yml, COMPOSE_PROFILES=dashboard in it"
else
  rrun '
    ENV=$1/infra/.env; SITE=$2; umask 077
    if [[ ! -f $ENV ]]; then
      python3 -c "import secrets; print(f\"POSTGRES_DB=rightwhale\nPOSTGRES_USER=rw\nPOSTGRES_PASSWORD={secrets.token_urlsafe(24)}\nREADER_USER=rw_reader\nREADER_PASSWORD={secrets.token_urlsafe(24)}\")" > "$ENV.tmp"
      mv "$ENV.tmp" "$ENV"; echo "    generated (passwords not shown)"
    fi
    setkv() { grep -q "^$1=" "$ENV" && sed -i "s|^$1=.*|$1=$2|" "$ENV" || echo "$1=$2" >> "$ENV"; }
    setkv RW_SITE "$SITE"
    setkv COMPOSE_FILE docker-compose.yml:docker-compose.server.yml
    setkv COMPOSE_PROFILES dashboard
    chmod 600 "$ENV"; echo "    RW_SITE, COMPOSE_FILE, COMPOSE_PROFILES set"
  ' "$APP" "$SITE" </dev/null
fi

# ---- 5. images -------------------------------------------------------------------------------------------------------
say "5. Images: linux/arm64 check, pull, build"
IMAGES=$(grep -E '^[[:space:]]+image:' infra/docker-compose.yml | awk '{print $2}'; awk '/^FROM /{print $2}' infra/api/Dockerfile)
NOARM=0
for img in $IMAGES; do
  plats=$(docker buildx imagetools inspect "$img" 2>/dev/null | awk '/Platform:/{print $2}' | tr '\n' ' ') || plats=""
  if [[ " $plats " == *" linux/arm64 "* || " $plats " == *" linux/arm64/"* ]]; then note "arm64 ok   ${img%%@*}"
  elif [[ -z "$plats" ]]; then warn "could not inspect ${img} (registry unreachable?); the pull on the server will tell"
  else printf '    NO ARM64  %s (has: %s)\n' "$img" "$plats"; NOARM=1; fi
done
[[ $NOARM -eq 0 ]] || block "an image has no linux/arm64 build (above); pin a multi-arch digest or another image"
if [[ $DRY -eq 1 ]]; then would "docker compose pull --ignore-buildable, then docker compose build api (on the server)"
else
  rrun 'cd "$1/infra"; docker compose pull -q --ignore-buildable; docker compose build -q api; echo "    pulled and built"' "$APP" </dev/null \
    || die "pull/build failed on the server (output above); an image without linux/arm64 shows as 'no matching manifest'"
fi

# ---- 6. data ---------------------------------------------------------------------------------------------------------
say "6. Data: Data/cogs -> $APP/Data/cogs"
L_COGS=$(find Data/cogs -type f ! -name '.DS_Store' ! -name '*.aux.xml' | wc -l | tr -d ' ')
note "Mac: $L_COGS files, $(du -sh Data/cogs | cut -f1)"
RS=(rsync -a --partial --exclude .DS_Store --exclude '*.aux.xml' -e "ssh -o BatchMode=yes")
if [[ $DATA -eq 0 ]]; then note "skipped (--no-data)"
elif [[ $DRY -eq 1 ]]; then
  if [[ "$S_COGS" == 0 ]]; then would "copy all $L_COGS files (nothing there yet)"
  else
    CH=$("${RS[@]}" -n --delete --itemize-changes Data/cogs/ "$HOST:$APP/Data/cogs/" | grep -v '/$' || true)
    nnew=$(echo "$CH" | grep -c '^[<>]f' || true); ndel=$(echo "$CH" | grep -c '^\*deleting' || true)
    would "copy $nnew new/changed file(s)"
    [[ $ndel -gt 0 ]] && note "$ndel file(s) on the server are not on the Mac: kept$([[ $DELETE_DATA -eq 1 ]] && echo ', DELETED with --delete-data')"
  fi
else
  DEL=(); [[ $DELETE_DATA -eq 1 ]] && DEL=(--delete)
  "${RS[@]}" ${DEL[@]+"${DEL[@]}"} --stats --rsync-path="mkdir -p $APP/Data/cogs && rsync" Data/cogs/ "$HOST:$APP/Data/cogs/" \
    | grep -E 'Number of (regular )?files transferred|Total transferred file size|deleting' | sed 's/^/    /' || true
fi
# published files (CLOUD_NATIVE_PLAN workstream 0), written by the pipeline; an empty or missing folder is fine
if [[ $DATA -eq 1 && -d Data/public ]]; then
  L_PUB=$(find Data/public -type f ! -name '.DS_Store' | wc -l | tr -d ' ')
  if [[ $DRY -eq 1 ]]; then would "rsync Data/public ($L_PUB files on the Mac) -> $APP/Data/public"
  else
    note "Data/public: $L_PUB files"
    "${RS[@]}" ${DEL[@]+"${DEL[@]}"} --stats --rsync-path="mkdir -p $APP/Data/public && rsync" Data/public/ "$HOST:$APP/Data/public/" \
      | grep -E 'Number of (regular )?files transferred|Total transferred file size|deleting' | sed 's/^/    /' || true
  fi
fi
# the PMTiles archive the new code names (infra/api/pmtiles.json, written by s37; CLOUD_NATIVE_PLAN workstream C) must be on
# the server before the code goes live, or the page's static overlays would have no tiles
PMF=$(grep -o 'static_[0-9a-f]\{8\}\.pmtiles' infra/api/pmtiles.json 2>/dev/null | head -1 || true)
if [[ -n $PMF ]]; then
  [[ -f Data/public/pmtiles/$PMF ]] || block "infra/api/pmtiles.json names $PMF, which is not in Data/public/pmtiles (run pipeline step s37)"
  if [[ $DATA -eq 0 || $DRY -eq 1 ]]; then
    if rrun 'test -f "$1/Data/public/pmtiles/$2"' "$APP" "$PMF"; then note "PMTiles archive $PMF: on the server"
    elif [[ $DATA -eq 1 ]]; then note "PMTiles archive $PMF: not on the server yet; the Data/public copy above brings it"
    else block "--no-data, but the server has no Data/public/pmtiles/$PMF (deploy without --no-data)"; fi
  fi
fi

# ---- 7. database -----------------------------------------------------------------------------------------------------
say "7. Database"
[[ -n $(lcompose ps -q --status running db 2>/dev/null) ]] || die "the Mac's db container is not running (cd infra && docker compose up -d db)"
L_DBFP=$(lpsql <<<"$FINGERPRINT_SQL" | tail -1)
L_SIZE=$(lpsql <<<"SELECT pg_size_pretty(pg_database_size(current_database()));" | tail -1)
note "Mac fingerprint (run|area catalog|layers): $L_DBFP, size $L_SIZE"
note "server fingerprint: $S_DBFP"
DO_DB=0
case $DB in force) DO_DB=1 ;; skip) note "skipped (--no-db)" ;; auto) [[ "$L_DBFP" != "$S_DBFP" ]] && DO_DB=1 || note "unchanged: skipped (--db forces a restore)" ;; esac
if [[ $DO_DB -eq 1 && $DRY -eq 1 ]]; then
  would "pg_dump -Fc on the Mac ($L_SIZE database), rsync it to $SRV/dumps/, stop api+martin, recreate the database,"
  would "create/alter the reader role, pg_restore, REVOKE TEMPORARY, ANALYZE, check the fingerprint (site down a few minutes)"
elif [[ $DO_DB -eq 1 ]]; then
  DUMP=Data/_deploy/rightwhale_$(date +%Y%m%d_%H%M%S).dump
  note "dumping to $DUMP ..."
  lcompose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc -Z 6' > "$DUMP.part" </dev/null
  mv "$DUMP.part" "$DUMP"
  NTOC=$(lcompose exec -T db pg_restore -l < "$DUMP" | grep -vc '^;' || true)
  [[ "$NTOC" -gt 100 ]] || die "dump looks wrong ($NTOC entries)"
  note "dump $(du -h "$DUMP" | cut -f1), $NTOC entries"
  find Data/_deploy -name 'rightwhale_*.dump' ! -path "$DUMP" -delete     # keep only the newest on the Mac
  "${RS[@]}" --rsync-path="mkdir -p $SRV/dumps && rsync" "$DUMP" "$HOST:$SRV/dumps/"
  rrun '
    APP=$1; DUMPFILE=$2; FP_SQL=$3
    cd "$APP/infra"; set -a; . ./.env; set +a
    docker compose up -d --wait db
    docker compose stop api martin 2>/dev/null || true
    psql_as() { docker compose exec -T db psql -X -q -At -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$1"; }
    echo "    recreating database $POSTGRES_DB and role $READER_USER"
    psql_as postgres <<SQL
DROP DATABASE IF EXISTS $POSTGRES_DB WITH (FORCE);
CREATE DATABASE $POSTGRES_DB OWNER $POSTGRES_USER TEMPLATE template0;
DO \$\$BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '"'"'$READER_USER'"'"') THEN CREATE ROLE $READER_USER LOGIN; END IF; END\$\$;
ALTER ROLE $READER_USER WITH LOGIN PASSWORD '"'"'$READER_PASSWORD'"'"';
ALTER ROLE $READER_USER SET default_transaction_read_only = on;
SQL
    echo "    pg_restore (single stream; several minutes) ..."
    t0=$(date +%s)
    docker compose exec -T db pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --exit-on-error < "$DUMPFILE"
    echo "    restored in $(( $(date +%s) - t0 )) s; ANALYZE ..."
    psql_as "$POSTGRES_DB" <<SQL
REVOKE TEMPORARY ON DATABASE $POSTGRES_DB FROM PUBLIC;
ANALYZE;
SQL
    echo "dbfp=$(psql_as "$POSTGRES_DB" <<<"$FP_SQL" | tail -1)"
    echo "srid=$(psql_as "$POSTGRES_DB" <<<"SELECT count(*) FROM spatial_ref_sys WHERE srid IN (910001, 910002);")"
    echo "reader=$(docker compose exec -T db psql -X -At -U "$READER_USER" -d "$POSTGRES_DB" <<<"SELECT current_setting('"'"'default_transaction_read_only'"'"') || '"'"' '"'"' || (SELECT count(*) FROM tiles.ref_land_ne10m);" | tail -1)"
    ls -1t '"$SRV"'/dumps/rightwhale_*.dump | tail -n +3 | xargs -r rm -f     # keep the newest two on the server
  ' "$APP" "$SRV/dumps/$(basename "$DUMP")" "$FINGERPRINT_SQL" </dev/null | tee Data/_deploy/.restore_out
  R=$(cat Data/_deploy/.restore_out); rm -f Data/_deploy/.restore_out
  rv() { echo "$R" | sed -n "s/^$1=//p" | tail -1; }
  [[ "$(rv dbfp)" == "$L_DBFP" ]] || die "server fingerprint $(rv dbfp) differs from the Mac's $L_DBFP after the restore"
  [[ "$(rv srid)" == 2 ]] || die "custom SRIDs 910001/910002 missing after the restore"
  [[ "$(rv reader)" == on\ * ]] || die "reader role check failed: '$(rv reader)' (expected read-only on and a row count)"
  note "restore checked: fingerprint matches, SRIDs present, reader role read-only and can read tiles"
fi

# ---- 8. start --------------------------------------------------------------------------------------------------------
say "8. Start the stack"
if [[ $DRY -eq 1 ]]; then
  would "docker compose up -d --remove-orphans (db, martin, titiler, api, web on 80/443)"
  [[ $CADDY_CHANGED -eq 1 ]] && would "validate the new Caddyfile, then restart web (Caddy) so it reads it"
else
  rrun 'mkdir -p "$1/Data/cogs" "$1/Data/public/stac" "$1/Data/public/pmtiles" "$1/Data/public/parquet"
        cd "$1/infra"
        if [[ $2 == 1 ]]; then
          if ! out=$(docker compose run --rm --no-deps -T web caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile 2>&1); then
            echo "$out" | tail -15 | sed "s/^/    /"
            echo "    ERROR: the new Caddyfile does not validate; Caddy was NOT restarted and still runs the previous config."
            echo "    Fix infra/Caddyfile, push, and deploy again. Do not restart web until then."; exit 1
          fi
          echo "    Caddyfile valid"
        fi
        docker compose up -d --remove-orphans --wait 2>&1 | tail -3 | sed "s/^/    /"
        if [[ $2 == 1 ]]; then docker compose restart web >/dev/null; echo "    web (Caddy) restarted with the new Caddyfile"; fi
        docker compose ps --format "    {{.Service}}: {{.Status}}"' "$APP" "$CADDY_CHANGED" </dev/null \
    || die "step 8 failed (output above)"
fi

# ---- 9. checks -------------------------------------------------------------------------------------------------------
say "9. Checks from the Mac"
DNS=$(dig +short "$SITE" 2>/dev/null | tail -1)
[[ "$DNS" == "$IP" ]] && note "DNS $SITE -> $DNS ok" || warn "DNS $SITE -> '${DNS:-nothing}', not $IP (Cloudflare proxied, or not set)"
closed() { if nc -z -G 3 "$IP" "$1" 2>/dev/null; then warn "port $1 is reachable from outside"; else note "port $1 closed from outside: ok"; fi; }
closed 5433; closed 5432; closed 8080
FAILS=0
if [[ $DRY -eq 1 ]]; then would "check over HTTPS: health + vintage, page, Martin tile, TiTiler tile (and its year-long cache with the COG version), TiTiler 2 workers, COG, PMTiles and GeoParquet Range requests, blocked routes and listings, HTTP->HTTPS"
else
  C=(curl -s -o /dev/null --max-time 20 --resolve "$SITE:443:$IP" --resolve "$SITE:80:$IP" -w '%{http_code}')
  note "waiting for HTTPS (Caddy obtains the certificate on first start) ..."
  for i in $(seq 1 24); do [[ "$("${C[@]}" "https://$SITE/api/health")" == 200 ]] && break; sleep 5; done
  L_VINT=$(lpsql <<<"SELECT grid.current_vintage();" | tail -1)
  H=$(curl -s --max-time 20 --resolve "$SITE:443:$IP" "https://$SITE/api/health" || true)
  chk() { local want=$1 path=$2 got; got=$("${C[@]}" "$path"); if [[ "$got" == "$want" ]]; then note "$got ok   $path"; else printf '    FAIL %s (wanted %s)  %s\n' "$got" "$want" "$path"; FAILS=$((FAILS+1)); fi; }
  [[ "$H" == *"\"$L_VINT\""* ]] && note "health: vintage $L_VINT matches the Mac" || { printf '    FAIL health: %s\n' "${H:-no answer}"; FAILS=$((FAILS+1)); }
  chk 200 "https://$SITE/"
  chk 200 "https://$SITE/report"
  chk 200 "https://$SITE/tiles/ref_land_ne10m/5/9/11"
  chk 200 "https://$SITE/cog/tiles/WebMercatorQuad/5/9/11.png?url=%2Fcogs%2F$L_VINT%2Fcovariates%2Fgebco2026_hillshade_1km_range_laea.tif&rescale=0,255"
  chk 404 "https://$SITE/tiles/catalog"
  # static publishing: COGs by Range request (206), no directory listings
  got=$("${C[@]}" -H 'Range: bytes=0-99' "https://$SITE/cogs/$L_VINT/covariates/gebco2026_hillshade_1km_range_laea.tif")
  if [[ "$got" == 206 ]]; then note "206 ok   https://$SITE/cogs/.../gebco2026_hillshade_1km_range_laea.tif (Range)"
  else printf '    FAIL %s (wanted 206)  COG Range request\n' "$got"; FAILS=$((FAILS+1)); fi
  # the PMTiles archive /api/health names: Range request 206 (CLOUD_NATIVE_PLAN workstream C)
  H_PMF=$(grep -o 'static_[0-9a-f]\{8\}\.pmtiles' <<<"$H" | head -1 || true)
  if [[ -z $H_PMF ]]; then note "health names no PMTiles archive (the page takes every layer from Martin)"
  else
    got=$("${C[@]}" -H 'Range: bytes=0-126' "https://$SITE/pmtiles/$H_PMF")
    if [[ "$got" == 206 ]]; then note "206 ok   https://$SITE/pmtiles/$H_PMF (Range)"
    else printf '    FAIL %s (wanted 206)  PMTiles archive %s\n' "$got" "$H_PMF"; FAILS=$((FAILS+1)); fi
  fi
  # the GeoParquet grid file of the vintage (CLOUD_NATIVE_PLAN workstream B, step s38): Range request 206, cached a day
  if [[ -f Data/public/parquet/$L_VINT/grid_$L_VINT.parquet ]]; then
    hd=$(curl -s -o /dev/null -D - --max-time 20 --resolve "$SITE:443:$IP" -H 'Range: bytes=0-3' -w '%{http_code}' "https://$SITE/parquet/$L_VINT/grid_$L_VINT.parquet" | tr -d '\r' || true)
    cc=$(grep -i '^cache-control:' <<<"$hd" | cut -d' ' -f2- || true)
    if [[ "${hd: -3}" == 206 && "$cc" == 'public, max-age=86400' ]]; then note "206 ok   https://$SITE/parquet/$L_VINT/grid_$L_VINT.parquet (Range, cached a day)"
    else printf '    FAIL GeoParquet grid file: %s, Cache-Control %s (wanted 206, a day)\n' "${hd: -3}" "${cc:-none}"; FAILS=$((FAILS+1)); fi
  fi
  # TiTiler tiles with the COG version from /api/health are cached for a year; TiTiler runs 2 workers (2026-12-08)
  H_COGV=$(grep -o '"cogs_version":"[0-9a-f]\{12\}"' <<<"$H" | grep -o '[0-9a-f]\{12\}' || true)
  if [[ -z $H_COGV ]]; then printf '    FAIL health gives no cogs_version\n'; FAILS=$((FAILS+1))
  else
    cc=$(curl -s -o /dev/null -D - --max-time 20 --resolve "$SITE:443:$IP" "https://$SITE/cog/tiles/WebMercatorQuad/5/9/11.png?url=%2Fcogs%2F$L_VINT%2Fcovariates%2Fgebco2026_hillshade_1km_range_laea.tif&rescale=0,255&v=$H_COGV" | tr -d '\r' | grep -i '^cache-control:' | cut -d' ' -f2- || true)
    if [[ "$cc" == 'public, max-age=31536000, immutable' ]]; then note "TiTiler tile with v=$H_COGV: cached a year ok"
    else printf '    FAIL TiTiler tile with v=%s: Cache-Control %s\n' "$H_COGV" "${cc:-none}"; FAILS=$((FAILS+1)); fi
    # the map's Web Mercator display copies (CLOUD_NATIVE_PLAN follow-up F, step s31b): health names the hillshade's copy
    # when the Mac has one, and TiTiler draws a tile from it (cached a year)
    if [[ -f Data/cogs/_display/$L_VINT/covariates/gebco2026_hillshade_1km_range_laea.tif ]]; then
      hs="/cogs/_display/$L_VINT/covariates/gebco2026_hillshade_1km_range_laea.tif"
      if [[ "$H" != *"\"hillshade\":\"$hs\""* ]]; then printf '    FAIL health does not name the hillshade display copy\n'; FAILS=$((FAILS+1))
      else
        hd=$(curl -s -o /dev/null -D - -w '%{http_code}' --max-time 20 --resolve "$SITE:443:$IP" "https://$SITE/cog/tiles/WebMercatorQuad/5/9/11.png?url=${hs//\//%2F}&rescale=0,255&v=$H_COGV" | tr -d '\r' || true)
        cc=$(grep -i '^cache-control:' <<<"$hd" | cut -d' ' -f2- || true)
        if [[ "${hd: -3}" == 200 && "$cc" == 'public, max-age=31536000, immutable' ]]; then note "200 ok   display copy tile (hillshade), cached a year"
        else printf '    FAIL display copy tile: %s, Cache-Control %s\n' "${hd: -3}" "${cc:-none}"; FAILS=$((FAILS+1)); fi
      fi
    fi
  fi
  nw=$(rrun 'docker exec rightwhale-titiler-1 sh -c "ps -eo args | grep -c \"[b]in/gunicorn -k\""' || true)
  if [[ "$nw" == 3 ]]; then note "TiTiler: 2 workers ok"
  else printf '    FAIL TiTiler gunicorn processes: %s (wanted 3: the master and 2 workers)\n' "${nw:-?}"; FAILS=$((FAILS+1)); fi
  chk 404 "https://$SITE/cogs/"
  chk 404 "https://$SITE/stac/"
  chk 404 "https://$SITE/parquet/$L_VINT/"
  chk 403 "https://$SITE/cog/info?url=/etc/passwd"
  chk 308 "http://$SITE/"
fi

# ---- summary ---------------------------------------------------------------------------------------------------------
say "Summary"
if [[ $DRY -eq 1 ]]; then
  note "dry run: nothing was changed on the Mac or the server (except this log in Data/_deploy/)"
  note "would deploy ${SHA:0:7}; database: $([[ $DO_DB -eq 1 ]] && echo restore || echo skip); data: $([[ $DATA -eq 1 ]] && echo rsync || echo skip)"
else
  note "deployed ${SHA:0:7} to $HOST; https://$SITE/  checks failed: $FAILS"
fi
for w in ${WARNINGS[@]+"${WARNINGS[@]}"}; do note "warning: $w"; done
for b in ${BLOCKERS[@]+"${BLOCKERS[@]}"}; do note "BLOCKER (a real run would stop): $b"; done
[[ ${#BLOCKERS[@]} -eq 0 && $FAILS -eq 0 ]] || exit 1
