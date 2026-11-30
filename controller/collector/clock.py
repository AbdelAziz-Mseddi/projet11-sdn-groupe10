"""Shared time origin of a run (contract with the EVA-02 runner).

The runner starts its clock with ``time.monotonic()`` and passes the value in
``P11_T0_MONOTONIC_S``.  On Linux ``CLOCK_MONOTONIC`` is shared by every process
of the machine, so the collector can reuse that origin as is: snapshot
``t_monotonic_s`` and port events are then directly comparable with the
runner's own events (``t_run_s``) and with ``ctl05_check.py``.

Without the variable the collector keeps its own start as origin (stand-alone
use).  A value that is not a finite number, is negative or lies in the future
is a configuration error: the collector stops instead of mixing time bases.
"""

from __future__ import annotations

import math

ENV_T0 = "P11_T0_MONOTONIC_S"
_FUTURE_TOLERANCE_S = 1e-3


class ClockError(ValueError):
    """Raised for an unusable shared time origin."""


def resolve_t0(value: str | None, now: float) -> tuple[float, str]:
    """Return ``(t0, origin)`` where origin is ``"runner"`` or ``"collector"``."""

    if value is None or not value.strip():
        return now, "collector"
    try:
        t0 = float(value)
    except ValueError as exc:
        raise ClockError(f"{ENV_T0}={value!r} is not a number") from exc
    if not math.isfinite(t0) or t0 < 0:
        raise ClockError(f"{ENV_T0}={value!r} must be a finite number >= 0")
    if t0 > now + _FUTURE_TOLERANCE_S:
        raise ClockError(f"{ENV_T0}={t0} is in the future (monotonic now = {now})")
    return t0, "runner"
