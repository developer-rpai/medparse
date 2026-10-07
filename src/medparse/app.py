# SPDX-License-Identifier: Apache-2.0
"""Streamlit review desk. Run with ``medparse-app`` or ``streamlit run``."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path


def main() -> None:
    """Console script. Launches Streamlit on an uncommon local port."""

    try:
        from streamlit.web import cli as stcli
    except ImportError as exc:  # pragma: no cover
        raise SystemExit("Install the app extra: pip install 'medparse[app]'.") from exc
    script = str(Path(__file__).resolve())
    sys.argv = [
        "streamlit",
        "run",
        script,
        "--server.port=8731",
        "--server.address=127.0.0.1",
        "--server.headless=true",
        "--browser.gatherUsageStats=false",
    ]
    raise SystemExit(stcli.main())


def _render() -> None:
    import streamlit as st

    from medparse import __version__
    from medparse.about import DISCLAIMER
    from medparse.analytics import range_positions
    from medparse.parse import parse

    st.set_page_config(page_title="medparse", layout="wide")
    st.markdown(_CSS, unsafe_allow_html=True)
    st.markdown(
        f'<div class="mp-banner"><strong>medparse {__version__}</strong><p>{DISCLAIMER}</p></div>',
        unsafe_allow_html=True,
    )

    with st.sidebar:
        st.markdown("### Source")
        st.caption("Rules extractor only in this demo, so the page stays on this machine.")
        uploaded = st.file_uploader("PDF or image", type=["pdf", "png", "jpg", "jpeg", "tif", "tiff"])
        samples = _sample_files()
        choice = st.selectbox(
            "Bundled synthetic sample",
            ["(none)"] + [str(path) for path in samples],
            format_func=lambda value: value if value == "(none)" else Path(value).name,
        )
        generate = st.button("Generate a synthetic chart", type="primary")
        st.markdown("### What v0.1 will not do")
        st.caption(
            "It will not read handwriting, DICOM pixels, or a hospital interface. "
            "ECG digitization is experimental. The LOINC table is a starter list, "
            "and bare LDL maps to the direct-assay code 2089-1."
        )

    target: Path | None = None
    if generate:
        from medparse.synthetic import render_corpus

        folder = Path(tempfile.mkdtemp(prefix="medparse-demo-"))
        render_corpus(folder, noisy=False, seed=7)
        target = next((folder / "digital").glob("*.pdf"))
        st.session_state["generated"] = str(target)
    elif st.session_state.get("generated") and not uploaded and choice == "(none)":
        target = Path(st.session_state["generated"])
    if uploaded is not None:
        suffix = Path(uploaded.name).suffix or ".pdf"
        temporary = Path(tempfile.mkdtemp(prefix="medparse-upload-")) / f"upload{suffix}"
        temporary.write_bytes(uploaded.getvalue())
        target = temporary
    elif choice != "(none)":
        target = Path(choice)

    if target is None:
        st.markdown(
            """
            ### Nothing loaded yet

            Generate a synthetic chart to walk a lab report from a PDF into a
            FHIR bundle, a readable summary, and a chart of where each result
            sits in its reference range. You can also upload a file you are
            allowed to process. This demo does not call an LLM.
            """
        )
        return

    with st.spinner("Reading the document…"):
        document = parse(target)
    patient = document.patient
    abnormal = sum(1 for item in document.observations if item.flag in {"H", "L", "HH", "LL", "A"})
    st.markdown(f"## {patient.display_name}")
    meta = " · ".join(
        part
        for part in [
            document.document_type.replace("_", " "),
            f"MRN {patient.mrn}" if patient.mrn else "",
            f"DOB {patient.birth_date}" if patient.birth_date else "",
            patient.gender,
            document.effective or "",
        ]
        if part
    )
    st.caption(meta)
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Observations", len(document.observations))
    c2.metric("Abnormal flags", abnormal)
    c3.metric("Medications", len(document.medications))
    c4.metric("Problems", len(document.conditions))

    summary_col, chart_col = st.columns([1.15, 0.85], gap="large")
    with summary_col:
        st.markdown("### Summary")
        st.markdown(document.to_markdown())
    with chart_col:
        st.markdown("### Reference range")
        frame = range_positions([document])
        plotted = frame.dropna(subset=["position"]) if not frame.empty else frame
        if plotted.empty:
            st.info("No numeric labs with a reference range on this document.")
        else:
            _range_chart(plotted)
        if not frame.empty:
            st.dataframe(
                frame[["analyte", "value", "unit", "flag"]],
                hide_index=True,
                width="stretch",
            )

    flat_tab, fhir_tab, text_tab = st.tabs(["Flat JSON", "FHIR bundle", "Page text"])
    flat = document.to_json()
    fhir = document.to_fhir()
    with flat_tab:
        st.download_button("Download JSON", json_dumps(flat), file_name="medparse.json")
        st.json(flat, expanded=False)
    with fhir_tab:
        st.download_button(
            "Download FHIR",
            json_dumps(fhir),
            file_name="medparse.fhir.json",
        )
        st.json(fhir, expanded=False)
    with text_tab:
        for page in document.pages:
            st.markdown(f"**Page {page.page}**")
            st.text(page.text or "(no text)")
    if document.warnings:
        with st.expander("Extractor warnings"):
            for warning in document.warnings:
                st.write(warning)


def _range_chart(frame) -> None:
    import streamlit as st

    try:
        import plotly.graph_objects as go
    except ImportError:  # pragma: no cover
        st.bar_chart(frame.set_index("analyte")["position"])
        return
    colors = {
        "H": "#8d2f2f",
        "HH": "#8d2f2f",
        "L": "#1e4d7b",
        "LL": "#1e4d7b",
        "N": "#0b3d36",
        "A": "#8a5a12",
        "": "#1c2420",
    }
    figure = go.Figure()
    figure.add_vrect(x0=0, x1=1, fillcolor="#d5ebe4", line_width=0)
    figure.add_vline(x=0, line_color="#7d9e96", line_width=1)
    figure.add_vline(x=1, line_color="#7d9e96", line_width=1)
    flags = ["" if flag is None else str(flag) for flag in frame["flag"].tolist()]
    low = min(-0.15, float(frame["position"].min()) - 0.1)
    high = max(1.35, float(frame["position"].max()) + 0.15)
    figure.add_trace(
        go.Scatter(
            x=frame["position"],
            y=frame["analyte"],
            mode="markers",
            marker={
                "size": 22,
                "symbol": "circle",
                "color": [colors.get(flag, "#1c2420") for flag in flags],
                "line": {"width": 2, "color": "#fffdf8"},
            },
            text=[
                f"{row.analyte}: {row.value} {row.unit or ''} ({row.flag or 'no flag'})"
                for row in frame.itertuples()
            ],
            hovertemplate="%{text}<extra></extra>",
        )
    )
    figure.update_layout(
        height=max(280, 36 * len(frame) + 80),
        margin={"l": 10, "r": 10, "t": 10, "b": 40},
        xaxis_title="0 = lower bound, 1 = upper bound",
        paper_bgcolor="#fffdf8",
        plot_bgcolor="#fffdf8",
        xaxis={"range": [low, high], "zeroline": False},
    )
    st.plotly_chart(figure, width="stretch")


def _sample_files() -> list[Path]:
    roots = []
    env = Path.cwd() / "samples"
    packaged = Path(__file__).resolve().parents[2] / "samples"
    for root in (env, packaged):
        if root.is_dir() and root not in roots:
            roots.append(root)
    found: list[Path] = []
    for root in roots:
        digital = root / "digital"
        scan = root / "scans"
        folder = digital if digital.is_dir() else root
        found.extend(sorted(folder.glob("*.pdf"))[:8])
        if scan.is_dir():
            found.extend(sorted(scan.glob("*.png"))[:4])
    # de-duplicate by name, keep first
    seen: set[str] = set()
    unique: list[Path] = []
    for path in found:
        if path.name in seen:
            continue
        seen.add(path.name)
        unique.append(path)
    return unique


def json_dumps(payload: dict) -> str:
    import json

    return json.dumps(payload, indent=2)


_CSS = """
<style>
  .stApp { background: #f4f0e6; }
  .mp-banner {
    background: #1c2420; color: #f4f0e6; border-radius: 14px;
    padding: 14px 18px; margin-bottom: 12px;
  }
  .mp-banner p { margin: 6px 0 0; color: #d9d3c5; font-size: 13px; }
  div[data-testid="stMetric"] {
    background: #fffdf8; border: 1px solid #e3dccb; border-radius: 12px; padding: 8px 12px;
  }
</style>
"""


if __name__ == "__main__":
    _render()
