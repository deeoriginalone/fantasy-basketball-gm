#!/usr/bin/env bash
# refresh-backup-readiness.sh — V2.3.3.5 / V2.3.3.5A operator backup gate for the Daily Matchup refresh controls.
#
# Produces a restore-validated PostgreSQL backup and, ONLY if every step passed, the manifest that the API's
# backup gate (app/features/waivers/matchup_refresh.py::backup_readiness) accepts. Run it on the Docker host as the
# operator, shortly before enabling/using the Daily Matchup refresh controls. It never modifies the source database.
# V2.3.3.5A: there is NO default target; the source container (or compose project+service) and the database name
# must be given explicitly, and --yes is still required.
#
# Fix Round 1 (B5): the dry run (no --yes) creates nothing (no directory, no chmod, no file); a real run holds an
# exclusive flock on the output directory (a concurrent run fails fast), names its dump with a UTC timestamp plus a
# random suffix (created exclusively, never overwriting), and a failing run deletes only the dump it created itself
# and never the dump referenced by the current manifest.
#
# Steps (any failure exits non-zero, deletes this run's dump and writes NO manifest):
#   1. One REPEATABLE READ READ ONLY transaction on the source database exports a snapshot and counts the rows of
#      every public base table (table inventory); `pg_dump -Fc --snapshot=<that snapshot>` dumps exactly that state.
#   2. The dump (umask 077) is chmod 600, checked for the PGDMP custom-format magic, hashed (sha256) and sized.
#   3. A throwaway postgres:16-alpine container on a new `--internal` network (tmpfs data, no published ports)
#      runs `pg_restore --list` (entry count recorded) and restores it with `pg_restore --exit-on-error`; every
#      table's row count must equal the inventory and the table sets must match. The container and network are
#      always removed.
#   4. The manifest (mode 600) is written atomically beside the dump (same directory; the API resolves the dump there):
#      {"manifest_version":2,"format":"custom","sha256","size_bytes","created_at","restore_validated":true,
#       "restore_validated_at","database","table_inventory":{table:rows},"file_mode":"0600","dump_file":<basename>,
#       "pg_restore_list_ok":true,"pg_restore_list_entries":N,
#       "restore_validation":{"method":"disposable_container","image":...,"tables_compared":N,"row_counts_match":true}}
#      created_at is stamped when the snapshot is exported (the instant the dump represents).
#
# Trust model (V2.3.3.5A): the API gate checks the manifest's fields, private mode, age and restore-validation
# evidence AND re-verifies the dump itself (regular file, not a symlink, mode 0600, PGDMP magic, exact size, sha256).
# Mount the output directory (manifest + dump) READ-ONLY into the api container. Keep it private to the operator.
# Retention: this script never deletes older dumps (only its own dump of a failed run, and never the one the current
# manifest references); the operator prunes old *.dump files. backups/ is git-ignored.
#
# Usage:
#   scripts/refresh-backup-readiness.sh --yes -d DB_NAME (-c CONTAINER | -p COMPOSE_PROJECT -s DB_SERVICE)
#                                       [-U DB_USER] [-o OUTPUT_DIR] [-m MANIFEST_PATH]
#   Without --yes (or CONFIRM=yes) the script only prints the target it would back up and exits 3.
#
# Options / environment (flags win; nothing defaults to a production target):
#   -c  FBGM_BACKUP_SOURCE_CONTAINER  source database container name/id
#   -p  COMPOSE_PROJECT          compose project name (with -s; alternative to -c)
#   -s  DB_SERVICE               compose database service (with -p)
#   -d  DB_NAME                  database to dump (required)
#   -U  DB_USER                  default: the source container's POSTGRES_USER, else postgres
#   -o  BACKUP_OUTPUT_DIR        directory for the dump           (default: ./backups/refresh-readiness)
#   -m  MANIFEST_PATH            manifest to write; must be in OUTPUT_DIR (default: <OUTPUT_DIR>/refresh-backup-manifest.json)
#       RESTORE_IMAGE            throwaway restore image          (default: postgres:16-alpine)
#       FBGM_BACKUP_FAULT        validation-only fault injection: "corrupt" (truncate the dump), "rowcount"
#                                (perturb one inventory count), "inventory_eof" (end the inventory session before
#                                its end marker) or "notcustom" (overwrite the magic). Refused unless -c names a
#                                container whose name does not start with "fantasy-basketball-gm".
#
# The API reads the manifest from Settings.refresh_backup_manifest_path (env REFRESH_BACKUP_MANIFEST_PATH, mounted
# read-only into the api container together with the dump) and requires age <= REFRESH_BACKUP_MAX_AGE_HOURS (default 12).
set -euo pipefail
umask 077

SRC_CONTAINER="${FBGM_BACKUP_SOURCE_CONTAINER:-}"
PROJECT="${COMPOSE_PROJECT:-}"
SERVICE="${DB_SERVICE:-}"
DB_NAME="${DB_NAME:-}"
DB_USER="${DB_USER:-}"
OUT_DIR="${BACKUP_OUTPUT_DIR:-./backups/refresh-readiness}"
MANIFEST="${MANIFEST_PATH:-}"
RESTORE_IMAGE="${RESTORE_IMAGE:-postgres:16-alpine}"
FAULT="${FBGM_BACKUP_FAULT:-}"
CONFIRM="${CONFIRM:-}"
ARGS=()
for arg in "$@"; do
  if [[ "$arg" == "--yes" ]]; then CONFIRM=yes; else ARGS+=("$arg"); fi
done
set -- "${ARGS[@]+"${ARGS[@]}"}"

usage() { sed -n '2,56p' "$0" | sed 's/^# \{0,1\}//'; }
while getopts ":c:p:s:d:U:o:m:h" flag; do
  case "$flag" in
    c) SRC_CONTAINER="$OPTARG" ;;
    p) PROJECT="$OPTARG" ;;
    s) SERVICE="$OPTARG" ;;
    d) DB_NAME="$OPTARG" ;;
    U) DB_USER="$OPTARG" ;;
    o) OUT_DIR="$OPTARG" ;;
    m) MANIFEST="$OPTARG" ;;
    h) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
done
MANIFEST="${MANIFEST:-$OUT_DIR/refresh-backup-manifest.json}"

log() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" >&2; }
die() { log "FAILED: $*"; exit 1; }

command -v docker >/dev/null || die "docker is required"
command -v python3 >/dev/null || die "python3 is required"
command -v sha256sum >/dev/null || die "sha256sum is required"
command -v flock >/dev/null || die "flock is required"
command -v realpath >/dev/null || die "realpath is required"

[[ -n "$DB_NAME" ]] || { usage >&2; die "the database name is required (-d DB_NAME); there is no default target"; }
if [[ -n "$SRC_CONTAINER" ]]; then
  [[ -z "$PROJECT$SERVICE" ]] || die "give either -c CONTAINER or -p PROJECT -s SERVICE, not both"
  SRC="$SRC_CONTAINER"
elif [[ -n "$PROJECT" && -n "$SERVICE" ]]; then
  SRC="$(docker compose -p "$PROJECT" ps -q "$SERVICE")"
  [[ -n "$SRC" ]] || die "compose service '$SERVICE' of project '$PROJECT' is not running"
else
  usage >&2
  die "the source is required: -c CONTAINER or -p COMPOSE_PROJECT -s DB_SERVICE; there is no default target"
fi
[[ "$(docker inspect -f '{{.State.Running}}' "$SRC" 2>/dev/null)" == "true" ]] || die "source database container is not running"
TARGET_NAME="$(docker inspect -f '{{.Name}}' "$SRC" | sed 's#^/##')"
if [[ -n "$FAULT" ]]; then
  [[ -n "$SRC_CONTAINER" && "$TARGET_NAME" != fantasy-basketball-gm* ]] \
    || die "FBGM_BACKUP_FAULT is validation-only: it requires -c with a disposable (non-production) container"
  [[ "$FAULT" =~ ^(corrupt|rowcount|inventory_eof|notcustom)$ ]] || die "unknown FBGM_BACKUP_FAULT"
fi
container_env() { docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$SRC" | sed -n "s/^$1=//p" | head -n1; }
DB_USER="${DB_USER:-$(container_env POSTGRES_USER)}"; DB_USER="${DB_USER:-postgres}"
# B5: path checks without creating anything (realpath -m resolves paths that do not exist yet).
[[ "$(realpath -m "$(dirname "$MANIFEST")")" == "$(realpath -m "$OUT_DIR")" ]] \
  || die "the manifest must be written in the dump's directory (-m inside -o): the API resolves the dump beside it"
if [[ "$CONFIRM" != "yes" ]]; then
  log "target: container '$TARGET_NAME', database '$DB_NAME' (user '$DB_USER'); output dir '$OUT_DIR'; manifest '$MANIFEST'"
  log "dry run: nothing was created; refusing to dump without confirmation: re-run with --yes (or CONFIRM=yes)"
  exit 3
fi

mkdir -p "$OUT_DIR"
chmod 700 "$OUT_DIR"
# B5: one run per output directory. The lock is released when this process (fd 9) exits.
exec 9<"$OUT_DIR"
flock -n 9 || die "another refresh-backup-readiness run holds the lock on the output directory"

# The dump the current manifest references (if any): a failing run never deletes it.
manifest_dump_file() {
  [[ -f "$MANIFEST" ]] || return 0
  python3 -c 'import json,sys
try:
    value = json.load(open(sys.argv[1])).get("dump_file")
    print(value if isinstance(value, str) else "")
except Exception:
    print("")' "$MANIFEST"
}
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
SUFFIX="$(head -c 6 /dev/urandom | od -An -tx1 | tr -d ' \n')"
DUMP="$OUT_DIR/fbgm-$STAMP-$SUFFIX.dump"
DUMP_CREATED=0
WORK="$(mktemp -d)"
RUN_ID="fbgm-restore-check-$$-$RANDOM"
RESTORE_NET="$RUN_ID-net"
SUCCESS=0
SQL_PID=""

cleanup() {
  local status=$?
  if [[ -n "$SQL_PID" ]] && kill -0 "$SQL_PID" 2>/dev/null; then kill "$SQL_PID" 2>/dev/null || true; fi
  docker rm -f "$RUN_ID" >/dev/null 2>&1 || true
  docker network rm "$RESTORE_NET" >/dev/null 2>&1 || true
  if [[ "$SUCCESS" != 1 ]]; then
    if [[ "$DUMP_CREATED" == 1 && "$(basename "$DUMP")" != "$(manifest_dump_file)" ]]; then
      rm -f "$DUMP"
    elif [[ "$DUMP_CREATED" == 1 ]]; then
      log "kept $(basename "$DUMP"): the current manifest references it"
    fi
    rm -f "$MANIFEST.tmp.$$"
    log "no manifest written; the current manifest and the dump it references were not touched"
  fi
  rm -rf "$WORK"
  exit "$status"
}
trap cleanup EXIT

# Row counts of every public base table, one "table|rows" line each, ordered by table name.
INVENTORY_SQL="SELECT format('%s|%s', table_name, (xpath('/row/n/text()', query_to_xml(format('SELECT count(*) AS n FROM public.%I', table_name), false, true, '')))[1]::text) FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name;"

# ---- 1. snapshot + inventory + dump ------------------------------------------------------------------------------
log "step 1/4: read-only snapshot, table inventory and pg_dump -Fc"
coproc PSQL { docker exec -i "$SRC" psql -X -q -A -t -v ON_ERROR_STOP=1 -U "$DB_USER" -d "$DB_NAME" 2>&1; }
SQL_PID="$PSQL_PID"
printf '%s\n' "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;" "SELECT pg_export_snapshot();" >&"${PSQL[1]}"
read -r -t 60 SNAPSHOT <&"${PSQL[0]}" || die "could not open a read-only snapshot"
[[ "$SNAPSHOT" =~ ^[0-9A-F-]+$ ]] || die "unexpected snapshot response"
# F4: the backup represents the exported snapshot, so it is stamped now, not when pg_dump finishes.
CREATED_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
if [[ "$FAULT" == "inventory_eof" ]]; then
  log "FAULT INJECTION: ending the inventory session before its end marker"
  printf '%s\n' "$INVENTORY_SQL" '\q' >&"${PSQL[1]}"
else
  printf '%s\n' "$INVENTORY_SQL" "SELECT '__INVENTORY_END__';" >&"${PSQL[1]}"
fi
: >"$WORK/inventory.txt"
INVENTORY_COMPLETE=0
while IFS= read -r -t 600 line <&"${PSQL[0]}"; do
  if [[ "$line" == "__INVENTORY_END__" ]]; then INVENTORY_COMPLETE=1; break; fi
  [[ "$line" =~ ^[^|]+\|[0-9]+$ ]] || die "unexpected inventory line"
  printf '%s\n' "$line" >>"$WORK/inventory.txt"
done
# F5: EOF, a timeout or a dead session ends the loop without the marker: the inventory is incomplete.
(( INVENTORY_COMPLETE == 1 )) || die "the table inventory did not complete"
[[ -s "$WORK/inventory.txt" ]] || die "the source database has no public tables"
# B5: exclusive create (noclobber) — never overwrite an existing file, including a referenced dump.
( set -o noclobber; : >"$DUMP" ) 2>/dev/null || die "the dump name already exists; nothing was overwritten"
DUMP_CREATED=1
docker exec "$SRC" pg_dump -Fc --snapshot="$SNAPSHOT" -U "$DB_USER" -d "$DB_NAME" >>"$DUMP" || die "pg_dump failed"
printf '%s\n' "COMMIT;" '\q' >&"${PSQL[1]}"
wait "$SQL_PID" 2>/dev/null || true
SQL_PID=""

# ---- 2. permissions, checksum, size ------------------------------------------------------------------------------
log "step 2/4: chmod 600, custom-format magic, sha256 and size"
[[ "$FAULT" == "corrupt" ]] && { log "FAULT INJECTION: truncating the dump"; truncate -s "$(( $(stat -c %s "$DUMP") / 2 ))" "$DUMP"; }
[[ "$FAULT" == "notcustom" ]] && { log "FAULT INJECTION: overwriting the magic"; printf 'XXXXX' | dd of="$DUMP" bs=1 seek=0 conv=notrunc status=none; }
chmod 600 "$DUMP"
[[ "$(stat -c %a "$DUMP")" == "600" ]] || die "dump permissions are not 600"
[[ -f "$DUMP" && ! -L "$DUMP" ]] || die "the dump is not a regular file"
[[ "$(head -c 5 "$DUMP")" == "PGDMP" ]] || die "the dump is not a PostgreSQL custom-format archive (no PGDMP magic)"
SIZE="$(stat -c %s "$DUMP")"
(( SIZE > 0 )) || die "the dump is empty"
SHA="$(sha256sum "$DUMP" | cut -d' ' -f1)"
[[ "$SHA" =~ ^[0-9a-f]{64}$ ]] || die "could not hash the dump"

# ---- 3. restore validation in a throwaway, network-isolated container --------------------------------------------
log "step 3/4: restore into a throwaway $RESTORE_IMAGE on an --internal network"
docker network create --internal "$RESTORE_NET" >/dev/null
docker run -d --name "$RUN_ID" --network "$RESTORE_NET" --tmpfs /var/lib/postgresql/data:rw \
  -e POSTGRES_PASSWORD="$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')" -e POSTGRES_DB=restore_check \
  "$RESTORE_IMAGE" >/dev/null
for _ in $(seq 1 60); do
  docker exec "$RUN_ID" pg_isready -U postgres -d restore_check >/dev/null 2>&1 && break
  sleep 1
done
sleep 1
docker exec "$RUN_ID" pg_isready -U postgres -d restore_check >/dev/null || die "the restore container did not start"
[[ "$(sha256sum "$DUMP" | cut -d' ' -f1)" == "$SHA" ]] || die "the dump changed after hashing"
docker exec -i "$RUN_ID" pg_restore --list <"$DUMP" >"$WORK/restore-list.txt" 2>"$WORK/restore-list.err" \
  || die "pg_restore --list could not read the archive"
LIST_ENTRIES="$(grep -cv '^;' "$WORK/restore-list.txt" || true)"
(( LIST_ENTRIES > 0 )) || die "pg_restore --list returned no archive entries"
docker exec -i "$RUN_ID" pg_restore --exit-on-error --no-owner --no-privileges -U postgres -d restore_check \
  <"$DUMP" >"$WORK/restore.log" 2>&1 || die "pg_restore --exit-on-error failed"
docker exec "$RUN_ID" psql -X -q -A -t -v ON_ERROR_STOP=1 -U postgres -d restore_check -c "$INVENTORY_SQL" \
  >"$WORK/restored.txt" || die "could not count restored rows"
if [[ "$FAULT" == "rowcount" ]]; then
  log "FAULT INJECTION: perturbing one inventory count"
  awk -F'|' 'NR==1{$2=$2+1} {print $1"|"$2}' "$WORK/inventory.txt" >"$WORK/inventory.perturbed"
  mv "$WORK/inventory.perturbed" "$WORK/inventory.txt"
fi
if ! diff -q "$WORK/inventory.txt" "$WORK/restored.txt" >/dev/null; then
  die "restored row counts differ from the inventory for $(diff "$WORK/inventory.txt" "$WORK/restored.txt" | grep -c '^<') table(s)"
fi
TABLES_COMPARED="$(wc -l <"$WORK/inventory.txt" | tr -d ' ')"
(( TABLES_COMPARED > 0 )) || die "no tables were compared"
RESTORED_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
docker rm -f "$RUN_ID" >/dev/null
docker network rm "$RESTORE_NET" >/dev/null

# ---- 4. manifest -------------------------------------------------------------------------------------------------
log "step 4/4: writing the manifest"
mkdir -p "$(dirname "$MANIFEST")"
python3 - "$WORK/inventory.txt" "$MANIFEST.tmp.$$" "$SHA" "$SIZE" "$CREATED_AT" "$RESTORED_AT" "$DB_NAME" \
  "$(basename "$DUMP")" "$LIST_ENTRIES" "$TABLES_COMPARED" "$RESTORE_IMAGE" <<'PY'
import json, os, sys
inventory_path, target, sha, size, created, restored, database, dump_file, entries, compared, image = sys.argv[1:12]
inventory = {}
with open(inventory_path) as handle:
    for line in handle:
        table, rows = line.rstrip("\n").rsplit("|", 1)
        inventory[table] = int(rows)
manifest = {"format": "custom", "sha256": sha, "size_bytes": int(size), "created_at": created,
    "restore_validated": True, "restore_validated_at": restored, "database": database,
    "table_inventory": inventory, "file_mode": "0600", "dump_file": dump_file, "manifest_version": 2,
    "pg_restore_list_ok": True, "pg_restore_list_entries": int(entries),
    "restore_validation": {"method": "disposable_container", "image": image, "tables_compared": int(compared),
        "row_counts_match": True}}
if len(inventory) != int(compared):
    raise SystemExit("inventory size changed while writing the manifest")
fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w") as handle:
    json.dump(manifest, handle, indent=2, sort_keys=True)
    handle.write("\n")
PY
chmod 600 "$MANIFEST.tmp.$$"
mv -f "$MANIFEST.tmp.$$" "$MANIFEST"
SUCCESS=1
log "OK: restore-validated backup ($(wc -l <"$WORK/inventory.txt") tables, $SIZE bytes); manifest written"
