"""Events published by the Flow Manager to the FM-05 controller loop."""

from __future__ import annotations

from os_ken.controller import event


class EventInstallResult(event.EventBase):
    """A contract-valid result from FM-03/FM-04 installation work."""

    def __init__(self, result: dict[str, object]):
        super().__init__()
        self.result = result
