# COFY Dispatch — Development Plan

Stage-2 breakdown of the [COFY Dispatch architecture](./COFY%20Dispatch%20Architecture.md) (v3.1, with the 8 December review amendments). Each chunk is a large, reviewable unit: it lands complete — code, tests, and the practical checks Jorg reviews by hand — before the next one starts. Nothing here touches a production system; the migration to Ecopower's fleet is chunk 9 and later, behind its own gates.

Tracked on GitHub in EnergieID/cofy as [#317](https://github.com/EnergieID/cofy/issues/317) (tracker) with one issue per chunk, #318–#329.

Status: not started. Dates are ordering, not commitments.

## Guardrails (the complexity budget)

Every chunk lists what it deliberately does **not** build. Standing rules across all of them:

- No per-group knobs for failure behaviour: one rule (stale/failed strategy → default layer), no exceptions until a real case appears.
- No fencing-token system: store-allocated sequence numbers are the fence.
- No second queue: Postgres `LISTEN/NOTIFY` plus polling ticks; an outbox only if a proven gap appears.
- No broker clustering: single Mosquitto node; the design must allow adding one later without a rewrite.
- No database registry for assets, no paging: settings files until a few hundred assets per community.
- No mTLS PKI for devices in v1: TLS with certificate verification plus per-device credentials; mTLS when a device integration actually needs it.
- No continuous aggregates, no Timescale-licensed features in the default path: Apache-build-compatible schema; compression/retention are config, added when volume asks.
- No hold-last-target, no MW caps, no staggered-start settings until the strategies run in shadow against real forecasts.
- Deferred entirely (not in any chunk): certified telemetry, aFRR, proof/compensation accounting, the twin's "model" (predicted production / state of charge).

| # | Chunk | New code lands in | Deps | Review amendments served |
|---|-------|-------------------|------|--------------------------|
| 1 | Persistence core: `cofy-store` + issue time | store, core | — | R2/R3; manual migrations, retention |
| 2 | Lifecycles | core, api, runner | — | R1 |
| 3 | Signals in: `forecast_push` + Elia imbalance | integrations, api | 1, 2 | R4, R9 |
| 4 | Assets, top-level | core, management-api, web-components | 2 | R8 |
| 5 | Roles + community token | management-api, api | 4 | R5, R6 |
| 6 | Dispatch module: strategies + arbitration | api (dispatch module), core | 1, 4 | stale rule, boundary decision, safety validation |
| 7 | Dispatcher: leases, twins, overrides | dispatch, dispatcher, store, api | 1, 2, 6 | D1 failure rules, seq fence, store contract, verdicts |
| 8 | Device contract + `cofy_broker` | dispatch-protocol, integrations, services | 7 | threat model, credential lifecycle, drift check, conformance suite |
| 9 | `powermine` integration + shadow run | integrations | 3, 7, 8 | migration steps 3–4, interim blast radius |
| 10 | Live console | frontend-sdk, web-components, runner | 5, 7 | R7, live fleet + timeline + overrides |
| 11 | `services/` + `demo_dispatch` | services, demo_dispatch | 7, 8 | hardened compose defaults, failure tests |
| 12 | Grafana per community | management-api, services | 11 | R11, hardened embed |
| 13 | Later, on demand | — | varies | site agent, optimiser, Vestas, batteries, e-boilers, R12, cutover |

Chunks 3, 4 and 5 are independent of each other once 1 and 2 land. 6 needs 4 (strategies take assets by family). 7 is the pivot: everything after it is device-facing or user-facing. 8–11 can partially overlap once 7 is reviewed; 12 last because the demo works without it.

---

## Chunk 1 — Persistence core: `cofy-store` + issue time (R2, R3)

**Goal.** State that outlives a request, without speculative schema: only what chunk 3 consumes on day one.

**Builds.**
- New package `cofy-store`: models, a repository interface, the Postgres implementation, Alembic migrations.
- `Timeseries` gains issue time and optional quantile columns (multi-column series from the EvO work make this straightforward); directive sources pass them through.
- A recorder that stores any source's output as series with issue time.
- A `migrate` command shipped by the image, run by hand as a one-off container (`docker compose run --rm migrate`); the app entrypoints never migrate and never write to the mounted data dir.
- Per-community schema + role groundwork (the pattern R11 and chunk 7's role separation build on).
- Retention: series table partitioned; a documented `drop_chunks`/retention policy for series and the audit trail, applied by hand.

**Migration protocol** — settled 8 December 2026, applies to every chunk that touches the schema. Some services don't take downtime well, so migrations never require a stop. The schema leads the code (expand/contract): every migration is compatible with the release that is running when it is applied.

- Expand first: add nullable/default columns and new tables; the running release ignores them. Contract later: drop the old shape, `SET NOT NULL` via `ADD CONSTRAINT ... NOT VALID` + `VALIDATE CONSTRAINT`. Destructive changes span two releases; each revision is marked expand/switch/contract.
- Migration sessions run with short `lock_timeout` and `statement_timeout` and fail fast; a failed migration is retried, never waited out — a queued lock behind a long migration is the outage.
- `CREATE INDEX CONCURRENTLY` only (autocommit block in Alembic); no in-place renames or `ALTER COLUMN TYPE` on live tables — add, dual-write, copy, switch, drop.
- Backfills are batched, resumable and idempotent; one big enough to hold locks is a job, not a migration step.
- Runbook: backup (`pg_dump`) → `compose run --rm migrate` with services running → roll the services. No stop-before-migrate; the backup remains the rollback. Purely additive changes and the contract phase are the same runbook.
- The `lock_timeout`/`statement_timeout` settings and these rules live in the store's migration README so every migration is written against them.

**Deliberately not.** Twin, lease, override, decision tables — designed in chunk 7 when their consumers exist. No repository abstraction beyond one interface + one implementation. No advisory lock against concurrent migrate runs (hand-run, one server), no automatic downgrade tooling (the backup is the rollback).

**Done when.** A source's output round-trips through Postgres with issue time and quantiles intact; CI applies the migrations from empty and from the previous release, then runs the previous release's suite against the migrated schema (old code against new schema — the check that keeps expand/contract honest); the migration README carries the protocol; suites pass with `poe test`, also on Python 3.12 (per the AGENTS CI rule — every chunk's "done" includes this).

**Review focus.** The schema: column types for series (issue time, quantiles), partitioning choice, the per-community schema/role pattern. This is the hardest schema to change later — scrutiny belongs here.

---

## Chunk 2 — Lifecycles (R1)

**Goal.** Objects that hold connections get a start and a stop; the runner stops leaking them on settings changes.

**Builds.**
- `CofyAPI` gains a lifespan that starts and stops what its integrations and modules hold; integrations, which already have `check()`, own their connections.
- The runner runs the lifespan when it builds and swaps a community.

**Deliberately not.** Restart policies, health endpoints, supervision — the dispatcher owns the long-running story (chunk 7).

**Done when.** An integration holding a database pool and one holding an MQTT client start, survive a settings rebuild, and stop cleanly; a swap test shows no leaked connections.

**Review focus.** The runner swap path: the moment a community's API is replaced mid-flight.

---

## Chunk 3 — Signals in: `forecast_push` + Elia imbalance (R4, R9)

**Goal.** The first real signals, arriving the two ways they will always arrive: pushed and polled.

**Builds.**
- `forecast_push` integration: ingest key inline and encrypted; ingest route on the community API; a source type that reads what was pushed from the store.
- Ingest hardening, cheap from the start: TLS assumed, key scoped per community, `issued_at` sanity bound (reject far-past/far-future), rate limit, strict schema validation.
- Elia imbalance sources on the existing `elia` integration: `ods161` (per minute), `ods162` (per quarter-hour), `ods134` (history), `ods147`/`ods136` (system-imbalance forecast with probability bands).
- Note in the code/docs: Elia's new imbalance-price formula (from 24 November 2026, pending CREG) — verify what it changes when wiring `ods162`.

**Deliberately not.** Quantile interpolation, forecast merging across sources, caching changes beyond what exists.

**Done when.** A pushed forecast is readable as a source with issue time; each Elia dataset returns live data during review; a replay of a past day reconstructs what was known when.

**Review focus.** The ingest route's rejection behaviour (what a bad push gets back) and the Elia sources' cache/max-age behaviour.

---

## Chunk 4 — Assets, top-level (R8)

**Goal.** One definition of an installation, in the console's existing shape.

**Builds.**
- Asset families in `cofy-core` (power limit first; operating modes and storage stubs only when chunk 6 needs them).
- Top-level `assets:` in settings; an asset type is offered by a device integration (the offering mechanism, derived from code — no hand-kept lists) and only appears while that integration is active.
- Management API: assets CRUD with the installer permission on assets only (the role's full definition lands in chunk 5).
- Console: Assets page as cards per type, typed create routes `/assets/new/:type`, referable fields defaulting to existing resources where fitting.
- The no-local-fallback flag from D4: an asset records where its fallback is enforced; the console shows the warning; the gate + waiver is a field and a rule, nothing more.

**Deliberately not.** Paging, per-asset files, database registry, location maps, the twin's "model".

**Done when.** Creating an asset of a type whose integration is missing is refused in API and console; an installer-role account can edit assets but nothing else (permission matrix test); forms render from JSON Schema as elsewhere.

**Review focus.** The family base classes in core — strategies (chunk 6) and reporting (R12) will live on them for years.

---

## Chunk 5 — Roles + community token (R5, R6)

**Goal.** Operators and installers as first-class roles, and one token mechanism for console-to-community-API, standalone and embedded.

**Builds.**
- Operator and installer roles in the permission matrix (read/write × subject); the PolicyRouter coverage test extended to every new route.
- EnergyID grant-sync mapping for both roles.
- Short-lived community token issued by the management API (for COFY session or allow-listed host token), accepted by community APIs beside API keys; scoped to one community.

**Deliberately not.** Viewer role, per-asset permissions, token refresh flows — expiry-and-reissue is enough.

**Done when.** Each role's matrix is walked by the coverage test; a token minted from a host-token login reaches a community API and is rejected after expiry; EnergyID's sync maps both roles in the dev IdP setup.

**Review focus.** The token's scope claims and lifetime; where the mapping from EnergyID grants lives.

---

## Chunk 6 — Dispatch module: strategies + arbitration (D5, no loop yet)

**Goal.** Signals in, targets out — as pure computation, exhaustively testable before anything can touch a device.

**Builds.**
- The `dispatch` module in `cofy-api` settings: groups (assets + strategy + minimum hold times).
- Threshold strategy first (hysteresis, confirming conditions); directive-response strategy on the existing directive module; the typed table strategy. One boundary-semantics decision, written down and enforced everywhere (directive puts an exact-boundary value in the step below; `<` does not — pick one).
- Arbitration: the layer stack (safety limits → grid operator → emergency release → asset override → group override → signal override → strategy → default) as a pure function; safety validation at save and at run.
- The stale rule: stale/failed strategy → strategy layer empty → default. Golden tests: the spike's 17-test day (96 quarter-hours × 6 groups) ported and extended with stale-input, hold-time and DST cases.

**Deliberately not.** The optimiser strategy (chunk 13), staggering, MW caps, any persistence of decisions (chunk 7), any device contact.

**Done when.** Golden tests pin the decisions byte-for-byte; a strategy naming an asset whose capability can't take the target is refused at save; the boundary test documents the chosen semantics.

**Review focus.** The arbitration table and the boundary decision — these are the semantics every strategy will inherit.

---

## Chunk 7 — Dispatcher: leases, twins, overrides (D1, D3, D8)

**Goal.** The loop, the state, and the contract with the API — the pivot everything device-facing stands on.

**Builds.**
- `cofy-dispatch`: the host-agnostic lease loop, conformance; per-asset-type renewal/expiry defaults; store-allocated `seq`.
- `cofy-dispatcher`: a dispatcher per community, one advisory lock each; the two D1 failure rules (no tick without the store; staggered resume after broker outage).
- Store schema v2, designed here where it's consumed: twins (desired + layer/reason, reported + observed-at, liveness), leases, overrides (requested → active/rejected with reason), decisions (inputs + outputs + version).
- Overrides end-to-end: API stores *requested*, dispatcher marks *active*/*rejected*, visible live; required end time on every override.
- DB role separation: community API's role writes overrides and reads twins; dispatcher's role writes twins/leases/decisions (table-level grants).
- `LISTEN/NOTIFY` wake + polling ticks; decisions persisted with strategy version.
- Failure tests from the start: kill the dispatcher mid-curtailment, drop Postgres mid-lease, flood forecast revisions, cross a DST change, verify quarter-hour alignment.

**Deliberately not.** Any real device (simulated assets only), the broker, a second strategy type, the console.

**Done when.** In a demo compose (chunk 11 may land its first version here): simulated assets follow the loop, overrides flow request → active, killing the dispatcher mid-lease ends in fallback, restarting it resumes without toggling; the failure tests are part of the suite.

**Review focus.** The store schema for twins/decisions; the tick's failure paths; the seq allocation. Practical check: kill -9 the dispatcher mid-curtailment in the demo and watch the simulated assets fall back.

---

## Chunk 8 — Device contract + `cofy_broker` (D4)

**Goal.** The MQTT contract and its first integration, with the security posture the threat model demands — this is where critical-infrastructure review concentrates.

**Builds.**
- `cofy-dispatch-protocol`: JSON Schemas + pydantic models; clock/seq semantics in the spec; a conformance test suite (lease expiry, retained-lease reconnect, liveness, sequence handling) that device integrations run against their drivers.
- `cofy_broker` integration: per-asset broker credentials generated and stored encrypted on the asset.
- Mosquitto provisioning as code from the fleet settings (dynamic security); startup verification that live ACLs match the fleet, drift alerting; no superuser service accounts.
- Credential lifecycle: generate at asset create → installer handover → hardware verify before first dispatch → rotate/revoke from the console. Revocation documented as the device-side break-glass.
- The threat model document and `SECURITY.md` (deliverable of the first slice): attacker paths, trust boundaries, break-glass per path.
- A simulated relay implementing the contract (the demo's device), passing the conformance suite.
- `services/` Mosquitto config: hardened by default (no plaintext listener, no public dashboard, TLS floor 1.2, cert verification) — the POC's public 1883/18084 posture named as forbidden in comments.

**Deliberately not.** mTLS, script signing key infrastructure beyond a documented key file, the Shelly bridge release pipeline (chunk 9/13), broker clustering.

**Done when.** The simulated relay passes the conformance suite including disconnect/reconnect and expired-lease fallback; revoking a credential cuts it off; the drift check catches a hand-edited ACL; the threat model is written and read.

**Review focus.** The contract document itself, the ACL provisioning path, the threat model. Practical check: connect as a device and try to publish into another asset's subtree — it must fail.

---

## Chunk 9 — `powermine` integration + shadow run (migration steps 3–4)

**Goal.** COFY listens to the production fleet and proves its decisions beside the POC, touching nothing.

**Builds.**
- The `powermine` integration: today's ELAN and Shelly topics, per-community credential, one broader interim blast radius (named in the threat model).
- Assets defined on it; twins fill from existing broker traffic — COFY only listens.
- Ecopower's forecast through `forecast_push`; a threshold strategy reproducing the old 0/1 decision; the decision log compared with what the POC did, for a few weeks.

**Deliberately not.** Any commanding. The POC keeps running everything; COFY is a shadow until Jorg and Ecopower decide otherwise (step 5 is its own decision, not a chunk).

**Done when.** The shadow comparison report shows where COFY's threshold agrees and diverges from the POC's decisions, with divergences explained (threshold tuning, timing, stale handling).

**Review focus.** The divergence report. This chunk's output is evidence, not code.

**Note.** Needs Ecopower's coordination (broker read credential, forecast push arrangement). Start the conversation during chunk 7–8 so this isn't blocked later.

---

## Chunk 10 — Live console (R7)

**Goal.** The fleet view, wherever the console runs.

**Builds.**
- `frontend-sdk`: a live collection reading a streamed `fetch` with a bearer header, self-reconnecting; asset and dispatch stores.
- Chart component themed through COFY's tokens (uPlot).
- Console pages: fleet with the five verdicts, asset detail (twin: desired/reported/lease/versions), forecast-against-action timeline, overrides (create, cancel, status incl. rejected-with-reason).
- CORS for host origins on the community API; no `EventSource`.

**Deliberately not.** The twin's "model" view, Grafana embedding (chunk 12), any editing beyond overrides and assets.

**Done when.** The fleet page shows live state in the demo, and is tried embedded (host-token login) as well as standalone from the start; verdicts change when a simulated asset stops reporting.

**Review focus.** The verdict rendering against the demo's failure injection; the embedded run.

---

## Chunk 11 — `services/` + `demo_dispatch` (R10)

**Goal.** The reproducible stack: broker, database, Grafana provisioning as code, and one compose file that runs the whole demo.

**Builds.**
- `services/`: Mosquitto, Postgres init, hardened Grafana provisioning — config in the repository, deploys apply it (the POC's hand-made-rules lesson).
- `demo_dispatch`: simulators, Mosquitto, Postgres, Grafana in one compose file; the single-community bundle skeleton for self-hosters grows from here.

**Deliberately not.** Production deploy pipelines (cofy-cloud's `deploy/` comes when Ecopower's server is real), backup automation beyond documented commands.

**Done when.** `compose up` from a clean machine gives the full demo; the failure tests from chunk 7 run against it; every service config in `services/` is applied by script, not by hand.

**Review focus.** The compose defaults — they are the template every self-hoster copies.

---

## Chunk 12 — Grafana per community (R11)

**Goal.** Custom dashboards, isolated, hardened from day one.

**Builds.**
- Community creation provisions: schema, read-only role, Grafana organisation, datasource on that role, locked official folder, open community folder; deletion removes them.
- The dashboard POC's three hardening gaps closed in code: snapshots off, alerting off or egress-firewalled, query watchdog (10 s cut on reader roles).
- Same-origin proxy adding the token per request; no token in URLs.

**Deliberately not.** Dashboards-as-code content beyond the official starter set; alerting rules (they live on the ops monitoring per D6).

**Done when.** Onboarding a community is one call, ~0.6 s, no restart — the POC's numbers reproduced; the 45-check isolation script passes against the deployed Grafana.

**Review focus.** Run the isolation script yourself; the POC proved Grafana's defaults are not tenant-safe.

---

## Chunk 13 — Later, on demand (each its own mini-plan when triggered)

- **Site agent** — first Modbus/SunSpec site; signed minimal images, cert-pinned MQTT, revocable credential, wiring fail-state recorded at install.
- **Optimiser strategy** (`[optimise]`, linopy + HiGHS) — when a battery is real; the spike's numbers say 4× a threshold rule.
- **Vestas integration** — private package in cofy-cloud; gated on open question 2 (can the API take power limits, what is the turbine's fallback — the no-local-fallback gate applies).
- **Battery and e-boiler integrations** — gated on open questions 1 and 3.
- **R12: production and balances from assets** — when EvO reporting needs community-owned production.
- **Cutover (migration steps 5–7)** — office test device first, one real site, then the rest; POC controller retired after.

---

## Open decisions this plan inherits

From the architecture's open questions, the ones that block or shape chunks: battery API (13), Vestas terms (9, 13), the forecast's cadence and quantiles (3, 9), where Ecopower works — own console or EnergyID-embedded (5, 10), who owns Grafana editors (12), and the name (Dispatch vs Control) before anything user-facing ships. The boundary-semantics decision is chunk 6's to settle.
