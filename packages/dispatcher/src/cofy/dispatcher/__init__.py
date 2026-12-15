"""cofy-dispatcher: the dispatch loop as a process - one per community, an advisory lock, LISTEN/NOTIFY plus polling."""

from .dispatcher import CommunityDispatcher, DispatcherSettings, lock_key

__all__ = [
    "CommunityDispatcher",
    "DispatcherSettings",
    "lock_key",
]
