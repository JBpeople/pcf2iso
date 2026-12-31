"""Regression tests for the opt-in, metadata-only drawing map."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

from pcf import (
    Callout, ComponentPosition, RenderOptions, RenderResult, WeldPosition,
    build_drawing_map, load, parse_document, render_pdf, save, write_drawing_map,
)

REPO = Path(__file__).resolve().parents[1]
DEMO = REPO / "examples" / "simple_spool" / "demo_spool.pcf"


def test_local_metadata_preserves_identity_and_missing_anchors(tmp_path):
    doc = parse_document("UNITS-CO-ORDS MM\nUNITS-BORE INCH\nPIPELINE-REFERENCE L-1\n")
    result = RenderResult(
        pdf_path=Path("line.12.pdf"),
        page_width_mm=431.8,
        page_height_mm=279.4,
        welds=[
            WeldPosition(1, "W01", "BW", "4", 10, 20, 100, 200, 300,
                         "L-1", None, "", uci="WELD-42"),
            WeldPosition(2, "W02", "BW", "4", 11, 21, 100, 200, 301,
                         "L-1", None, ""),
        ],
        dimensions=[],
        cut_pieces=[],
        component_positions=[
            ComponentPosition(0, "L-1", "PIPE", None, "1", None, "PIPE-42",
                              12.3, 45.6, [(0, 0, 0), (100, 0, 0)]),
            ComponentPosition(1, "L-1", "WELD", "WW", None, None, None,
                              None, None, []),
        ],
        callouts=[Callout("1A", "pipe", 10, 15, 12.3, 45.6, True, 0)],
    )
    data = build_drawing_map(result, doc, source_name="line.12.pcf",
                             drawing_number="ISO-1", revision="B")
    assert data["schema_version"] == 1
    assert data["revision"] == "B"
    assert data["page"]["origin"] == "top-left"
    assert data["page"]["number"] == 1
    assert data["model_units"] == doc.units_coords
    assert data["components"][0]["uci"] == "PIPE-42"
    assert data["components"][0]["connection_points"] == [(0, 0, 0), (100, 0, 0)]
    assert data["components"][1]["uci"] is None
    assert data["components"][1]["anchor_x_mm"] is None
    assert data["welds"][0]["uci"] == "WELD-42"
    assert data["welds"][1]["uci"] is None
    assert data["callouts"][0]["component_index"] == 0
    assert result.welds[1].uci == ""  # source result not mutated
    path = write_drawing_map(data, tmp_path / "line.12.drawing-map.json")
    read = json.loads(path.read_text(encoding="utf-8"))
    assert read["pdf_file"] == "line.12.pdf"
    assert read["components"][0]["anchor_y_mm"] == 45.6


def test_render_map_tracks_actual_components_and_cut_piece_labels(tmp_path):
    pytest.importorskip("fpdf")
    doc = load(DEMO)
    pipe = next(c for c in doc.real_components() if c.type == "PIPE")
    pipe.set("UNIQUE-COMPONENT-IDENTIFIER", "PIPE-REAL-101")
    result = render_pdf(doc, tmp_path / "direct.pdf",
                        RenderOptions(group_cuts_by_length=True))
    data = build_drawing_map(result, doc, source_name=DEMO.name,
                             drawing_number="ISO-123")
    assert len(data["components"]) == len(doc.real_components())
    mapped = next(c for c in data["components"] if c["uci"] == "PIPE-REAL-101")
    assert 0 < mapped["anchor_x_mm"] < result.page_width_mm
    assert 0 < mapped["anchor_y_mm"] < result.page_height_mm
    assert mapped["connection_points"] == [p.xyz for p in pipe.connection_points()]
    assert [(w["x_mm"], w["y_mm"]) for w in data["welds"]] == [
        (w.x_mm, w.y_mm) for w in result.welds
    ]
    cut = next(c for c in data["cut_pieces"] if c["uci"] == "PIPE-REAL-101")
    assert cut["component_index"] == mapped["component_index"]
    label = next(c for c in data["callouts"]
                 if c["component_index"] == mapped["component_index"])
    assert label["kind"] == "pipe"
    assert label["item"] == cut["drawing_label"]
    for callout in data["callouts"]:
        assert 0 <= callout["component_index"] < len(data["components"])


def test_cli_opt_in_leaves_existing_artifacts_unchanged(tmp_path):
    pytest.importorskip("fpdf")
    doc = load(DEMO)
    source = save(doc, tmp_path / "line.12.pcf")
    common = [sys.executable, str(REPO / "scripts" / "render_iso.py"),
              str(source), "--drawing-no", "ISO-123", "--revision", "2",
              "--no-continuations"]
    baseline = tmp_path / "baseline"
    exported = tmp_path / "export"
    subprocess.run(common + ["--out-dir", str(baseline)], check=True)
    subprocess.run(common + ["--out-dir", str(exported), "--drawing-map"], check=True)
    name = "line.12.drawing-map.json"
    assert not (baseline / name).exists()
    data = json.loads((exported / name).read_text(encoding="utf-8"))
    assert data["drawing_number"] == "ISO-123"
    assert data["revision"] == "2"
    assert data["source_name"] == "line.12.pcf"
    for suffix in ("_welds.csv", "_bom.csv", "_cuts.csv", ".dims.json"):
        path = "line.12" + suffix
        assert (baseline / path).read_bytes() == (exported / path).read_bytes()
    with (exported / "line.12_welds.csv").open(newline="", encoding="utf-8") as stream:
        csv_welds = list(csv.DictReader(stream))
    assert [(w["x_mm"], w["y_mm"]) for w in data["welds"]] == [
        (float(w["x_mm"]), float(w["y_mm"])) for w in csv_welds
    ]
    assert len(data["components"]) == len(doc.real_components())
    assert (exported / "line.12.pdf").is_file()
