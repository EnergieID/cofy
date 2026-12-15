# COFY Dispatch — threat model (chunk 8 deliverable)

Critical energy infrastructure: this document names the attacker paths, the trust boundaries between
them, and the break-glass for each. It travels with the code (`cofy-dispatch-protocol`, the
`cofy_broker` integration, `services/mosquitto`); `SECURITY.md` at the repo root is the reporting
channel. The POC's lessons are folded in: its broker had superuser service accounts and hand-edited
ACLs that silently dropped a safety rule, and its dashboard subscribed to `#`.

## Trust boundaries

```
internet ──TLS──▶ broker (Mosquitto) ──TLS──▶ devices (relays, site agents)
                      ▲  ▲   │
                      │  │   │ control topic ($CONTROL/dynamic-security/v1)
                      │  │   ▼
        community API / dispatcher ──▶ Postgres (per-community schema + roles)
                      │                │
                      ▼                ▼
              management API (console, grants)   vendor APIs (one key reaches every turbine)
```

1. **Internet to broker.** The broker's listener is TLS 1.2+ with certificate verification, MQTT 5,
   username/password per device, `allow_anonymous false`, no dashboard, no plaintext listener. ACLs are
   per-asset subtrees provisioned from the fleet settings by the dynamic-security plugin; no superuser
   service account exists (the POC's two did). The provisioner account's ACLs cover only the control
   topic.
2. **Broker to devices.** Each device gets one credential, generated at asset create and stored
   encrypted on the asset (`cofy_broker` relay assets). A device may publish only its own
   `state`/`status` and read only its own `lease` and the controller status — the conformance/broker
   tests probe exactly this and publishing into another asset's subtree is denied. Commands are
   leases: retained, message-expiry-bounded, seq-fenced (store-allocated), and devices fall back by
   themselves on expiry measured on a monotonic clock — so a compromised controller cannot hold a device
   curtailed forever, and a broker outage is a fail-safe, not a fail-open.
3. **Dispatcher to vendor APIs.** One Vestas key reaches every turbine (named as the worst blast
   radius); vendor integrations live in private packages, and an asset whose integration can command but
   never release (`fallback: nowhere`) needs a recorded waiver before it is dispatchable.
4. **Stolen device credential.** Break-glass: revoke from the console (`revoked: true` on the asset);
   the next provisioning — which the runner triggers on every settings change — deletes the client at
   the broker, and a live connection is dropped. Revocation is the device-side break-glass: it works
   even if COFY itself is compromised, because the broker enforces it. Tested: revoking cuts the device off.
   A deleted asset's client is dropped the same way: every provisioning lists the broker's clients and
   removes any device client the fleet no longer holds, and startup verification flags one that is
   still there.
5. **COFY internals.** Postgres separates roles per community (the API role writes overrides, the
   dispatcher role writes twins/leases/decisions; an override transition trigger enforces who may decide
   what). The dispatcher holds one advisory lock per community with a liveness ping — no split-brain. The
   store-allocated `seq` fences commands across dispatcher restarts. Secrets are HPKE-encrypted at rest
   and reported only by id.
6. **The console session.** Browser login is OIDC (Authlib, PKCE, public client); the management API takes
   bearer tokens, no cookies; community APIs additionally accept short-lived community tokens scoped to
   one community. CORS is configured per host with `allow_credentials=false`. Overrides — the only write
   the console makes to the control loop — require an explicit role and a mandatory end time, and are
   decided by the dispatcher, not the API.
7. **Insider with the installer role.** Can edit assets (including credentials: rotate, revoke) but
   nothing else — the permission matrix is walked by a coverage test. Hand-editing the broker's ACLs is
   caught by the startup drift verification (probed behaviourally per asset) and refuses dispatcher start.
8. **Config as code.** Broker, database and Grafana configuration live in the repository and deploys
   apply them; the POC's hand-made-rules gap is closed by the drift check, not by vigilance.

## Attacker paths and their break-glass

| Path | Consequence if it succeeds | Break-glass / mitigation |
| --- | --- | --- |
| Internet → broker with a stolen device credential | command one asset's subtree | revoke the credential (break-glass); ACLs confine it to one asset; seq fence + lease expiry bound the damage |
| Internet → broker, no credential | nothing (auth refused; anonymous off) | — |
| Hand-edited ACL widens a device's access | a device could command another | startup drift verification probes and refuses dispatcher start; config as code restores |
| Dispatcher compromised | could publish arbitrary leases | leases are seq-fenced and time-bounded; devices fall back on expiry; overrides need roles; store roles separate API from dispatcher writes |
| Broker outage | devices fall back by lease expiry (fail-safe); dispatcher sends nothing while down, resumes staggered | D1 rules in the loop; broker reconnect with delay |
| One vendor key stolen (e.g. Vestas) | every turbine of that vendor | private package, key on the integration only, rotate at the vendor; recorded as the widest single blast radius |
| The interim powermine listen credential stolen (migration only) | read the whole legacy fleet's traffic; write only what EMQX's ACLs for that credential allow | **named interim blast radius**: one broader per-community credential until devices move to `cofy_broker`; the credential is created in EMQX out of band, scoped read-only by its ACLs, and the shadow channel has no publish path to device control topics by construction |
| Console session stolen | override requests within role | short-lived tokens, mandatory end time on overrides, dispatcher decides; audit via decisions table |
| Installer-role insider | asset/credential edits | permission matrix coverage test; revocation is logged on the asset; provisioning is code; credential reveal is a logged, privileged route |

## What is deliberately not in v1

mTLS for devices (TLS + per-device credentials first; mTLS when a device integration needs it), broker
clustering (single Mosquitto node, designed to add one later), script-signing key infrastructure beyond
a documented key file, certified telemetry, and aFRR/proof accounting. Publishing the Shelly bridge
logic under MIT needs Ecopower's consent — nothing of it is in this repo.
