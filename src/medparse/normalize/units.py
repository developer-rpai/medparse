# SPDX-License-Identifier: Apache-2.0
"""Unit cleanup.

Reported values stay in the unit printed on the page. ``ucum_code`` tags a
UCUM symbol when we know one. ``to_si`` applies a few clinical conversion
factors (glucose, creatinine, lipids) that need a molecular weight pint does
not know. ``convert_quantity`` uses pint for temperature, mass, and length.
"""

from __future__ import annotations

from functools import lru_cache

# Keys are lowercase, spaces removed, micro signs folded to "u".
_UCUM: dict[str, str] = {
    "g/dl": "g/dL",
    "g/l": "g/L",
    "mg/dl": "mg/dL",
    "mmol/l": "mmol/L",
    "umol/l": "umol/L",
    "meq/l": "meq/L",
    "u/l": "U/L",
    "iu/l": "[IU]/L",
    "%": "%",
    "mmhg": "mm[Hg]",
    "mm[hg]": "mm[Hg]",
    "bpm": "/min",
    "/min": "/min",
    "f": "[degF]",
    "c": "Cel",
    "degf": "[degF]",
    "degc": "Cel",
    "kg": "kg",
    "lb": "[lb_av]",
    "lbs": "[lb_av]",
    "cm": "cm",
    "in": "[in_i]",
    "10*3/ul": "10*3/uL",
    "k/ul": "10*3/uL",
    "x10e3/ul": "10*3/uL",
    "10^3/ul": "10*3/uL",
    "10*6/ul": "10*6/uL",
    "m/ul": "10*6/uL",
    "fl": "fL",
    "pg": "pg",
    "ng/ml": "ng/mL",
    "pg/ml": "pg/mL",
    "miu/l": "m[IU]/L",
    "m[iu]/l": "m[IU]/L",
    "ml/min": "mL/min",
    "ml/min/1.73m2": "mL/min/{1.73_m2}",
    "kg/m2": "kg/m2",
    "{inr}": "{INR}",
    "inr": "{INR}",
    "ratio": "{INR}",
    "{ratio}": "{INR}",
    "1": "1",
}

# (canonical analyte, from ucum or raw folded unit) -> (factor, si unit)
_SI: dict[tuple[str, str], tuple[float, str]] = {
    ("Glucose", "mg/dL"): (1 / 18.0182, "mmol/L"),
    ("Glucose", "mmol/L"): (18.0182, "mg/dL"),
    ("Creatinine", "mg/dL"): (88.4, "umol/L"),
    ("Urea nitrogen", "mg/dL"): (0.357, "mmol/L"),
    ("Cholesterol", "mg/dL"): (0.02586, "mmol/L"),
    ("Cholesterol in HDL", "mg/dL"): (0.02586, "mmol/L"),
    ("Cholesterol in LDL", "mg/dL"): (0.02586, "mmol/L"),
    ("Triglyceride", "mg/dL"): (0.01129, "mmol/L"),
    ("Bilirubin", "mg/dL"): (17.104, "umol/L"),
    ("Calcium", "mg/dL"): (0.2495, "mmol/L"),
}

_PINT = {
    "[degF]": "degF",
    "Cel": "degC",
    "[lb_av]": "lb",
    "[in_i]": "inch",
    "mm[Hg]": "mmHg",
    "kg": "kg",
    "cm": "cm",
    "g/dL": "g/dL",
    "mg/dL": "mg/dL",
    "mmol/L": "mmol/L",
}


def _fold(unit: str) -> str:
    return unit.strip().replace(" ", "").replace("µ", "u").replace("μ", "u").lower()


def ucum_code(unit: str | None) -> str | None:
    if unit is None or not str(unit).strip():
        return None
    return _UCUM.get(_fold(unit))


def to_si(name: str, value: float | None, unit: str | None) -> tuple[float, str] | None:
    if value is None or unit is None:
        return None
    code = ucum_code(unit) or unit
    factor = _SI.get((name, code))
    if factor is None:
        return None
    multiplier, si_unit = factor
    return (round(float(value) * multiplier, 4), si_unit)


@lru_cache(maxsize=1)
def _registry():
    import pint

    return pint.UnitRegistry()


def convert_quantity(value: float, from_unit: str, to_unit: str) -> float:
    """Convert with pint. Units may be UCUM symbols we know or pint names."""

    ureg = _registry()
    src = _PINT.get(from_unit, _PINT.get(ucum_code(from_unit) or "", from_unit))
    dst = _PINT.get(to_unit, _PINT.get(ucum_code(to_unit) or "", to_unit))
    quantity = ureg.Quantity(value, src)
    return float(quantity.to(dst).magnitude)


def infer_flag(
    value: float | None,
    low: float | None,
    high: float | None,
) -> str:
    if value is None or (low is None and high is None):
        return ""
    if high is not None and value > high:
        return "H"
    if low is not None and value < low:
        return "L"
    return "N"
