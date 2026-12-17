# SPDX-License-Identifier: Apache-2.0
"""Start the local UI. FastAPI and Uvicorn are imported only from here."""

from __future__ import annotations

import ipaddress
import logging
import threading
import webbrowser

from rich.console import Console

from medparse import __version__
from medparse.ui.catalog import LOCAL_BANNER, UI_INSTALL_HINT

console = Console()
log = logging.getLogger("medparse.ui")


class UiExtraMissing(RuntimeError):
    """``medparse[ui]`` is not installed."""


def is_loopback(host: str) -> bool:
    """True for localhost and loopback addresses."""

    value = host.strip().lower()
    if value in {"localhost", "127.0.0.1", "::1", "[::1]"}:
        return True
    literal = value[1:-1] if value.startswith("[") and value.endswith("]") else value
    try:
        return ipaddress.ip_address(literal).is_loopback
    except ValueError:
        return False


def browser_url(host: str, port: int) -> str:
    """URL to open. Wildcard binds are opened on the loopback address."""

    shown = host.strip()
    if shown in {"0.0.0.0", "::", "[::]"}:
        shown = "127.0.0.1"
    elif ":" in shown and not shown.startswith("["):
        shown = f"[{shown}]"
    return f"http://{shown}:{port}/"


def load_runtime():
    """Import the web stack and build the app.

    A missing extra becomes :class:`UiExtraMissing` with the install command.
    """

    import importlib

    try:
        importlib.import_module("fastapi")
        uvicorn = importlib.import_module("uvicorn")
        server = importlib.import_module("medparse.ui.server")
        app = server.create_app()
    except ImportError as exc:
        raise UiExtraMissing(UI_INSTALL_HINT) from exc
    except RuntimeError as exc:
        if "multipart" in str(exc).lower():
            raise UiExtraMissing(UI_INSTALL_HINT) from exc
        raise
    return uvicorn, app


def serve(*, host: str = "127.0.0.1", port: int = 8000, open_browser: bool = True) -> None:
    """Bind the UI. The default host is loopback."""

    uvicorn, app = load_runtime()
    if not is_loopback(host):
        _warn_exposed(host)
    url = browser_url(host, port)
    console.print(f"[bold]medparse {__version__}[/bold]  {url}")
    console.print(LOCAL_BANNER)
    if open_browser:
        _schedule_browser(url)
    uvicorn.run(app, host=host, port=int(port), log_level="info")


def _warn_exposed(host: str) -> None:
    message = (
        f"Binding to {host}, which is not a loopback address. "
        "medparse ui is meant to stay on this machine at 127.0.0.1. "
        "Anyone who can reach this host can open files you parse here."
    )
    console.print(f"[yellow]Warning:[/yellow] {message}")
    log.warning(message)


def _schedule_browser(url: str) -> None:
    timer = threading.Timer(0.4, webbrowser.open, args=[url])
    timer.daemon = True
    timer.start()
