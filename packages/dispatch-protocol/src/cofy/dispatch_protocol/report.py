"""What one device reports over any channel: its applied state, when it was observed, and its liveness."""

import datetime as dt
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Report:
    """One device's report, as the channel received it; `at` is the controller's clock, not the device's."""

    asset_id: str
    state: dict[str, Any]
    at: dt.datetime
    online: bool = True
