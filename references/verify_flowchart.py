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
LABEL_VPAD = 0.25    # fraction of label height inset top+bottom for D2 —
                     # glyphs don't fill the line box, edge grazes are fine
D2_MIN_RUN = 40      # px: a strike-through shorter than this (~5 glyphs at
                     # 13px) stays legible; the hiring reference's "no" tag
                     # sits centered on its own line (24px strike) by design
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


@dataclass
class Finding:
    code: str
    severity: str  # ERROR | WARN | INFO
    message: str
    bbox: tuple    # logical coords, for targeted crops


@dataclass
class Edge:
    arrow: Arrow
    src: Node | None
    dst: Node | None
    labels: list


def signed_dist(pt, node) -> float:
    """Distance from pt to the node's boundary. Negative = inside."""
    x, y = pt
    bx, by, w, h = node.bbox
    cx, cy = bx + w / 2, by + h / 2
    if node.shape == "rectangle":
        dx = max(bx - x, x - bx - w)
        dy = max(by - y, y - by - h)
        if dx <= 0 and dy <= 0:
            return max(dx, dy)
        return math.hypot(max(dx, 0), max(dy, 0))
    nx = (x - cx) / (w / 2 if w else 1)
    ny = (y - cy) / (h / 2 if h else 1)
    m = (abs(nx) + abs(ny)) if node.shape == "diamond" else math.hypot(nx, ny)
    return (m - 1) * min(w, h) / 2


def pt_seg_dist(p, a, b) -> float:
    px, py = p
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def arrow_dist(pt, arrow: Arrow) -> float:
    return min(pt_seg_dist(pt, arrow.pts[i], arrow.pts[i + 1])
               for i in range(len(arrow.pts) - 1)) if len(arrow.pts) > 1 \
        else math.hypot(pt[0] - arrow.pts[0][0], pt[1] - arrow.pts[0][1])


def attach(pt, nodes) -> Node | None:
    """The node whose boundary this endpoint touches, or None."""
    best, best_d = None, float("inf")
    for n in nodes:
        d = signed_dist(pt, n)
        if -INSIDE_TOL <= d <= EDGE_TOL and abs(d) < abs(best_d):
            best, best_d = n, d
    return best


def make_edges(chart: Chart) -> list:
    flow_labels = [l for l in chart.labels if l.kind == "flow"]
    edges = []
    for a in chart.arrows:
        src = attach(a.pts[0], chart.nodes)
        dst = attach(a.pts[-1], chart.nodes)
        near = [l for l in flow_labels
                if arrow_dist((l.bbox[0] + l.bbox[2] / 2,
                               l.bbox[1] + l.bbox[3] / 2), a) <= LABEL_NEAR]
        edges.append(Edge(a, src, dst, near))
    return edges


def _pt_bbox(pt, pad=40):
    return (pt[0] - pad, pt[1] - pad, 2 * pad, 2 * pad)


def check_endpoints(chart: Chart, edges: list) -> list:
    out = []
    for e in edges:
        style = "dashed" if e.arrow.dashed else "solid"
        for which, pt, node in (("start", e.arrow.pts[0], e.src),
                                ("end", e.arrow.pts[-1], e.dst)):
            if node is None:
                d = min((abs(signed_dist(pt, n)) for n in chart.nodes),
                        default=float("inf"))
                out.append(Finding(
                    "D1", "ERROR",
                    f"{style} arrow {which} at ({pt[0]:.0f},{pt[1]:.0f}) "
                    f"touches no node (nearest boundary {d:.0f}px away) — "
                    f"dangling arrowhead or arrow to nowhere",
                    _pt_bbox(pt)))
            else:
                d = signed_dist(pt, node)
                if d < -INSIDE_TOL:
                    out.append(Finding(
                        "D1", "WARN",
                        f"{style} arrow {which} overshoots {-d:.0f}px into "
                        f"node \"{node.text}\"", _pt_bbox(pt)))
    return out


def _rects_overlap(r1, r2, shrink=0.0):
    x1, y1, w1, h1 = r1
    x2, y2, w2, h2 = r2
    return not (x1 + w1 - shrink <= x2 + shrink
                or x2 + w2 - shrink <= x1 + shrink
                or y1 + h1 - shrink <= y2 + shrink
                or y2 + h2 - shrink <= y1 + shrink)


def _seg_run_in_rect(a, b, rect) -> float:
    """Approximate length of segment a-b lying inside rect (sampled)."""
    length = math.hypot(b[0] - a[0], b[1] - a[1])
    if length == 0:
        return 0.0
    # sample along the segment — robust and simple at our scales
    steps = max(2, int(length / SAMPLE_STEP))
    inside = sum(1 for i in range(steps + 1)
                 if _inside(a[0] + (b[0] - a[0]) * i / steps,
                            a[1] + (b[1] - a[1]) * i / steps, rect))
    return length * inside / (steps + 1)


def _label_arrow_dist(l: Label, a: Arrow) -> float:
    """Distance from the label's text box (corners + center) to the arrow.

    Center distance overstates separation for wide labels that hug their
    line — e.g. the template's "loop back" annotation beside a long
    vertical loop segment — and made D3 flag legitimate placements.
    """
    x, y, w, h = l.bbox
    pts = [(x, y), (x + w, y), (x, y + h), (x + w, y + h),
           (x + w / 2, y + h / 2)]
    return min(arrow_dist(p, a) for p in pts)


def check_label_collisions(chart: Chart) -> list:
    out = []
    flow = [l for l in chart.labels if l.kind == "flow"]
    for l in flow:
        lb = (l.bbox[0] + 2, l.bbox[1] + 2,
              max(l.bbox[2] - 4, 1), max(l.bbox[3] - 4, 1))
        # D2: an arrow polyline striking through enough of the text to bury
        # it. Glyphs don't fill the text box vertically (line-height
        # padding), so inset LABEL_VPAD of the height per side; and a short
        # strike stays legible — the hiring reference's "no" tag has its own
        # line 1px from the box center yet renders fine, so length (not
        # depth) is what separates "on the line" from "buried".
        vin = l.bbox[3] * LABEL_VPAD
        d2box = (l.bbox[0] + 2, l.bbox[1] + vin,
                 max(l.bbox[2] - 4, 1), max(l.bbox[3] - 2 * vin, 1))
        for a in chart.arrows:
            run = sum(_seg_run_in_rect(a.pts[i], a.pts[i + 1], d2box)
                      for i in range(len(a.pts) - 1))
            if run > D2_MIN_RUN:
                out.append(Finding(
                    "D2", "ERROR",
                    f"label \"{l.text}\" is crossed by an arrow line for "
                    f"~{run:.0f}px — illegible", l.bbox))
                break
        # D14: label sitting on a node
        cx, cy = l.bbox[0] + l.bbox[2] / 2, l.bbox[1] + l.bbox[3] / 2
        for n in chart.nodes:
            corners = [(lb[0], lb[1]), (lb[0] + lb[2], lb[1]),
                       (lb[0], lb[1] + lb[3]), (lb[0] + lb[2], lb[1] + lb[3]),
                       (cx, cy)]
            if any(signed_dist(p, n) < -2 for p in corners):
                out.append(Finding(
                    "D14", "ERROR",
                    f"label \"{l.text}\" overlaps node \"{n.text}\"",
                    l.bbox))
                break
        # D3: orphan / ambiguous attachment
        dists = sorted(_label_arrow_dist(l, a) for a in chart.arrows)
        if not dists or dists[0] > ORPHAN_DIST:
            out.append(Finding(
                "D3", "WARN",
                (f"label \"{l.text}\" is {dists[0]:.0f}px from the nearest "
                 f"arrow — orphaned") if dists else
                f"label \"{l.text}\" has no arrows to attach to",
                l.bbox))
        elif (len(dists) > 1 and dists[1] <= AMBIG_WINDOW
              and dists[0] / max(dists[1], 1e-9) > AMBIG_RATIO):
            out.append(Finding(
                "D3", "WARN",
                f"label \"{l.text}\" is ambiguous — {dists[0]:.0f}px vs "
                f"{dists[1]:.0f}px from two arrows", l.bbox))
    return out


def check_arrow_crossings(chart: Chart, edges: list) -> list:
    out = []
    for e in edges:
        skip = {id(n.el) for n in (e.src, e.dst) if n is not None}
        for n in chart.nodes:
            if id(n.el) in skip:
                continue
            hit = False
            for i in range(len(e.arrow.pts) - 1):
                a, b = e.arrow.pts[i], e.arrow.pts[i + 1]
                length = math.hypot(b[0] - a[0], b[1] - a[1])
                steps = max(2, int(length / SAMPLE_STEP))
                for s in range(steps + 1):
                    t = s / steps
                    p = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
                    if signed_dist(p, n) < -CROSS_TOL:
                        hit = True
                        break
                if hit:
                    break
            if hit:
                src = e.src.text if e.src else "?"
                dst = e.dst.text if e.dst else "?"
                out.append(Finding(
                    "D4", "ERROR",
                    f"arrow \"{src}\" → \"{dst}\" passes through node "
                    f"\"{n.text}\"", n.bbox))
    return out


def check_node_layout(chart: Chart) -> list:
    out = []
    ns = chart.nodes
    for i in range(len(ns)):
        for j in range(i + 1, len(ns)):
            if _rects_overlap(ns[i].bbox, ns[j].bbox, shrink=2):
                out.append(Finding(
                    "D5", "ERROR",
                    f"nodes \"{ns[i].text}\" and \"{ns[j].text}\" overlap",
                    ns[i].bbox))
    lane_bands = sorted(chart.bands, key=lambda b: b.get("y", 0))[1:]
    for n in ns:
        y0, y1 = n.bbox[1], n.bbox[1] + n.bbox[3]
        fits = any(b.get("y", 0) - 4 <= y0 and
                   y1 <= b.get("y", 0) + abs(b.get("height", 0)) + 4
                   for b in lane_bands)
        if lane_bands and not fits:
            out.append(Finding(
                "D6", "WARN",
                f"node \"{n.text}\" straddles a lane boundary — ambiguous "
                f"lane membership", n.bbox))
    return out


def check_escapes(chart: Chart) -> list:
    out = []
    tx, ty, tw, th = chart.table
    box = (tx - TABLE_TOL, ty - TABLE_TOL, tw + 2 * TABLE_TOL,
           th + 2 * TABLE_TOL)
    for a in chart.arrows:
        for p in a.pts:
            if not _inside(p[0], p[1], box):
                out.append(Finding(
                    "D7", "ERROR",
                    f"arrow point ({p[0]:.0f},{p[1]:.0f}) is outside the "
                    f"table — route it through an internal corridor",
                    _pt_bbox(p)))
                break
    for n in chart.nodes:
        if not (_inside(n.bbox[0], n.bbox[1], box)
                and _inside(n.bbox[0] + n.bbox[2],
                            n.bbox[1] + n.bbox[3], box)):
            out.append(Finding(
                "D7", "ERROR",
                f"node \"{n.text}\" sits outside the table", n.bbox))
    for l in chart.labels:
        if l.kind != "flow":
            continue
        if not (_inside(l.bbox[0], l.bbox[1], box)
                and _inside(l.bbox[0] + l.bbox[2],
                            l.bbox[1] + l.bbox[3], box)):
            out.append(Finding(
                "D7", "ERROR",
                f"label \"{l.text}\" sits outside the table", l.bbox))
    return out
