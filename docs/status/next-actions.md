# Next Actions

The Waiver Center is implemented and closed out as a database-only, descriptive
post-draft capability; generic "waivers" is no longer future scope. Selected-
player replacement rankings, fixed-drop impact, bounded roster coverage,
small-sample labels, Next 7 Days, Phase-2 Best Supported Transaction,
Phase-3 descriptive role, Phase-4 roster capacity/team needs and the
non-actionable decision-support layer with the decision-first page (BEST
MEASURED OPTION, WATCH, POTENTIAL TARGETS TO CHECK IN YAHOO, HIGH/MEDIUM/
COVERED needs) are implemented. Hypothetical transaction analysis is not
Yahoo transaction history or execution.

Source Integrity & Coverage is **deployed** (2026-11-13 audit: running images
match commit `93fd50f`). Phase 4 Roster Capacity & Team Needs and the
2026-11-13 decision-support redesign (both `waiver-capacity-phase4`) are
**deployed** (2026-11-13 23:59 UTC, verified by post-deployment acceptance).
Phase 5 (`waiver-availability-phase5`: one-click REFRESH WAIVER DATA,
authoritative availability classes, the recommendation invariant, acquisition
context, timeout handling and faster reads) is **deployed** (2026-11-14 08:26
UTC), and the user's first REFRESH WAIVER DATA run (job `629bd689b6f0`,
08:31-08:33 UTC) **succeeded** with every stage verified, so persisted
rosters, slots, statuses and NBA data are current as of that run. The four
post-refresh acceptance fixes (OFS status, named gate explanations,
regular-season stats verification, mobile overflow) are **deployed**
(2026-11-14 11:40 UTC) and verified read-only. The blank Yahoo status policy
review (same day) first **rejected** treating blank as "no designation"; the
user then explicitly approved the override. The Phase-6 release
(`waiver-horizon-evidence-phase6`: the fresh-missing-field NO CURRENT YAHOO
DESIGNATION policy with the earlier status-diagnostic correction,
board/optimizer reconciliation, Next 14 Days, Rest of Season Outlook, form
windows, tiered recent sample, move intent) is **deployed** (2026-11-14
21:30 UTC, application-only: no migration, refresh or data change) and
verified read-only. A Phase-6 ordering and wording cleanup (Compare a
Specific Drop lists supported moves before WATCH; concise Next 14 Days
intent wording) is **deployed** (2026-11-15 02:36 UTC, application-only: no
migration, refresh or data change) and verified read-only, with no
recommendation change; see the [current-state report](current-state.md)
and the [2026-11-14 session record](../sessions/2026-11-14.md). Dated
acceptance counts are not current population claims.

On 2026-11-15 (11:09-11:21 UTC) the deployed Waiver Center stopped updating:
refresh status timed out, and board and best moves returned 504. Root cause:
the idle API had been swapped out to the rotational system disk, and the
deployed API kept computing reads its clients had abandoned. It is
**recovered** without a restart, and the user's own REFRESH WAIVER DATA
(job `68a294158101`) **succeeded** at 11:20:50 UTC. The heavy-read admission
fix was then validated and **deployed API-only at 14:50 UTC** (one heavy read
at a time, cancelled when its client leaves; responses unchanged). The host
limits remain. The Waiver Center is now
**PC-only**: validate at desktop 1440 × 1000 only. See the
[current-state report](current-state.md) and the
[2026-11-15 session record](../sessions/2026-11-15.md).

On 2026-11-21 a read-only decision-integrity audit reproduced the user's
09:37 UTC snapshot exactly and proved a general defect. A schedule advantage
(a game-count percentile) could outweigh a real production loss even when
the add trails in the window's Yahoo fantasy points. Rest of Season Outlook
therefore featured ADD Isaiah Jackson / DROP Jarrett Allen (+1.03): 66 × 22.6
= 1490.9 vs 63 × 30.3 = 1908.3 points.

The fix, model `waiver-decision-integrity-phase7`, adds:

- an explanation-consistency gate;
- per-pair explanations;
- transaction verdicts;
- exact drops on OTHER GOOD OPTIONS;
- labeled evidence.

It is **deployed and verified** (2026-11-21 16:36 UTC, commit `a9a0367`,
`api` and `frontend` only, no migration or data change). The live page now
features **Isaiah Jackson / Kevin Huerter (+0.412)** in Rest of Season
Outlook, and Jackson / Allen is DO NOT ADD everywhere. The follow-up Phase
7.1 (`waiver-decision-integrity-phase7.1`, commit `7a02a4f`) is **deployed
and verified** (2026-11-21 21:46 UTC): Compare a Specific Drop now answers
from the same gate, so drop Jarrett Allen in Rest of Season reads HOLD
Jarrett Allen. See the
[current-state report](current-state.md) and the
[2026-11-21 session record](../sessions/2026-11-21.md).

On 2026-11-24 a read-only audit resolved the weekly production blend
question. Phase 7.1's blend shrank only the last 14 days toward the prior
season with ten games of weight. The prior therefore kept at least 55.6% of
every weekly value all season, earlier current-season games never counted,
and 11 SUPPORTED ADDs (including Rest of Week DeRozan / Dunn) ranked an add
who trailed on both current views. Phase 8 (`waiver-season-blend-phase8`)
counts every current-season game once beside the prior season counted as 2
games. It is **deployed and verified** (2026-11-24 10:32 UTC, commit
`d16607f`, `api` and `frontend` only, no migration or data change). See the
[2026-11-24 session record](../sessions/2026-11-24.md). Phase 9
(`waiver-permanent-drop-phase9`) adds the short-horizon permanent-drop rule.
It is **deployed and verified** (accepted 2026-11-25 02:31 UTC, commits
`8e51670` and `db8d307`, no migration or data change; item 1) and was
**re-verified read-only on 2026-11-28** with nothing rebuilt or recreated
(`docs/sessions/2026-11-28.md`). The schedule eligibility fix (`c35f9bc`)
counts only fantasy regular-season games: the NBA Cup Championship,
preseason and other non-`002` games never enter schedules or windows. It was
**installed API-only and verified** on 2026-11-28 21:14 UTC, with the same
model version and no migration (item 1).

Driveway Dudes is Head-to-Head Points, not categories. Fantasy PPG uses
`PTS + 1.2*REB + 1.5*AST + 3*BLK + 3*STL - TO` from persisted Yahoo settings.
It uses a continual rolling waiver list, **not FAAB**. The `ros` horizon is
labeled **Rest of Season Outlook** (Phase 6); **Season Evidence** is the
historical, stat-based evidence behind it, never a projection.

## Immediate

**Latest (2026-12-29, V2.3.3.5C/D security fix and activation gates):**
the Docker-bridge client and subnet-proxy configuration defect is fixed,
tested (full suite 2358 passed, 0 failed) and committed in the V2.3.3.5D
security commit. It is **not deployed**. Backup tooling and the restore
procedure are validated on disposable data only. Next, in order:
1. Owner actions R-1 and D-1, and decisions A-1, W-1 and N-1, plus the
   `.env` edit (Gate A).
2. The production backup B-1 and rollback tags (Gate B).
3. The controlled deployment and acceptance (Gate C).

Status:
[current state](current-state.md#v2335cd-production-security-fix-and-activation-gates-2026-12-29).

**Previous (2026-12-29, V2.3.3.5B production activation readiness):**
preparation only; nothing was deployed or changed in production. HEAD
`82005e2` (= `origin/main`) is **not deployed**: production runs an older
2026-12-27 build. Gates:

- backup **BLOCKED** (no production backup);
- router exposure and DHCP reservations **NOT VERIFIED** (owner actions
  R-1 and D-1);
- proxies verified but dynamic (owner decision N-1);
- access configuration absent (owner decision A-1);
- `watchtower` can recreate production Caddy and PostgreSQL (owner
  decision W-1).

The procedure is in the
[production activation runbook](../runbooks/production-activation.md); the
status is in
[current state](current-state.md#v2335b-production-activation-readiness-2026-12-29).

**Previous (2026-12-29, repository closeout):** V2.3 through V2.3.3.5A
(including the refresh controls, the backup gate, synthetic preview
providers and personal-use access) is **implemented and validated locally
(DONE)** and committed and pushed to `main` in the closeout commit (hash in
`git log` and `qa-work/v2335a-repository-closeout/05-commit-and-push.md`).
**Production deployment: NOT DONE. Production refresh: NOT enabled. Live
Yahoo/NBA refresh through the new controls: NOT VERIFIED.** The prioritized
production path is in
[Production Activation Path After the V2.3.3.5A Closeout](#production-activation-path-after-the-v2335a-closeout-2026-12-29).

**Earlier (2026-12-29, Phase K):** V2.3.1 follow-ups (fresh-Yahoo
acceptance, D-1/D-2/D-3 corrections, R-1 tie-break) and the offline
learning engine (V2.3.2, V2.3.3, V2.3.3.1) were implemented locally and
pending owner review; they are now committed in the closeout commit (not
deployed). Champion Model A is kept; 0 genuine predictions evaluated when
recorded. See
[the learning-engine section below](#learning-engine-and-v231-follow-ups-2026-12-29).

**Earlier (2026-12-28):** Weekly Points Maximizer V2.3.1 Roster Visibility
and Lineup Reliability was implemented locally; it is now committed in the
2026-12-29 closeout commit (**not deployed**); see
[the V2.3.1 section below](#weekly-points-maximizer-v231--roster-visibility-and-lineup-reliability-2026-12-28).

**Earlier (2026-12-27):** Weekly Points Maximizer V2.3 Hybrid Dashboard
Redesign was implemented locally; it is now committed in the 2026-12-29
closeout commit (**not deployed**); see
[the V2.3 section below](#weekly-points-maximizer-v23--hybrid-dashboard-redesign-2026-12-27).

**Earlier (2026-12-27):** the Daily Matchup Command Center / Weekly Points
Maximizer V1 to V2.2.1 is delivered locally and committed to `main` (not
deployed). Its open items and the deployment gate are in
[the closeout section below](#daily-matchup-command-center-and-weekly-points-maximizer--v1-to-v221-closeout-2026-12-27).

The Phase-5 deployment, the first refresh, the 2026-11-14 acceptance-fix
patch, the Phase-6 deployment (2026-11-14 21:30 UTC), the Phase-6 ordering
and wording cleanup deployment (2026-11-15 02:36 UTC) and the heavy-read
admission deployment (2026-11-15 14:50 UTC), the Phase-7
decision-integrity deployment (2026-11-21 16:36 UTC), the Phase-7.1
Compare-a-Drop deployment (2026-11-21 21:46 UTC), the Phase-8 weekly
production blend deployment (2026-11-24 10:32 UTC), the Phase-9
permanent-drop deployment (accepted 2026-11-25 02:31 UTC), the schedule
eligibility install (2026-11-28 21:14 UTC, API only) and the Phase-10
exact-pair delta install (2026-11-29 08:29 UTC, `api` and `frontend`) are
complete (see the [current-state report](current-state.md)); do not repeat
them.
Nothing below may run without explicit user authorization, and none of it
may run as a side effect of review or documentation work.

1. **Phase 10 is installed and verified** (`waiver-exact-pair-delta-phase10`,
   commit `190e4d5`, `api` and `frontend` recreated together with
   `docker compose up -d --no-deps api frontend` on 2026-11-29 at 08:29 UTC;
   GET-only acceptance; no migration, refresh or data change); do not repeat
   it. Phase 9 below remains the recommendation foundation.
   - The running API is `c28853e4c795` (image `sha256:f3be11766dfb…`) and the
     frontend `8975994da195` (`sha256:f3f4b9c0e1e6…`). The API keeps the
     Compose memory keys, committed on 2026-11-29 (item 8).
   - **Rollback:** retag `fantasy-basketball-gm-api:pre-phase10` (the
     replaced `c35f9bc` image, `sha256:a6e43f9f…`) and
     `fantasy-basketball-gm-frontend:pre-phase10` (the replaced `db8d307`
     image, `sha256:ca61bbfd…`) as `latest`, then run
     `docker compose up -d --no-deps api frontend`. Roll back both together:
     each side fails closed on the other's model version. No database
     rollback is needed. Backup:
     `~/fantasy-gm-pre-phase10-20261129T072641Z.dump`. Evidence:
     `qa-work/2026-11-28-exact-pair-delta-phase10/`.
   - Before Phase 10 the API was `4d8d15e666be`, from commit `c35f9bc`
     (schedule eligibility; model `waiver-permanent-drop-phase9`), installed
     API-only on 2026-11-28 at 21:14 UTC.

   **Phase 9 is deployed and verified** (`waiver-permanent-drop-phase9`,
   accepted 2026-11-25 02:31 UTC; re-verified read-only 2026-11-28); do not
   repeat it.
   - **Roll back the schedule fix alone** (meaningful only after rolling back
     Phase 10): retag
     `fantasy-basketball-gm-api:pre-schedule-eligibility` (the replaced
     `455c7a7` image, `sha256:66a3c068…`) as `latest`, then run
     `docker compose up -d --no-deps api`. No database rollback is needed.
     Backup: `~/fantasy-gm-pre-schedule-eligibility-20261128T194448Z.dump`.
     Evidence: `qa-work/2026-11-28-schedule-eligibility/`.
   - The API the schedule fix replaced, `ae3a52bf1e8a`, had been recreated by
     a `docker compose up -d` on 2026-11-28 at 16:45 UTC from the same
     `8e51670` image (which applied the Compose memory keys).
   - Until Phase 10 the frontend ran the accessibility fix `db8d307`
     (2026-11-25 01:52 UTC to 2026-11-29 08:29 UTC). No migration. See item 7,
     `docs/sessions/2026-11-24.md` and `docs/sessions/2026-11-28.md`.
   - **How it was deployed:**
     1. A build of the then-uncommitted Phase 9 tree recreated `api` and
        `frontend` at 21:20–21:24 UTC, outside the planned closeout (origin
        unknown).
     2. REFRESH WAIVER DATA at 21:24:35 UTC set the data baseline, which the
        closeout kept.
     3. The closeout proved live Phase 9 equal to the committed Phase 9
        shadow.
     4. Its first browser acceptance failed axe `heading-order` (the
        permanent-drop block was an h5 under an h3 inside OTHER GOOD OPTIONS
        cards).
     5. The fix was deployed frontend-only, and the final desktop acceptance
        passed with axe 0.
   - **Acceptance (GET only):** the live payloads equal the Phase 9 shadow;
     the database is unchanged; 0 refresh, provider, OAuth or non-GET
     requests. Evidence: `qa-work/2026-11-24-phase9-deploy/` (fix-forward in
     `fix-forward/`).
   - **Rollback** (only after rolling back Phase 10 above): the fix alone:
     retag
     `fantasy-basketball-gm-frontend:pre-phase9-a11y` as `latest`, then
     `docker compose up -d --no-deps frontend` (brings back the heading
     defect). All of Phase 9: retag both `pre-phase9` images (Phase 8, rebuilt
     from `2e6f379`) as `latest`, then
     `docker compose up -d --no-deps api frontend`. No database rollback is
     needed. `pre-phase8` holds Phase 7.1.
   - **Phase 8** (`waiver-season-blend-phase8`, 2026-11-24 10:32 UTC, commit
     `d16607f`) was the previous verified deployment; do not repeat it.
     Evidence: `qa-work/2026-11-24-phase8-deploy/deployment-acceptance.md`.
   - **Latest data refresh:** REFRESH WAIVER DATA ran from an open `/waivers`
     page on 2026-11-24 at 21:24:35 UTC (job `f56f60744a47`, SUCCEEDED). It
     was not part of a deployment. Yahoo evidence is fresh until about
     21:24 UTC on 2026-11-25, and game logs run through 2026-11-23. An
     earlier user refresh ran at 16:24–16:28 UTC (job `90afb1dacea3`). Never
     refresh as part of a deploy.
   - **Build note:** `backend/requirements.txt` uses version ranges. When the
     pip layer is not cached, a rebuild picks up new releases: on 2026-11-24,
     fastapi 0.165.0, pydantic 2.14.4 and SQLAlchemy 2.1.9. Validate the
     built image before deploying (backend suites inside it and a read-only
     shadow parity check), or decide to pin dependencies.
   - **Host note:** the host's watchtower (daily, `--cleanup`) recreated the
     production `db` container on 2026-11-22 05:25 UTC with a newer
     `postgres:16-alpine` image; the data volume was kept. It can do the same
     to `caddy`.
   - **Logs:** save the replaced containers' logs before recreating them;
     the json-file logs are deleted with the container.
2. **Confirm in Yahoo before acting on a deployed recommendation.** The
   user's REFRESH WAIVER DATA at 15:50–15:58 UTC on 2026-11-21 (job
   `043e463ebb71`) saved the snapshot behind the first answers below. While
   that evidence was fresh, the live page (Phase 7.1) showed:
   - Rest of Week: ADD DeMar DeRozan / DROP Kris Dunn (+0.589), flagged
     PRIOR-SEASON DRIVEN and drop-permanent.
   - Next 7 Days: STREAM Keldon Johnson / DROP Jarrett Allen (+0.566). The
     window holds (+28.6 FP), but it permanently drops a 30.3 FP/G player
     for a 7-day stream.
   - Next 14 Days: STREAM Keldon Johnson / DROP Jarrett Allen (+0.567),
     **FRAGILE** (+2.4 FP, less than one game).
   - Rest of Season Outlook: ADD Isaiah Jackson / DROP Kevin Huerter
     (+0.412). Jackson / Allen is DO NOT ADD.
   - Compare a Specific Drop: DROP Jarrett Allen in Rest of Season reads
     HOLD Jarrett Allen; Isaiah Jackson appears only as the highest raw
     model comparison (DO NOT ADD, raw +1.03, reconciled −0.39).

   These are hypothetical analysis. Check FA/waiver state, locks, status and
   remaining weekly adds in Yahoo; the app never executes a move. Earlier
   answers (the Phase-6 Jackson / Allen pair and the 2026-11-14/15 pairs)
   are historical. On the same snapshot at its fresh instant the deployed
   Phase 8 code answers (read-only): Rest of Week Tari Eason / Kevin Huerter
   (+0.226), Next 7 and Next 14 Days Derrick Jones Jr. / Jarrett Allen
   (+0.656 / +0.657), Rest of Season unchanged, and DeRozan / Dunn DO NOT ADD
   (−0.42). The live Phase 9 page on the 2026-11-24 21:24 refresh (fresh
   until about 21:24 UTC on 2026-11-25) shows:
   - Rest of Week: ADD Derrick Jones Jr. / DROP Kevin Huerter.
   - Next 7 Days: ADD DeMar DeRozan / DROP Kris Dunn, with no permanent drop
     cost (Dunn 23.04 vs Tari Eason 24.06 FP/G).
   - Next 14 Days: ADD Derrick Jones Jr. / DROP Kevin Huerter.
   - Rest of Season Outlook: ADD Pelle Larsson / DROP Kevin Huerter.

   The live Phase 10 page on the user's 2026-11-28 23:58 UTC refresh (job
   `e8e46d6c9385`; Yahoo evidence fresh until about 23:58 UTC on 2026-11-29)
   shows, on Sunday 2026-11-29 (Pacific):
   - Rest of Week: ADD Keegan Murray / DROP Kevin Huerter (+0.32).
   - Next 7 Days: STREAM Javon Small / DROP Cameron Johnson (+0.34).
   - Next 14 Days: STREAM Jordan Goodwin / DROP Kevin Huerter (+1.08).
   - Rest of Season Outlook: ADD Keegan Murray / DROP Kevin Huerter (+0.47).
   - Any pair dropping Norman Powell: CANNOT EVALUATE (no game in the last 7
     days).
3. **Phase 7.1 was deployed and verified** (2026-11-21 21:46 UTC, commit
   `7a02a4f`, `api` and `frontend` only; replaced by Phase 8 on 2026-11-24);
   do not repeat it.
   - Compare a Specific Drop answers come from the gated `drop_summary`:
     BEST VALID REPLACEMENT, WATCH, HOLD <drop> or CANNOT EVALUATE. The raw
     leader appears only as a subordinate "HIGHEST RAW MODEL COMPARISON —
     not a recommendation", with its gate reason and an exact-pair Analyze.
     Phase 8 keeps this unchanged.
   - Production acceptance: 64 drop × horizon views with 0 violations;
     global BEST MOVES unchanged; database unchanged; 0 refresh, provider
     or non-GET requests. Evidence:
     `qa-work/2026-11-21-phase71-deploy/deployment-acceptance.md`.
   - Its `pre-phase71` rollback tags now predate Phase 8 as well; roll Phase
     8 back with `pre-phase8` (item 1), which is Phase 7.1 itself.
4. **Watch the deployed heavy-read admission.** It has been live since
   2026-11-15 14:50 UTC; every API image since then carries it unchanged,
   including the deployed Phase 9 api `e8ec57d94aae` (`admission.py`,
   `router.py` and `app/core` equal Phase 7.1's).
   - A cancelled read logs `status=499` with a `queue` phase in
     `request_timing`.
   - If it ever misbehaves, do not retag
     `fantasy-basketball-gm-api:pre-waiver-reliability`: that image predates
     Phases 7, 7.1, 8 and 9, so it would revert them too and leave the Phase 9
     frontend failing closed on the model mismatch. Plan a targeted fix
     instead.
   - It bounds abandoned and overlapping reads; it does not fix the host
     (item 8).
5. **Validate the Waiver Center on desktop only.** It is PC-only: use
   1440 × 1000, one Playwright project (`--project=desktop`) and one worker.
   Do not run mobile/390 px projects for waiver validation. Start the browser,
   let host pressure settle and warm the API with one internal read before
   page tests; then let I/O pressure settle again before loading the page.
   On 2026-11-21 Chromium's start pushed the API back into swap, and a page
   load right after a 122 s warm-up hit a 504 on its queued best-moves read.
   Never let the client abandon the warm-up read: on 2026-11-25 a 600 s
   client timeout cut one off (API `status=499`, the API paged out under
   other workloads' I/O), and that attempt was voided and repeated.
   Never run heavy reads in parallel. Browser acceptance must reach every
   surface that renders a new block: the mocked Phase 9 scenario missed
   OTHER GOOD OPTIONS, where live axe found the heading-order defect.
6. **Review the tiered-sample observations** (decision only; nothing
   changes without approval):
   - The 13% FP/G tolerance decides exactly one promotion, Kris Dunn
     (-9.5%), the Next 7 Days drop.
   - A 5-game sample can never qualify the 3 + 3 role, so only 6-game
     samples are promoted.
   - The tolerance is symmetric (it protects a hot drop and admits a hot
     add).
   - 0-2-game positive pairs still show as WATCH.
7. **Weekly production blend: RESOLVED (2026-11-24, Phase 8).** WC-04: the
   Phase 7.1 weekly value leaned on 2025-26 (DeRozan 24.89 = 0.412 × 16.54
   last 14 days + 0.588 × 30.73 prior, so he "beat" Dunn while trailing him
   on both current views) and ignored earlier current-season games. Phase 8
   counts every current-season game once beside the prior season counted as
   2 games (`docs/sessions/2026-11-24.md`); it is deployed (Phase 9 keeps it).

   **Remaining method questions now that Phases 8 and 9 are deployed**
   (decisions only; nothing changes without approval):
   1. **Short-horizon permanent-drop policy** (WC-18): **DECIDED and
      DEPLOYED (Phase 9, verified 2026-11-25; item 1).** A weekly
      stream that leans on a schedule edge must cover the drop's production
      above the best available player over his remaining games
      (replacement break-even in Yahoo FP). Otherwise it is HOLD / DO NOT ADD,
      and the optimizer moves to a cheaper drop. Evidence:
      `qa-work/2026-11-24-permanent-drop-audit/`. Known limits: remaining
      games run to the end of the NBA regular season, not the fantasy
      league's end or playoffs; replacement level assumes the best available
      player stays available.
   2. **Next independent method decision: schedule component scaling.** The
      schedule component is the
      percentile of an integer game count, so 1–3 games can swing it by
      40–87 points. The Phase-7 gate stops claims that fail in Yahoo points.
      Rescaling the component is a method decision.
   3. **Optional re-validation of K = 2** once more current-season games
      exist: K = 2 is observationally supported on the 2026-27 games so far
      (the data cannot separate K = 1–4 for fantasy-relevant players), so
      re-run the read-only backtest later in the season.
8. **Host capacity.** Until 2026-11-28 the shared host (then 7.3 GB of RAM)
   swapped under load; waiver reads then stalled for minutes, nginx returned
   504 at 60 s, and a new database connection could hit asyncpg's 60 s
   connect timeout (one 500 during the 2026-11-14 patch acceptance). After an
   idle period the API itself was swapped out: at the Phase-6 baseline (21:19
   UTC) health took 12 s and three reads returned 504 until it paged back in.
   - During the cleanup's mobile acceptance (2026-11-15 03:04-03:32 UTC) the
     API stopped answering for 28 minutes. The system disk is a single
     rotational laptop drive that then also held the 4 GB swap file; it ran
     at 85% utilization on about 114 random reads/s.
   - The API kept computing heavy reads whose clients had already gone (nginx
     504, browser timeouts), so the backlog grew. Restarting only the `api`
     container (same image, no data involved) restored it.
   - **2026-11-15 11:09-11:21 UTC (user-visible incident):** the API had been
     ~93% swapped out (329 MB). The user's normal page load and retries
     caused 78,229 API major faults with the disk at 93-98%. Abandoned reads
     ran for up to 472 s, and the pool filled, so new connects timed out
     (500). One normal desktop page load reproduced it at 12:10 UTC.
   - The options were to add memory, move services, put swap on faster
     storage or give the `api` container a no-swap memory limit. Do not raise
     proxy or connect timeouts to hide a slow host. Bounding concurrent heavy
     waiver reads and stopping work for disconnected clients are deployed
     (2026-11-15 14:50 UTC, item 4); they bound the damage.
   - **2026-11-28 (host work):** swap moved to an 8 GiB file on a USB 3 SSD
     (`vm.swappiness` 10), and the `api` service runs without swap (1.5 GB
     limit, 512 MB reservation). A first read after 4.5 h idle took 8.98 s
     (52.8 s that morning), and the re-verification saw 0 kB API swap and
     4.6–9.6 s warm reads. Record:
     `qa-work/2026-11-28-swap-infra/CURRENT_STATE_AND_ROLLBACK.md`.
   - **2026-11-29: DONE.** The `api` memory controls (1536 MiB limit,
     512 MiB reservation, no swap) are committed in `docker-compose.yml`, so
     a checkout or rebuild keeps them. The swap file and `system.slice`
     `MemoryLow=512M` stay host-only settings. The host now has 16 GB of RAM
     (2 × 8 GB, the board maximum; verified read-only:
     `qa-work/2026-11-29-ram-upgrade-verification/`).
   - **Still open (decisions only):**
     - PostgreSQL data stays on the rotational disk. Move it to SSD storage
       if cold reads or other services' disk load start to hurt.
     - The host is shared with other services.
     - Memory and I/O pressure need monitoring (Prometheus with
       node-exporter and cAdvisor on `:9090`).
9. **Later refreshes** are user-initiated from `/waivers` when the panel
   reports stale sources (Yahoo after 24 hours, NBA after 7 days). Never call
   the individual import routes or refresh as a side effect. An API restart or
   deploy drops the in-memory refresh job record; the panel then reads "All
   waiver evidence current as of …" from persisted evidence, which is not a
   reason to refresh. If the panel cannot read freshness, wait for the API
   instead of clicking again: a POST that timed out in the browser can still
   start the job once the API catches up (2026-11-15, job `68a294158101`).
10. **2026-11-28 findings** (evidence: `docs/sessions/2026-11-28.md`;
    nothing changes without approval):
    - **Weekly blind spot: RESOLVED (Phase 10, installed 2026-11-29 08:29
      UTC, item 1).** One non-injury roster player without a weekly value
      (Yahoo O, no game in 7+ days, IL 3/3) made every weekly pair CANNOT
      EVALUATE. Now his unknown value cancels from each exact pair that keeps
      him; only pairs whose own add or drop lacks a value stay CANNOT
      EVALUATE, and unknown roster-index levels are null with a reason.
      Evidence: `qa-work/2026-11-28-weekly-blind-spot-audit/` (Method F) and
      `qa-work/2026-11-28-exact-pair-delta-phase10/`.
    - **Still open from that audit (separate tasks; decisions only):** the
      optional-component mask (schedule and opportunity still leave the mask
      for every pair when any comparable row lacks them, for example schedule
      in a one-day Rest of Week on Sunday), the Weekly Winning Value
      methodology, schedule scaling (item 7), usable opportunity, FA/W and
      claim timing, Yahoo matchup periods, schedule completeness, game-level
      usage and starts, fantasy-season-end scope and the later K = 2
      re-validation.
    - **Non-counting games in schedules: RESOLVED** (`c35f9bc`, installed
      API-only 2026-11-28 21:14 UTC, item 1). Only `002` regular-season
      games enter `player_schedule` and every window. The NBA Cup
      Championship (`0062600001`, 2026-12-11) and preseason games are
      excluded at rebuild and at read time. The rule is in
      `docs/project-memory.md`. Today's data was unaffected, because the
      final still has TBD teams.

## Remaining Evidence Roadmap

### SLICE 1 — EXISTING EVIDENCE / NO NEW PROVIDER

1. **High-confidence Yahoo-to-NBA identity reconciliation**
   - Resolve only from stable persisted evidence.
   - Never fuzzy-map on name alone or infer trades/team changes from conflict.
   - Preserve ambiguous, no-match and team-conflict cases for review.
2. **Existing NBA source capability audit**
   - Determine whether the existing source can provide game-level `USG_PCT`,
     `GS`, and `START_POSITION`.
   - Distinguish available-but-not-imported fields from unsupported or
     unverified source capability.
3. **NBA schedule completeness**
   - Determine whether the existing source contract can establish COMPLETE.
   - Row counts, all teams, date span and opponents alone do not prove
     completeness; preserve PARTIAL/UNKNOWN unless a contract proves it.

Do not prioritize another generic NBA provider before this slice establishes
whether the existing NBA source can close these gaps.

### SLICE 2 — YAHOO AUTHENTICATED IDENTITY

4. **[BLOCKED — 2026-12-26](../sessions/2026-12-26.md).** Establish authoritative
   Yahoo flag semantics, including omission and co-management, and confirm
   account binding. Obtain separate explicit owner approval before live
   documentation access, a provider GET, OAuth or credential refresh.
   Do not auto-refresh expired access.

### SLICE 3 — YAHOO SCOREBOARD / PERIOD

5. Verify the Yahoo scoreboard/matchup source contract.
6. Verify matchup-week/current-week/date semantics.
7. Verify stable participating team keys.
8. Verify correction/update and completeness semantics.

Rest of Week and Next 7 Days remain local Pacific calendar windows until this
slice is proved.

### SLICE 4 — YAHOO TRANSACTION / ACQUISITION CONTEXT

9. Weekly acquisitions used and remaining and the current rolling waiver
   priority are normalized from the existing supported Yahoo teams payload
   (`roster_adds`, `waiver_priority`) and `max_weekly_adds`; confirmed
   against the user's Yahoo page after the first Phase-5 refresh (2 of 4
   adds used in week 4, priority 4th on 2026-11-14).
10. Verify player waiver/free-agent state (FA/W) where supplied; the
    player-pool resource used today does not supply it, so unrostered players
    stay UNROSTERED — CONFIRM FA/WAIVER STATE IN YAHOO.
11. Verify exact claim-clear evidence where supplied (unsupported today).
12. Verify transaction stable IDs and type/status/date/team/player fields.
13. Verify pagination and correction/update semantics.

Do not infer these values from league rules: four adds per week is not
remaining adds; a continual rolling list is not current priority. Roster and
game-time locks and live IL eligibility also need verified semantics; until
then every Phase-4 capacity action (ADD ONLY, IL move, ADD + DROP) remains
conditional on Yahoo confirmation.

### SLICE 5 — REASSESS SOURCE GAPS

14. Evaluate richer injury/status evidence only if Yahoo status remains
    materially insufficient after preceding source work. Any new provider
    requires a documented contract, permitted use, stable identity, freshness
    and persistence semantics, failure preservation, tests, and a demonstrated
    material evidence gap.

### SLICE 6 — LATER MODEL / METHOD WORK

15. **Matchup quality:** require a verified source and validated method;
    opponent identity alone is not matchup difficulty.
16. **Validated forward projections:** Season Evidence remains historical;
    define inputs, method and error evaluation before prediction claims.
17. **Opponent demand:** do not infer intent or bidding from roster/draft
    behavior without validated evidence and method.
18. **What Changed / recommendation history:** define the persisted evidence
    snapshot, diff and version contract first; current waiver GETs remain
    non-writing.
19. **Outcome tracking/calibration:** define outcomes and sample coverage
    first. Evidence-quality labels are not probabilities; make no calibrated
    probability claims without validation.
20. **Yahoo transaction execution — LAST:** require a separately verified
    Yahoo write contract, authenticated ownership, state/rules/limits,
    idempotency/conflict behavior, explicit user confirmation and an audit
    trail. Hypothetical transaction analysis does not authorize execution.

## Early-Season Evidence Limit

Current-season samples may simply require more games. Legitimate early-season
small samples are not a source defect, and prior history never bypasses the
at-least-seven-current-season-game strong-action gate. Do not lower evidence
gates or tune weights to manufacture a winner.

## Secondary Draft-Era Leftovers

These remain secondary to Championship HQ/Waiver post-draft work and are not
the immediate development priority.

### Production Live

- Actual active-draft Yahoo `draftresults` behavior remains unverified.
- Source cadence and mapping remain unverified.
- Full manual fallback/correction/recovery browser acceptance remains
  unverified.
- Yahoo Mock Practice does not validate Production Live.

### Draft intelligence

- Fantrax ADP coverage remains partial; it does not establish draft rank,
  XRank, frequency, sample size or upstream update timestamp.
- Survival/wait remains heuristic and uncalibrated.
- Historical engine-versus-ranking outperformance remains unproven.

## Explicitly Unsupported / Non-Priority Work

- No FAAB for this configured league.
- Category-weakness waiver optimization is not a priority for this H2H Points
  league.
- No injury return-date forecasts or fabricated ownership percentages.
- No opponent bidding/demand claims or unsupported matchup difficulty.
- No inferred Yahoo matchup period.
- No calibrated confidence/probabilities or predictive-accuracy claim.
- No Yahoo transaction execution absent the final roadmap gate.
- No source gap may be converted to zero merely to score it.

## Historical Yahoo Source Authorization Notes

These notes preserve source-evidence chronology and safety boundaries; the
ordered roadmap above controls priority. They are not evidence that a new Yahoo
contract has passed, and they do not authorize a provider call.

- The 2026-10-19 source-evidence attempt found an expired stored access token;
  no Yahoo HTTP request was sent and no endpoint contract was established.
- On 2026-10-25, normal authorization recovery and a supported `teams` canary
  allowed existing imports. That did not establish manager ownership,
  scoreboard/matchup or transaction semantics.
- Candidate `league/{league_key}/teams`, `scoreboard` and `transactions`
  resources are not verified contracts merely because a path exists or a
  request succeeds. Explicit ownership, stable keys, week/date meaning,
  transaction fields, pagination and correction/update behavior require
  representative evidence.
- When separately authorized source work resumes, stop on authorization or
  rate-limit evidence. Never refresh OAuth or retry merely to reconcile these
  docs; do not alter credentials/scopes, probe unrelated leagues, replay
  callbacks, publish private payloads, scrape or use browser CDP as a source.
- Only after a source contract and permitted use are verified may a controlled,
  idempotent, failure-preserving persistence/import path be implemented.

All source work requires separate authorization. Do not refresh Yahoo or NBA,
start OAuth, call Fantrax, write database rows, migrate or execute Yahoo
transactions as a side effect of documentation or evidence review.

## Conditional Daily Lineup — Milestone 1 Slice 2 closeout (2026-12-26)

The separate backend-only conditional daily-lineup Milestone 1 Slice 2 is
validated and committed on `main`; it is not deployed. Its route,
limits, known schedule/eligibility gaps, negative cases, focused test results,
and reviewer conditions are recorded in the
[dated session](../sessions/2026-12-26.md). This closeout does not modify or
unblock evidence-roadmap Slice 2 (Yahoo-authenticated identity) above.
The frontend Command Center, weekly matchup optimization, and advanced
injury/IL contingency planning are not implemented. *(Dated correction
2026-12-27: superseded by V1 to V2.2.1; see the closeout section at the end
of this file.)* NBA schedule
`game_status` is stored from the provider's `gameStatusText`; the persisted
labels for upcoming games have not been checked. If they are tip-off times
rather than `Scheduled`, the lineup fails closed as `INCOMPLETE` until a
verified status contract is added. No later lineup slice is included or
authorized by this record; obtain separate owner approval
before broadening scope. Do not deploy, refresh providers, or execute a
transaction as part of this next step.

## Schedule Status and 14-Day Plan — Milestone 1 Slice 3 (2026-12-26)

- **DONE:** Slice 3 implementation, validation, independent Basketball QA
  and Repository Guardian review.
- **DONE:** Slice 3 commit `7c967d2` and normal push to `origin/main`; local
  and remote `main` were verified equal. The implementation is **not
  deployed**.

Details are in the [dated session](../sessions/2026-12-26.md).

- **Status-label risk resolved.** The persisted NBA status labels have now
  been checked: upcoming games carry tip-off times, not `Scheduled`. The
  verified contract `nba-schedule-status-code-v1` makes them playable. This
  closes the open status-label risk from the Slice 2 closeout.
- **Next actions (separate; neither is authorized yet):**
  - **A. Slice 3 deployment and production read-only acceptance.** Deploy
    the committed `main`, then verify the daily and plan endpoints read-only
    against persisted production data. This needs separate explicit
    deployment authorization.
  - **B. Slice 4: team-schedule completeness and zero-game verification
    (recommended next slice).** A player date without a row is currently
    unknown, so most real dates are INCOMPLETE. The slice would establish
    complete team schedules (1,230 regular-season games) and current NBA team
    assignment before any missing row is treated as a verified zero. This
    needs separate owner approval.
- **Before any UI or streaming feature uses `confirmed_open_slot_count`**
  (QA-S3-10): handle IL returns and designation changes. The count assumes
  the current persisted Yahoo designations hold on every date.
- **Follow-ups:**
  - the importer's UTC-date `as_of`, which omits today's rows after about
    16:00–17:00 Pacific;
  - the lineup's compute cost while it holds the heavy-read slot;
  - the dead duplicate `UNAVAILABLE` branch from Slice 2.
- **Optional nits:**
  - the `validate_analysis_date` message hard-codes "13 days";
  - a missing roster candidate is skipped rather than treated as an
    any-slot filler (unreachable today);
  - there is no direct uncertainty tie-break test (QA-S3-02);
  - `test_lineup_service` fixtures read the real clock;
  - a conflicted duplicate identity whose records are both on IL is still
    treated as able to fill any slot (direct optimizer calls only).
- **Not implemented:** the frontend Command Center, weekly matchup
  optimization, advanced injury/IL planning and waiver streaming. The Yahoo
  lock, matchup-week and authenticated-ownership gates remain unverified or
  BLOCKED. *(Dated correction 2026-12-27: the Command Center, weekly points
  analysis and IL holdover strategy now exist, V1 to V2.2.1; the Yahoo gates
  are unchanged.)*

Do not deploy, refresh providers, start OAuth or execute a transaction as part
of these steps.

## Team-Schedule Completeness and Zero-Game Verification — Milestone 1 Slice 4 (2026-12-27)

**Dated correction (2026-12-27) to Slice 3 next action A above.** The
deployment has already happened outside a controlled release:
- On 2026-12-26 at about 15:39 PST the owner ran
  `docker compose up --build -d`.
- A read-only verification found that the production API runs `4acac1e`,
  which includes Slices 1–3
  (`qa-work/2026-12-26-api-provenance-verify/report.md`).
- Production read-only acceptance of Slices 1–3 is still outstanding.
- No fresh backup or rollback image tag exists.

Slice 3 next action B (Slice 4) has been carried out locally.

- **DONE (local):** Slice 4 implementation and the review-fix round.
  - The contract is `nba-team-schedule-completeness-v1`.
  - The read-only source gate shows a COMPLETE manifest, with 16 of 16
    configured-team assignments verified.
  - Round 1: implementer RED/GREEN with 51 new tests; focused lineup suites
    195 passed; regressions 391 passed.
  - Review-fix round:
    - QA-F1 closed: the manifest never raises; a malformed timestamp gives
      INCOMPLETE.
    - Guardian #1 closed: postponed or cancelled-only dates get a
      per-player note and stay unknown.
    - Guardian #2 resolved by documentation: changes such as postponements
      or reschedules after the import are not detected.
    - Implementer: RED 6 failed / 49 passed, then GREEN 55 completeness
      tests and 199 focused (`qa-work/slice4-development/logs/review-fixes/`).
    - QA rerun: 88 adversarial passed, 199 focused, 391 regressions, and all
      16 targeted mutants killed.
  - Final QA decision: PASS WITH CONDITIONS with no open QA defects
    (`qa-work/slice4-development/qa/qa-report.md`, "Review-fix round").
  - Repository Guardian final re-review: PASS WITH CONDITIONS, limited to
    documentation bookkeeping
    (`qa-work/slice4-development/guardian/review-1.md` and `review-2.md`).
  - The work is **uncommitted and not deployed.** *(Dated correction
    2026-12-27: later committed as `e886b63` and pushed; still not
    deployed.)*
- **DONE:** full backend suite, **750 passed, 0 failed**.
  - Run on disposable tmpfs PostgreSQL, with `DATABASE_URL` =
    `TEST_DATABASE_URL`.
  - The harness variant `qa-work/slice4-development/harness/pytest-full.sh`
    adds a read-only `scripts/` mount so that
    `tests/test_browser_observer.py` can be collected. The first attempt
    without that mount failed at collection only, an environment gap
    already recorded in Slice 3.
  - Log: `qa-work/slice4-development/logs/final/full-backend-suite.log`.
- **R10 canonical documentation:** done (local, uncommitted).
- **Next actions, in order (none is authorized yet):**
  1. **Slice 4 commit authorization.** All validation is recorded. The owner
     decides whether to commit and push; the Release Manager prepares the
     commit and stages named paths only. **DONE:** committed as `e886b63`
     and pushed
     (`qa-work/slice4-commit-closeout/08-final-closeout-report.md`).
  2. **Controlled deployment.** This covers Slices 1–4. It needs a fresh
     backup, a rollback image tag and production read-only acceptance of the
     daily and plan endpoints, including the `schedule_completeness`
     summary. Separate explicit deployment authorization is required.
  3. **Caddy TLS renewal recheck.** Run a read-only recheck after about
     07:56Z on 2026-12-27, when the renewal window opens. A firm answer needs
     a check after the leaf expires at 11:56:23Z
     (`qa-work/2026-12-27-caddy-tls-renewal-verification/attempt2/report.md`).
- **Follow-ups:**
  - Define a snapshot maximum-age / freshness policy for future-date zero
    verification (Guardian #2; not part of Slice 4).
  - Detect trades, signings and schedule changes such as postponements or
    reschedules after the import, which needs an authorized provider
    refresh.
  - Fix the importer's UTC-date `as_of`.
  - Decide whether to rebuild `player_schedule` without the stale-team
    players. The 87 `roster_status`-1 players outside the latest snapshot
    remain unverified.
- **Still not implemented or verified:**
  - the frontend Command Center, weekly optimization, IL planning and
    streaming *(dated correction 2026-12-27: the Command Center, weekly
    points analysis and IL holdover strategy now exist, V1 to V2.2.1;
    multi-day streaming sequences do not)*;
  - Yahoo lineup locks and matchup weeks;
  - Yahoo-authenticated ownership, which is BLOCKED.

Do not deploy, refresh providers, start OAuth or execute a transaction as part
of these steps. See the [dated session](../sessions/2026-12-27.md).

## Production Activation Path After the V2.3.3.5A Closeout (2026-12-29)

Details, evidence and the network, backup and rollback plans are in
[current state](current-state.md#v2332-to-v2335a-and-repository-closeout-2026-12-29).

**DONE:**

- Local development of V2.3 through V2.3.3.5A:
  - the refresh controls (REFRESH EVERYTHING, YAHOO and NBA, plus
    RECALCULATE);
  - the backup gate and `scripts/refresh-backup-readiness.sh`;
  - owner-session and personal-use access;
  - synthetic preview providers;
  - the draft-sync access guard;
  - the roster-integrity and Best Moves corrections;
  - the offline learning-evaluation workflow.
- Local validation and independent reviews of all of the above.
- Canonical documentation.
- The closeout commit and push to `main` (hash in `git log` and
  `qa-work/v2335a-repository-closeout/05-commit-and-push.md`).

None of these remain future development work.

**NOT DONE / NOT VERIFIED:**

- production deployment;
- production access-mode and environment configuration;
- a production backup manifest;
- enabling refresh in production;
- any live Yahoo or NBA refresh through the new controls;
- active Yahoo draft sync under the new guard.

**Prioritized next steps.** Each needs its own owner authorization.
Preparing deployment is not deploying.

*V2.3.3.5B update (2026-12-29):* steps 3 and 4 are **prepared**: the proxy
peers were verified, and a proposed Compose override and `.env` additions
were rendered and checked, but not applied. Steps 1, 2 and 5 are still open
(R-1, D-1, backup BLOCKED). New owner decisions:

- **N-1:** pin static addresses, which needs one network recreation;
- **W-1:** exclude the production services from `watchtower`;
- **A-1:** choose the access mode.

Step 2 now also covers the server's own address (192.168.0.85 uses DHCP).
Steps 6 to 12 follow the
[production activation runbook](../runbooks/production-activation.md).

1. **Confirm router exposure.** In the router admin page, confirm there
   is no port-forward and no UPnP mapping for 18002 or 5190. Until then
   production refresh stays disabled.
2. **Confirm the desktop DHCP reservation**, so the allowlisted LAN
   address cannot move to another device.
3. **Finalize the production proxy addresses.**
   - Verify the nginx and Caddy peer addresses and the hop count (2)
     against the live topology.
   - Trust /32 peers only, never the Docker subnet (Guardian N1).
   - Decide whether to pin static addresses. That requires recreating the
     network, with a brief outage.
4. **Prepare the production Compose and environment changes** as a
   reviewed diff, not applied:
   - `FBGM_ACCESS_MODE`, `FBGM_PRIVATE_CLIENT_CIDRS`,
     `FBGM_TRUSTED_PROXY_CIDRS`, `FBGM_TRUSTED_PROXY_HOPS` and
     `FBGM_OWNER_ORIGIN`;
   - `REFRESH_BACKUP_MANIFEST_PATH`, `REFRESH_BACKUP_MAX_AGE_HOURS` and a
     read-only backup directory mount;
   - `MATCHUP_REFRESH_ENABLED=false` at first;
   - no synthetic or insecure-preview flags.
5. **Verify production backup readiness.** Run
   `scripts/refresh-backup-readiness.sh` against production, as
   separately authorized, and confirm the manifest is READY.
6. **Obtain deployment authorization**, including tagging rollback images
   first.
7. **Deploy the validated application.** Rebuild and recreate only the
   approved services; no migration is involved.
8. **Perform GET-only production acceptance.**
   - `GET /api/v1/health` *(dated correction 2026-12-29, V2.3.3.5B: the
     route in source is `/api/v1/health`; this step previously read
     `/api/health`)*;
   - `GET /api/v1/matchup/refresh` controls: the access mode, the backup
     state and `synthetic_providers=false`;
   - `/matchup` and `/waivers` render through Caddy;
   - a denied device sees the denied line.
9. **Separately authorize the first Yahoo refresh** (REFRESH YAHOO only).
10. **Verify Yahoo roster reconciliation.** Compare the refreshed roster,
    slots, statuses and adds with Yahoo, and clear the roster-changed flag
    only by owner confirmation.
11. **Separately authorize the NBA refresh** (REFRESH NBA).
12. **Verify the refreshed recommendations**: lineup, Best Moves, IL and
    weekly opportunities on fresh data, before relying on REFRESH
    EVERYTHING.

**Remaining model and source evidence gaps** (separate from deployment;
unchanged by this closeout):

| ID | Gap |
|---|---|
| L-NBA | Genuine pregame predictions are still unevaluated. Scoring needs Final games plus an authorized NBA refresh, and must follow the FR1-SCORING rule |
| L-PERSIST / L-SCHED | Production learning persistence (migration 0007+) and any scheduler are **not authorized** |
| L-DECISION / L-SNAPSHOT / L-INPUTS / L-DRIFT | Decision history, recommendation snapshots, store-2 inputs and the Model A drift watch (tables below) |
| CAPTURE-3 | The `v2332-pregame-capture-3` schema is ready in code but has not been run; no capture is authorized |
| DQ items | V231-DQ (DQ-3 is the higher priority) and V232-CARRIED (tables below) |
| V23-GP | Games played is not in any API |
| Yahoo timing / IL history | Transaction timing, game-time locks and waiver-claim processing are unverified; there is no append-only roster history (V1–V2.2.1 table below) |
| Evidence roadmap | Slices 2–6 in [Remaining Evidence Roadmap](#remaining-evidence-roadmap) (Yahoo identity is still BLOCKED) |
| Residual risks | From `qa-work/v2335a-refresh-activation/04-release-readiness.md`: R2 a copied cookie stays valid until the secret is rotated; R3 the per-process login rate limit; R4 the cookie is not isolated by port; R6 in-process idempotency (latest job only); R7 Yahoo client transport retries; R8 the backup script refuses production by container name only; R9 the stale-roster flag is per browser; R10 the pre-existing `learning-summary.json` checksum mismatch. R1 is resolved by the draft-sync guard; R5 by ignoring `qa-work/` |

## Learning Engine and V2.3.1 Follow-ups (2026-12-29)

Status: **IMPLEMENTED LOCALLY, NOT COMMITTED, NOT DEPLOYED, PENDING OWNER
REVIEW** (HEAD `b3c8aa8`, nothing staged). Details and evidence paths are in
[current state](current-state.md#learning-engine-and-v231-follow-ups-2026-12-29).
Current champion: **Model A `waiver-season-blend-phase8`, no promotion.**

*Dated update (2026-12-29): now committed and pushed in the repository
closeout commit on `main`; still **not deployed**.*

Gate order (each step needs its own owner authorization):
1. **Owner visual reviews** (**next owner decision**) at
   http://192.168.0.85:5190/matchup and /waivers: V2.3.1 with D-1/D-2/D-3,
   MINOR-1 open-slot wording and R-1; V2.3.2 MODEL PERFORMANCE; V2.3.3
   learning section; V2.3.3.1 genuine counts and compact BEST MOVES
   wording. Accept or reject KEEP CHAMPION.
2. V2.3.3.1 independent QA, data-quality and Repository Guardian reviews
   (owner prompt §18–§20) and its final report; not yet recorded in
   `qa-work/v2331-learning-validation/`.
3. One NBA refresh after the Dec 28–29 games are Final, then re-run
   `python -m app.learning.v2331_cli evaluate --store-id
   v233-pregame-store-2 …` to score the 359 genuine predictions (store-2
   sha256 `b3d77198…`; fail closed, no fallback).
4. Commits in order **V2.3.1 → V2.3.2 → V2.3.3 → V2.3.3.1** (V2.3.1 carries
   the uncommitted V2.3 tree), explicit paths only, never `qa-work/`.
5. Deployment, separately authorized.

*Dated update (2026-12-29 repository closeout): the owner-review and commit
gates above are superseded by the owner-authorized closeout commit (DONE).
Deployment remains NOT DONE and follows the
[production activation path](#production-activation-path-after-the-v2335a-closeout-2026-12-29).
Open items in the table below that are not about committing stay open.*

| ID | Open item |
|---|---|
| L-NBA | 359 GENUINE PREGAME predictions pending; **0 evaluated**. Needs an authorized NBA refresh (`qa-work/v2331-learning-validation/07-genuine-evaluation.md`) |
| L-REVIEW | V2.3.3.1 §18–§20 reviews and final report not yet recorded |
| L-PERSIST | Production persistence (migration 0007+, postgres-guardian + recovery-guardian) — **not authorized** |
| L-SCHED | Any learning scheduler — **not authorized**; learning runs only via explicit offline CLIs |
| L-DECISION | Decision history is a prototype only; no historical rosters, lineups, IL, transactions or waiver pools; DECISION LEARNING NOT YET VERIFIABLE (`qa-work/v233-learning-from-mistakes/10`, `11`) |
| L-SNAPSHOT | Recommendations are not frozen; original snapshots NOT REPRODUCIBLE (`v233 …/12`) |
| L-INPUTS | Store-2 lacks recent-form inputs and Model A minutes forecasts (`v2331 …/08`, `09`); 3 records UNVERIFIED IDENTITY (`04`) |
| L-DRIFT | Model A W8 under-prediction bias +0.62 FP/game is a watch item (`v232 …/13`) |
| V231-DQ | DQ-1 (final-game filter), DQ-2 (0.0 with `value_complete=true`), DQ-3 (schedules from old-team rows; higher priority) — follow-ups (`v231-fresh-yahoo-acceptance/14-guardian-review.md`) |
| V231-MINOR1 | Owner acceptance of the open-slot wording extension (`v231-defect-correction/10-final-report.md`) |
| V231-TOKEN | Owner acknowledgment of the 2026-12-28 refresh-token grant (Guardian INFO-a1/C3) |
| V231-R1-INFO | Future plan days use today's saved Yahoo slots for tie labels (INFO-2) |
| V232-CARRIED | F5–F8, F10 low data-quality items (`v232 …/19`) |

### Fix Round 1 addendum (2026-12-29)

*Append-only; the gate order and table above are kept as recorded. This
addendum updates them.* Details:
[current state](current-state.md#fix-round-1-addendum-2026-12-29).

- **L-REVIEW is resolved as a recording gap:** QA `15` PASS WITH CONDITIONS,
  DQ `16` PASS WITH CONDITIONS, Guardian `17` / `17a` PASS WITH CONDITIONS,
  NOT COMMIT READY (owner gates). Gate 2 above is replaced by gate 2a below.
- Fix Round 1 closed DQ F1–F4, F8; Guardian M1, L1, L2; QA-L1–L3.
  Implementer GREEN: backend v2331+v233+v232 514 passed / 1 skipped; full
  backend 1612 passed / 1 skipped; frontend 286 + 1 todo, `tsc` OK;
  matchup Playwright 112/112.

| ID | Open item |
|---|---|
| FR1-QA | **Gate 2a:** independent QA re-verification of Fix Round 1 — **pending** (implementer results only so far) |
| FR1-L3 | Owner decision: Guardian L3, pinned production hashes in `test_v2331_safety.py` |
| FR1-F2 | Owner decision: accept or reject the learning-module identity-over-explicit-status overlay (DQ F2; affects 1 store-2 record) |
| FR1-QAFILES | Owner decision: include QA's `test_v2331_qa_adversarial.py` and `v2331.qa.test.mjs` in the commit |
| FR1-COMMIT | **DONE (2026-12-29):** superseded by the single owner-authorized repository closeout commit (was: owner commit authorization, order V2.3.1 → V2.3.2 → V2.3.3 → V2.3.3.1) |
| FR1-CAPTURE | **Before the next capture:** DQ F5 / F7 (Guardian L5) — record the status class at capture and bump the capture schema version |
| FR1-SCORING | **Before scoring real outcomes (after L-NBA):** DQ F11 — per-game log-completeness check before any DNP inference; new run directory, never overwrite `runs/genuine-evaluation-1` |

## Weekly Points Maximizer V2.3.1 — Roster Visibility and Lineup Reliability (2026-12-28)

Status: **V2.3.1 IMPLEMENTED LOCALLY, NOT COMMITTED, NOT DEPLOYED**. It is
built on the uncommitted V2.3 tree (HEAD `b3c8aa8`). Details are in
[current state](current-state.md#weekly-points-maximizer-v231--roster-visibility-and-lineup-reliability-2026-12-28).

*Dated update (2026-12-29): now committed and pushed in the repository
closeout commit on `main`; still **not deployed**.*

Gate order:
1. Owner visual review at http://192.168.0.85:5190/matchup (**next owner
   decision**).
2. Commit approval. V2.3 and V2.3.1 are both uncommitted, so the commit
   must use explicit paths only.
3. Deployment, with separate owner authorization.

*Dated update (2026-12-29 repository closeout): the owner-review and commit
gates above are superseded by the owner-authorized closeout commit (DONE).
Deployment remains NOT DONE and follows the
[production activation path](#production-activation-path-after-the-v2335a-closeout-2026-12-29).
Open items in the table below that are not about committing stay open.*

| ID | Open item |
|---|---|
| V231-LIVE | The live lineup success path is not observed. It needs an authorized Yahoo league-settings refresh, then a re-run of the QA live spec. *Dated note 2026-12-29: the refresh ran 2026-12-28 and the live path was exercised (`qa-work/v231-fresh-yahoo-acceptance/07`, `11`), exposing D-1, since corrected locally; owner visual review pending* |
| V231-F3 | `/rosters` `roster_data_status` compares import order, not age (the page does not rely on it for freshness) |
| V231-GATE | Evaluating potential moves on stale settings or roster would change the freshness gate. Not approved; the real fix is an authorized Yahoo import |
| V231-NITS | Guardian NIT-2 (an unreachable backend `else`) and NIT-3 (LOADING if the roster read never starts); "D · UNKNOWN" status label (pre-existing) |
| V231-FR2 | **CLOSED (2026-12-28):** Fix Round 2 was independently re-checked. Guardian spot-check: PASS. QA: PASS WITH CONDITIONS, 0 defects (unit 242/242, synthetic 23/23). A final full frontend suite run before commit is still a QA condition |

Games played (V23-GP) and O-01 remain open in the V2.3 table below.

## Weekly Points Maximizer V2.3 — Hybrid Dashboard Redesign (2026-12-27)

Status: **IMPLEMENTED LOCALLY, NOT COMMITTED, NOT DEPLOYED** (HEAD
`b3c8aa8`). This is presentation-only frontend work. Details are in
[current state](current-state.md#weekly-points-maximizer-v23--hybrid-dashboard-redesign-2026-12-27).

*Dated update (2026-12-29): now committed and pushed in the repository
closeout commit on `main`; still **not deployed**.*

Gate order:
1. Owner visual review of the development preview and the QA screenshots
   (**next step**).
2. Repository Guardian review: **done**,
   `qa-work/weekly-points-maximizer-v23/09-guardian-review.md`, PASS WITH
   CONDITIONS; its MINORs were addressed in Fix Round 2.
3. Commit, after owner approval, by explicit paths only.
4. Deployment, with separate owner authorization.

*Dated update (2026-12-29 repository closeout): the owner-review and commit
gates above are superseded by the owner-authorized closeout commit (DONE).
Deployment remains NOT DONE and follows the
[production activation path](#production-activation-path-after-the-v2335a-closeout-2026-12-29).
Open items in the table below that are not about committing stay open.*

| ID | Open item |
|---|---|
| V23-GP | Games played is not in the API; it needs a backend milestone (the page shows "Not reported") |
| V23-STALE | Live data has been stale since about 2026-12-28T03:35Z (preview and production imports both from about 2026-12-27T03:35Z; the page fails closed to Blocked). Live interactive checks need an authorized Yahoo refresh |
| O-01 | Owner decision: a move can show "Supported" while usable starts are not verified (backend gate unchanged). *Dated update 2026-12-29: addressed on `/matchup` by V2.3.3.4 (D1) — such moves read "Model Supported — Lineup Impact Unverified" and are never actionable; the backend gate is still unchanged* |
| O-06..O-09 | Low observations: acquisition line briefly NOT VERIFIED while loading (same as D-V221-01); roster height on TODAY; VIEW ALL status column word-break; a 409 lineup failure not named in VIEW MISSING INFORMATION |
| DQ R1–R3, n2–n6 | Non-blocking data-quality nits (for example, the next game shown is the first listed game rather than the first verified one) |

## Daily Matchup Command Center and Weekly Points Maximizer — V1 to V2.2.1 closeout (2026-12-27)

- **DONE (delivered locally and committed to `main`; NOT deployed):**
  - V1 Daily Matchup Command Center (`/matchup`);
  - V2 Weekly Points Maximizer (batched lineup scenarios, named waiver
    comparisons, historical-rate scenario estimates, protection controls);
  - V2.1 TODAY / TOMORROW windows and the single comparison table;
  - V2.2 IL holdover classification, KEEP vs ACTIVATE comparison and the
    shared transaction eligibility;
  - V2.2.1 per-type transaction eligibility (owner-observed ADD ONLY rule)
    and performance stabilization.

  V2.2.1 independent QA r2 and Repository Guardian r2 are PASS. Details and
  dated validation are in [current state](current-state.md).
- **Deployment (not authorized):** the controlled deployment in Slice 4
  next action 2 now also covers V1 to V2.2.1. It still needs a fresh
  backup, a rollback image tag, production read-only acceptance (including
  `/matchup` and `/waivers` through Caddy) and separate explicit owner
  authorization. The current production images (started 2026-12-27T09:43Z)
  predate V2.2 and their content is unverified.

**Open items (none blocks the commit; none is authorized yet):**

| ID | Severity | Item | Recommended action |
|---|---|---|---|
| D-V221-01 | MINOR | The acquisition panel briefly shows "ACQUISITION AVAILABILITY NOT VERIFIED" while waiver reads are loading | Show a loading label until the acquisition context arrives |
| G-N1 | MINOR | Context-cache pickle/unpickle runs on the event loop | Move it to `asyncio.to_thread` |
| QA-N1 | INFO | The FP column shows "NOT ESTIMABLE" for rows that were not checked | Consider "NOT CHECKED" wording |
| QA-N3 | RISK | Cold all-settled load has only a thin margin against the 20 s target (development preview) | Monitor; G-N1 would help |
| L-1 | LIMITATION | The owner-observed open-slot ADD ONLY rule is verified only synthetically; the saved roster was full | Re-verify read-only when a regular spot is open |
| L-2 | LIMITATION | Acquisition freshness has a 24-hour source-age limit; afterwards adds and the owner rule degrade to check-required (fail closed) | A team import needs owner authorization |
| Yahoo timing | LIMITATION | Yahoo transaction timing, game-time locks and waiver-claim processing are not fully verified | Needs a verified Yahoo source contract (evidence-roadmap Slice 4) |
| IL history | LIMITATION | No append-only historical roster evidence exists, so an IL holdover can never be VERIFIED (only POSSIBLE) | Design roster-history persistence (separate approval; schema change) |
| L-3 | LIMITATION | Production performance is not measured through Caddy or a production build; server-side abort propagation through a proxy is unverified | Measure during production acceptance |
| L-5 | FOLLOW-UP | ACTIVATE + IL SWAP is not modelled; drop candidates are not ordered by Phase 9 rank | Future slice |
| L-6 | LIMITATION | NEXT 14 DAYS was not checked live (TODAY, TOMORROW and NEXT 7 DAYS were) | Include it in production acceptance |
| Deploy | GATE | Production deployment requires separate owner authorization | See the deployment item above |

Source: `qa-work/weekly-points-maximizer-v2.2.1/13-defects-and-limitations.md`
(local, not committed). Do not deploy, refresh providers, start OAuth or
execute a Yahoo transaction as part of these steps.
