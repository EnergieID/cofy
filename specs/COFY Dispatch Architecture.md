COFY Dispatch

1. [In short](#summary)
2. [What changed](#changes)
3. [The POC today](#poc)
4. [COFY today, and the gap](#cofy)
5. [Ecopower's starting point](#ecopower)
6. [The field](#field)
7. [What the tests showed](#tests)
8. [Proposed architecture](#architecture)
9. [Decisions and options](#decisions)
10. [Packages and dependencies](#packages)
11. [Changes to COFY itself](#refactors)
12. [From PowerMine to COFY](#migration)
13. [Open questions](#questions)

Architecture exploration · version 3.1 · 8 December 2026

# COFY Dispatch

How COFY could steer large energy assets on short-term imbalance price forecasts, as open-source modules: what the PowerMine curtailment POC teaches, what already exists in the field, and how the pieces could be cut into packages. Version 3 rebuilds the plan on COFY as it is now: integrations as the way in for every outside system, devices included, and a console that also runs inside EnergyID. Section 2 lists what moved.

Sources

The three PowerMine repositories, COFY at `250c6d5` with cofy-cloud's `feat/integrations` branch (the integrations rework and the EnergyID embedding, not yet reviewed), issues #59, #89, #184 and #203, web research on platforms, standards, building blocks and licences, and three proofs of concept run on 6 November 2026.

Not read

PowerMine's forecasting and telemetry services. They are not in these repositories, so where the curtail decision is made is only known from how it arrives.

Name

Dispatch, as a working name: COFY already stands for community flexibility. "Control" is the alternative.

Earlier versions

[Version 2](https://claude.ai/artifact/BeRVTJ3Ektc6EfBgQELfh6) and [version 1](https://claude.ai/artifact/3Uo8agMY42A7WebHfeLstp), unchanged.

1 · In short

## Where it stands, on today's COFY

1. **Build Dispatch in COFY.** OpenRemote was tested as a platform and as a device layer: it handles the plumbing quickly, but leases, priority between rule and override, override audit and forecast revisions all end up in superuser-only Groovy on a last-writer-wins model. VOLTTRON is worth reading, not adopting.
2. **The dispatcher is its own process, level-triggered, with leases.** Every tick recomputes each asset's desired state from settings, signals and overrides; a lease keeps it alive on the device, and a stopped dispatcher leaves every asset falling back by itself, as the POC's pulses already did.
3. **Integrations are the way in, for signals and for devices.** COFY now configures every outside system once, as an integration with its credentials inline, and lets it offer what can be built on it. Dispatch uses exactly that: a Vestas integration offers turbine assets the way ENTSO-E offers price sources; COFY's broker is an integration offering relay and site-agent assets; Ecopower's forecast comes in through a generic push integration. The separate "adapter" concept of version 2 disappears.
4. **Assets are defined once, for control and for reporting.** A top-level `assets` list beside `integrations`, with capability families (power limit, operating modes, storage) in core, mirroring the source families. Dispatch's strategies take assets by family; production and energy-balance reporting, which the EvO work deferred to this design, read the same assets.
5. **Inputs flexible, outputs standard.** Vendors vary only on the integration side. Dispatch serves one standard output, a `dispatch` module with twins, decisions and overrides, and strategies work on capabilities, never on vendors.
6. **Rules are typed strategies.** Threshold, directive response, a typed table, and an optimiser for storage, edited in COFY's own forms. The spike showed identical decisions to ZEN and CEL with better validation and no new runtime.
7. **Runner and dispatcher meet only in the store.** The community API writes override requests and reads twins; the dispatcher does the reverse, woken by Postgres notifications.
8. **The same views wherever the console runs.** Dispatch's pages live in the console package, so they appear inside EnergyID's workspace as they do standalone. Embedding asks for a token exchange towards the community API and a fetch-based live stream; custom Grafana dashboards open in their own COFY tab rather than nested inside EnergyID.
9. **Licences and openness as before.** Postgres with TimescaleDB, Mosquitto by default, COFY stays MIT. Code is public; credentials, site inventory and device addresses are not, and the POC's broker setup is fixed before its logic is published.

|  | Decision | Status | Where it landed |
| --- | --- | --- | --- |
| [D1](#d1) | Where the control loop runs | Decided | A separate dispatcher process |
| [D2](#d2) | Where assets are defined | Lean, revised | A top-level `assets` list beside integrations, each asset on a device integration; shared with reporting |
| [D3](#d3) | How state and history are stored | Lean | Postgres with TimescaleDB; the Apache build as the open fallback; a schema and role per community |
| [D4](#d4) | How commands reach devices | Decided principle, revised | Through device integrations; COFY's broker integration and contract by default |
| [D5](#d5) | How rules are expressed | Lean | Typed strategies over asset families; an optimiser for storage |
| [D6](#d6) | Who draws the dashboards | Lean, revised | Fixed views in the console, standalone and embedded; Grafana for custom ones, in its own tab when embedded |
| [D7](#d7) | What runs on site | Decided principle | Whatever the site allows, each as an integration; a COFY site agent at the first Modbus site |
| [D8](#d8) | Where people act | Decided, extended | The community API, meeting the dispatcher in the store; reached through a short-lived token, also from EnergyID |
| [D9](#d9) | How it is packaged | Decided, revised | Asset families in cofy-core, device drivers in cofy-integrations; cofy-dispatch holds only the decisions and the loop |

2 · What changed since version 2

## A new base: integrations and an embeddable console

Version 3 builds on the repository as it is on 23 November 2026: the integrations rework on `feat/integrations` (not yet reviewed, but the direction is settled), the console embedded in EnergyID's workspaces, and the EvO work that deferred the asset model to this design. Version 2 ([its own link](https://claude.ai/artifact/BeRVTJ3Ektc6EfBgQELfh6), with the tests and your input of early November) and version 1 ([here](https://claude.ai/artifact/3Uo8agMY42A7WebHfeLstp)) stay available.

| Topic | Version 2 | Version 3 | Because |
| --- | --- | --- | --- |
| Reaching devices | Adapters, a concept of Dispatch's own | Device integrations, offering asset types | Integrations are now how COFY reaches any outside system |
| Assets | A fleet file read by Dispatch | A top-level `assets` list, shared with reporting | The integrations shape, and the EvO plan's "assets defined once" |
| Asset types | Capabilities per asset type, in Dispatch | Capability families in core, like source families | Strategies take a family; reporting modules too |
| Credentials | Community secrets, referenced by name | Inline and encrypted, on the integration or the asset | Secrets were removed as a concept |
| Ecopower's forecast | An ingest endpoint | A generic push integration offering a forecast source, its ingest key inline | The same shape as every other input; no Ecopower code in COFY |
| Console | Fleet pages in the console app | Assets as cards per type, typed create routes, live pages in the console package | The console's new card pattern; the console now lives in `@cofy/web-components/console` |
| Console to community API | A short-lived token from the management API | The same, also for EnergyID's host token; live updates over a streamed fetch | Embedding: no COFY session, cross-origin, a bearer header |
| Grafana | Embedded in the console | Embedded standalone; its own COFY tab from EnergyID | An iframe inside the embedded console has no COFY session to ride on |
| Roles | Operator and installer in COFY's grants | The same, and mappable from EnergyID's managed grants | EnergyID syncs grants for embedded communities |
| Packaging | Adapters as extras of cofy-dispatch | Device drivers in cofy-integrations; families in core | A device integration is an integration |

### Review amendments, 8 December 2026

A security-and-failure-mode review of this version, checked against the three POC repositories, folded in a dozen refinements. All of them are rules, none adds machinery:

- A stale or failed strategy leaves the strategy layer empty: arbitration falls through to the default.
- The lease contract fixes clock and sequence semantics: expiry measured from receipt, monotonic; sequence numbers allocated by the store, which also fences a second writer.
- An asset whose integration can command but never release may not leave its default without a site agent and a recorded waiver.
- The dispatcher commands only what the store confirmed; without the database a tick does not run and leases expire on the devices.
- The store enforces the API–dispatcher contract with database roles; `LISTEN/NOTIFY` wakes, ticks poll.
- The broker's provisioning identity, the device-credential lifecycle (provision, verify, rotate, revoke) and startup drift verification are specified; revocation is the device-side break-glass.
- The site agent gets security requirements, and every installation records its wiring fail-state.
- A threat model and `SECURITY.md` are deliverables of the first slice, not a later gate.
- Ops alerting lives with the platform's monitoring, not inside the per-community Grafana embed.
- Store migrations run by hand on the server, never in the container, with retention for the audit trail.

Each lands in the section that owns it.

3 · The POC today

## PowerMine Flex: what runs in production

PowerMine Flex curtails PV installations on a binary signal. A separate forecasting service decides when producing will cost money and publishes `1`; every installation in a group that follows that signal then closes a relay on its inverter's curtailment input. All traffic, including administration, goes through one EMQX broker.

PowerMine Flex today. Everything goes through the broker, including device registration and inventory, which travel as typed JSON commands. The accent path is the control loop: while a group is curtailed the controller pulses each device, and each device falls back by itself when the pulses stop.

Fleet

17 ELAN relay modules and a few Shelly Pro 1/Pro 2 relays, each wired to an inverter's curtailment input. Curtailed or normal, nothing in between.

Decision

Made outside these repositories. The forecasting service publishes 0 or 1 per signal source, on a topic shaped like an ELAN's.

Groups

"Follow signals". A device's group lives in the controller's database and changes at runtime; each signal source drives one group.

Commanding

While curtailing, the controller publishes `1` to each device's own control topic every 55 s. Stop sends `0` three times. Emergency stop sends nothing and lets devices fall back.

Fallback

The Shelly bridge returns to normal 120 s after the last `1` and reboots itself after 10 minutes without a broker connection. ELANs revert by themselves too; how is part of their on-site configuration, not of these repositories.

Feedback

Relay contact state, and on ELANs the device's own curtail intent. A device is offline after 180 s of silence.

Overrides

A manual start or stop marks devices *manual*. Automatic signals skip them until an operator releases the override.

State

SQLite on an Azure file share (controller), a JSON snapshot (dashboard timeline and last-seen), Azure Table Storage (telemetry), users in a JSON file.

Hosting

Azure Container Instances (EMQX 5.8 with Caddy, controller at 0.5 CPU), App Service (dashboard), Azure DevOps classic releases.

Size

340 commits since March 2025. About 6,000 lines of Python in the controller and 7,000 lines of Python and JavaScript in the dashboard, plus 7,500 lines of tests.

### Lessons worth keeping

The POC's best parts are operational rules learned in production. Most of them show up in its docs as incidents with dates.

| Lesson | How it shows in the POC | What it becomes in COFY |
| --- | --- | --- |
| A device must fall back on its own | Pulses every 55 s, fallback 120 s after the last one. Emergency stop works by going silent. | Every command is a lease with an expiry, enforced on the device or on site wherever possible. "Release all" means "stop renewing", so it also works when the controller is dead. |
| Desired and observed are different facts | A relay state only confirms curtailment once observed from the device, never when replayed from SQLite. | Twins keep desired and reported state apart, each with its own time and source. |
| The operator's question is "did the fleet do what we asked?" | Five verdicts, worst first, each with the action it implies (`conformance.js`). | The fleet view is built on the same verdicts, generalised from relay contacts to setpoints. |
| Unknown is not off, and old is not live | Three-state liveness; retained messages never count as activity; timeline gaps are drawn as "no record". | Reported values carry the time they were observed; liveness and charts tell unknown, offline and off apart. |
| Groups must not live in hardware | Follow signals replaced hardware-configured shared topics, so a device changes group without a site visit. | Groups are configuration; devices are addressed one by one. |
| Verify identity against the hardware | Registration checks the UUID the broker saw the device subscribe to, and asks a Shelly for its own id over RPC. | Onboarding has a verify step per device integration. |
| Ship device-side code like software | The bridge script is versioned, hash-pinned and deployed by the controller. | Relay scripts and site agents are released artefacts whose version the twin reports. |
| Broker access follows the registry | ACLs guard the control plane. Per-device rules generated from the registry are designed but not built. | COFY answers the broker's authentication and authorisation from the fleet settings. |
| Health means end to end | A static `/health` answered "ok" through a broker outage of 9 h 46 min. | Health and alerts cover forecast freshness, controller ticks, lease renewals and conformance. |
| Configuration as code | Broker rules created by hand on dev never reached production, so a safety check was silently off there. | Broker, database and Grafana configuration live in the repository and deploys apply them. |

### What to redo

| In the POC | Why it hurts | Redo as |
| --- | --- | --- |
| Start and stop events applied to in-memory target sets and override flags | Every new case needs its own reconcile path (moving a device between groups during a curtailment had to be patched in); races are on the roadmap; a restart loses intent. | Level-triggered control: each tick recomputes desired state from persisted inputs and converges on it. |
| The decision arrives as 0/1 from another service | No record of why an installation was curtailed; thresholds change somewhere else. | Raw forecasts in, strategies in COFY, every decision logged with its inputs. |
| Binary relays only | Batteries, wind turbines and e-boilers need setpoints, operating modes and state of charge. | A small capability model: power limit, operating modes, storage. |
| Administration and inventory over MQTT | Authorisation rests on broker ACLs that the two service accounts bypass as superusers. | An HTTP API with COFY's login and policies. MQTT carries device data only. |
| The dashboard subscribes to `#` and merges broker and controller data in the browser | Every tab rebuilds the truth; the volume grows with the broker. | Twins built server-side; the console reads the API and a live stream. |
| Every topic shaped like an ELAN's, signal sources as fake devices | Up to four identifiers per device; three production defects on one day came from mixing them up. | One asset id. Protocol addresses are fields of the asset type, normalised in its integration. Legacy topics live only in a temporary `powermine` integration. |
| Three stores of truth plus file snapshots | The 24-hour history the UI promises depends on a file on App Service storage. | One Postgres for state and history. |
| A user store of its own | Passwords, lockout rules and roles reimplemented. | COFY's OIDC login and grants, with a new operator role. |
| Azure-specific hosting | Hard to reproduce, unusable by anyone else. | COFY's images, compose files and workflows. |

Little of the code carries over as code: it is single-purpose, bound to Azure and closed. What carries over well is the Shelly bridge's device-side logic (fallback timer, break-before-make on the Pro 2's complementary outputs, the broker watchdog), the conformance and liveness rules together with their tests, and the debugging guides. Publishing any of it under MIT needs Ecopower's consent.

4 · COFY today, and the gap

## A request-driven framework built on integrations

COFY builds each community's API from its settings: typed YAML whose types are discovered from what is installed, and whose JSON Schema drives the console's forms. Sources fetch data when a request asks for it and cache it in memory; the runner rebuilds a community's API within seconds of its settings changing. Nothing is stored and nothing runs between requests: #89 removed Postgres and the worker in March 2026, in one pull request "to make it easily revertible", and #203 already plans a broker, Grafana and Postgres for later.

### What changed in COFY since version 2

| Change | What it is | What it means for Dispatch |
| --- | --- | --- |
| Integrations, first-class | A top-level `integrations:` list. An integration is a connection to an outside system, configured once, with a `check()` for its status. What it offers (source types, community data kinds) follows from code: everything whose `integration` field takes that type. Only what an active integration offers can be configured. | The pattern for devices: a device integration offers asset types. Asset types appear in the console only when their integration is set up, and system admins restrict them per community like any type. |
| Secrets gone | Credentials are inline on the integration, encrypted by the management API on write, never returned. | Vendor keys (Vestas) sit on their integration; per-device broker credentials can sit on the asset the same way. |
| Cards and typed routes | Menu Integrations · Sources · Modules; lists as cards per type, used types first; create at `/<items>/new/:type`. | Assets follow the same pattern: an Assets page of cards per type, `/assets/new/:type`. |
| The console is a package | `<cofy-console>` and its pages live in `@cofy/web-components/console`; `apps/management-web` is the shell and the `embed.js` build. | Dispatch's pages are written once and appear standalone and inside EnergyID. |
| Embedded in EnergyID | EnergyID loads the console cross-origin and passes its own IdP access token; the management API accepts it for allow-listed host clients, with CORS and no COFY session. EnergyID syncs workspace admins as managed grants; machine calls use API-key clients with roles. | Live data must reach the console from the community API without a COFY session; operator and installer roles should be mappable from EnergyID. |
| EvO and energy balances | An `EnergyBalanceSource` family (consumption and injection), multi-column series, EvO integration and sources. The asset model for community-owned production was explicitly deferred to this design. | Assets are shared: Dispatch controls them, reporting counts their energy. |

### What Dispatch still adds

| Dispatch needs | COFY has | So |
| --- | --- | --- |
| State that outlives a request: twins, leases, overrides, history | Nothing persisted | A database comes back |
| Work without a request: ticks, lease renewal, ingest | Nothing runs between requests | A long-running dispatcher with a lifecycle |
| Push in both directions: devices, pushed forecasts | Pull-only sources | A broker integration and a push integration |
| Things to control | Sources and community data | Assets, offered by device integrations |
| A live view, also embedded | Configuration forms; host-token login to the management API | Live stores, and a token the community API accepts |
| Exactly one writer per device | Runners can be replicated freely | One active dispatcher per community |
| People acting on operations rather than configuration | Settings edits only | Overrides, and operator and installer roles |

What already fits: the price and numeric source families for signals, caching with a maximum age, the Elia solar forecast, the `directive` module (half a rule engine already), and now the integration mechanism itself.

5 · Ecopower's starting point

## The first user, and what it asks of the design

Role in the market

Ecopower is taking over its balancing responsibility from Next Kraftwerke, step by step. Start with quick wins such as switching PV off at negative prices; requirements will grow.

Signal

Ecopower used to send 0 or 1. It will now send a price series with a confidence interval, so each kind of device can decide for itself. The shape is ours to choose.

Assets

PV through relays, as today. Wind turbines through a proprietary Vestas API, whose connector cannot be open source. Batteries through an API still to be explored. E-boilers through a 4-channel Shelly that switches each of four boilers.

Who operates

Ecopower writes the rules, installs devices, does maintenance and overrides. EnergyID supports the platform.

Hosting

Ecopower's own server, with console, login and management, limited to its one community. Future communities ideally on EnergyID's multitenant setup.

Proof and compensation

A nice-to-have, not a requirement yet.

Openness

As much as possible open source, but this is critical energy infrastructure: nothing that creates a security risk.

### The signal

One value per quarter-hour, with when it was issued and how sure it is. Ecopower pushes it to the community API through a `forecast_push` integration, and from there it is an ordinary COFY source:

```
{
  "source": "ecopower",
  "issued_at": "2026-11-06T14:01:00Z",
  "start": "2026-11-06T14:15:00Z",
  "duration": "PT15M",
  "unit": "EUR/MWh",
  "p10": -120.0, "p50": -45.0, "p90": 30.0
}
```

This fits the forecast models in the field: FlexMeasures' beliefs (a value, the time it was held, its source), S2's forecast bands and Elia's probability bins all map onto it, and more quantiles can be added as optional fields. The open alternatives, so COFY never depends on Ecopower's code, in order of effort: ENTSO-E day-ahead prices (a source COFY already has, and enough for the negative-price quick win), a persistence forecast from Elia's per-minute imbalance price, and Elia's system-imbalance forecast with its probability bands.

### What follows from it

- **Roles.** Ecopower's rule writers use the existing community editor role; installers get a new permission on assets only; operators a new role for overrides and live state. EnergyID's team stays system admin. If Ecopower works from an EnergyID workspace, these roles come through EnergyID's managed grants.
- **A single-community install is the multitenant stack with one community.** The console already sends someone with one community straight into it. What is missing is a self-hostable compose bundle: management API, runner, dispatcher, console, broker, Postgres and Grafana.
- **Private code has a home.** The Vestas integration is a private package offering a turbine asset type, as cofy-cloud's private integrations already do, installed in Ecopower's image. Whether Ecopower or EnergyID maintains it is open.
- **Grow without redesign.** Taking over from Next Kraftwerke may later mean portfolio positions and explicit balancing (aFRR: setpoints every 4 seconds, certified telemetry). Leases work at that pace; certified telemetry would be a project of its own.
- **NIS2.** As an energy supplier Ecopower probably falls under the Belgian NIS2 law of October 2024, which argues for doing device security properly from the start.

6 · The field

## What others built, and what they agree on

Three research passes on 5 November 2026: open-source platforms, standards and the Belgian market, and building blocks. Licences and versions were checked against their sources that day. The short version: no open-source platform covers this in a way COFY could adopt without a second stack, login, tenancy model and UI, and the mature systems converged on the same patterns the POC found in production.

### Platforms

| Project | Licence | Stack | Where control runs | Override and fallback | For COFY |
| --- | --- | --- | --- | --- | --- |
| FlexMeasures 1.0 (Aug 2026) | Apache-2.0 | Python 3.10–3.12, Flask, Postgres, Redis | Schedules computed in the cloud; a gateway executes | None: it plans, it does not control | Run beside COFY for storage optimisation; copy its belief model |
| OpenEMS 2026.11 (monthly) | EPL-2.0; UI AGPL-3.0 | Java, OSGi, Angular, InfluxDB | On site, a one-second cycle | Controllers in priority order; API writes expire after a timeout | Learn from; drive a site's Edge through its API where one exists |
| OpenRemote 1.33 | AGPL-3.0 | Java, Keycloak, Postgres, Lit | Cloud, or on site as a gateway | Rules write attributes; no lease, no precedence | Tested in a POC (section 7): not as the core; a gateway at most |
| VOLTTRON 9.3 | Apache-2.0 | Python, ZeroMQ | On site | Reservations with priorities, heartbeat, global override with revert | Learn its override specification |
| evcc 0.318 | MIT, minus sponsor-only parts | Go, Vue | On site | Watchdog repeats writes; revert on shutdown; EEBus failsafe | Learn its capability interfaces and device templates |
| ThingsBoard 4.4 | BUSL-1.1 since Sep 2026 | Java, Angular | Server | Rule chains; commands with expiry | Avoid: free commercial use is capped at 100 devices, with its branding |
| EMHASS, Home Assistant | MIT, Apache-2.0 | Python | One home | Optimiser with re-planning; automations | Learn: re-planning, blueprints as rule templates |

- **FlexMeasures** stores every measurement, forecast and schedule as a *belief* with the time it was held and its source (the timely-beliefs model), so it can answer what was known at any moment. Its flex-model describes storage and converters well, including an e-boiler coupled to a heat buffer. It pins Python below 3.13, brings its own Flask app, logins and Redis, and two maintainers carry most of the work, so it fits beside COFY rather than inside it.
- **OpenEMS** runs a PLC-like cycle on a frozen snapshot of inputs; controllers run in a fixed order, and an earlier write cannot be overwritten by a later one. External setpoints arrive through API controllers whose values lapse after `apiTimeout` ([ApiWorker](https://github.com/OpenEMS/openems/blob/develop/io.openems.edge.controller.api.common/src/io/openems/edge/controller/api/common/ApiWorker.java)), which is the POC's lease. It has no imbalance-price provider, and the research found no wind turbine or large e-boiler drivers.
- **VOLTTRON** has the most complete published specification of the POC's semantics: a heartbeat point the device watches, revert to registry defaults, and a [global override](https://volttron.readthedocs.io/en/latest/agent-framework/core-service-agents/platform-driver/global-override-specification.html) by device pattern with a duration and a failsafe revert, persisted across restarts.
- **evcc** models devices as small capability interfaces (curtailer, battery controller, power limiter) and builds devices from YAML templates that compose Modbus, SunSpec, MQTT and HTTP plugins, so a new inverter is data. Its watchdog plugin repeats a write every half timeout.
- **OpenRemote** is the closest all-in-one: assets, protocol agents, rules, dashboards, and a newer EMS extension with manual power-limit profiles per quarter-hour. But asset types are Java code, isolation between realms has needed security fixes, and it brings Keycloak.

### Standards and protocols

| Standard | Layer | Fits | State in 2026 | For COFY |
| --- | --- | --- | --- | --- |
| S2 (EN 50491-12-2) | Energy manager to device | Power envelopes (PEBC) for curtailment, fill rate (FRBC) for batteries and heat buffers, operation modes (OMBC) for stages and relays | [s2-python](https://pypi.org/project/s2-python/) 0.11 (Apache-2.0); deployments early and residential; no public rule found for loss of connection | The shape of the internal capability model; an adapter for S2 devices |
| SunSpec Modbus | Device registers | PV and battery inverters (models 123, 124, 704, 802) | Mature; every control has a revert timer (`WMaxLimPct_RvrtTms`), model 704 an explicit reversion value | Site agent; always program the revert timer |
| Plant controllers over Modbus TCP | Site | PV parks (SMA Data Manager, Huawei SmartLogger), wind parks | Vendor register maps with their own fallback settings and timeouts | Vendor profiles in the site agent |
| IEC 60870-5-104 | Site and grid operator | Park controllers, RTUs, Fluvius telecontrol, aggregator boxes | The de facto protocol; Python's `c104` is GPLv3 | At the edge, in a separate process; read grid-operator limits as constraints |
| IEC 61850-7-420, 61400-25 | Utility | All DER, wind plant control | Heavy; libiec61850 is GPLv3 or commercial | Not now |
| MQTT Sparkplug B 3.0 | Session | Any edge node | ISO/IEC 20237; birth and death messages, a retained host state; thin Python tooling; no setpoint fallback | Borrow its liveness semantics in COFY's contract |
| IEEE 2030.5 / CSIP | Utility to inverter | Inverter PV and storage | US and Australia; [envoy](https://github.com/bsgip/envoy) is a server on FastAPI and Postgres | Design reference: a default control, and "finish the scheduled event, then revert" |
| EEBus LPC/LPP | Grid operator to device | Consumption and production limits (Germany, §14a) | eebus-go (MIT) | Reference: a failsafe limit held for at least 2 to 24 hours |
| OpenADR 3.1 | Signals in | Prices, capacity limits | 3.1 (Aug 2025) is not compatible with 3.0; [openleadr-rs](https://github.com/OpenLEADR/openleadr-rs) is used by some Dutch DSOs; ElaadNL's `openadr3-client` is a Python client; a European initiative started in March 2026. No issue time or confidence in a price event | A client adapter once a provider speaks it |
| USEF / UFTP | Flexibility trading | Congestion (GOPACS) | Quiet; Shapeshifter libraries in Java and Python | Not for imbalance |
| W3C WoT, OpenFMB, OpenADR 2.0b | A description format still in draft, a dormant field-bus profile, and a version whose Python library is unmaintained |  |  | No |

The standards research summed it up as *OpenADR-shaped signals in, S2-shaped flexibility out, COFY as the community energy manager in between*. That last role is the one TNO's S2 material already draws: a manager between retailer or grid operator and a community's assets.

### The Belgian context

Elia publishes what a first version needs on its open data platform, which COFY's `elia` integration already reads for the solar forecast:

| Dataset | Content | Notes |
| --- | --- | --- |
| `ods161` | Imbalance price per minute | Near real time, an indication of the quarter-hour price; since MARI went live on 22 May 2024 |
| `ods162` | Imbalance price per quarter-hour | Near real time, current day |
| `ods134` | Imbalance prices, historical | Validated after the 15th of the next month |
| `ods147`, `ods136` | System imbalance forecast, next and current quarter-hour | Issued every minute: a point forecast plus probabilities over six MW bands. A ready template for a forecast with issue time |
| `ods169` | System imbalance per minute |  |

- **A price forecast** exists as an Elia trial through traXes: one minute before the quarter-hour, with a confidence rating, API-only on request. Its status in 2026 could not be confirmed, and no commercial Belgian imbalance-price forecast API turned up.
- **Who benefits.** Reacting to the imbalance price is implicit balancing: it pays the balance responsible party of the access point, or whoever has a contract passing the price through. Offering flexibility to Elia explicitly (aFRR, mFRR) makes you a balancing service provider, with transfer of energy, now live in the Flexhub since June 2026, settling with the supplier. aFRR means setpoints and measurements every 4 seconds, well beyond this design.
- **Herd behaviour.** A 2026 VUB/UGent study ([arXiv 2602.17352](https://arxiv.org/html/2602.17352v1)) finds that reactions of about 200 MW lower balancing costs, while above about 450 MW they overshoot and raise them. Strategies should be able to stagger starts, ramp, and cap the MW a group moves.
- **Negative prices in Flanders.** From 1 January 2027, green-power and CHP certificates are withheld for every quarter-hour with a negative price, not only after six consecutive hours, for installations of 400 kW and above (200 kW if commissioned from 2026), even for electricity used on site ([decision of 11 September 2026](https://www.vlaanderen.be/vlaamse-regering/beslissingen-van-de-vlaamse-regering/toekenning-van-groenestroomcertificaten-en-warmtekrachtcertificaten-bij-negatieve-prijzen-0)). That is a direct business case for curtailment, possibly on the day-ahead rather than the imbalance price.
- **Grid operators come first.** According to vendors' documentation, Fluvius telecontrol is required for connections from 1 MVA: a customer RTU receives one site-wide setpoint over IEC 104 and mirrors a heartbeat. Park controllers already arbitrate between the grid operator's setpoint and a market party's, and the grid operator wins. Elia has asked for decentralised generation to become remotely controllable.

### How aggregators do it

Commercial aggregators publish little, but what is public agrees. Next Kraftwerke's Next Box is a PLC with a 4G modem, speaking IEC 104 to the control centre over a closed mobile network and Modbus or plain I/O to the plant, with a kW setpoint or steps of 0/30/60/90 % and a "control active" flag back. withthegrid's Teleport, which Yuso uses in Belgium, is an outbound-only edge gateway with a schedule API: commands with a start and an end, a new schedule replacing the old, delivered on reconnect. Powernaut (for Luminus) and Kraken go cloud to cloud through manufacturers' APIs. The common ground: something on site that dials out, kW setpoints with discrete steps for relay-only plants, a "remote control active" signal, time-bounded schedules, and the grid operator's setpoint above everyone else's. None documents how its customers override it.

### Building blocks

| Need | Pick | Why | Passed over |
| --- | --- | --- | --- |
| Twins | Postgres tables in the device-shadow shape: desired, reported, versions | Eclipse Ditto stores desired state but leaves reconciling it to you, and needs about five JVM services and MongoDB | Ditto, Orion-LD (AGPL), BaSyx, WoT runtimes |
| Broker | Mosquitto 2.1 | See [D4](#d4) | EMQX (BSL since 5.9; 5.8 unmaintained), HiveMQ CE |
| MQTT client | aiomqtt 2.5, then 3.0 | 3.0 is MQTT 5 only, with reconnects built in; FastStream's MQTT support is too young for a control loop | paho-mqtt, gmqtt |
| Storage | Postgres, partitioned | See [D3](#d3) | InfluxDB 3 Core, QuestDB, VictoriaMetrics |
| Internal messaging | Postgres `LISTEN/NOTIFY`, an outbox if needed | No second queue to run | Redis (source-available or AGPL since 8), NATS |
| Rules | Typed strategies, including a generic table | See [D5](#d5) and the spike in section 7 | ZEN, CEL, durable_rules (no release since 2020), pyDMNrules (GPLv3) |
| Charts in the console | uPlot | Small and fast (it draws Grafana's time series); Web Awesome's chart is in its paid Pro tier | ECharts 6 |
| Custom dashboards | Grafana OSS, embedded per community | See [D6](#d6) and the POC in section 7 | Superset, Metabase, Perses |
| Control runtime | asyncio tasks, a Postgres advisory lock | State rebuilds from Postgres after a crash, so no workflow engine is needed | APScheduler 4 (still alpha), Temporal; DBOS if durable timers are ever needed |
| Optimisation | linopy with HiGHS | MIT, fast, natural for time-indexed schedules | Pyomo, PuLP, CVXPY |
| Expected PV output | pvlib | For estimating curtailed energy | windpowerlib (no release since 2024) |

### Patterns everyone converged on

1. **Commands expire unless renewed.** OpenEMS's API timeout, VOLTTRON's heartbeat, evcc's watchdog, SunSpec's revert timers, EEBus's failsafe, the POC's pulses.
2. **Every device has a known fallback.** IEEE 2030.5's default control, the EEBus failsafe limit, VOLTTRON's registry defaults, SMA's fallback setting.
3. **Writers in a fixed order of priority.** OpenEMS's controller order, VOLTTRON's reservations, park controllers putting the grid operator first.
4. **Desired and reported apart, with versions.** Device shadows, ThingsBoard's attribute scopes, OpenEMS's read and write channels.
5. **Forecasts as beliefs.** FlexMeasures' timely-beliefs, Elia's forecast datasets: a value, the time it was issued, its source and its uncertainty.
6. **A few capability shapes, many adapters.** S2's control types, OpenEMS's natures, evcc's interfaces, SunSpec's models.
7. **Devices as data.** evcc's templates, OpenRemote's agent links, OpenEMS's JsonLogic rules.
8. **Planning apart from real-time control.** OpenEMS plans per quarter-hour and acts every second; FlexMeasures schedules and something else executes.
9. **Overrides bounded in time and scope, with a revert.** VOLTTRON's global override, OpenRemote's quarter-hour limit profiles.

The POC had found the first four on its own. Section 8 builds on all nine.

7 · What the tests showed

## Three proofs of concept and a licence read

Run on 6 November 2026. Each POC is a repository on your machine with a README, the scripts that produced the numbers below, and screenshots; nothing is committed. Results marked as read come from documentation or code rather than from running.

### OpenRemote, as platform and as device layer

`~/Documents/tmp/cofy-openremote-poc`. OpenRemote 1.33.0 with Keycloak and Postgres; three simulated Shelly Pro relays (two PV relays, a 4-channel e-boiler bank) that fall back 120 s after their last command; a forecast mock with issue time and quantiles; a realm `ecopower` with an operator and a viewer; rules, an override, an Insights dashboard, Keycloak brokering to a Duende-based login, a custom Java connector, and a Python controller driving it from outside.

| Requirement | Result | Evidence |
| --- | --- | --- |
| Lease with device fallback | Partly | Not an OpenRemote concept. 150 lines of Groovy renewed every 50–53 s; plain When-Then rules only with a polling trick and a rules tick lowered from 50 s to 5 s. With OpenRemote stopped, every relay fell back exactly 120 s after its last command. |
| Desired against reported | Partly | No model for it; built as three attributes plus Groovy. Writing a desired value through the agent link is broken in 1.33. |
| Priority between sources | No, only in Groovy | The last writer wins: a manual write to a relay was overwritten 19 s later. |
| Overrides with end and audit | Partly | The end is enforced by Groovy or a date constraint. No record of which user wrote what; the event source is a class name. |
| Forecast revisions | Partly | Predicted values per quantile can be charted, but there is no issue time, revisions overwrite each other, and timestamps lack a time zone. |
| Rules by non-programmers | Partly | A decent When-Then editor for thresholds. Anything with time or precedence needs Groovy, which only a superuser of the master realm may create. |
| Device registry, groups, tenancy | Yes | Assets and agents at runtime, a realm per community. But 22 security advisories in 2026, 11 of them across tenants (read). |
| External login, branding | Yes | The "EnergyID" button worked through Keycloak; logo, colours and title per realm without a fork. |
| Private connector | Yes, with a licence catch | A 13 KB Java JAR dropped in without rebuilding. It runs in OpenRemote's process, so AGPL asks for its source, or a commercial licence. |
| API for a COFY controller | Yes | REST, WebSocket and MQTT with a service user: 10 ms per write, 58 ms from a write to the relay's reported state. |
| Operating it | Heavy | About 1.8 GiB of RAM and 6 GB of images; 42 releases in 2026, 19 with upgrade notes; energy asset types moved out of the core this year (read). |

It took about three hours of agent time, and an estimated two to four days for a developer new to OpenRemote, most of it in gotchas: no password grant for automation, rules editors that show one rule per ruleset, CORS breaking on a non-standard port. Contributions go through a CLA that assigns copyright to OpenRemote.

**As the whole platform: no.** Everything that makes Dispatch safe lands in superuser-only Groovy. **As a device layer under COFY's dispatcher: it works, but buys little** for Ecopower's devices, which Python reaches easily, at the price of a second platform, registry, login and tenant model. It becomes interesting only as a gateway for a long tail of field protocols. Worth borrowing: the split between a connection and per-value links with filters and write templates, server-enforced value constraints, forecasts stored as future values, and explicit desired, reported, conformant and active-source values per asset.

### Rules: typed settings, ZEN and CEL

`~/Documents/tmp/cofy-dispatch-spikes/rules`. The same rule set (PV off when p50 \< −50 and p90 \< 0, wind off below −150, e-boiler stages by price band, battery charge and discharge) as a ZEN decision table, as typed Pydantic strategies and as CEL rule cards, over a generated day with negative midday prices. 17 tests pass on Python 3.12.

|  | Typed strategies | ZEN with its editor | CEL rule cards |
| --- | --- | --- | --- |
| Same decisions | Yes: 96 quarter-hours × 6 groups, zero differences, with and without hysteresis and minimum hold times |  |  |
| Editing by operators | COFY's existing form renders it unchanged; long tables need a grid widget | The best table UI, but React with antd, English only, a JavaScript node always in the palette | Writing code, with traps: Google's binding rejects `p50 < -50` until written `-50.0` |
| Safety at save | Every output typed; 120 % or a missing stage refused | Only the checks we write; a misspelled field and a function node making HTTP calls passed its validator | Good with Google's binding, weak with the pure-Python one |
| State (hysteresis) | A validated field | Extra table columns per rule | An expression with our own meaning |
| Seven typical operator mistakes | All refused | `< -150,5` silently read as "below −150 or equal to 5" | Some found only at run time |
| Fit with the Lit console | Native | 6.8 MB of JavaScript, 1.7 MB of WebAssembly, four shadow-DOM workarounds | Native |
| Runs on COFY's Alpine images | Yes | No musl wheels | Google's binding: no musl wheels |

| Battery, 500 kW / 1 MWh, one day | Revenue at p50 | Note |
| --- | --- | --- |
| Threshold rule | 118 € | Keeps asking a full battery to charge; clipped in 14 quarter-hours |
| Linear program (linopy, HiGHS) | 468 € | Charges and discharges at once in 11 quarter-hours: not physical |
| With a charge-or-discharge switch | 457 € | Solves in 0.2 s |

**Typed strategies only.** Three to start: a threshold with hysteresis and confirming conditions, a directive response reusing COFY's directive module and its boundary widget, and a generic table of typed `signal · comparison · value → target` rows, which covers what CEL and decision tables were meant to add. An optimiser strategy for storage. The safety layer (capability checks at save and at run time, minimum hold times on the group, a version reference on every decision, replay before publishing) stays independent of the strategy type. One detail to settle once: COFY's directive puts a value exactly on a boundary in the step below, while a `< −50` rule does not.

### Embedded dashboards: Grafana and Superset

`~/Documents/tmp/cofy-dispatch-spikes/dashboards`. Postgres 18 with a schema and a read-only role per community, generated forecasts, telemetry and overrides for two communities, Grafana 13.3 and Superset 6.1 provisioned by script, and a small FastAPI app standing in for COFY's management API: it logs a user in, mints a short-lived token and embeds the community's dashboard in a branded page.

|  | Grafana OSS 13.3 | Superset 6.1 | Metabase OSS |
| --- | --- | --- | --- |
| Tenants | An organisation per community; the database role is the real boundary | No organisations; a guest token per dashboard plus row-level security | Tenants are a paid feature |
| Login from COFY | Our own signed token (verified) | Guest token (verified); needs cookies on the same site | Paid for anything beyond view-only |
| Users build dashboards | Yes, as editors inside the embed (verified) | No: embedded guests can only view (verified) | Paid |
| Branding | Kiosk mode, light and dark; a "Powered by Grafana" footer stays; logo and theme are Enterprise | Strong theming (verified) | "Powered by Metabase" banner unless paid |
| Energy time series | Forecast bands, state timelines (verified) | Line and area charts | BI-oriented |
| Memory | 370 MiB, 550 at peak | 290 MiB, more with Redis and workers | A JVM |

Isolation was tested with scripts: community A's user tried to reach community B's data through raw SQL, Grafana's API, other organisations' identifiers, forged and expired tokens, and B's dashboard URL in the browser. With hardened settings: 45 checks passed, none failed. Grafana's defaults are not safe for tenants, though. Three gaps were found and closed:

- **Snapshots** are open links any editor can create and anyone can read: switched off.
- **Alert contact points** let an editor make Grafana call internal addresses: alerting switched off, or Grafana's outgoing traffic firewalled.
- **Query time limits** on the role can be lifted by any viewer: a watchdog cuts reader queries after 10 s (a connection pooler in production).

Two remain by design: a community can list another's table names through the catalogue (a database per community would close it), and viewers can send any read-only SQL to their own data. Onboarding a community took one SQL call and one provisioning call, 0.6 s, without restarting Grafana.

**Grafana OSS for custom dashboards, embedded per community and hardened from day one**, with official dashboards as code in a read-only folder and an editable folder for the community's power users. In production COFY's backend proxies Grafana on the console's own origin and adds the token to each request, so no token travels in a URL. Superset only wins if view-only embeds with strong theming were the goal. The fixed operational views are built in the console itself: they need COFY's branding, Dutch, and actions such as creating an override.

### Licences, in three situations

An engineering reading of the licence texts, not legal advice. *Own use* is a self-hosted install for the owner's staff; *hosting* is EnergyID or a third party running COFY for communities.

| Component | Licence | Own use | Hosting for others | Conditions |
| --- | --- | --- | --- | --- |
| TimescaleDB, Apache build | Apache-2.0 | Allowed | Allowed | No compression, continuous aggregates or retention policies; `-oss` images maintained |
| TimescaleDB Community | Timescale License | Allowed for staff only | Allowed as part of a larger service | Tell communities about the licence; their roles may never change the schema. Whether a third party hosting COFY qualifies needs a lawyer |
| TimescaleDB Enterprise | Commercial, self-managed | Paid; in public beta since April 2026, no public prices |  | Priced on compute |
| EMQX 5.9 and later | BSL 1.1 | One node free, internal | Likely needs a licence; a non-profit exception may apply | Clustering always paid. Members' devices on Ecopower's broker may already count as third parties |
| EMQX 5.8 | Apache-2.0 | Allowed, but unmaintained |  | No security fixes since 28 February 2026 |
| Mosquitto, NanoMQ | EPL/EDL, MIT | Allowed | Allowed | No clustering in open Mosquitto |
| Grafana OSS | AGPL-3.0 | Allowed | Allowed | Run unmodified; patched branding would have to be published. Don't use the free Enterprise binary for hosting |
| Superset | Apache-2.0 | Allowed | Allowed | None |
| Metabase OSS | AGPL-3.0 | Allowed | Allowed | Banner on embeds; single sign-on embedding paid |
| OpenRemote | AGPL-3.0 + commercial | Allowed | Allowed | An in-process private connector needs its source published or a commercial licence; via its API it can stay private |

For COFY itself, BSL is not open source and fails the criteria of LF Energy's best-practice badge and of the Digital Public Goods standard; its "no hosting for others" grant would hit the federations and cooperatives COFY is for. AGPL for the services and console is possible later, since MIT code may be relicensed with its notice kept; keeping the option to sell exceptions to it would need a CLA. Staying MIT keeps adoption friction lowest.

8 · Proposed architecture

## Signals in, leases out, twins in between

This is the shape the decisions in section 9 add up to. Each part can be swapped for its alternative without changing the others much, which is the point of drawing the seams here.

### Concepts

| Concept | What it is | Lives in |
| --- | --- | --- |
| Integration | A connection to an outside system, with its credentials inline: ENTSO-E, Elia, a forecast push feed, Vestas, a battery vendor, COFY's own broker. It offers source types, asset types or both. | Settings |
| Signal | A source's values over time, each with the time it was issued and its quantiles (p10, p50, p90), so a decision can be replayed with what was known then. | Postgres, as recorded; memory, as cached |
| Asset | One installation on a device integration: its type, rating, constraints such as minimum on and off times, and the fallback its site enforces when a lease expires. Defined once; Dispatch controls it, reporting counts its energy. | Settings |
| Asset family | What an asset can be told: a power limit, an operating mode, a storage target. Asset types subclass a family, as source types subclass a source family. | Code, in core |
| Group | Assets that follow one strategy. The POC's follow signal. | Settings, in the `dispatch` module |
| Strategy | Turns signals into a target per interval for a group: threshold, directive response, typed table, optimiser for storage. Takes assets by family, never by vendor. | Settings, in the `dispatch` module |
| Override | A person's or system's time-bounded instruction for a signal, a group or an asset, with a reason; requested through the API, accepted or rejected by the dispatcher. | Postgres |
| Lease | The command in flight: target, expiry, sequence number. | Postgres, and on the device |
| Twin | Per asset: desired state and why, reported state and when, liveness and the conformance verdict. | Postgres |
| Decision | One tick's inputs and outputs, to answer "why was this curtailed at 14:15?". | Postgres |

The split is the one COFY already makes: what someone configures lives in settings, with revisions, forms and per-community type availability. What happens while it runs lives in Postgres.

### Integrations in, standard outputs

COFY's rule is that inputs are flexible and outputs standard. Dispatch keeps it: every vendor difference lives in an integration, and what comes out is the same for every community.

Accent marks what Dispatch adds. Vendors vary only in the left column; a new turbine brand is a new integration offering an asset type in an existing family, and no strategy or module changes. The same assets also feed reporting, such as the production of a community-owned park.

In settings it reads like the rest of COFY. Groups and strategies belong to the `dispatch` module, the standard output; assets sit beside integrations because more than one module reads them:

```
integrations:
  - type: vestas               # private package; credentials encrypted inline
    credentials: { encrypted: "…" }
  - type: cofy_broker          # COFY's broker: Shelly bridges, site agents
  - type: forecast_push        # Ecopower posts its forecast here
    ingest_key: { encrypted: "…" }
assets:
  - type: vestas_turbine       # offered by the vestas integration
    name: turbine-1
    turbine: "V112-1"
    rated_kw: 3000
  - type: relay_pv             # offered by cofy_broker; power-limit family
    name: pv-depot
    rated_kw: 250
    fallback: normal
modules:
  - type: dispatch
    groups:
      - name: pv-west
        assets: [pv-depot]
        strategy: { type: threshold, signal: imbalance, below: -50, release_above: -30 }
```

### One tick

The controller is the only thing that writes to devices. People and systems change what it does by editing settings or creating overrides, both of which it reads; they never talk to devices directly. Accent arrows carry commands.

1. **Record.** Forecasts arrive by polling a source (with the cache's maximum age) or pushed through a `forecast_push` integration, and are stored with their issue time.
2. **Plan.** Each group's strategy turns the latest signals into targets for the coming intervals, say the next two hours, applying hysteresis and minimum hold times so a forecast hovering around a threshold does not toggle relays.
3. **Arbitrate.** Per asset, the highest-priority active layer wins: safety limits, emergency release, asset override, group override, strategy, default. The result is the asset's desired state with the reason it won.
4. **Dispatch.** For every asset whose desired state differs from its default, the dispatcher keeps a lease alive: it sends the target with an expiry and renews it before the expiry. When the asset returns to default it stops renewing, and sends an explicit release where the protocol has one.
5. **Observe.** Device integrations turn device reports into reported state with the time it was observed. The twin derives liveness and the conformance verdict from desired and reported state.
6. **Persist.** Changes to desired state, decisions, commands and reports go to Postgres, and the console receives them as a live stream.

The loop is level-triggered: nothing depends on having seen an event. A settings change, a new override or a restarted controller all just mean the next tick computes from different inputs. That removes the POC's hardest code, the reconcile paths for every combination of start, stop, rebind and release.

### Leases

The POC's pulse and fallback, generalised. Renewal interval and expiry are per asset type; 55 s and 120 s are the POC's values. Device B shows why the lease matters: when the controller dies mid-curtailment, nothing has to happen for the asset to return to normal.

Where the lease is enforced depends on what is on site, and the twin says which, so the console can warn about assets without one:

- **On the device:** a relay script with a fallback timer (as the Shelly bridge does), or a device with a native reversion timeout, as SunSpec inverters have for their power limit.
- **On site:** a site agent that holds the last setpoint only until its expiry, then writes the default.
- **Nowhere:** a vendor cloud API that only takes "set to X". The integration has to send "back to normal" itself, and the asset shows a *no local fallback* warning.

With MQTT 5 the lease can be published retained with a message expiry equal to its lifetime: a device that reconnects gets the current lease while it is valid, and the broker drops it when it is not. Emergency release for a scope is "stop renewing and send releases", and works even while the controller is down, as long as the devices enforce expiry.

Three refinements come from the standards and platforms in section 6:

- **A fallback per asset, not always "normal".** IEEE 2030.5 has a default control that applies whenever no other is active, and EEBus a failsafe limit. An asset's settings name what its site enforces when a lease expires: for most assets normal operation, for a battery perhaps idle. Devices differ here already; an SMA Data Manager can be set to limit its inverters to 0 % when its setpoint stops.
- **A lease may carry its plan.** Under CSIP a device that loses its connection finishes the scheduled event it knows and then reverts. A lease can likewise carry the targets up to its expiry, so a site agent rides out a short outage on a known plan and still falls back when the plan ends.
- **No flapping on a flaky line.** EEBus keeps a device in failsafe for at least two hours; evcc's watchdog defers mode changes. A minimum time in fallback before control resumes, and minimum hold times on targets, keep a bad connection from toggling an asset.

### The device contract

COFY's own contract for anything that speaks MQTT: relay scripts, site agents, devices with MQTT firmware, all reached through the `cofy_broker` integration, whose per-asset credentials are generated and kept encrypted on the asset. It is small on purpose, versioned, and scoped per community and asset so the broker can enforce who may publish what. The existing ELAN and Shelly topics stay inside the `powermine` integration until those devices are moved over.

```
cofy/{community}/{asset}/lease    controller → site
    retained, message expiry = lease lifetime
cofy/{community}/{asset}/state    site → controller
    measurements, applied target, control active
cofy/{community}/{asset}/status   site → controller
    online/offline as last will, versions
cofy/{community}/controller       controller → sites
    retained online, last will offline
```

```
{
  "v": 1,
  "seq": 4187,
  "target": { "power_limit": { "percent": 0 } },
  "until": "2026-11-05T14:17:00Z",
  "reason": "strategy:pv-negative-imbalance"
}
```

Liveness works both ways, as in Sparkplug B. A site's last will tells the controller it is gone; the controller's own retained status, with a last will of `offline`, tells every site the same about the controller. Sites show that at once but keep their lease until it expires, so a controller restart or handover does not toggle anything. The `control active` flag in the state is what Next Kraftwerke's box reports too: whether the plant is following external control right now.

Clock and sequence numbers are part of the contract. `until` is for people; a device measures expiry from the moment it received the lease, on a monotonic timer, never by comparing wall clocks — a site device has no trustworthy clock. Timestamps are UTC. `seq` increases strictly per asset and is allocated by the store, so a restarted dispatcher cannot reset it and a second writer is detectable: the fence the advisory lock cannot provide on its own.

COFY provisions the broker from the fleet settings: every asset gets its own credentials and may only publish and subscribe in its own subtree. With Mosquitto that is its dynamic-security plugin, managed over the broker's control topic; brokers with an HTTP authentication hook (EMQX, or Mosquitto through a plugin) can ask COFY instead. Either way the access rules follow the fleet, which closes the POC's open gap where any authenticated device could publish into another site's topics, and no superuser service account bypasses them.

Credentials follow a lifecycle: generated when the asset is created, handed to the installer at onboarding, verified against the hardware before its first dispatch, rotatable and revocable by the community's admins from the console. Revocation is the break-glass for the device side: a revoked asset loses the control plane even if COFY itself is compromised. ACL changes are configuration as code: the fleet settings are the source, the broker is brought to match, and a startup verification compares the live rules with the fleet — the POC lost a safety rule to silently persisted ACL edits — with drift raising an alert. An HTTP authentication hook, where used, is internet-reachable attack surface and is built like one: rate limits, constant-time checks, an audit log.

Open source does not mean exposed: the code is public, while credentials, the site inventory, device addresses and the keys that sign device scripts stay private. Before the bridge logic is published, the contract gets TLS with certificate verification, a credential per device and signed scripts.

The threat model is a deliverable of the first slice, not a gate that follows it. It names the attacker paths — internet to broker, broker to devices, dispatcher to vendor APIs (one Vestas key reaches every turbine), a stolen device credential, the console session, an insider with the installer role — the trust boundaries between them, and the break-glass for each: revoke a device's broker credential, block the broker's egress, lift overrides at the store. It travels with a `SECURITY.md` for reporting vulnerabilities.

### Rules: typed strategies

A strategy turns signals into a target per interval for a group. It never touches devices: its output goes through arbitration and the dispatcher like every other request. Strategies may read the forecast's quantiles directly, so a battery can weigh the price and its uncertainty, or read directive steps when a simple table is enough. Four types cover everything tested so far:

| Strategy | Reads | For | Example |
| --- | --- | --- | --- |
| Threshold | One quantile, plus confirming conditions | The quick win; replaces the POC's 0/1 | PV to 0 % when p50 \< −50 and p90 \< 0, back when p50 > −30, held at least 30 minutes |
| Directive response | Steps from COFY's directive module | Simple tables per asset type | The table below |
| Table | Typed rows: signal, comparison, value, target | What CEL or a decision table would have done | E-boiler stages 1–4 by price band |
| Optimiser | The forecast's distribution and the asset's state | Storage: batteries, an e-boiler with a heat buffer | A day's charge and discharge plan, re-planned on every new forecast |

The directive response, as one of those types (example values only):

| Step | Imbalance forecast, for example | PV park | Wind turbine | E-boiler bank |
| --- | --- | --- | --- | --- |
| `--` | below −150 €/MWh | limit to 0 % | limit to 0 % | all four on |
| `-` | −150 to 0 €/MWh | limit to 0 % | normal, if its support still pays | one on |
| `0` | 0 to 150 €/MWh | normal | normal | off |
| `+`, `++` | above 150 €/MWh | normal | normal | off |

What every strategy gets from COFY, whatever its type, so a new type never weakens safety:

- **Validation against capabilities**, when saved and when run: a target an asset cannot take (120 %, a fifth boiler stage) is refused, and a strategy that fails produces no desired state rather than a guess.
- **A defined behaviour when inputs are stale.** A forecast older than the cache's maximum age, or a strategy that cannot compute, leaves the strategy layer empty: arbitration falls through to the default and the asset returns to normal. A hold-last-target variant waits until a real case asks for it — one rule, not a per-group knob.
- **Minimum hold times on the group**, persisted, because they protect the asset rather than express a rule. Optionally staggered starts and a cap on the MW a group moves at once, against the herd effect.
- **A version on every decision**, and a replay of a new version against recent days before it is published.
- **One definition of boundaries.** COFY's directive puts a value exactly on a boundary in the step below; a `< −50` threshold does not. Pick one meaning and use it everywhere.
- **Several signals per group.** From 2027 a Flemish park above 400 kW loses its certificates in every negative-price quarter-hour, possibly on the day-ahead price, while the imbalance forecast decides within the quarter-hour.

### Overrides

An override is an input to the same computation, with a priority, a scope, an end and an author. Nothing is a flag on a device. The layers, highest first:

| Layer | Scope | Example | Ends |
| --- | --- | --- | --- |
| Safety limits | Asset | Minimum on and off times, ramp limits, a rating that a target may never exceed | Never; part of the asset's settings |
| Grid operator | Site | A Fluvius telecontrol setpoint, read from the site as a constraint; the site's own controller enforces it regardless | When the grid operator lifts it |
| Emergency release | Community, group or asset | "Everything back to normal now" | When lifted |
| Asset override | Asset | Keep PV park X at 100 % for an inverter test; exclude an asset during maintenance | Required end time |
| Group override | Group | Curtail group West now, whatever the forecast says | Required end time |
| Signal override | Signal | "Treat the next hour as `--`": replaces the input, strategies still apply | Required end time |
| Strategy | Group | The configured rule | Continuous |
| Default | Asset | Normal operation | Continuous |

Every override needs an end time (a default of a few hours, a maximum of days), so nothing stays forgotten in "manual" as it can in the POC. Overrides are created and cancelled through the API, by people in the console or by systems with a token, show up on the signal timeline, and are kept as an audit trail.

### Twins

A twin is three things. Its **description** comes from settings: type, rating, location, constraints, connection. Its **live state** is the desired state with the layer and reason that produced it, the reported state with when it was observed, the active lease and the site's software versions. Its **model** is what it predicts: expected PV production from a production source (the Elia forecast scaled to the park, or the park's own history), state of charge for a battery. The model is what turns "curtailed from 14:05 to 14:17" into "about 180 kWh not produced", which matters for proving value and for compensating whoever lost the production. Ecopower calls that a nice-to-have for now, so the model can come later.

The verdicts carry over from the POC, generalised from relay contacts to targets. Five, worst first, each derived from stored facts with a named producer, so no verdict depends on data nothing writes — the POC's `disagreeing` and `unverified` read fields no component ever produced:

- **reports something else** — the device integration's reported state contradicts the desired state
- **no feedback** — a desired state is set, none reported since
- **offline** — liveness says gone
- **awaiting confirmation** — a new desired state, not yet reported
- **conforming** — reported matches desired

9 · Decisions and options

## The choices the architecture turns on

Each decision is marked *decided* (you chose), *decided principle* (the direction is set, details per site), or *lean* (where I would start, open for the team). "Revised" marks what moved with the integrations rework and the embedding.

D1

### Where does the control loop run?

Decided

What changes between A and B is who can reach the devices. In A, the API process does, and as many times as there are replicas; in B only the process holding the community's lock does, and a settings save never interrupts it.

**B: a separate dispatcher process**, one active per community through a Postgres advisory lock, written so a single self-hosted community can also run it inside its own API process. You asked to look harder at C, building on an external platform; section 7 has the OpenRemote test. In short: as the whole platform it would put leases, priorities and override expiry in superuser-only Groovy on a last-writer-wins model; as a device layer under the dispatcher it works but adds a second platform for little gain. It stays an option as a gateway for protocols COFY does not speak, as an integration like any other.

Two failure rules sit with this decision. The dispatcher commands only what the store confirmed: with the database unreachable, a tick does not run and leases simply expire on the devices — the fail-safe is that nothing new is commanded. And after a broker outage, resume is staggered and honours the minimum time in fallback, so one recovery does not toggle the whole fleet at once.

D2

### Where are assets defined?

Lean, revised

#### A · Top-level, beside integrations

Lean

An `assets:` list in the community's settings. Each asset's type is offered by a device integration and belongs to an asset family; the `dispatch` module's groups refer to assets by name.

- The same shape as integrations and sources: cards per type, typed create routes, availability per community
- Defined once: Dispatch controls an asset, production and energy-balance reporting count it
- An asset type is only offered while its integration exists
- Settings grow with the fleet; installers need their own permission on assets

#### B · Inside the dispatch module

Assets as part of the module's own settings, as version 1 had it.

- Everything about Dispatch in one place
- Reporting would need its own copy of the same installations
- Breaks the integrations pattern the console now follows

#### C · A database registry

Assets in Postgres with an API of their own.

- Scales to thousands; suits self-registration
- A second configuration system beside settings, without forms or availability

**Lean A.** Whether assets are stored in the community's file or in one of their own is the management API's storage detail; split them out once fleets grow. A database registry stays the fallback past a few hundred assets per community.

D3

### How are state and history stored?

Lean

#### A · Postgres with TimescaleDB

Lean

The full Community build under the Timescale License: compression, continuous aggregates and retention policies.

- One database, rollups and compression without code
- Allowed for EnergyID's hosting as part of a larger service
- Conditions: tell communities about the licence; their roles may never change the schema (no ownership, no CREATE, no temporary tables)
- Whether a third party hosting COFY qualifies needs a lawyer

#### B · The Apache build only

Hypertables, `time_bucket` and `drop_chunks`; rollups kept by the dispatcher.

- Open source in every situation
- No compression or continuous aggregates

**Lean A, with B as the open fallback for self-hosters:** use compression and retention freely, and either avoid continuous aggregates or keep an Apache path for the few rollups that use them. A schema and a read-only role per community, as #184 planned and the dashboard POC tested.

D4

### How do commands reach devices?

Decided principle, revised

Through device integrations. A device integration holds the connection and its credentials, offers asset types, and its asset types know how to send a lease and read a report; the dispatcher only calls that interface. Each integration states where its fallback is enforced (on the device, on site, or nowhere, which the console flags).

| Integration | Offers | Fallback | Ships as |
| --- | --- | --- | --- |
| `cofy_broker` | Assets that speak COFY's MQTT contract: Shelly relays (PV, the 4-channel e-boiler bank), site agents, native devices. Per-asset broker credentials are generated and kept encrypted on the asset. | On the device or site, by lease expiry | Default |
| `powermine` | Today's ELAN and Shelly topics, during the migration | As today | Temporary |
| `vestas` | Turbines through Vestas' API | To be found out | Private package |
| Battery vendor | Batteries, and probably their state of charge as a source | To be found out | Open or private, by the API's terms |
| `modbus`, `s2`, `openems`, a commercial gateway | Devices reachable that way, directly or through a site agent | Revert timers, the site agent, or theirs | When a site needs them |

The broker itself: Mosquitto by default (open in every situation); move the POC off EMQX 5.8, which has had no security fixes since February 2026.

One rule the table implies: an asset whose integration can command but never release — most vendor cloud APIs — may not be driven away from its default. Either a site agent enforces the lease's expiry, or the asset is not dispatchable. The console warning is a gate: taking such an asset into service records an explicit waiver on the asset.

D5

### How are rules expressed?

Lean

You asked whether typed strategies reinvent the wheel. The spike in section 7 says the wheel worth reusing is small here: the evaluation is a few lines, and what costs effort (validation against what a device can do, state such as hysteresis, explanations, versions, an editor that fits the console) had to be built for every engine anyway.

| Option | Verdict | Why |
| --- | --- | --- |
| Typed strategies | Yes | Strongest validation, existing forms, no new runtime; a generic typed table covers the advanced cases |
| Optimiser (linopy, HiGHS) | Yes, for storage | Four times the threshold rule's revenue in the test; emits the same desired states |
| GoRules ZEN | No | Safety checks are ours anyway; its editor is heavy React; versioning and approvals are its paid product; no Alpine wheels |
| CEL | Not now | Operators would write code; an expert-only escape hatch later, with Google's binding |
| JsonLogic, DMN, Drools, Node-RED | No | React-only builders; GPL or watermarked editors; a Java service; an unsandboxed second runtime |
| Home Assistant blueprints | As a model | Parameterised templates, holds and run traces are the user experience to copy |

**Typed strategies only**, with spending on a good grid widget for tables rather than on an engine. Arbitration copies OCPP's charging profiles, the closest precedent: stack levels, an end on every instruction, invalidation when offline.

D6

### Who draws the dashboards?

Lean, revised

The console's fixed views (fleet with verdicts, an asset's detail, the forecast-against-action timeline, overrides) live in the console package, so they appear inside EnergyID as they do standalone, branded by the host. Custom dashboards stay with Grafana OSS, one organisation, schema and read-only role per community, hardened as the POC showed. Ops alerting does not live inside the per-community embed, whose alerting the hardening switched off: tick freshness, lease renewal failures, forecast staleness and conformance regressions leave the dispatcher as metrics and logs, and alert from the platform's own monitoring — the ops Grafana and Loki — where alerts route to a human contact point.

#### A · Grafana in its own COFY tab when embedded

Lean

Standalone, Grafana is embedded through the same-origin proxy as tested. From EnergyID, "Custom dashboards" opens `app.cofy.cloud` in a new tab, where COFY's login is single sign-on through the same IdP.

- Same mechanism as tested; no token in a URL; works with third-party cookies blocked
- Power users leave EnergyID for their dashboards

#### B · Grafana inside EnergyID too

An iframe in the embedded console, logged in with a short-lived token in its URL.

- Everything inside EnergyID
- A token in the iframe URL (logs, history), which the POC deliberately avoided
- Grafana framed inside a third party's page

D7

### What runs on site?

Decided principle

Whatever the site allows, each reached through an integration: nothing extra where a relay script or a device's own revert timer enforces the lease; a COFY site agent (Python, MQTT up, Modbus or SunSpec down, the lease enforced locally) on the `cofy_broker` integration at the first site that needs one; OpenEMS Edge or a commercial gateway such as withthegrid's Teleport where a site already has one. A written fallback per device type, and a console warning for any asset without one. The site agent is the highest-value target on site and ships like it: a signed, minimal image, no inbound ports, a certificate-pinned MQTT connection, a defined update policy, and a credential revocable from the console like any device's. Installation records the wiring's fail-state per asset type — what a de-energised relay or a dead agent leaves the asset doing — checked at install, because that, not any software, is the deepest fallback.

D8

### Where do people act?

Decided, extended

Live state, overrides and pushed signals live in the community API's `dispatch` module, for people in the console and for systems with a token; the management API stays for settings. The community API and the dispatcher never call each other: **the store is their contract**, and Postgres `LISTEN/NOTIFY` is the trigger. The API stores an override as *requested*; the dispatcher marks it *active* or *rejected* with a reason, shown live.

Embedding adds how the console reaches the community API:

- **A short-lived community token from the management API.** The console asks the management API, with whatever logged it in there (COFY's session standalone, EnergyID's access token embedded), and sends that token to the community API. One mechanism for both, and the community API never has to know EnergyID's IdP.
- **Live updates over a streamed fetch,** not `EventSource`, which cannot send an `Authorization` header cross-origin. The community API allows the host origins by CORS, without credentials, as the management API already does.
- **Roles from EnergyID.** EnergyID's grant sync maps workspace admins to `community_editor` today; operators and installers need a mapping too, if Ecopower's people work from an EnergyID workspace.
- **The store enforces the contract.** The community API's database role may write overrides and read twins; the dispatcher's writes twins, leases and decisions — table-level grants, in the same per-community role work as R11, so the contract holds even if a process is compromised.
- **`LISTEN/NOTIFY` wakes, ticks decide.** Notifications are not durable; every tick polls regardless, so an override requested while the dispatcher is restarting is late, never lost.

10 · Packages and dependencies

## Where each piece lives

One boundary decides the layout: what computes is separated from how it is served. `cofy-core` holds the framework and the shared vocabulary (integrations, source families, and now asset families); `cofy-integrations` every vendor, whether it offers data or devices; `cofy-api` the HTTP layer and its modules, including Dispatch's endpoints. `cofy-store` is where the runner and the dispatcher meet, and `cofy-dispatch` holds only the decisions and the loop.

Top: what runs and how it connects. Bottom: what each service stands on; a box uses what lies below it. Solid accent is new code; a dashed accent outline is today's `cofy-api`, split. The runner never installs `cofy-dispatch` and the dispatcher never installs FastAPI: they meet in the store. The dashed arrows on site are implementations of the contract, not imports (the Shelly script) or imports of it alone (the site agent).

```
cofy/                                public monorepo
├─ packages/
│  ├─ core/              refactor  cofy-core: settings registry, discovery, Integration and
│  │                               IntegrationRef, error classes, Timeseries, source families,
│  │                               asset families (power limit, modes, storage)
│  ├─ integrations/      refactor  cofy-integrations: ENTSO-E, Elia (+ imbalance data), EnergyID,
│  │                               EvO, energy-cost, NED, demo; new: cofy_broker, forecast_push,
│  │                               powermine (temporary), modbus, s2, openems; an extra each
│  ├─ api/               refactor  cofy-api: CofyAPI, modules, formats, auth; + lifecycles;
│  │                               + the dispatch module: twins, overrides, pushed signals
│  ├─ store/             new       cofy-store: models, repository, Postgres; series with issue
│  │                               time, twins, overrides, decisions; history for any source
│  ├─ dispatch/          new       cofy-dispatch: groups, strategies, arbitration, the lease
│  │                               loop, conformance; [optimise]; no HTTP, no device code
│  ├─ dispatcher/        new       cofy-dispatcher: a Dispatcher per community, one lock each
│  ├─ dispatch-protocol/ new       the MQTT contract: JSON Schemas and pydantic models
│  ├─ site-agent/        new       MQTT up; Modbus and SunSpec down; enforces leases on site
│  ├─ shelly-bridge/     new       the relay script, built and hashed per release
│  ├─ runner/                      + lifecycles; + CORS for host origins
│  ├─ management-api/              + assets, operator and installer roles, community tokens
│  ├─ frontend-sdk/                + asset and dispatch stores, live collections
│  └─ web-components/              + console: Assets cards, fleet, twin, timeline, overrides
├─ apps/
│  ├─ management-web/              the shell and embed.js; no changes needed
│  ├─ demo_dispatch/     new       simulators, Mosquitto, Postgres, Grafana in one compose file
│  └─ website/                     + Dispatch docs
└─ services/             new       Mosquitto, Postgres, hardened Grafana provisioning

cofy-cloud/                        private
├─ packages/integrations/          + vestas, on cofy-core (or a repository of Ecopower's own)
└─ deploy/                         + dispatcher image, Mosquitto, Postgres, Grafana for EnergyID,
                                     and the single-community bundle for self-hosters
```

| Package | Role | Depends on | Third-party, new | Ships as |
| --- | --- | --- | --- | --- |
| `cofy-core` | Settings registry, discovery, the integration base and references, error classes, `Timeseries`, source and asset families | nothing of ours | none | PyPI |
| `cofy-integrations` | Every vendor: data sources and device drivers, one extra each; `cofy.integrations.*` paths unchanged | `cofy-core`; the broker extra also `cofy-dispatch-protocol` | per extra: aiomqtt, pymodbus, s2-python … | PyPI, extras |
| `cofy-api` | The HTTP layer and modules, including the `dispatch` module's endpoints | `cofy-core`; the dispatch module also `cofy-store` | FastAPI, as today | PyPI, extras |
| `cofy-store` | The contract between runner and dispatcher: models, a repository interface, its Postgres implementation; migrations | `cofy-core` | SQLAlchemy 2, asyncpg or psycopg 3, Alembic | PyPI |
| `cofy-dispatch` | Groups, strategies, arbitration, the host-agnostic lease loop, conformance | `cofy-core`, `cofy-store` | highspy with `[optimise]` | PyPI |
| `cofy-dispatcher` | Hosts a dispatcher per community from a settings directory | `cofy-dispatch` and the device integrations a deployment uses | none | Image |
| `cofy-dispatch-protocol` | The device contract | nothing | pydantic | PyPI, plus schema files |
| `cofy-site-agent` | On-site gateway enforcing leases locally | `cofy-dispatch-protocol` | aiomqtt, pymodbus | Image for arm64 and amd64 |

D9

### How is it packaged?

Decided, revised

A separate distribution when a package is deployed on its own, owns state or runs in the background, needs its own review bar, or must install without the rest; everything else is an extra. Version 2's split by kind stands. What moves: device drivers are integrations, so they go to `cofy-integrations` instead of being extras of `cofy-dispatch`, and asset families join the source families in `cofy-core`. A device integration then never depends on Dispatch: it implements an interface core defines, and the dispatcher calls it.

**In three steps, as before:** split the error classes from their HTTP handlers and replace FastAPI's `Query` in sources' `extra_args`; then, once the integrations rework is merged, move core and integrations out of today's package when work on the store starts. The rework already put each vendor's integration in its own subpackage, which makes that move mechanical. The protocol package ships a conformance test suite that every device integration runs against its own driver — lease expiry, retained-lease reconnect, liveness, sequence handling — the same pattern as the EvO golden tests.

### Own repositories?

- **None yet.** Everything public goes in the cofy monorepo as self-contained packages.
- **Private, in cofy-cloud:** the Vestas integration, unless Ecopower keeps it in a repository of its own, and the deployments.
- **Later candidates:** the site agent, once it needs OS images and a release rhythm of its own; the device contract, if outside device makers are meant to implement it.

11 · Changes to COFY itself

## What the existing packages need

None of these is large, and most are useful without Dispatch. The integrations rework already did the hardest part of version 2's list: a way to configure outside systems once, with credentials, status and per-community availability. What is left builds on it.

|  | Change | Why | Where |
| --- | --- | --- | --- |
| R1 | **A lifecycle for built objects.** `CofyAPI` gets a lifespan that starts and stops what its integrations and modules hold, and the runner runs it when it builds and swaps a community. | Database pools and MQTT clients need a start and a stop; today the runner swaps app objects without one. Integrations, which already hold connections and a `check()`, are the natural owner. | core, api, runner |
| R2 | **Persistence returns, scoped.** `cofy-store`: models, a repository, Postgres; migrations per package; series tables with issue time; a recorder that stores any source's output; migrations run by hand on the server (a one-off container command), never in the container, expand/contract so they never need a stop, with retention for series and the audit trail. | Dispatch needs it, and it gives every community an archive of forecasts and prices. Communities without Dispatch still need no database. | store |
| R3 | **Issue time in `Timeseries`.** When values were issued, and optional quantiles; directive sources pass them through. | A forecast and a measurement must not look alike, and a decision must be replayable with what was known then. The multi-column series from the EvO work make quantile columns straightforward. | core |
| R4 | **A `forecast_push` integration.** Its ingest key inline and encrypted; it offers a source type that reads what was pushed from the store. The community API gets the ingest route. | Ecopower's forecast arrives as an integration like every other input, with no Ecopower code in COFY; anyone else can push their own. | integrations, api |
| R5 | **Operator and installer roles.** An operator sees live state and creates and cancels overrides; an installer edits assets only. Neither changes rules, integrations or access. EnergyID's grant sync gets a mapping for both. | The role matrix was built to grow this way; embedded communities get their grants from EnergyID. | management-api |
| R6 | **A community token.** The management API issues a short-lived token scoped to one community for whoever is logged in, by COFY session or by an allow-listed host's access token. Community APIs accept it beside API keys; standalone, a same-origin proxy hands it to Grafana. | D8 and D6, the same way standalone and embedded, and no token in a URL. | management-api, api |
| R7 | **Live data in the frontend.** A collection in the SDK that reads a streamed `fetch` with a bearer header, reconnecting by itself; a chart component themed through COFY's tokens; CORS for host origins on the community API. | The fleet view and the signal timeline, also inside EnergyID, where `EventSource` cannot carry the token. | frontend-sdk, web-components, runner |
| R8 | **Assets, top-level.** An `assets` list beside `integrations`; asset families in core; an Assets page of cards per type with `/assets/new/:type`; paging once fleets grow, and a file of their own when that helps. | D2: defined once, for Dispatch and for reporting, in the shape the console already uses. | core, management-api, web-components |
| R9 | **Elia's imbalance data as sources.** The imbalance price per minute and per quarter-hour, its history, and the system-imbalance forecast with its probability bands, offered by the existing `elia` integration. | The first signals a strategy needs, from an integration COFY already has. | integrations |
| R10 | **A `services/` folder.** Broker configuration, Postgres initialisation and Grafana dashboards as code, for the demo and for self-hosters. | #203's plan, and the POC's lesson about hand-made broker rules. cofy-cloud's deploy reuses them. | repo root |
| R11 | **Grafana per community.** Creating a community also creates its schema, its read-only role, a Grafana organisation with a datasource on that role, a locked folder with the official dashboards and an open one; deleting it removes them. | Tested in the dashboard POC: 0.6 s per community, no restart. | management-api, services |
| R12 | **Production and balances from assets.** Reporting modules read an asset's metered output by family, so a community-owned park counts in EvO's energy balance without a second definition. | The EvO plan deferred the asset model to this design; this is the other half of "defined once". | api, integrations |

12 · From PowerMine to COFY

## Moving a production fleet without a gap

The POC controls real installations, so COFY should prove itself beside it before it takes over. The order below never has two controllers driving the same device.

1. **Secure what runs today.** The POC's broker is EMQX 5.8, unmaintained since February 2026, with TLS that does not verify certificates, superuser service accounts and a data plane any authenticated client can write to. Plan its replacement now, and per-device credentials with it.
2. **Ecopower's own server.** The single-community stack (management API, runner, dispatcher, console, Mosquitto, Postgres, Grafana) from one compose bundle, logging in through EnergyID, and reachable embedded in Ecopower's EnergyID workspace if they prefer to work there.
3. **Model the fleet.** The `powermine` integration for the ELAN and Shelly topics, the assets on it, and the groups, in COFY settings. COFY only listens: twins fill from the existing broker traffic. Legacy topics do not fit per-asset credentials, so until the devices move over the `powermine` integration holds one broader per-community credential — an interim blast radius the threat model names.
4. **Shadow.** Ecopower's forecast goes to the `forecast_push` integration; a threshold strategy reproduces the old 0/1 decision. The decision log is compared with what the POC did, for a few weeks.
5. **One group, then everything.** The office test device and one real site first, then the remaining groups; the POC's controller and dashboard are switched off after.
6. **The new contract.** Shellys get a bridge script that speaks COFY's contract and move to the `cofy_broker` integration, reviewed for security before the script is published; ELANs stay on `powermine` until they are replaced.
7. **New asset types.** E-boilers on the 4-channel Shelly first (closest to what exists), then the Vestas integration and the batteries once their APIs are known.

A first slice

Before step 3: the smallest end-to-end path that tests the architecture. `cofy-store`, top-level assets with one family, the `dispatch` module with the threshold strategy, the lease dispatcher, the `powermine` integration and a simulated relay, twins with verdicts, `forecast_push`, and one console page listing the fleet live, all running in a `demo_dispatch` app with Postgres and Mosquitto in one compose file. It touches R1 to R4 and R6 to R9, and nothing in production. The console page is tried embedded as well as standalone from the start.

Because this is safety-relevant logic COFY will own, the slice comes with failure tests from the start: kill the dispatcher mid-curtailment, drop the broker, flood forecast revisions, cross a daylight-saving change, and check that targets stay aligned to quarter-hours.

13 · Open questions

## What is still to find out

1. **The batteries.** Which vendor and API, can it take setpoints or schedules, and what does it do when the connection drops? Is its state of charge a source of the same integration?
2. **Vestas.** Does its API take power limits, how fast, with which limits on calls, and what is the turbine's fallback? Do Vestas' terms allow the integration's code to be shown to anyone? Who maintains the private integration: Ecopower or EnergyID, and in which repository?
3. **The e-boilers' wiring.** A Shelly relay cannot carry a large resistive boiler; confirm they switch through contactors, and that "off" is the safe fallback for the heat network.
4. **The forecast's details.** How often Ecopower issues it, how far ahead, and which quantiles it can deliver. Elia plans a new imbalance-price formula from 24 November 2026, pending CREG approval; check what it changes for the forecast.
5. **Size of the reaction.** How many MW will Ecopower's flexible fleet move at once? Above roughly 450 MW the herd effect starts to cost the system; well below it, caps can wait.
6. **Where Ecopower works.** In COFY's own console on their server, or embedded in an EnergyID workspace? Embedded needs the operator and installer mapping from EnergyID's grants, and Grafana opens in its own tab.
7. **Assets in reporting.** Which of Ecopower's assets also count in EvO's energy balances, and is the metered output from the device integration good enough, or does it come from the grid operator's meter?
8. **For a lawyer.** Whether a third party hosting COFY meets the Timescale License's conditions; whether Ecopower, a cooperative, counts as a non-profit under EMQX's licence if it stays on EMQX; and NIS2's consequences for Ecopower and for EnergyID as its platform supplier.
9. **Who may build dashboards.** Which of Ecopower's people get editor rights in Grafana, and who owns the official dashboards.
10. **The name.** Dispatch, as used here, or Control.