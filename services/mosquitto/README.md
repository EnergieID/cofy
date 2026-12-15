# services/mosquitto — COFY's broker, as code

The Mosquitto config every deploy applies; nothing is configured by hand on a server (the POC lost a
safety rule that way). `mosquitto.conf` is the production posture: one TLS listener on 8883, no
plaintext, no anonymous access, no dashboard, dynamic-security ACLs that no superuser account
bypasses. The POC's public 1883 and dashboard on 18084 are forbidden and named in the config's comments.

## dynamic-security.json

`dynamic-security.json` (the one next to `mosquitto.conf`) is the bootstrap document: one `bootstrap`
client whose only ACL is the dynamic-security control topic, so COFY can provision the real accounts.
Its `encoded_password` is a placeholder that fails closed - a real deployment generates its own
bootstrap credential and never commits it:

```
docker run --rm eclipse-mosquitto:2 sh -c \
  'mosquitto_passwd -c -b /tmp/pw bootstrap "$BOOTSTRAP_PASSWORD" && cut -d: -f2 /tmp/pw'
# write that $7$... hash as bootstrap's encoded_password in dynamic-security.json
```

COFY's first provisioning (the `cofy_broker` integration's `start`, run by the runner on every settings
rebuild) creates the `provisioner` and `controller` accounts from the integration's settings and
**deletes the bootstrap client** — the shipped credential stops working from then on. Keep
`plugin_opt_config_file` pointing at a writable path: the plugin persists every change there.

## test/

`test/mosquitto.conf` + `test/dynamic-security.json` run the broker for the `cofy_broker` tests
(CI's api-tests job, or locally: `docker run -d -p 127.0.0.1:1884:1883 -v $PWD/services/mosquitto/test:/mosquitto/config eclipse-mosquitto:2 mosquitto -c /mosquitto/config/mosquitto.conf`,
then `COFY_BROKER_TEST_URL=mqtt://localhost:1884 COFY_BROKER_TEST_BOOTSTRAP_PASSWORD=cofy-dev-bootstrap pytest tests/cofy/integrations/cofy_broker`).
**`test/` must never be deployed**: it ships a working hash of the public dev password
`cofy-dev-bootstrap`, and its bootstrap role holds control-topic ACLs - on a production listener that
is full ACL administration until first provisioning. Plaintext on 1883 there is acceptable only
because the listener is never exposed beyond the CI host's loopback; the production config has no
plaintext listener at all.

The broker process runs as the `mosquitto` user, so `test/dynamic-security.json` must be readable by
it (and writable, because the plugin persists every change: `chmod 666` the file and `chmod 777`
the directory before `docker run` — CI's broker-tests job does exactly this). A running test broker
rewrites the file; recreate the container from the committed config before each local run.

The tests cover what the threat model demands: provisioning over the control topic, per-asset ACLs
(a device publishing into another asset's subtree is denied), revocation cutting a device off, drift
detection when an ACL is hand-edited, and the full conformance suite of `cofy-dispatch-protocol` run
over real MQTT.
