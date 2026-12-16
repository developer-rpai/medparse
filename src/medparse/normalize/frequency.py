# SPDX-License-Identifier: Apache-2.0
"""Map a few printed medication frequencies onto doses per day.

Only the strings listed here are mapped. Anything else stays None. The
original text is left on ``MedicationRec.frequency``.
"""

from __future__ import annotations

# QHS is one dose at bedtime. q8h is every eight hours, three doses in a day.
_PER_DAY = {
    "daily": 1.0,
    "bid": 2.0,
    "tid": 3.0,
    "qhs": 1.0,
    "q8h": 3.0,
}


def frequency_per_day(frequency: str | None) -> float | None:
    """Return doses per day for a known frequency token, or None."""

    if frequency is None:
        return None
    key = frequency.strip().casefold()
    if not key:
        return None
    return _PER_DAY.get(key)
