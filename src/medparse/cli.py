# SPDX-License-Identifier: Apache-2.0
"""Command line interface."""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from medparse import __version__
from medparse.about import DISCLAIMER
from medparse.errors import MedparseError

app = typer.Typer(
    no_args_is_help=True,
    help="Parse clinical documents locally. Not a medical device. Synthetic data preferred.",
)
console = Console()
_FORMATS = {"fhir", "json", "md", "html", "markdown"}


def cli() -> None:
    app()


@app.callback()
def _main() -> None:
    """medparse {version}. {disclaimer}"""


_main.__doc__ = f"medparse {__version__}. {DISCLAIMER}"


@app.command("parse")
def parse_cmd(
    path: Path = typer.Argument(..., exists=True, readable=True, help="File or directory."),
    fmt: str = typer.Option("json", "--format", "-f", help="fhir, json, md, or html."),
    out: Path | None = typer.Option(None, "--out", "-o", help="File or directory."),
    ocr: str = typer.Option("auto", "--ocr", help="auto, off, force, or an engine name."),
    extractor: str = typer.Option("rules", "--extractor", help="rules or llm."),
    llm_base_url: str | None = typer.Option(None, "--llm-base-url"),
    llm_model: str | None = typer.Option(None, "--llm-model"),
    llm_api_key: str | None = typer.Option(None, "--llm-api-key", envvar="MEDPARSE_LLM_API_KEY"),
    date_order: str = typer.Option(
        "MDY",
        "--date-order",
        help="MDY (default) or DMY for numeric dates such as 04/02/1978.",
    ),
) -> None:
    """Parse a document or a directory into FHIR, flat JSON, Markdown, or HTML."""

    from medparse.errors import ExtractionError
    from medparse.extract.rules import normalize_date_order
    from medparse.parse import parse

    try:
        date_order = normalize_date_order(date_order)
    except ExtractionError as exc:
        raise typer.BadParameter(str(exc)) from exc
    kind = "md" if fmt.lower() == "markdown" else fmt.lower()
    if kind not in {"fhir", "json", "md", "html"}:
        raise typer.BadParameter("format must be fhir, json, md, or html")
    sources = _sources(path)
    if not sources:
        raise typer.BadParameter(f"No PDF or image files under {path}")
    if out is not None and _is_file_target(out) and len(sources) > 1:
        raise typer.BadParameter("Pass a directory to --out when parsing more than one file.")
    failures = 0
    for source in sources:
        try:
            document = parse(
                source,
                ocr=ocr,
                extractor=extractor,
                llm_base_url=llm_base_url,
                llm_model=llm_model,
                llm_api_key=llm_api_key,
                date_order=date_order,
            )
        except MedparseError as exc:
            failures += 1
            console.print(f"[red]{source.name}[/red]: {exc}")
            continue
        payload = _render(document, kind)
        destination = _destination(source, out, kind)
        if destination is None:
            console.print(payload)
        else:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(payload if payload.endswith("\n") else payload + "\n", encoding="utf-8")
            console.print(
                f"{source.name} -> {destination} "
                f"({document.document_type}, {len(document.observations)} observations)"
            )
    if failures:
        raise typer.Exit(code=1)


@app.command("analyze")
def analyze_cmd(
    path: Path = typer.Argument(..., exists=True, readable=True),
    out: Path = typer.Option(Path("medparse-out"), "--out", "-o"),
) -> None:
    """Load a directory of documents into tables, DuckDB, and charts."""

    from medparse.analytics import load_documents, records_to_frames, write_outputs

    if path.resolve() == out.resolve():
        raise typer.BadParameter("Input and output must be different paths")
    documents = load_documents(path, output_dir=out)
    if not documents:
        raise typer.BadParameter(f"No documents found under {path}")
    frames = records_to_frames(documents)
    written = write_outputs(frames, out)
    table = Table(title=f"Analyzed {len(documents)} documents")
    table.add_column("Output")
    table.add_column("Path")
    for name, target in written.items():
        table.add_row(name, target)
    console.print(table)


@app.command("ecg")
def ecg_cmd(
    path: Path = typer.Argument(..., exists=True, readable=True, help="Image, CSV, or WFDB header."),
    out: Path | None = typer.Option(None, "--out", "-o", help="Directory for features, plot, and CSV."),
    fs: float | None = typer.Option(None, "--fs", help="Sampling rate, if the file does not say."),
    method: str = typer.Option("builtin", "--method", help="builtin, neurokit2, or auto."),
) -> None:
    """Digitize an ECG printout or load a waveform, then write HR and HRV features."""

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from medparse.ecg import compute_features, digitize_image, features_to_row, load_waveform

    suffix = path.suffix.lower()
    experimental = False
    notes: list[str] = []
    if suffix in {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}:
        digitized = digitize_image(path)
        signal = digitized.as_array()
        sampling_rate = digitized.sampling_rate
        experimental = True
        notes.extend(digitized.notes)
    else:
        signal, sampling_rate = load_waveform(path, sampling_rate=fs)
    features = compute_features(
        signal,
        sampling_rate,
        method=method,
        experimental_trace=experimental,
    )
    features.notes = notes + features.notes
    row = features_to_row(features, source=str(path))
    console.print_json(json.dumps(features.model_dump()))
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        (out / "features.json").write_text(
            json.dumps(features.model_dump(), indent=2) + "\n", encoding="utf-8"
        )
        import pandas as pd

        pd.DataFrame([row]).to_csv(out / "features.csv", index=False)
        fig, ax = plt.subplots(figsize=(8, 3))
        time = [index / sampling_rate for index in range(len(signal))]
        ax.plot(time, signal, color="#1c2420", linewidth=1)
        if features.qrs_peaks:
            ax.scatter(
                [time[index] for index in features.qrs_peaks],
                [signal[index] for index in features.qrs_peaks],
                color="#8d2f2f",
                s=18,
                zorder=3,
            )
        ax.set_xlabel("seconds")
        ax.set_ylabel("mV")
        title = "Digitized ECG (experimental)" if experimental else "ECG waveform"
        ax.set_title(title)
        fig.tight_layout()
        fig.savefig(out / "trace.png", dpi=140)
        plt.close(fig)
        console.print(f"Wrote {out}")


@app.command("generate")
def generate_cmd(
    out: Path = typer.Option(Path("samples"), "--out", "-o"),
    seed: int = typer.Option(7, "--seed"),
    noisy: bool = typer.Option(True, "--noisy/--no-noisy"),
) -> None:
    """Render the bundled synthetic cohort to PDF, PNG, ECG CSV, and ground truth."""

    from medparse.synthetic import render_corpus

    written = render_corpus(out, noisy=noisy, seed=seed)
    console.print(f"Wrote {len(written)} files under {out}")


@app.command("ui")
def ui_cmd(
    host: str = typer.Option("127.0.0.1", "--host", help="Bind address. Defaults to loopback."),
    port: int = typer.Option(8000, "--port", min=1, max=65535, help="Port. Defaults to 8000."),
    no_browser: bool = typer.Option(False, "--no-browser", help="Do not open a browser tab."),
) -> None:
    """Open a local web UI. Files stay on this machine and are not uploaded."""

    from medparse.ui.launch import UiExtraMissing, serve

    try:
        serve(host=host, port=port, open_browser=not no_browser)
    except UiExtraMissing as exc:
        # markup=False so the extra name medparse[ui] is not read as a style tag.
        console.print(str(exc), style="red", markup=False)
        raise typer.Exit(code=1) from exc


@app.command("benchmark")
def benchmark_cmd(
    path: Path = typer.Argument(Path("samples"), exists=True),
    out: Path | None = typer.Option(None, "--out", "-o"),
) -> None:
    """Score parsed fields against sibling ``*.gt.json`` files."""

    from medparse.benchmark import run_benchmark

    report = run_benchmark(path)
    table = Table(title="Field-level benchmark")
    table.add_column("Suite")
    table.add_column("Docs", justify="right")
    table.add_column("Precision", justify="right")
    table.add_column("Recall", justify="right")
    table.add_column("F1", justify="right")
    for name, suite in report["suites"].items():
        table.add_row(
            name,
            str(suite["n_documents"]),
            f"{suite['precision']:.3f}",
            f"{suite['recall']:.3f}",
            f"{suite['f1']:.3f}",
        )
    overall = report["overall"]
    table.add_row(
        "overall",
        "",
        f"{overall['precision']:.3f}",
        f"{overall['recall']:.3f}",
        f"{overall['f1']:.3f}",
    )
    console.print(table)
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        console.print(f"Wrote {out}")


def _sources(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    suffixes = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
    return sorted(
        item
        for item in path.rglob("*")
        if item.is_file() and item.suffix.lower() in suffixes and not item.name.endswith(".gt.json")
    )


def _is_file_target(path: Path) -> bool:
    if path.exists():
        return path.is_file()
    return path.suffix != ""


def _destination(source: Path, out: Path | None, kind: str) -> Path | None:
    if out is None:
        return None
    extension = {"fhir": ".fhir.json", "json": ".json", "md": ".md", "html": ".html"}[kind]
    if _is_file_target(out):
        return out
    out.mkdir(parents=True, exist_ok=True)
    return out / f"{source.stem}{extension}"


def _render(document, kind: str) -> str:
    if kind == "fhir":
        return json.dumps(document.to_fhir(), indent=2)
    if kind == "json":
        return json.dumps(document.to_json(), indent=2)
    if kind == "html":
        return document.to_html()
    return document.to_markdown()
