# SPDX-License-Identifier: Apache-2.0
"""Generate the built-in synthetic samples in memory, on demand."""

from __future__ import annotations

import shutil
import tempfile
import threading
from pathlib import Path

from medparse.synthetic import render_demo
from medparse.ui.catalog import SAMPLE_SPECS

_LOCK = threading.Lock()
_CACHE: dict[str, tuple[str, bytes]] = {}


def sample_ids() -> set[str]:
    return {item["id"] for item in SAMPLE_SPECS}


def load_sample(sample_id: str) -> tuple[str, bytes]:
    """Return ``(filename, bytes)`` for one built-in sample.

    The first call renders the lab PDF, discharge PNG, and ECG pair with
    :func:`medparse.synthetic.render_demo`, then keeps the bytes in this
    process. Nothing is written into the repository.
    """

    if sample_id not in sample_ids():
        raise KeyError(sample_id)
    with _LOCK:
        cached = _CACHE.get(sample_id)
        if cached is None:
            _CACHE.update(_generate())
            cached = _CACHE[sample_id]
        return cached


def _generate() -> dict[str, tuple[str, bytes]]:
    folder = Path(tempfile.mkdtemp(prefix="medparse-ui-sample-"))
    try:
        rendered = render_demo(folder)
        return {key: (path.name, path.read_bytes()) for key, path in rendered.items()}
    finally:
        shutil.rmtree(folder, ignore_errors=True)
