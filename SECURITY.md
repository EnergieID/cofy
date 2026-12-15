# Security

COFY Dispatch controls energy assets — relays, site agents, turbines — so security reports are treated
as critical-infrastructure reports.

## Reporting a vulnerability

Email **security@energieid.be** with a description, the affected component (broker contract,
`cofy_broker` integration, dispatcher, management API), and a reproducer if you have one. Please do not
open a public issue for a vulnerability. We will acknowledge within 2 working days and aim to confirm
and fix within 30 days; coordinated disclosure is appreciated and we will credit you unless you prefer
not to be named.

## Scope

- The MQTT device contract and broker integration (`cofy-dispatch-protocol`, `cofy.integrations.cofy_broker`,
  `services/mosquitto`): credential theft, ACL bypass, command injection into a device's topic subtree.
- The dispatch loop and store contract (`cofy-dispatch`, `cofy-dispatcher`, `cofy-store`): leases that
  outlive their expiry, seq-fence bypass, override escalation, cross-community access in Postgres.
- The management API and console embedding: auth bypass, token misuse, CORS misconfiguration.

The threat model for dispatch is `specs/COFY Dispatch Threat Model.md`; it names the trust boundaries
and the break-glass for each attacker path (device-credential revocation is the device-side break-glass).

Out of scope: the demo apps under `apps/demo_*` are local-only and not production surfaces; the POC
repositories under `~/Documents/ci-ecopower-*` are closed and not covered here.

## Safe harbor

We support good-faith research: no legal action for reports made in good faith, within the scope above,
without accessing other users' data or degrading the service.
