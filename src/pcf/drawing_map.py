"""Local, vendor-neutral isometric drawing metadata.

Inspired by upstream Zipmap v1.1, but deliberately independent of any
server schema, embedded raster image, or extra dependencies. Coordinates
come from the actual render result; never re-project the PCF.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from .model import PcfDocument
from .render import RenderResult

DRAWING_MAP_VERSION = 1


def build_drawing_map(
    result: RenderResult,
    doc: PcfDocument,
    *,
    source_name: str,
    drawing_number: str,
    revision: str = "",
) -> dict:
    """Build a page-1 map with true PCF UCIs and sheet-local indices.

    A missing UCI stays null. Neither the component index nor weld number
    is a persistent BIM identity. Components with no captured anchor keep
    their model metadata with null page coordinates.
    """
    welds = []
    for weld in result.welds:
        row = asdict(weld)
        row["uci"] = weld.uci or None
        welds.append(row)
    return {
        "schema": "pcf2iso-drawing-map",
        "schema_version": DRAWING_MAP_VERSION,
        "source_name": source_name,
        "drawing_number": drawing_number,
        "revision": revision,
        "pdf_file": result.pdf_path.name,
        "page": {
            "number": 1,
            "width_mm": result.page_width_mm,
            "height_mm": result.page_height_mm,
            "origin": "top-left",
            "x_direction": "right",
            "y_direction": "down",
        },
        "model_units": doc.units_coords,
        "components": [asdict(component) for component in result.component_positions],
        "welds": welds,
        "callouts": [asdict(callout) for callout in result.callouts],
        "bom": [asdict(row) for row in result.bom],
        "cut_pieces": [
            {
                "label": piece.label,
                "drawing_label": (result.drawing_cut_labels or {}).get(
                    piece.comp_index, piece.label),
                "component_index": piece.comp_index,
                "uci": piece.uci or None,
                "pipeline": piece.pipeline,
                "item_code": piece.item_code,
                "nps": piece.nps,
                "raw_length": piece.raw_length,
                "cut_length": piece.cut_length,
                "length_source": piece.length_source,
            }
            for piece in result.cut_pieces
        ],
        "warnings": list(result.warnings),
    }


def write_drawing_map(document: dict, path: str | Path) -> Path:
    """Write UTF-8 local JSON; reject non-JSON numeric values."""
    out = Path(path)
    content = json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content + "\n", encoding="utf-8")
    return out
