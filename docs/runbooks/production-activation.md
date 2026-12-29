# Production Activation Runbook (V2.3.3.5B, 2026-12-29)

**Status: PREPARED, NOT EXECUTED.** No write, deployment or refresh step
in this document has been executed; only the read-only checks recorded
below were run. Deployment, every production write, the backup run, the
first live refresh and any router, DHCP or network change each need separate
owner authorization. Current state and the gate summary are in
[current state](../status/current-state.md#v2335b-production-activation-readiness-2026-12-29);
the ordered owner actions are in
[next actions](../status/next-actions.md#production-activation-path-after-the-v2335a-closeout-2026-12-29).

Observations below were made read-only on 2026-12-29 (from about 19:20 UTC).
They are dated facts, not durable guarantees: re-verify each one at execution
time. Desktop addresses are placeholders on purpose.

## Production baseline (2026-12-29)

- Production runs an **older build**: the api source equals `e886b63` except
  `app/main.py` (equal to its `efa98b9` version) and three
  `app/features/lineup/` files that match no commit. The frontend bundle
  (`index-DrXUpJOH.js`) has none of the V2.3+ features.
  `GET /api/v1/matchup/refresh` returns 404. HEAD is **not deployed**.
- `schema_migrations`: `0001`–`0006` (max `0006_observer_connections`).
  HEAD adds **no** migration and no new table.
- Topology: client → Caddy `172.21.0.5` (publishes `0.0.0.0:18002`) → nginx
  `172.21.0.4` (`frontend`) → api `172.21.0.3`; db `172.21.0.2`. Addresses are
  assigned dynamically.
- Limits: api 1536 MiB with swap disabled and a 512 MiB reservation;
  restart policy `no` for api, frontend and db, `unless-stopped` for Caddy.
- `watchtower` (daily, `--cleanup`, no label filter) can recreate the
  production Caddy and PostgreSQL containers when their upstream images
  change. Labels in an override only take effect when those containers are
  recreated (step 11a).

## Network, exposure, DHCP, proxy and access

### Router / internet exposure — **NOT VERIFIED (OWNER ACTION REQUIRED)**

Host evidence (read-only):

- `ss -ltn`: `0.0.0.0:18002` (Caddy, production) and `0.0.0.0:5190` (preview `fbgm-dmcc-prev-web`) listen on
  **all** host interfaces: LAN `enp0s25`, `tailscale0` and Docker bridges.
- Host default route via the router (192.168.0.1); the host has a public egress address (not recorded).
- Firewall: `ufw`/`iptables` need root; `sudo -A` was unavailable → **firewall rules NOT VERIFIED**. Note that
  Docker-published ports bypass `ufw` INPUT rules anyway.
- UPnP (a read-only SSDP discovery plus `GetGenericPortMappingEntry` listing): one IGD; **one** mapping,
  UDP 41642 → this host:41641 (Tailscale NAT-PMP). **No UPnP mapping for 18002 or 5190.**
- Static router port-forwards are not visible over UPnP, and no external vantage point was used.
  **No claim is made that 18002/5190 are closed to the internet.**

Owner action R-1 (router admin page, read-only check):
1. Open the router admin UI (http://192.168.0.1) → *Port Forwarding / Virtual Server / NAT*.
   Confirm no rule targets this host for TCP 18002, 5190 (or any range including them).
2. *UPnP* page: confirm the list matches the single Tailscale UDP mapping (or note any others).
3. *DMZ / Exposed host*: confirm disabled, or not pointing at this host.
4. Optional external check from a phone on cellular data: `https://<public-ip>:18002` must not connect.
Record the result (yes/no per item) for the deployment approval; do not change settings in this milestone.

### Desktop DHCP reservation — **NOT VERIFIED (OWNER ACTION REQUIRED)**

- Pi-hole DHCP is inactive (`dhcp.active = false`, empty lease file); the router is the DHCP server.
- The desktop's historical LAN address currently has a neighbour entry (MAC present, **not recorded**), but no ping/NetBIOS reply;
  the device identity cannot be proven from this host.
- **New finding:** the server itself (192.168.0.85) also uses DHCP (`proto dhcp`). The production origin
  `https://192.168.0.85:18002`, Caddy `PUBLIC_HOST` and the TLS certificate depend on it.

Owner action D-1: in the router's DHCP client/reservation list, confirm reservations for **both** the server
(192.168.0.85) and the desktop, and that the desktop entry is the intended PC (compare its MAC
with `ipconfig /all` on the PC). Do not publish MACs.

### Trusted proxies — **VERIFIED (current), NOT STABLE**

Live chain: client → **Caddy 172.21.0.5** (publishes 18002) → **nginx 172.21.0.4** (`frontend`) → **api 172.21.0.3**.

- nginx access log, last 72 h: **all 5,868 requests from 172.21.0.5** (Caddy) — verified peer.
- nginx is the only proxy to `api:8000` (`frontend/nginx.conf` `/api/` and `/api/v1/nba/import`), and sets
  `X-Forwarded-For $proxy_add_x_forwarded_for` (appends Caddy's address).
- Caddy v2.11.9 `reverse_proxy frontend:80`, no `trusted_proxies`: by Caddy's documented default (≥2.5) a
  client-supplied `X-Forwarded-For` is not trusted and is replaced by the real client address. Not yet
  live-tested through Caddy → acceptance tests A-12 (forged XFF not honoured) and A-12b (client taken from Caddy).
  Even if Caddy appended instead, `derive_client` ignores entries left of `entries[-2]`, so a forged entry is
  never the client.
- `derive_client` (`backend/app/core/owner_auth.py`) with hops = 2: peer must be trusted (nginx), XFF
  `client, caddy` → client = `entries[-2]`, `entries[-1]` (Caddy) must be trusted. So
  `FBGM_TRUSTED_PROXY_CIDRS=172.21.0.4/32,172.21.0.5/32`, `FBGM_TRUSTED_PROXY_HOPS=2`. **Never 172.21.0.0/16.**
- **Stability:** addresses are allocated dynamically (no `ipv4_address`, subnet not declared in Compose).
  Recreating `frontend` or `caddy` (deployment, or watchtower) can change them → private writes fail **closed**
  (403 `PRIVATE_ACCESS_UNVERIFIED`). Also nginx resolves `api` once at start; recreating only `api` can leave
  nginx pointing at a stale address (502) until nginx restarts.
- Proposed fix (not applied): declare the existing subnet and pin `ipv4_address` for all four services
  (the proposed Compose override below, rendered OK with `docker compose config --quiet`).
  Compose stamps a config hash on the network, so this needs **one network recreation** (all four
  containers recreated; `postgres_data`, `caddy_data` volumes persist; brief outage). Owner decision N-1.

### Access-mode readiness — **OWNER ACTION REQUIRED** (code verified; configuration absent)

Source verified (`config.py`, `owner_auth.py`):

| Setting | Current production | Proposed | Status |
|---|---|---|---|
| `FBGM_ACCESS_MODE` | unset → OWNER_SESSION | `PERSONAL_PRIVATE` | owner decision A-1 |
| `FBGM_PRIVATE_CLIENT_CIDRS` | unset | `<DESKTOP_LAN_IP>/32` | needs D-1; tailnet excluded (see Proposed configuration) |
| `FBGM_TRUSTED_PROXY_CIDRS` | unset | `172.21.0.4/32,172.21.0.5/32` | verified now; stable only after N-1 |
| `FBGM_TRUSTED_PROXY_HOPS` | unset (0) | `2` | verified from topology |
| `FBGM_OWNER_ORIGIN` | unset | `https://192.168.0.85:18002` (LAN only; tailnet excluded) | needs server reservation (D-1) |
| `FBGM_OWNER_SECRET` | unset | only if OWNER_SESSION is chosen (placeholder) | — |
| `MATCHUP_REFRESH_ENABLED` | unset (false) | `false` at deploy | verified default |
| `REFRESH_BACKUP_MANIFEST_PATH` | unset | `/refresh-backup/refresh-backup-manifest.json` + `./backups/refresh-readiness:/refresh-backup:ro` | needs a backup (05) |
| `REFRESH_BACKUP_MAX_AGE_HOURS` | unset (12) | 12 | default |
| `FBGM_SYNTHETIC_PROVIDERS`, `FBGM_OWNER_ALLOW_INSECURE_PREVIEW`, `FORWARDED_ALLOW_IPS` | unset | **must stay unset** | — |

Preview-only values (`192.168.0.85/32` client, preview proxy `172.22.0.4/32`, hops 1) must not be copied.
The allowlist accepts only private/CGNAT/loopback ranges (IPv4 ≥ /16); a `0.0.0.0/0` entry is 503. It does **not**
reject Docker bridge addresses: never add `172.21.0.1` or any `172.16.0.0/12` bridge address to the client list
(server-local, hairpin and userland-proxy traffic arrive from the gateway, so that would authorize them).
Follow-up (code, separate ticket): refuse client entries inside the Docker subnet or overlapping the proxy list.

### Behaviour change on deployment (fail-closed)

If HEAD is deployed **without** the new settings (OWNER_SESSION, no secret):

| Route | Before (production today) | After deploy, unconfigured |
|---|---|---|
| `POST /api/v1/waivers/refresh` (REFRESH WAIVER DATA) | unauthenticated, runs | 503 `OWNER_AUTH_NOT_CONFIGURED` |
| `POST /api/v1/nba/import`, `/leagues/import`, `/players/import` | unauthenticated | 503 |
| `POST /api/v1/matchup/refresh` | 404 | 503 `OWNER_AUTH_NOT_CONFIGURED` (once access is configured: 403 `REFRESH_CONTROLS_DISABLED` while `MATCHUP_REFRESH_ENABLED=false`) |
| `POST /api/v2/draft/sessions/{id}/sync` | unauthenticated Yahoo draft sync | 503 `OWNER_AUTH_NOT_CONFIGURED` |

With PERSONAL_PRIVATE configured: allowed device + exact Origin passes access; refresh writes then still need a
READY backup (412 otherwise) and `MATCHUP_REFRESH_ENABLED=true` for the matchup POST. Draft sync needs access
only (no backup gate). Active Yahoo draft sync under the guard is **NOT VERIFIED** (no draft is active).

## Backup readiness — BLOCKED

### Script contract (verified in `scripts/refresh-backup-readiness.sh`, 287 lines)

- No default target: `-d DB_NAME` and `-c CONTAINER` (or `-p PROJECT -s SERVICE`) required; without `--yes`
  it prints the target and exits 3, creating nothing.
- Exclusive `flock` on the output dir; unique UTC+random dump name created with `noclobber`.
- Step 1: one `REPEATABLE READ READ ONLY` transaction exports a snapshot and counts every public base table;
  `pg_dump -Fc --snapshot=…` dumps exactly that state (no source writes).
- Step 2: umask 077, chmod 600, `PGDMP` magic, sha256, size.
- Step 3: throwaway `postgres:16-alpine` on a new `--internal` network with tmpfs data, no published ports;
  `pg_restore --list` (entries recorded) and `pg_restore --exit-on-error`; table set and every row count must
  match; container and network always removed.
- Step 4: manifest v2 (mode 0600) written atomically beside the dump; failure deletes only this run's dump and
  writes no manifest. Fault injection refuses containers named `fantasy-basketball-gm*`.
- API gate (`matchup_refresh.py::backup_readiness`): regular file, not symlink, mode 0600, ≤ max size,
  `restore_validated`, age ≤ `REFRESH_BACKUP_MAX_AGE_HOURS` (default 12, ≤ 168), not in the future, and
  re-verifies the dump (inode, 0600, PGDMP, size, sha256). The api runs as root, so host-uid-owned 0600 files
  are readable through a read-only mount.

### Existing backups (metadata only)

| Location | Content | Usable for production? |
|---|---|---|
| `backups/refresh-readiness/` (production default output) | **empty** | — |
| `backups/preview-v2335a/` | manifest v2, `database=fbgm_preview`, created 2026-12-29T15:23:58Z, restore validated, 29 tables, row counts match | **No** — preview database |
| `backups/preview-v2335a-owner/` | preview owner-secret file (not opened) | No |

**No verified production backup exists.** Status: **BLOCKED** until a separately authorized run of
the step-5 backup command (run from the repository root) produces a READY manifest. Because the gate's max age is 12 h, the backup must be re-run before each refresh session.

### Rollback readiness — **NOT VERIFIED** (procedure ready)

- No migration is involved, so application rollback = re-run the previous images.
- Rollback images must be tagged **before** build (runbook step 8), because `compose build` moves the
  `fantasy-basketball-gm-api`/`-frontend` tags and leaves the old images untagged, where an image prune would
  delete them. (Correction 2026-12-29: watchtower `--cleanup` removes only images of containers watchtower itself
  updated; it cannot update the locally built images.) Use a dated tag and check it does not exist yet.
- Database restore is a separate authorized action using a READY dump, never automatic; procedure in
  [Database restore](#database-restore-separately-authorized) (NOT VERIFIED).

## Proposed configuration (not applied)

The override is split so that each owner decision can be applied on its own (Automation review 2026-12-29:
pinned addresses cannot be applied to the existing dynamically addressed network without recreating it).
Both files are created only at deployment time, by copying the reviewed proposals from the local evidence
(`qa-work/v2335b-production-readiness/proposed/docker-compose.{activation,network}.proposed.yml`) to the repository
root as `docker-compose.activation.yml` / `docker-compose.network.yml` (owner WRITE, step 3), then diffing them
against the blocks below.

**`docker-compose.activation.yml`** (access, backup mount, watchtower labels — no network change):

```yaml
# PROPOSED ONLY (V2.3.3.5B). NOT APPLIED. Values come from .env; no secret is written here.
services:
  db:
    labels:
      com.centurylinklabs.watchtower.enable: "false"   # takes effect only when db is recreated (W-1 step 11a)
  api:
    labels:
      com.centurylinklabs.watchtower.enable: "false"
    environment:
      FBGM_ACCESS_MODE: ${FBGM_ACCESS_MODE:-}
      FBGM_PRIVATE_CLIENT_CIDRS: ${FBGM_PRIVATE_CLIENT_CIDRS:-}
      FBGM_TRUSTED_PROXY_CIDRS: ${FBGM_TRUSTED_PROXY_CIDRS:-}
      FBGM_TRUSTED_PROXY_HOPS: ${FBGM_TRUSTED_PROXY_HOPS:-0}
      FBGM_OWNER_ORIGIN: ${FBGM_OWNER_ORIGIN:-}
      FBGM_OWNER_SECRET: ${FBGM_OWNER_SECRET:-}
      MATCHUP_REFRESH_ENABLED: ${MATCHUP_REFRESH_ENABLED:-false}
      REFRESH_BACKUP_MANIFEST_PATH: /refresh-backup/refresh-backup-manifest.json
      REFRESH_BACKUP_MAX_AGE_HOURS: ${REFRESH_BACKUP_MAX_AGE_HOURS:-12}
    volumes:
      - ./backups/refresh-readiness:/refresh-backup:ro
  frontend:
    labels:
      com.centurylinklabs.watchtower.enable: "false"
  caddy:
    labels:
      com.centurylinklabs.watchtower.enable: "false"   # takes effect only when caddy is recreated (W-1 step 11a)
```

**`docker-compose.network.yml`** (owner decision N-1 only; requires one network recreation):

```yaml
# PROPOSED ONLY (V2.3.3.5B, N-1). NOT APPLIED. Use together with docker-compose.activation.yml.
services:
  db:
    networks: { default: { ipv4_address: 172.21.0.2 } }
  api:
    networks: { default: { ipv4_address: 172.21.0.3 } }
  frontend:
    networks: { default: { ipv4_address: 172.21.0.4 } }
  caddy:
    networks: { default: { ipv4_address: 172.21.0.5 } }
networks:
  default:
    ipam:
      config:
        - subnet: 172.21.0.0/16
          gateway: 172.21.0.1
          ip_range: 172.21.128.0/17   # dynamic allocation never hands out the pinned .2–.5
```

`.env` additions (placeholders in `<>` need owner confirmation; secrets are never committed):

```bash
# PROPOSED .env ADDITIONS (V2.3.3.5B). NOT APPLIED. Placeholders in <> must be confirmed by the owner.
FBGM_ACCESS_MODE=PERSONAL_PRIVATE
FBGM_PRIVATE_CLIENT_CIDRS=<DESKTOP_LAN_IP>/32
FBGM_TRUSTED_PROXY_CIDRS=172.21.0.4/32,172.21.0.5/32
FBGM_TRUSTED_PROXY_HOPS=2
FBGM_OWNER_ORIGIN=https://192.168.0.85:18002
# FBGM_OWNER_SECRET=<only if OWNER_SESSION is chosen instead; >= 43 random chars; never commit>
MATCHUP_REFRESH_ENABLED=false
REFRESH_BACKUP_MAX_AGE_HOURS=12
# Never set in production: FBGM_SYNTHETIC_PROVIDERS, FBGM_OWNER_ALLOW_INSECURE_PREVIEW, FORWARDED_ALLOW_IPS
# Never put 172.21.0.1, 172.21.0.0/16 or any 172.16.0.0/12 Docker bridge address in FBGM_PRIVATE_CLIENT_CIDRS:
# server-local, hairpin and Docker userland-proxy traffic all arrive from the bridge gateway.
```

Tailnet access is **excluded** from this activation: Caddy serves only `https://{$PUBLIC_HOST}` and
`FBGM_OWNER_ORIGIN` lists only the LAN origin, so a tailnet client entry would not work. Adding it needs a
separate Caddy site, an Origin entry, and a check that tailnet traffic arrives from `100.64.0.0/10` rather than
the bridge gateway, under its own approval.

| Change | Current | Proposed | Reason | Rollback | Owner decision |
|---|---|---|---|---|---|
| Access settings | unset (OWNER_SESSION, no secret: guarded writes 503) | PERSONAL_PRIVATE values above | Personal-use access without login | unset `FBGM_ACCESS_MODE`, recreate api, restart frontend | A-1 |
| Backup gate | unset (NOT_CONFIGURED) | manifest path + read-only mount | Refresh writes need a READY backup | remove the mount and the variable | — |
| Static addresses | dynamic | `docker-compose.network.yml`: pinned `172.21.0.2`–`.5`, dynamic range `172.21.128.0/17` | Trusted /32 peers must not move or be reused | R3 | N-1 (one network recreation, brief outage) |
| Watchtower opt-out | all containers monitored | label `false` on the four services; db/caddy only after step 11a | No unplanned DB or proxy recreation | remove the labels and recreate | W-1 |
| `MATCHUP_REFRESH_ENABLED` | unset (false) | `false` | Refresh stays off until the first-refresh authorization | — | — |

## Deployment runbook

Target: deploy `82005e2` (or a later approved docs-only HEAD with identical application source) to the
`fantasy-basketball-gm` Compose project. **No migration. No refresh.** Run every command from the repository root
(`cd /home/deeoriginalone/fantasy-basketball-gm`). `ACT=docker-compose.activation.yml`,
`NET=docker-compose.network.yml` (only with N-1). Stop at the first failed check; rollback = section R.

| # | Step | Command / check (read-only unless marked WRITE) | Pass condition |
|---|---|---|---|
| 1 | Owner approval | Written approval naming: deploy, N-1 yes/no, W-1 yes/no, A-1 access mode, backup run, step 15b probes | All decisions recorded |
| 2 | Repository verification | `git status -sb`; `git rev-parse HEAD origin/main`; `git ls-remote origin refs/heads/main`; `git diff --stat 82005e2 HEAD -- backend frontend` | Clean, equal, empty app diff |
| 3 | Production config review | Owner edits `.env` (WRITE, owner) from the proposed environment; `docker compose -f docker-compose.yml -f $ACT [-f $NET] config --quiet`; confirm `WAIVER_MANAGER_TEAM_KEY` is unset or `478.l.50505.t.9` | Renders; no synthetic/insecure flags; no bridge address in the client list; `MATCHUP_REFRESH_ENABLED=false` |
| 4 | Network / proxy verification | Router R-1 and DHCP D-1 owner checks done; `docker network inspect fantasy-basketball-gm_default`; nginx log peer = Caddy | R-1/D-1 recorded; peers match the trusted /32s |
| 5 | Backup execution (WRITE to `backups/` only, separately authorized; must precede the first `up` with the mount so Docker does not create the directory as root) | `cd /home/deeoriginalone/fantasy-basketball-gm && scripts/refresh-backup-readiness.sh --yes -c fantasy-basketball-gm-db-1 -d <POSTGRES_DB> -o "$PWD/backups/refresh-readiness"`; not while a refresh job runs | exit 0; manifest written |
| 6 | Backup restore verification | Manifest: `restore_validated=true`, `pg_restore_list_ok=true`, `row_counts_match=true`, `database=<POSTGRES_DB>`, mode 0600; script log shows disposable restore | All true |
| 7 | Existing image identification | `docker inspect fantasy-basketball-gm-{api,frontend}-1 --format '{{.Image}}'` | Expect `c20673db96be…` / `0406df4754ff…` (or record the new values) |
| 8 | Rollback image tagging (WRITE: tags only) | `T=rollback-<deploy YYYYMMDD>`; `docker image ls fantasy-basketball-gm-api:$T` must be empty first (`docker tag` overwrites silently); `docker tag <api image id> fantasy-basketball-gm-api:$T`; same for frontend | Both tags exist, pointing at the step-7 ids, before any build |
| 9 | DB baseline | `SELECT revision FROM schema_migrations`; table set; row counts of every public table; league-scoped `max(imported_at)` from `leagues`, `fantasy_teams`, `rosters`; `count(*)`, `max(game_date)`, `max(imported_at)` from `nba_games` and `player_game_logs` | Recorded |
| 10 | Build verification (WRITE: images) | `docker compose -f docker-compose.yml -f $ACT build api frontend` | Build OK; new image ids recorded |
| 11a | Watchtower opt-out for db/caddy (WRITE, only if W-1 approved **and N-1 not approved**; with N-1 skip it — the step-11b `down`/`up` applies the labels to all four services; brief DB and proxy interruption) | `docker compose -f docker-compose.yml -f $ACT up -d --no-deps db caddy`; `docker inspect -f '{{index .Config.Labels "com.centurylinklabs.watchtower.enable"}}' fantasy-basketball-gm-db-1 fantasy-basketball-gm-caddy-1` | Both `false`; db healthy. Without N-1, re-read Caddy's address and update `FBGM_TRUSTED_PROXY_CIDRS` if it moved |
| 11b | Controlled deployment (WRITE) | Without N-1: `docker compose -f docker-compose.yml -f $ACT up -d --no-deps api frontend`. With N-1: `docker compose -f docker-compose.yml -f $ACT -f $NET down` (no `-v`) then `up -d` (network recreated, volumes kept) | Containers running |
| 11c | Address re-check | `docker network inspect fantasy-basketball-gm_default`: exactly db, api, frontend, caddy; frontend and caddy addresses equal the trusted /32s | Match. If not (no N-1): update `.env`, `docker compose -f docker-compose.yml -f $ACT up -d --no-deps api`, then `docker compose restart frontend` |
| 12 | Health | `curl -sk https://192.168.0.85:18002/api/v1/health` = 200; `docker inspect` restarts 0; `docker logs --tail 50` api shows no traceback; nginx not 502 | All OK. After **any** api-only recreate run `docker compose restart frontend` (nginx resolves `api` once) and re-check |
| 13 | Source verification | Repeat the sha256 comparison of `app/**/*.py` in the container vs `git archive HEAD backend/app` | 0 differences |
| 14 | Bundle verification | `docker exec … grep -c "REFRESH EVERYTHING" /usr/share/nginx/html/assets/index-*.js` ≥ 1; bundle name matches a local HEAD build | OK |
| 15 | GET-only acceptance | [Production acceptance](#production-acceptance) GET checks A-1…A-11, A-14, A-15, A-17 | All PASS |
| 15b | Non-GET rejection probes (**owner approval at execution time**) | [Production acceptance](#production-acceptance) A-12, A-12b, A-13, A-13a/c/d; A-13b separately | Rejected with the expected codes; no job started |
| 16 | DB integrity comparison (A-16) | Repeat step 9 | Revisions 0001–0006 only; same table set, row counts and timestamps (no writes) |
| 17 | Owner signoff | Owner reviews `/matchup`, `/waivers` at 1440×1000 | Signed |

Never in this runbook: `docker compose down -v`, migrations, `MATCHUP_REFRESH_ENABLED=true`, any POST refresh other
than the approved step-15b rejection probes, Yahoo transactions, router/DHCP edits, Caddy config change (Caddy is
only recreated under W-1 or N-1).

Host reboot: api, frontend and db have restart policy `no` and will **not** come back after a reboot; start them
manually (`docker compose -f docker-compose.yml -f $ACT [-f $NET] up -d`) and repeat steps 11c–12.

### R — Rollback (each WRITE separately authorized at the time)

1. **Access/refresh only:** set `MATCHUP_REFRESH_ENABLED=false` and/or unset `FBGM_ACCESS_MODE`
   (→ OWNER_SESSION with no secret = all guarded writes 503), then `docker compose -f docker-compose.yml -f $ACT
   [-f $NET] up -d --no-deps api` **and** `docker compose restart frontend`; check health.
2. **Application:** retag `…:$T` to the Compose image names
   (`docker tag fantasy-basketball-gm-api:$T fantasy-basketball-gm-api`, same for frontend); verify
   `docker image inspect fantasy-basketball-gm-api --format '{{.Id}}'` equals the step-7 id; then
   `docker compose -f docker-compose.yml [-f $NET] up -d --no-deps --no-build --force-recreate api frontend`
   (keep `$NET` if N-1 was applied, otherwise Compose rejects the network). Verify steps 11c–14 against the old
   hashes (the 2026-12-29 baseline: bundle `index-DrXUpJOH.js`; per-file hashes in the local readiness evidence).
3. **Network (only if N-1 was applied and must be undone):** run **before** any R2 without `$NET`:
   `docker compose -f docker-compose.yml -f $ACT -f $NET down` (no `-v`), then `up -d` without `$NET`;
   addresses become dynamic again; update `FBGM_TRUSTED_PROXY_CIDRS` and recreate api + restart frontend.
4. **Database:** never needed for an application-only deploy (no migration). See
   [Database restore](#database-restore-separately-authorized).
5. **Git:** revert with a new commit only; no history rewrite.

### Database restore (separately authorized)

**NOT VERIFIED in production** — rehearse on a disposable target first. Never automatic.

1. Stop writers: `docker compose stop api` (no refresh job can run; a job interrupted by a crash loses its
   in-memory record (R6), its advisory lock is released when the connection drops, and stages already committed
   stay written).
2. Pre-restore dump of the current state: rerun step 5 (a new manifest; the previous dump stays).
3. Restore the chosen READY dump:
   `docker exec -i fantasy-basketball-gm-db-1 sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --single-transaction --exit-on-error' < backups/refresh-readiness/<dump file>`.
4. Verify: every public table's row count equals that dump's manifest `table_inventory`; `schema_migrations`
   = 0001–0006.
5. Start: `docker compose -f docker-compose.yml -f $ACT [-f $NET] up -d --no-deps api`, then
   `docker compose restart frontend`; step 12 health.

## Production acceptance

Base `B=https://192.168.0.85:18002`, `curl -sk`. League `478.l.50505`, team `478.l.50505.t.9` (must equal
`WAIVER_MANAGER_TEAM_KEY`). `D` = today's fantasy date, `YYYY-MM-DD`, America/Los_Angeles. All routes and responses
verified in source at `82005e2`. Desktop checks at **1440×1000**.

### GET-only checks (step 15)

| ID | Check | Request | Expected |
|---|---|---|---|
| A-1 | Health | `GET $B/api/v1/health` | 200 `{"status":"ok"}` |
| A-2 | SPA routes | `GET $B/`, `$B/matchup`, `$B/waivers`, `$B/foo` | 200 HTML referencing the new `index-*.js` (`/foo` falls back to the SPA) |
| A-3 | Refresh controls (allowed desktop; in OWNER_SESSION from the logged-in browser — a bare curl has no cookie and gets `owner_authorized=false`) | `GET $B/api/v1/matchup/refresh` | 200; `controls.access_mode` = chosen mode; `owner_configured=true`; `owner_authorized=true`; `synthetic_providers=false`; `enabled=false`; `available=false`; `blocked_code="REFRESH_CONTROLS_DISABLED"`; `backup.state` ∈ READY / NOT_READY / NOT_CONFIGURED, `backup.code` never a path; `sources` = YAHOO and NBA rows |
| A-3b | Refresh controls (denied device) | same GET from a non-allowlisted LAN device | 200; `owner_authorized=false` |
| A-4 | Waiver refresh status | `GET $B/api/v1/waivers/refresh` | 200; persisted freshness; no job started |
| A-5 | Lineup context | `GET $B/api/v1/lineup/context` | 200; league/team keys as above |
| A-6 | Today's lineup | `GET $B/api/v1/leagues/478.l.50505/teams/478.l.50505.t.9/lineup?date=$D` | 200; conditional, non-executable plan |
| A-6n | Negative: missing date / wrong team | same without `date`; same with another team key | 422 each |
| A-7 | 14-day plan | `GET …/lineup/plan` | 200 |
| A-8 | Scenario (Best Moves input) | `GET …/lineup/scenarios?pairs=<ADD_ID>:<DROP_ID>` with ids from persisted data | 200 |
| A-8n | Negative: no pair or activation | `GET …/lineup/scenarios` | 422 "At least one ADD:DROP pair or activation is required" |
| A-9 | Waiver board | `GET $B/api/v1/waivers?mode=this_week` (the page's board call) | 200 within the heavy-read budget |
| A-9b | Replacements / transactions | `GET $B/api/v1/waivers/replacements?drop_player_id=<rostered id>&mode=this_week`; `GET $B/api/v1/waivers/transactions?mode=this_week` | 200 each; without `drop_player_id` → 422 |
| A-10 | Learning reports | `GET $B/api/v1/learning/model-performance`, `GET $B/api/v1/learning/learning-summary` | 200 with `"status":"NOT CONFIGURED"` (`LEARNING_REPORT_DIR` unset) — never 500 |
| A-11 | UI `/matchup` at 1440×1000 | Daily Matchup Command Center, Weekly Points Maximizer, Today's lineup, Best Moves, roster protection, IL handling, weekly opportunities, data freshness; refresh toolbar visible but disabled; 0 console errors | Matches the validated preview |
| A-14 | Denied device UI (1440×1000 if a desktop) | Open `/matchup` from a non-allowlisted LAN device | Denied line shown, controls disabled |
| A-15 | Draft sync guard | Only `GET $B/api/v2/draft/sessions/{id}/sync` when an existing session id is known; **never** the POST (it calls Yahoo when allowed) | Read-only state; guard verified by source + A-3 mode |
| A-17 | No automatic Yahoo transactions | api logs and the Yahoo roster | No transaction request; roster unchanged by the app |

### Non-GET rejection probes (step 15b — owner approval at execution time)

Body for the matchup probes: `-H 'Content-Type: application/json' -d '{"scope":"BOGUS","client_request_id":"acceptance01","confirm":true}'`
(well-formed JSON with an invalid scope: even if access passed, the handler returns 422 and starts no job).
Body for the waivers probe: `-H 'Content-Type: application/json' -d '{"retry_failed":"BOGUS"}'` (invalid → 422 if access passed).
Precondition: record `docker exec fantasy-basketball-gm-caddy-1 caddy version` (v2.11.9 on 2026-12-29).

| ID | Check | Request | Expected |
|---|---|---|---|
| A-12 | Forged XFF not honoured | From a **non-allowlisted** LAN device: `POST $B/api/v1/matchup/refresh`, `Origin: <exact FBGM_OWNER_ORIGIN>`, `X-Forwarded-For: <desktop LAN ip>`, matchup body | PERSONAL_PRIVATE: 403 `PRIVATE_ACCESS_DENIED`. OWNER_SESSION: 401 `OWNER_AUTH_REQUIRED`. Never 202 |
| A-12b | Client taken from Caddy, not the left-most XFF | From the **allowlisted** desktop: same POST with `X-Forwarded-For: 192.0.2.1` | PERSONAL_PRIVATE: access passes → 422 (body validation; never `PRIVATE_ACCESS_*`). OWNER_SESSION: run from the logged-in browser session → 422; without the cookie → 401 `OWNER_AUTH_REQUIRED` |
| A-13 | Wrong Origin | From the **allowlisted** desktop: `Origin: https://evil.example`, matchup body | 403 `OWNER_ORIGIN_REJECTED` (503 if access is not configured) |
| A-13a | Missing Origin | allowlisted desktop, no `Origin` header | 403 `OWNER_ORIGIN_REJECTED` |
| A-13c | Cross-site fetch metadata | allowlisted desktop, correct Origin + `Sec-Fetch-Site: cross-site` | 403 `OWNER_ORIGIN_REJECTED` |
| A-13d | Gateway / hairpin | shell on the server: `curl -sk -X POST $B/api/v1/matchup/refresh -H "Origin: $B"` + matchup body | PERSONAL_PRIVATE: 403 `PRIVATE_ACCESS_DENIED` (bridge gateway is not a client). OWNER_SESSION: 401 `OWNER_AUTH_REQUIRED` (no cookie) |
| A-13b | Wrong Origin on the legacy refresh (**separate approval**) | allowlisted desktop: `POST $B/api/v1/waivers/refresh`, `Origin: https://evil.example`, waivers body | 403 `OWNER_ORIGIN_REJECTED`. This route has no `MATCHUP_REFRESH_ENABLED` guard: with a correct Origin, a valid body and a READY backup it would start a real refresh |

### Integrity (step 16)

| ID | Check | Expected |
|---|---|---|
| A-16 | Step 9 vs step 16: revisions, table set, per-table row counts, league-scoped and NBA timestamps; prediction store: 6 artifacts OK, `learning-summary.json` mismatch unchanged | Identical |

Not proposed for production: the untrusted-peer (`PRIVATE_ACCESS_UNVERIFIED`) case, which needs a container on the
production network; it was proven on the preview (local evidence `qa-work/v2335a-personal-access/`).

## First live refresh

Preconditions: deployment accepted (deployment runbook and production acceptance), access verified from the
desktop (A-3 `owner_authorized=true`), router R-1 and DHCP D-1 confirmed, and either W-1 applied (step 11a) or no
watchtower run expected during the session (it can recreate PostgreSQL daily).

| # | Step | How | Success evidence |
|---|---|---|---|
| 1 | Deployment accepted | production acceptance signed | — |
| 2 | Production access verified | A-3 from the desktop; `WAIVER_MANAGER_TEAM_KEY` unset or `478.l.50505.t.9` | `owner_authorized=true`, mode as approved |
| 3 | Backup readiness | Step-5 command (authorized) | `controls.backup.state=READY` |
| 4 | Owner authorizes Yahoo refresh | Set `MATCHUP_REFRESH_ENABLED=true`; `docker compose -f docker-compose.yml -f $ACT [-f $NET] up -d --no-deps api`; `docker compose restart frontend`; repeat A-1 and A-3 | `controls.enabled=true`, `available=true`, access mode and `owner_authorized` unchanged |
| 4b | Baseline (read-only) | Save `GET /api/v1/matchup/refresh` (`sources[*].last_success_at/_source`, `evidence[*].as_of`) and the step-9 timestamp queries | Recorded **after** step 4 (an api restart clears the in-memory job record, so earlier values are not comparable) |
| 5 | Yahoo refresh | `/matchup` → REFRESH YAHOO (scope `YAHOO_ONLY`) | `job.scope=YAHOO_ONLY`, `job.league_key=478.l.50505`, `job.team_key=478.l.50505.t.9`; `job.state=SUCCEEDED`; every stage `verification=PASSED` with `rows_persisted` and `source_timestamp` |
| 6 | Yahoo roster reconciliation | Compare roster, slots, statuses, recent adds with Yahoo; read the `YAHOO_AVAILABILITY_STATUS` stage summary — "FA/W state not supplied (confirm in Yahoo)" means availability must be checked in Yahoo; clear the roster-changed flag only by owner confirmation | Owner confirms match |
| 7 | Owner authorizes NBA refresh | explicit; if > 12 h since step 3, rerun the backup first | — |
| 8 | NBA refresh | REFRESH NBA (`NBA_ONLY`) | `job.scope=NBA_ONLY`; `job.state=SUCCEEDED`; every stage `verification=PASSED`; stage `source_timestamp` newer than the step-4b baseline (the NBA `CURRENT` label alone allows data up to 7 days old) |
| 9 | Freshness verification | `GET /api/v1/matchup/refresh` → `sources[]` per source; `GET /api/v1/waivers/refresh` → `stale_stages` empty and each `evidence[].as_of` newer than step 4b | Both sources advanced past the baseline. `last_complete_refresh_at` on the waivers GET is only set by a full-scope job; after separate YAHOO_ONLY + NBA_ONLY runs expect `last_complete_refresh_source` = `persisted_evidence` or null — not a failure |
| 10 | Recalculate | RECALCULATE (GET-only reload) | No non-GET request |
| 11 | Review decisions | Lineup, Best Moves, IL, weekly opportunities | Owner review |
| 12 | Yahoo transactions | Manually in Yahoo only, by the owner | The app never executes them |

**Stop conditions:** job `league_key`/`team_key` differ from the expected values; the job's `scope` is not the
one clicked; job ends PARTIAL_FAILURE or FAILED; any stage `verification` is not PASSED; a source's
`last_success_at` / `as_of` did not move past the step-4b baseline; availability says "not supplied" and the owner
has not checked Yahoo; backup not READY; access mode or `owner_authorized` changed.

**Job end states:** SUCCEEDED (every stage passed — the only success), PARTIAL_FAILURE (a stage failed but at least
one stage saved data), FAILED (nothing saved). A failed post-refresh verification also fails the job. A failed stage
keeps the previous data for that source. Per scope: `YAHOO_ONLY` and `NBA_ONLY` run only their own stages;
`YAHOO_THEN_NBA` stops before NBA when Yahoo failed; `ALL` (Waiver Center) still runs the NBA stages after a Yahoo
failure; the post-refresh verification always runs. Retry the failed scope only after reading the code; restore
only via [Database restore](#database-restore-separately-authorized).

**Read-only database check (league-scoped):**

```sql
SELECT max(imported_at) FROM leagues WHERE league_key = '478.l.50505';
SELECT max(imported_at) FROM fantasy_teams WHERE league_key = '478.l.50505';
SELECT max(imported_at) FROM rosters WHERE league_key = '478.l.50505';
SELECT max(imported_at) FROM league_settings WHERE league_key = '478.l.50505';
SELECT count(*), max(game_date), max(imported_at) FROM nba_games;
SELECT count(*), max(game_date), max(imported_at) FROM player_game_logs;
SELECT season, count(*), max(imported_at) FROM nba_player_season_stats GROUP BY season ORDER BY season;
```

Timestamps must be newer than the step-4b baseline; row counts alone prove nothing (a successful re-import can keep
them equal).

**Stale roster:** the app does not detect Yahoo changes made after a refresh (Yahoo data shows stale only after
24 h). If you change or learn of changes in Yahoo, set the roster-changed flag and run `YAHOO_ONLY` again.
**Duplicate jobs:** within one api process a second start returns 202 with the running job (`already_running=true`)
for any scope — so check that the job's `scope` matches what was clicked. A 409 comes only from the provider import
lock (another process or a manual import) or from reusing a `client_request_id` for a different scope. Only the latest
job is remembered, in memory; after an api restart the same `client_request_id` starts a new job (risk R6).
**Provider locking:** `ProviderImportLock` (PostgreSQL advisory lock) serializes provider imports, including the
manual import routes. Do not run the backup script while a job is active (the script takes only a directory `flock`, not the provider advisory lock).
**Backup age:** every refresh start re-checks the backup; past `REFRESH_BACKUP_MAX_AGE_HOURS` (12) the start fails
with 412 `BACKUP_TOO_OLD`.
**A 202 alone is not success.**
After the session: set `MATCHUP_REFRESH_ENABLED=false`, `docker compose -f docker-compose.yml -f $ACT [-f $NET] up -d --no-deps api`, `docker compose restart frontend`,
then re-check A-1 and A-3 (access mode unchanged; project-memory rule 43).
