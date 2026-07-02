#!/usr/bin/env -S uv run
# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow"]
# ///
"""Verify a rendered swimlane flowchart PNG against its Excalidraw source.

Layer 1 — geometric audit: detects dangling arrows, label/line collisions,
escaped geometry, convention breaches, and prints the as-drawn edge list.
Layer 2 — crop generation: content-aware PNG tiles + per-finding crops +
a manifest of what to verify in each tile.

Usage:
    uv run references/verify_flowchart.py chart.excalidraw [chart.png] \
        --out verify_out [--no-crops] [--tile-px 2200]

Exit codes: 0 = no ERRORs, 1 = ERRORs found, 2 = usage/input problem.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path

# Tunable constants — calibrated against the two reference charts.
EDGE_TOL = 18        # px: endpoint within this of a node boundary = attached
INSIDE_TOL = 25      # px: endpoint deeper inside a node = overshoot
CROSS_TOL = 6        # px: polyline sample deeper inside a node = crossing
SAMPLE_STEP = 8      # px: sampling step along arrow segments
ORPHAN_DIST = 100    # px: flow label farther than this from every arrow
AMBIG_RATIO = 0.6    # d_nearest/d_second above this = ambiguous label
AMBIG_WINDOW = 120   # px: second arrow must be within this to be a rival
LABEL_NEAR = 90      # px: label counts as "attached" to an arrow within this
CHAR_W = 0.60        # monospace glyph width factor × fontSize (fontFamily 3)
TABLE_TOL = 6        # px: slack outside the table before flagging escape
EXPORT_PAD = 10      # excalidraw exportToSvg default padding


@dataclass
class Node:
    el: dict
    shape: str
    text: str
    bbox: tuple


@dataclass
class Arrow:
    el: dict
    pts: list
    dashed: bool


@dataclass
class Label:
    el: dict
    text: str
    bbox: tuple
    kind: str  # flow | phase | lane | furniture


@dataclass
class Chart:
    elements: list
    nodes: list
    arrows: list
    labels: list
    bands: list
    dividers: list
    unclassified: list
    table: tuple
    bbox: tuple


def el_bbox(e: dict) -> tuple:
    return (e.get("x", 0), e.get("y", 0),
            abs(e.get("width", 0)), abs(e.get("height", 0)))


def full_bbox(elements: list) -> tuple:
    """Bounding box using the same rules as the renderer."""
    mnx = mny = float("inf")
    mxx = mxy = float("-inf")
    for e in elements:
        if e.get("isDeleted"):
            continue
        x, y = e.get("x", 0), e.get("y", 0)
        if e.get("type") in ("arrow", "line") and e.get("points"):
            for px, py in e["points"]:
                mnx, mny = min(mnx, x + px), min(mny, y + py)
                mxx, mxy = max(mxx, x + px), max(mxy, y + py)
        else:
            w, h = abs(e.get("width", 0)), abs(e.get("height", 0))
            mnx, mny = min(mnx, x), min(mny, y)
            mxx, mxy = max(mxx, x + w), max(mxy, y + h)
    if mnx == float("inf"):
        return (0, 0, 0, 0)
    return (mnx, mny, mxx - mnx, mxy - mny)


def _union(bboxes: list) -> tuple:
    x0 = min(b[0] for b in bboxes)
    y0 = min(b[1] for b in bboxes)
    x1 = max(b[0] + b[2] for b in bboxes)
    y1 = max(b[1] + b[3] for b in bboxes)
    return (x0, y0, x1 - x0, y1 - y0)


def _inside(cx: float, cy: float, box: tuple, tol: float = 0) -> bool:
    x, y, w, h = box
    return x - tol <= cx <= x + w + tol and y - tol <= cy <= y + h + tol


def load_chart(path) -> Chart:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    els = [e for e in data.get("elements", []) if not e.get("isDeleted")]
    texts = [e for e in els if e.get("type") == "text"]
    bound = {e["containerId"]: e for e in texts if e.get("containerId")}
    shapes = [e for e in els
              if e.get("type") in ("rectangle", "diamond", "ellipse")]
    bands = [e for e in shapes if e.get("type") == "rectangle"
             and e.get("strokeColor") == "transparent"]
    band_ids = {id(b) for b in bands}

    nodes, unclassified = [], []
    for s in shapes:
        if id(s) in band_ids:
            continue
        t = bound.get(s.get("id"))
        if t is not None:
            nodes.append(Node(s, s["type"], t.get("text", ""), el_bbox(s)))
        else:
            unclassified.append(s)

    arrows = [
        Arrow(e,
              [(e.get("x", 0) + p[0], e.get("y", 0) + p[1])
               for p in (e.get("points") or [[0, 0]])],
              e.get("strokeStyle") == "dashed")
        for e in els if e.get("type") == "arrow"
    ]
    dividers = [e for e in els if e.get("type") == "line"]

    table = (_union([el_bbox(b) for b in bands]) if bands
             else full_bbox(els))
    header = min(bands, key=lambda b: b.get("y", 0)) if bands else None
    first_div_x = min((d.get("x", 1e18) for d in dividers), default=None)

    labels = []
    for t in texts:
        if t.get("containerId"):
            continue
        bb = el_bbox(t)
        cx, cy = bb[0] + bb[2] / 2, bb[1] + bb[3] / 2
        if not _inside(cx, cy, table):
            kind = "furniture"          # title, caption, legend
        elif header and _inside(cx, cy, el_bbox(header)):
            kind = "phase"
        elif first_div_x is not None and cx < first_div_x:
            kind = "lane"
        else:
            kind = "flow"
        labels.append(Label(t, t.get("text", ""), bb, kind))

    return Chart(els, nodes, arrows, labels, bands, dividers,
                 unclassified, table, full_bbox(els))
