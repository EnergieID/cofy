"""cofy-dispatch: the dispatch loop - leases, twins, overrides - host-agnostic.

The loop (`Dispatcher`) recomputes each asset's desired state every tick from settings, signals and
overrides, keeps a lease alive over a `DeviceChannel`, and records twins and decisions in the
store. The process wrapper - advisory lock, LISTEN/NOTIFY, polling - lives in cofy-dispatcher.
"""

from .channel import DeviceChannel, Report, SimulatedChannel, SimulatedDevice
from .loop import Dispatcher, LoopSettings, TickResult
from .models import VERDICT_WORST_FIRST, Verdict, verdict_of

__all__ = [
    "VERDICT_WORST_FIRST",
    "DeviceChannel",
    "Dispatcher",
    "LoopSettings",
    "Report",
    "SimulatedChannel",
    "SimulatedDevice",
    "TickResult",
    "Verdict",
    "verdict_of",
]
