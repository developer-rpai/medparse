# SPDX-License-Identifier: Apache-2.0
"""Tidy tables, DuckDB, cohort stats, and charts for many parsed documents."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from medparse.parse import parse
from medparse.types import ParsedDocument

_SOURCE_SUFFIXES = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
_COLORS = {
    "H": "#8d2f2f",
    "HH": "#8d2f2f",
    "L": "#1e4d7b",
    "LL": "#1e4d7b",
    "A": "#8a5a12",
    "N": "#2c6e49",
    "": "#5c675f",
}


# Explicit schemas make empty and sparse extracts queryable with the same types
# as populated extracts. Pandas otherwise infers no columns for an empty list,
# or an arbitrary type for a column whose values are all missing.
_DOCUMENT_SCHEMA = dict.fromkeys(
    ("document_id", "source_path", "document_type", "effective", "mrn", "family", "given"),
    "string",
)
_FRAME_SCHEMAS = {
    "patients": dict.fromkeys(("mrn", "family", "given", "birth_date", "gender"), "string"),
    "observations": {
        **_DOCUMENT_SCHEMA,
        "analyte": "string",
        "loinc": "string",
        "value": "float64",
        "unit": "string",
        "ucum": "string",
        "value_si": "float64",
        "unit_si": "string",
        "reference_low": "float64",
        "reference_high": "float64",
        "flag": "string",
        "category": "string",
        "confidence": "float64",
        "page": "int64",
    },
    "medications": {
        **_DOCUMENT_SCHEMA,
        "name": "string",
        "rxnorm": "string",
        "dose": "float64",
        "dose_unit": "string",
        "route": "string",
        "frequency": "string",
        "frequency_per_day": "float64",
    },
    "conditions": {**_DOCUMENT_SCHEMA, "text": "string"},
}
# Only these paths are managed by analyze. Don't exclude an entire output
# subtree: it may also hold valid input records or unrelated user files.
_CHARTS = (
    "charts/abnormal_flags.png",
    "charts/lab_trends.png",
    "charts/medication_timeline.png",
)
_OUTPUT_PATHS = ("cohort_stats.json", *_CHARTS)


def load_documents(path: str | Path, *, output_dir: str | Path | None = None) -> list[ParsedDocument]:
    """Parse every supported file under ``path``, or load flat ``*.json`` exports.

    Ground-truth files named ``*.gt.json`` are skipped. Waveform CSV is skipped;
    use the ECG commands for those. When analyzing recursively into a specified
    output directory, skip only the generated JSON summary and chart paths.
    """

    root = Path(path)
    files = [root] if root.is_file() else sorted(item for item in root.rglob("*") if item.is_file())
    generated = set()
    if root.is_dir() and output_dir is not None:
        generated = {(Path(output_dir) / name).resolve() for name in _OUTPUT_PATHS}
    documents: list[ParsedDocument] = []
    for file in files:
        if generated and file.resolve() in generated:
            continue
        name = file.name.lower()
        if name.endswith(".gt.json") or name == "manifest.json":
            continue
        if file.suffix.lower() in _SOURCE_SUFFIXES:
            documents.append(parse(file))
            continue
        if file.suffix.lower() == ".json":
            documents.append(ParsedDocument.model_validate_json(file.read_text(encoding="utf-8")))
    return documents


def records_to_frames(documents: list[ParsedDocument]) -> dict[str, pd.DataFrame]:
    patients: list[dict] = []
    observations: list[dict] = []
    medications: list[dict] = []
    conditions: list[dict] = []
    seen_patients: set[str] = set()
    for doc in documents:
        patient_key = doc.patient.mrn or doc.document_id
        if patient_key not in seen_patients:
            seen_patients.add(patient_key)
            patients.append(
                {
                    "mrn": doc.patient.mrn,
                    "family": doc.patient.family,
                    "given": " ".join(doc.patient.given),
                    "birth_date": doc.patient.birth_date,
                    "gender": doc.patient.gender,
                }
            )
        base = {
            "document_id": doc.document_id,
            "source_path": doc.source_path,
            "document_type": doc.document_type,
            "effective": doc.effective,
            "mrn": doc.patient.mrn,
            "family": doc.patient.family,
            "given": " ".join(doc.patient.given),
        }
        for obs in doc.observations:
            observations.append(
                {
                    **base,
                    "analyte": obs.name,
                    "loinc": obs.loinc,
                    "value": obs.value,
                    "unit": obs.unit,
                    "ucum": obs.ucum,
                    "value_si": obs.value_si,
                    "unit_si": obs.unit_si,
                    "reference_low": obs.reference_low,
                    "reference_high": obs.reference_high,
                    "flag": obs.flag,
                    "category": obs.category,
                    "confidence": obs.confidence,
                    "page": obs.provenance.page,
                }
            )
        for med in doc.medications:
            medications.append(
                {
                    **base,
                    "name": med.name,
                    "rxnorm": med.rxnorm,
                    "dose": med.dose,
                    "dose_unit": med.dose_unit,
                    "route": med.route,
                    "frequency": med.frequency,
                    "frequency_per_day": med.frequency_per_day,
                }
            )
        for condition in doc.conditions:
            conditions.append({**base, "text": condition.text})
    records = {
        "patients": patients,
        "observations": observations,
        "medications": medications,
        "conditions": conditions,
    }
    return {
        name: pd.DataFrame(records[name], columns=list(schema)).astype(schema)
        for name, schema in _FRAME_SCHEMAS.items()
    }


def to_duckdb(frames: dict[str, pd.DataFrame], path: str | Path | None = None):
    """Create patients, observations, medications, and conditions tables."""

    import duckdb

    target = ":memory:" if path is None else str(path)
    connection = duckdb.connect(target)
    sql_types = {"string": "VARCHAR", "float64": "DOUBLE", "int64": "BIGINT"}
    try:
        for name, frame in frames.items():
            schema = _FRAME_SCHEMAS.get(name, {})
            # Older versions of DuckDB may infer INTEGER for an entirely null
            # pandas string column. Explicit casts make the SQL schema stable.
            columns = []
            for column in frame.columns:
                identifier = _sql_identifier(column)
                dtype = schema.get(column)
                columns.append(
                    f"CAST({identifier} AS {sql_types[dtype]}) AS {identifier}" if dtype else identifier
                )
            projection = ", ".join(columns)
            source = f"{name}_df"
            connection.register(source, frame)
            connection.execute(
                f"CREATE OR REPLACE TABLE {_sql_identifier(name)} AS "
                f"SELECT {projection} FROM {_sql_identifier(source)}"
            )
            connection.unregister(source)
    except Exception:
        connection.close()
        raise
    return connection


def _sql_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def lab_trends(observations: pd.DataFrame, mrn: str, analyte: str) -> pd.DataFrame:
    if observations.empty:
        return observations
    subset = observations[(observations["mrn"] == mrn) & (observations["analyte"] == analyte)].copy()
    return subset.sort_values("effective")


def abnormal_summary(observations: pd.DataFrame) -> pd.DataFrame:
    if observations.empty:
        return pd.DataFrame(columns=["analyte", "n", "n_abnormal", "abnormal_rate"])
    frame = observations.copy()
    frame["abnormal"] = frame["flag"].isin(["H", "L", "HH", "LL", "A"])
    grouped = (
        frame.groupby("analyte", dropna=False)
        .agg(n=("value", "size"), n_abnormal=("abnormal", "sum"))
        .reset_index()
    )
    grouped["abnormal_rate"] = grouped["n_abnormal"] / grouped["n"]
    return grouped.sort_values(["n_abnormal", "n"], ascending=False)


def medication_timeline(medications: pd.DataFrame) -> pd.DataFrame:
    """Mentions of a medication on document dates. This is not a start/stop interval."""

    if medications.empty:
        return medications
    frame = medications.copy()
    return frame.sort_values(["name", "effective"])


def cohort_stats(frames: dict[str, pd.DataFrame]) -> dict:
    observations = frames["observations"]
    medications = frames["medications"]
    conditions = frames["conditions"]
    patients = frames["patients"]
    abnormal = 0
    if not observations.empty:
        abnormal = int(observations["flag"].isin(["H", "L", "HH", "LL", "A"]).sum())
    n_obs = int(len(observations))
    return {
        "n_patients": int(patients["mrn"].nunique()) if not patients.empty else 0,
        "n_documents": int(observations["document_id"].nunique())
        if not observations.empty
        else int(len(patients)),
        "n_observations": n_obs,
        "n_abnormal": abnormal,
        "abnormal_rate": (abnormal / n_obs) if n_obs else 0.0,
        "top_conditions": _topk(conditions, "text") if not conditions.empty else [],
        "top_medications": _topk(medications, "name") if not medications.empty else [],
        "analytes": abnormal_summary(observations).head(12).to_dict(orient="records")
        if not observations.empty
        else [],
    }


def range_positions(documents: list[ParsedDocument]) -> pd.DataFrame:
    """Where each lab sits relative to its reference interval.

    Two-sided ranges use ``(value - low) / (high - low)`` so 0 and 1 are the bounds.
    An upper bound only (``<100``) uses ``value / high``.
    """

    rows = []
    for doc in documents:
        for obs in doc.observations:
            if obs.category != "laboratory" or obs.value is None:
                continue
            position = None
            if obs.reference_low is not None and obs.reference_high is not None:
                span = obs.reference_high - obs.reference_low
                if span:
                    position = (obs.value - obs.reference_low) / span
            elif obs.reference_high is not None and obs.reference_high != 0:
                position = obs.value / obs.reference_high
            elif obs.reference_low is not None and obs.reference_low != 0:
                position = obs.value / obs.reference_low
            rows.append(
                {
                    "mrn": doc.patient.mrn,
                    "analyte": obs.name,
                    "value": obs.value,
                    "unit": obs.unit,
                    "flag": obs.flag,
                    "position": position,
                    "effective": obs.effective,
                }
            )
    return pd.DataFrame(rows)


def write_outputs(frames: dict[str, pd.DataFrame], out_dir: str | Path) -> dict[str, str]:
    """Write CSV, a DuckDB file, parquet via DuckDB, stats, and charts.

    Build the complete output in a temporary directory first. If a parser or
    writer fails, the previous result is left intact. Reserved chart filenames
    from an earlier successful analysis are removed when no longer applicable.
    """
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    previous_run = (target / "cohort_stats.json").is_file() and (target / "cohort.duckdb").is_file()
    with TemporaryDirectory(prefix=".medparse-", dir=target) as temporary:
        stage = Path(temporary)
        staged = _write_outputs(frames, stage)
        written = {}
        for name, raw_path in staged.items():
            source = Path(raw_path)
            destination = target / source.relative_to(stage)
            destination.parent.mkdir(parents=True, exist_ok=True)
            source.replace(destination)
            written[name] = str(destination)
        if previous_run:
            generated = set(written.values())
            for chart in _CHARTS:
                path = target / chart
                if str(path) not in generated and path.is_file():
                    path.unlink()
    return written


def _write_outputs(frames: dict[str, pd.DataFrame], target: Path) -> dict[str, str]:
    import json

    chart_dir = target / "charts"
    chart_dir.mkdir(exist_ok=True)
    written: dict[str, str] = {}
    for name, frame in frames.items():
        csv_path = target / f"{name}.csv"
        frame.to_csv(csv_path, index=False)
        written[name] = str(csv_path)
    stats = cohort_stats(frames)
    stats_path = target / "cohort_stats.json"
    stats_path.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    written["cohort_stats"] = str(stats_path)
    db_path = target / "cohort.duckdb"
    parquet = target / "observations.parquet"
    with to_duckdb(frames, db_path) as connection:
        connection.table("observations").write_parquet(str(parquet))
    written["observations_parquet"] = str(parquet)
    written["duckdb"] = str(db_path)
    flags = plot_abnormal_counts(frames["observations"], chart_dir / "abnormal_flags.png")
    trends = plot_lab_trends(frames["observations"], chart_dir / "lab_trends.png")
    meds = plot_medication_timeline(frames["medications"], chart_dir / "medication_timeline.png")
    if flags:
        written["abnormal_flags"] = str(flags)
    if trends:
        written["lab_trends"] = str(trends)
    if meds:
        written["medication_timeline"] = str(meds)
    summary = target / "cohort_summary.md"
    summary.write_text(_cohort_markdown(stats), encoding="utf-8")
    written["summary"] = str(summary)
    return written


def plot_abnormal_counts(observations: pd.DataFrame, path: str | Path) -> Path | None:
    summary = abnormal_summary(observations)
    summary = summary[summary["n_abnormal"] > 0].head(10)
    if summary.empty:
        return None
    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.barh(summary["analyte"][::-1], summary["n_abnormal"][::-1], color="#8d2f2f")
    ax.set_xlabel("Abnormal results (H/L/HH/LL/A)")
    ax.set_title("Abnormal flags")
    fig.tight_layout()
    fig.savefig(path, dpi=140)
    plt.close(fig)
    return Path(path)


def plot_lab_trends(observations: pd.DataFrame, path: str | Path) -> Path | None:
    if observations.empty:
        return None
    labs = observations[observations["category"] == "laboratory"].dropna(subset=["effective", "value"]).copy()
    if labs.empty:
        return None
    counts = labs.groupby("analyte")["effective"].nunique()
    analytes = [name for name, count in counts.items() if count >= 2][:4]
    if not analytes:
        analytes = list(labs["analyte"].value_counts().head(4).index)
    if not analytes:
        return None
    fig, axes = plt.subplots(len(analytes), 1, figsize=(8, 2.4 * len(analytes)), sharex=False)
    if len(analytes) == 1:
        axes = [axes]
    for ax, analyte in zip(axes, analytes, strict=True):
        subset = labs[labs["analyte"] == analyte]
        for mrn, group in subset.groupby("mrn"):
            ordered = group.sort_values("effective")
            ax.plot(ordered["effective"], ordered["value"], marker="o", label=str(mrn))
        ax.set_title(analyte)
        ax.set_ylabel(subset["unit"].dropna().iloc[0] if subset["unit"].notna().any() else "")
        ax.tick_params(axis="x", labelrotation=30)
        ax.legend(fontsize=8, loc="best")
    fig.tight_layout()
    fig.savefig(path, dpi=140)
    plt.close(fig)
    return Path(path)


def plot_medication_timeline(medications: pd.DataFrame, path: str | Path) -> Path | None:
    if medications.empty:
        return None
    frame = medications.dropna(subset=["effective"]).copy()
    if frame.empty:
        return None
    frame["label"] = frame["name"] + " · " + frame["mrn"].fillna("")
    labels = list(dict.fromkeys(frame["label"]))[:12]
    fig, ax = plt.subplots(figsize=(8, 4.5))
    for index, label in enumerate(labels):
        subset = frame[frame["label"] == label]
        ax.scatter(subset["effective"], [index] * len(subset), s=40, color="#0e6b66")
    ax.set_yticks(range(len(labels)))
    ax.set_yticklabels(labels, fontsize=8)
    ax.set_title("Medication mentions by document date")
    ax.tick_params(axis="x", labelrotation=30)
    fig.tight_layout()
    fig.savefig(path, dpi=140)
    plt.close(fig)
    return Path(path)


def _topk(frame: pd.DataFrame, column: str, n: int = 8) -> list[dict]:
    counts = frame[column].value_counts().head(n)
    return [{"name": str(index), "n": int(value)} for index, value in counts.items()]


def _cohort_markdown(stats: dict) -> str:
    lines = [
        "# Cohort summary",
        "",
        "Synthetic or locally authorized records only. medparse is not a medical device.",
        "",
        f"- Patients: {stats['n_patients']}",
        f"- Documents with observations: {stats['n_documents']}",
        f"- Observations: {stats['n_observations']}",
        f"- Abnormal flags: {stats['n_abnormal']} ({stats['abnormal_rate']:.1%})",
        "",
        "## Conditions",
        "",
    ]
    if stats["top_conditions"]:
        lines += [f"- {item['name']} ({item['n']})" for item in stats["top_conditions"]]
    else:
        lines.append("- None extracted.")
    lines += ["", "## Medications", ""]
    if stats["top_medications"]:
        lines += [f"- {item['name']} ({item['n']})" for item in stats["top_medications"]]
    else:
        lines.append("- None extracted.")
    lines.append("")
    return "\n".join(lines)
