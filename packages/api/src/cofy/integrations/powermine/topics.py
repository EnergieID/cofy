"""The legacy PowerMine topic shapes, as the shadow integration reads them.

Today's fleet announces under device-specific roots: an ELAN under its MAC prefix
(`{mac}/GET/REL/#` relay state, `{mac}/PUB/CH1` liveness, `{mac}/status`), a Shelly under its
device id (`{shelly-id}/status`). The POC's control path is `{uuid}/PUB/CH1` per device - which
COFY's shadow integration never writes. Signal sources are fake devices publishing `0` or `1` on
their own ELAN-shaped topic.

Every name is checked against `LEGACY_NAME` before it goes into a topic, so a configured prefix
can never inject a wildcard or an extra level.
"""

import json
import re
from typing import Any

LEGACY_NAME = r"^[A-Za-z0-9_.:-]+$"
"""What a legacy device identifier may hold: MACs, UUIDs, Shelly device ids - never `/`, `+`, `#` or space."""


def check_name(value: str) -> str:
    if not re.fullmatch(LEGACY_NAME, value):
        raise ValueError(f"a legacy device identifier is letters, digits and _ . : - only, got {value!r}")
    return value


def device_filter(prefix: str) -> str:
    """Everything a device announces under one root: `{prefix}/#` (a read-only subscription)."""
    return f"{check_name(prefix)}/#"


def state_topic(prefix: str) -> str:
    """`{prefix}/status` - the device's status payload (on ELANs including its curtail intent)."""
    return f"{check_name(prefix)}/status"


def relay_topic(prefix: str, channel: str = "CH1") -> str:
    """`{prefix}/GET/REL/{channel}` - an ELAN's relay contact state."""
    return f"{check_name(prefix)}/GET/REL/{check_name(channel)}"


def liveness_topic(prefix: str) -> str:
    """`{prefix}/PUB/CH1` - the device's health/liveness pulse."""
    return f"{check_name(prefix)}/PUB/CH1"


def command_topic(uuid: str) -> str:
    """`{uuid}/PUB/CH1` - the POC's per-device control topic. The shadow integration never publishes here;
    this builder exists so tests can assert that."""
    return f"{check_name(uuid)}/PUB/CH1"


def signal_value(payload: bytes) -> float | None:
    """A signal source's payload as its numeric value (`0`/`1`, or JSON carrying `value`); None when not one."""
    text = payload.decode(errors="replace").strip()
    if text in ("0", "1"):
        return float(text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    value = data.get("value") if isinstance(data, dict) else data
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def parse_state(topic: str, payload: bytes) -> dict[str, Any] | None:
    """A legacy device message as the applied target it reports, or None when it is not a state message.

    Recognised shapes: a relay contact topic (`.../GET/REL/CH1`) or status payload carrying `0`/`1` under
    a curtail/relay key, mapped to the power-limit family the assets declare: curtailed is 0 percent.
    """
    parts = topic.split("/")
    value: float | None = None
    if len(parts) >= 4 and parts[1] == "GET" and parts[2] == "REL":
        value = signal_value(payload)
    elif len(parts) == 2 and parts[1] == "status":
        try:
            data = json.loads(payload.decode(errors="replace"))
        except json.JSONDecodeError:
            data = None
        if isinstance(data, dict):
            for key in ("curtailsignal", "curtail", "relay", "state"):
                if key in data and isinstance(data[key], int | float) and not isinstance(data[key], bool):
                    value = float(data[key])
                    break
        else:
            value = signal_value(payload)
    if value is None:
        return None
    return {"kind": "power_limit", "percent": 0.0 if value else 100.0}
