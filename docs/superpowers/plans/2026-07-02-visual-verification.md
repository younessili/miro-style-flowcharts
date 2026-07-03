# Visual Verification Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a two-layer verification system (geometric audit from JSON + budgeted visual pass over generated PNG crops) so broken renders are caught before a flowchart is presented, proven by a seeded-defect eval.

**Architecture:** A single self-contained script `references/verify_flowchart.py` (PEP 723, Pillow only) parses the `.excalidraw`, classifies elements (bands/nodes/arrows/labels), runs ~14 geometric detections, prints an as-drawn edge list, and slices the PNG into content-aware tiles plus per-finding crops with a manifest. A protocol guide `references/visual-verification.md` tells the agent how to use it within a strict token budget. An `eval/` harness injects randomized known defects into the gold example and scores detection.

**Tech Stack:** Python ≥3.10, Pillow (via PEP 723 inline metadata, run with `uv run`), pytest for tests (via `uv run --with pytest`).

## Global Constraints

- Scripts are self-contained PEP 723 files; the ONLY third-party dependency allowed is `pillow` (verify script) — `eval/seed_defects.py` is stdlib-only.
- No modifications to `~/.claude/skills/excalidraw-diagram/` (the render engine) or its venv.
- Renderer transform: `png_px = (coord − bbox_min + 10) × scale`, scale inferred as `png_width / (bbox_width + 20)`, validated against png_height within 1.5%. Never assume scale = 2.
- Excalidraw bbox rule (must match `render_excalidraw.py`): skip `isDeleted`; arrows/lines contribute `x+px, y+py` for each point; other elements contribute `x, y, x+|w|, y+|h|`.
- Token budget baked into the guide: ONE full visual pass + ONE targeted re-check, then present with known issues and a mandatory user-feedback ask.
- Eval acceptance: ≥90% seeded-defect detection by protocol B, B strictly > A, zero ERROR/WARN findings on untouched `examples/hiring-process.excalidraw` AND `template.excalidraw`.
- Test command (all tasks): `uv run --with pytest --with pillow python -m pytest tests/ -q`
- Commit after every task. Work happens on branch `visual-verification`.

## File Structure

```
references/verify_flowchart.py    # Task 1–5 (one file, built up incrementally)
references/visual-verification.md # Task 7
tests/conftest.py                 # Task 1
tests/helpers.py                  # Task 1
tests/test_classify.py            # Task 1
tests/test_geometry.py            # Task 2
tests/test_detections.py          # Task 3–4
tests/test_crops.py               # Task 5
eval/seed_defects.py              # Task 9
eval/README.md                    # Task 9–10
SKILL.md, SETUP.md, README.md     # Task 8
```

Constants live at the top of `verify_flowchart.py` and may ONLY be tuned in Task 6 (calibration), never silently inside other tasks.

---

### Task 1: Parsing & classification

**Files:**
- Create: `references/verify_flowchart.py`
- Create: `tests/conftest.py`, `tests/helpers.py`, `tests/test_classify.py`

**Interfaces:**
- Produces: `load_chart(path: str|Path) -> Chart`; dataclasses `Chart`, `Node`, `Arrow`, `Label`; helper `el_bbox(e) -> (x,y,w,h)`; `full_bbox(elements) -> (x,y,w,h)`.
- `Chart` fields: `elements, nodes: list[Node], arrows: list[Arrow], labels: list[Label], bands: list[dict], dividers: list[dict], unclassified: list[dict], table: (x,y,w,h), bbox: (x,y,w,h)`.
- `Node`: `el, shape ("rectangle"|"diamond"|"ellipse"), text, bbox`. `Arrow`: `el, pts (absolute), dashed`. `Label`: `el, text, bbox, kind ("flow"|"phase"|"lane"|"furniture")`.

- [ ] **Step 1: Write failing tests**

`tests/conftest.py`:
```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "references"))
```

`tests/helpers.py`:
```python
"""Builders for minimal synthetic excalidraw charts."""
import itertools

_ids = itertools.count(1)


def _base(type_, x, y, w, h, **kw):
    el = {
        "id": kw.pop("id", f"el{next(_ids)}"), "type": type_,
        "x": x, "y": y, "width": w, "height": h,
        "strokeColor": "#334155", "backgroundColor": "#ffffff",
        "strokeStyle": "solid", "strokeWidth": 2, "roughness": 0,
        "opacity": 100, "isDeleted": False, "angle": 0,
        "boundElements": None,
    }
    el.update(kw)
    return el


def mk_band(x, y, w, h, color="#dbeafe", **kw):
    return _base("rectangle", x, y, w, h, strokeColor="transparent",
                 backgroundColor=color, strokeWidth=1, **kw)


def mk_divider(x, y, h, **kw):
    return _base("line", x, y, 0, h, strokeColor="#cbd5e1", strokeWidth=1,
                 points=[[0, 0], [0, h]], **kw)


def mk_node(x, y, w=180, h=64, shape="rectangle", text="Do thing",
            fill="#ffffff", font=16, **kw):
    nid = kw.pop("id", f"el{next(_ids)}")
    tid = f"{nid}t"
    node = _base(shape, x, y, w, h, id=nid, backgroundColor=fill,
                 boundElements=[{"id": tid, "type": "text"}], **kw)
    txt = _base("text", x + 10, y + h / 2 - 10, w - 20, 20, id=tid,
                text=text, fontSize=font, fontFamily=3, containerId=nid,
                strokeWidth=1)
    return [node, txt]


def mk_text(x, y, text, font=13, **kw):
    w = len(max(text.split("\n"), key=len)) * font * 0.6
    h = font * 1.35 * len(text.split("\n"))
    return _base("text", x, y, w, h, text=text, fontSize=font, fontFamily=3,
                 containerId=None, strokeWidth=1, **kw)


def mk_arrow(pts, dashed=False, head="triangle", **kw):
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    rel = [[p[0] - pts[0][0], p[1] - pts[0][1]] for p in pts]
    return _base("arrow", pts[0][0], pts[0][1], max(xs) - min(xs),
                 max(ys) - min(ys),
                 points=rel, startArrowhead=None, endArrowhead=head,
                 strokeStyle="dashed" if dashed else "solid",
                 backgroundColor="transparent", **kw)


def chart_json(*element_groups):
    els = []
    for g in element_groups:
        els.extend(g if isinstance(g, list) else [g])
    return {"type": "excalidraw", "version": 2, "elements": els}


def write_chart(tmp_path, *groups, name="chart.excalidraw"):
    import json
    p = tmp_path / name
    p.write_text(json.dumps(chart_json(*groups)))
    return p
```

`tests/test_classify.py`:
```python
from pathlib import Path

from helpers import mk_band, mk_divider, mk_node, mk_text, mk_arrow, write_chart
import verify_flowchart as vf

REPO = Path(__file__).resolve().parent.parent


def test_classify_real_hiring_example():
    c = vf.load_chart(REPO / "examples/hiring-process.excalidraw")
    assert len(c.arrows) == 22
    assert len(c.bands) == 6            # header row + 5 lane bands
    assert len(c.nodes) == 18           # every shape with bound text
    flow = [l for l in c.labels if l.kind == "flow"]
    assert len(flow) == 11              # the yes/no edge labels
    assert {l.kind for l in c.labels} >= {"flow", "phase", "lane", "furniture"}


def test_classify_template_smoke():
    c = vf.load_chart(REPO / "template.excalidraw")
    assert len(c.arrows) == 24
    assert len(c.bands) >= 6
    assert len(c.nodes) >= 10
    assert c.table[2] > 2000            # table spans the chart width


def test_classify_synthetic(tmp_path):
    header = mk_band(0, 0, 1000, 52, "#f1f5f9")
    lane = mk_band(0, 52, 1000, 175)
    div = mk_divider(200, 0, 227)
    node = mk_node(300, 100, text="Screen CV")
    title = mk_text(0, -40, "My Chart", font=26)
    phase = mk_text(400, 15, "1 · PHASE")
    lane_lbl = mk_text(10, 120, "Recruiter")
    yes = mk_text(520, 110, "yes")
    arr = mk_arrow([[480, 132], [560, 132]])
    p = write_chart(tmp_path, header, lane, div, node, title, phase,
                    lane_lbl, yes, arr)
    c = vf.load_chart(p)
    assert len(c.nodes) == 1 and c.nodes[0].text == "Screen CV"
    assert len(c.bands) == 2 and len(c.arrows) == 1
    kinds = {l.text: l.kind for l in c.labels}
    assert kinds["My Chart"] == "furniture"     # outside the table
    assert kinds["1 · PHASE"] == "phase"        # inside header band
    assert kinds["Recruiter"] == "lane"         # left of first divider
    assert kinds["yes"] == "flow"
    assert c.table == (0, 0, 1000, 227)
```

- [ ] **Step 2: Run tests, verify they fail** — `uv run --with pytest --with pillow python -m pytest tests/ -q` → FAIL: `ModuleNotFoundError: No module named 'verify_flowchart'`.

- [ ] **Step 3: Write `references/verify_flowchart.py` (parsing + classification)**

```python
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

# Tunable constants — calibrated against the two reference charts (Task 6).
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
```

- [ ] **Step 4: Run tests, verify pass** — `uv run --with pytest --with pillow python -m pytest tests/ -q` → 3 passed. If the real-file counts differ, print actual counts (`python3 -c ...`), confirm the classification logic (not the test) is correct, and fix whichever is wrong.

- [ ] **Step 5: Commit** — `git add references/verify_flowchart.py tests/ && git commit -m "Add chart parser and element classification for verification"`

---

### Task 2: Geometry helpers, endpoint attachment, edge list (D1, D13)

**Files:**
- Modify: `references/verify_flowchart.py` (append)
- Create: `tests/test_geometry.py`

**Interfaces:**
- Produces: `signed_dist(pt, node) -> float` (negative = inside), `pt_seg_dist(p, a, b) -> float`, `arrow_dist(pt, arrow) -> float`, `attach(pt, nodes) -> Node|None`, `Edge` dataclass (`arrow, src: Node|None, dst: Node|None, labels: list[Label]`), `make_edges(chart) -> list[Edge]`, `Finding` dataclass (`code, severity ("ERROR"|"WARN"|"INFO"), message, bbox`), `check_endpoints(chart, edges) -> list[Finding]`.

- [ ] **Step 1: Write failing tests**

`tests/test_geometry.py`:
```python
from pathlib import Path

from helpers import mk_band, mk_node, mk_arrow, write_chart
import verify_flowchart as vf

REPO = Path(__file__).resolve().parent.parent


def _mini(tmp_path, arrow_pts):
    band = mk_band(0, 0, 1200, 400)
    a = mk_node(100, 100, text="A")          # bbox 100..280 x, 100..164 y
    b = mk_node(600, 100, text="B")
    arr = mk_arrow(arrow_pts)
    p = write_chart(tmp_path, band, a, b, arr)
    return vf.load_chart(p)


def test_signed_dist_rectangle():
    n = vf.Node({}, "rectangle", "", (100, 100, 180, 64))
    assert abs(vf.signed_dist((280, 132), n)) < 1e-9      # on right edge
    assert vf.signed_dist((300, 132), n) == 20            # 20px outside
    assert vf.signed_dist((190, 132), n) < -20            # deep inside


def test_signed_dist_diamond_tip():
    n = vf.Node({}, "diamond", "", (0, 0, 190, 100))
    assert abs(vf.signed_dist((190, 50), n)) < 3          # right tip
    assert vf.signed_dist((190, 0), n) > 30               # bbox corner is far


def test_edges_attach_to_nodes(tmp_path):
    c = _mini(tmp_path, [[280, 132], [600, 132]])         # A right → B left
    edges = vf.make_edges(c)
    assert edges[0].src.text == "A" and edges[0].dst.text == "B"
    assert vf.check_endpoints(c, edges) == []


def test_dangling_endpoint_flagged(tmp_path):
    c = _mini(tmp_path, [[280, 132], [540, 132]])         # stops 60px short
    edges = vf.make_edges(c)
    findings = vf.check_endpoints(c, edges)
    assert any(f.code == "D1" and f.severity == "ERROR" for f in findings)
    assert edges[0].dst is None


def test_arrow_to_nowhere_flagged(tmp_path):
    c = _mini(tmp_path, [[280, 132], [400, 300]])         # empty band space
    findings = vf.check_endpoints(c, vf.make_edges(c))
    assert any(f.code == "D1" for f in findings)


def test_real_hiring_all_edges_resolve():
    c = vf.load_chart(REPO / "examples/hiring-process.excalidraw")
    edges = vf.make_edges(c)
    assert len(edges) == 22
    assert all(e.src is not None and e.dst is not None for e in edges)
    assert vf.check_endpoints(c, edges) == []
```

- [ ] **Step 2: Run tests, verify new ones fail** — FAIL: `AttributeError: ... no attribute 'signed_dist'`.

- [ ] **Step 3: Append implementation**

```python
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
```

- [ ] **Step 4: Run tests, verify pass** — all tests green.
- [ ] **Step 5: Commit** — `git commit -am "Add endpoint attachment, edge inference, dangling-arrow detection"`

---

### Task 3: Collision & layout detections (D2–D7, D14)

**Files:**
- Modify: `references/verify_flowchart.py` (append)
- Create: `tests/test_detections.py`

**Interfaces:**
- Produces: `check_label_collisions(chart) -> list[Finding]` (D2 label×line, D14 label×node, D3 ambiguity/orphan), `check_arrow_crossings(chart, edges) -> list[Finding]` (D4), `check_node_layout(chart) -> list[Finding]` (D5 overlap, D6 lane straddle), `check_escapes(chart) -> list[Finding]` (D7). Internal: `_seg_hits_rect(a, b, rect) -> bool`, `_sample_pts(a, b, step) -> iterator`.

- [ ] **Step 1: Write failing tests**

`tests/test_detections.py`:
```python
from pathlib import Path

from helpers import mk_band, mk_node, mk_text, mk_arrow, write_chart
import verify_flowchart as vf

REPO = Path(__file__).resolve().parent.parent


def _codes(findings):
    return {f.code for f in findings}


def test_label_buried_by_line(tmp_path):
    band = mk_band(0, 0, 1200, 400)
    a = mk_node(100, 100, text="A"); b = mk_node(600, 100, text="B")
    lbl = mk_text(400, 124, "feeds the next confirm")   # sits ON the line y=132
    arr = mk_arrow([[280, 132], [600, 132]])
    c = vf.load_chart(write_chart(tmp_path, band, a, b, lbl, arr))
    assert "D2" in _codes(vf.check_label_collisions(c))


def test_label_overlapping_node(tmp_path):
    band = mk_band(0, 0, 1200, 400)
    d = mk_node(100, 100, w=190, h=100, shape="diamond", text="Fix?")
    lbl = mk_text(270, 140, "yes")                       # inside diamond bbox tip
    arr = mk_arrow([[290, 150], [400, 150]])
    c = vf.load_chart(write_chart(tmp_path, band, d, lbl, arr))
    assert "D14" in _codes(vf.check_label_collisions(c))


def test_clean_label_no_findings(tmp_path):
    band = mk_band(0, 0, 1200, 400)
    a = mk_node(100, 100, text="A"); b = mk_node(600, 100, text="B")
    lbl = mk_text(420, 106, "yes")                       # 12px above the line
    arr = mk_arrow([[280, 132], [600, 132]])
    c = vf.load_chart(write_chart(tmp_path, band, a, b, lbl, arr))
    assert vf.check_label_collisions(c) == []


def test_arrow_through_shape(tmp_path):
    band = mk_band(0, 0, 1200, 400)
    a = mk_node(100, 100, text="A"); mid = mk_node(400, 100, text="Mid")
    b = mk_node(800, 100, text="B")
    arr = mk_arrow([[280, 132], [800, 132]])             # straight through Mid
    c = vf.load_chart(write_chart(tmp_path, band, a, mid, b, arr))
    assert "D4" in _codes(vf.check_arrow_crossings(c, vf.make_edges(c)))


def test_node_overlap_and_lane_straddle(tmp_path):
    lane1 = mk_band(0, 0, 1200, 175); lane2 = mk_band(0, 175, 1200, 175)
    a = mk_node(100, 80, text="A")       # y 80..144 + straddles nothing
    b = mk_node(200, 100, text="B")      # overlaps A (x 100..280 vs 200..380)
    strad = mk_node(600, 140, text="S")  # y 140..204 crosses y=175 boundary
    c = vf.load_chart(write_chart(tmp_path, lane1, lane2, a, b, strad))
    f = vf.check_node_layout(c)
    assert "D5" in _codes(f) and "D6" in _codes(f)


def test_escape_below_table(tmp_path):
    band = mk_band(0, 0, 1200, 300)
    a = mk_node(100, 100, text="A"); b = mk_node(600, 100, text="B")
    arr = mk_arrow([[190, 164], [190, 450], [690, 450], [690, 164]])
    c = vf.load_chart(write_chart(tmp_path, band, a, b, arr))
    assert "D7" in _codes(vf.check_escapes(c))


def test_real_files_clean():
    for f in ("examples/hiring-process.excalidraw", "template.excalidraw"):
        c = vf.load_chart(REPO / f)
        edges = vf.make_edges(c)
        bad = [x for x in (vf.check_label_collisions(c)
                           + vf.check_arrow_crossings(c, edges)
                           + vf.check_node_layout(c)
                           + vf.check_escapes(c))
               if x.severity in ("ERROR", "WARN")]
        assert bad == [], f"{f}: {[ (b.code, b.message) for b in bad ]}"
```

- [ ] **Step 2: Run tests, verify new ones fail.**

- [ ] **Step 3: Append implementation**

```python
def _rects_overlap(r1, r2, shrink=0.0):
    x1, y1, w1, h1 = r1
    x2, y2, w2, h2 = r2
    return not (x1 + w1 - shrink <= x2 + shrink
                or x2 + w2 - shrink <= x1 + shrink
                or y1 + h1 - shrink <= y2 + shrink
                or y2 + h2 - shrink <= y1 + shrink)


def _seg_hits_rect(a, b, rect) -> bool:
    """Does segment a-b pass through rect (2px-shrunk)?"""
    x, y, w, h = rect
    if _inside(*a, rect, -2) or _inside(*b, rect, -2):
        return True
    # sample along the segment — robust and simple at our scales
    length = math.hypot(b[0] - a[0], b[1] - a[1])
    steps = max(2, int(length / SAMPLE_STEP))
    for i in range(steps + 1):
        t = i / steps
        px, py = a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])
        if x + 2 < px < x + w - 2 and y + 2 < py < y + h - 2:
            return True
    return False


def check_label_collisions(chart: Chart) -> list:
    out = []
    flow = [l for l in chart.labels if l.kind == "flow"]
    for l in flow:
        lb = (l.bbox[0] + 2, l.bbox[1] + 2,
              max(l.bbox[2] - 4, 1), max(l.bbox[3] - 4, 1))
        # D2: any arrow polyline through the label's text box
        for a in chart.arrows:
            if any(_seg_hits_rect(a.pts[i], a.pts[i + 1], lb)
                   for i in range(len(a.pts) - 1)):
                out.append(Finding(
                    "D2", "ERROR",
                    f"label \"{l.text}\" is crossed by an arrow line — "
                    f"illegible", l.bbox))
                break
        # D14: label sitting on a node
        for n in chart.nodes:
            cx, cy = l.bbox[0] + l.bbox[2] / 2, l.bbox[1] + l.bbox[3] / 2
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
        cx, cy = l.bbox[0] + l.bbox[2] / 2, l.bbox[1] + l.bbox[3] / 2
        dists = sorted(arrow_dist((cx, cy), a) for a in chart.arrows)
        if not dists or dists[0] > ORPHAN_DIST:
            out.append(Finding(
                "D3", "WARN",
                f"label \"{l.text}\" is {dists[0]:.0f}px from the nearest "
                f"arrow — orphaned" if dists else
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
```

Note: `_inside` is called as `_inside(x, y, box, tol)` — the existing Task 1 signature `(cx, cy, box, tol=0)` already matches; `_inside(*a, rect, -2)` unpacks a 2-tuple point.

- [ ] **Step 4: Run tests.** `test_real_files_clean` is the critical one — if the reference charts trip any detection, the detection constants or logic are wrong (the references are ground-truth-clean by definition). Diagnose which finding fired and adjust the LOGIC for legitimate patterns (e.g. loop-backs, dashed feeds) — do NOT loosen a constant to the point a test-seeded defect passes; the synthetic tests must stay green.
- [ ] **Step 5: Commit** — `git commit -am "Add collision, crossing, layout and escape detections"`

---

### Task 4: Convention checks (D8–D12), report writer, CLI

**Files:**
- Modify: `references/verify_flowchart.py` (append)
- Modify: `tests/test_detections.py` (append)

**Interfaces:**
- Produces: `check_conventions(chart, edges) -> list[Finding]` (D8 overflow, D9 arrowheads, D10 diamond rules, D11 terminals), `check_staleness(chart, png_size) -> list[Finding]` (D12), `run_audit(chart, png_size=None) -> tuple[list[Finding], list[Edge]]`, `write_report(chart, findings, edges, out_dir) -> Path`, `main(argv)` CLI.
- `write_report` creates `<out_dir>/report.md`; findings sorted ERROR, WARN, INFO; then `## As-drawn connections` section listing every edge as `"A" → "B" (solid) [yes]` plus `## Graph notes` (unreachable / dead-end WARNs folded into findings).

- [ ] **Step 1: Append failing tests to `tests/test_detections.py`**

```python
def test_text_overflow_flagged(tmp_path):
    band = mk_band(0, 0, 1200, 400)
    n = mk_node(100, 100, w=180, text="Coordinate cross-functional alignment")
    c = vf.load_chart(write_chart(tmp_path, band, n))
    f = vf.check_conventions(c, vf.make_edges(c))
    assert any(x.code == "D8" for x in f)


def test_wrong_arrowhead_flagged(tmp_path):
    band = mk_band(0, 0, 1200, 400)
    a = mk_node(100, 100, text="A"); b = mk_node(600, 100, text="B")
    arr = mk_arrow([[280, 132], [600, 132]], head="arrow")
    c = vf.load_chart(write_chart(tmp_path, band, a, b, arr))
    f = vf.check_conventions(c, vf.make_edges(c))
    assert any(x.code == "D9" and x.severity == "ERROR" for x in f)


def test_diamond_three_exits_flagged(tmp_path):
    band = mk_band(0, 0, 1200, 600)
    d = mk_node(400, 100, w=190, h=100, shape="diamond", text="Choose?")
    t1 = mk_node(800, 100, text="T1"); t2 = mk_node(800, 300, text="T2")
    t3 = mk_node(100, 300, text="T3")
    arrs = [mk_arrow([[590, 150], [800, 150]]),
            mk_arrow([[495, 200], [495, 332], [800, 332]]),
            mk_arrow([[400, 150], [190, 150], [190, 300]])]
    c = vf.load_chart(write_chart(tmp_path, band, d, t1, t2, t3, *[[a] for a in arrs]))
    f = vf.check_conventions(c, vf.make_edges(c))
    assert any(x.code == "D10" and x.severity == "ERROR" for x in f)


def test_staleness_mismatch_flagged():
    c = vf.load_chart(REPO / "examples/hiring-process.excalidraw")
    f = vf.check_staleness(c, (15040, 4188))
    assert f == []                       # committed render is in sync
    f2 = vf.check_staleness(c, (8000, 4188))
    assert any(x.code == "D12" for x in f2)


def test_run_audit_real_files_zero_errors_and_warns():
    for name in ("examples/hiring-process.excalidraw", "template.excalidraw"):
        c = vf.load_chart(REPO / name)
        findings, edges = vf.run_audit(c)
        bad = [f for f in findings if f.severity in ("ERROR", "WARN")]
        assert bad == [], f"{name}: {[(b.code, b.message) for b in bad]}"


def test_report_written(tmp_path):
    c = vf.load_chart(REPO / "examples/hiring-process.excalidraw")
    findings, edges = vf.run_audit(c)
    p = vf.write_report(c, findings, edges, tmp_path)
    text = p.read_text()
    assert "As-drawn connections" in text
    assert "→" in text
```

- [ ] **Step 2: Run tests, verify new ones fail.**

- [ ] **Step 3: Append implementation**

```python
def check_conventions(chart: Chart, edges: list) -> list:
    out = []
    # D8: bound text overflow risk
    by_id = {n.el.get("id"): n for n in chart.nodes}
    for e in chart.elements:
        if e.get("type") != "text" or not e.get("containerId"):
            continue
        n = by_id.get(e["containerId"])
        if n is None:
            continue
        fs = e.get("fontSize", 16)
        lines = (e.get("text") or "").split("\n")
        est_w = max((len(ln) for ln in lines), default=0) * fs * CHAR_W
        pad = 16
        if est_w > n.bbox[2] - pad:
            out.append(Finding(
                "D8", "WARN",
                f"text in \"{n.text}\" is ~{est_w:.0f}px wide for a "
                f"{n.bbox[2]:.0f}px box — likely clipped in the PNG",
                n.bbox))
        if len(lines) > 2:
            out.append(Finding(
                "D8", "WARN",
                f"node \"{n.text}\" has {len(lines)} text lines (max 2)",
                n.bbox))
    # D9: arrowheads
    for a in chart.arrows:
        if a.el.get("endArrowhead") != "triangle":
            out.append(Finding(
                "D9", "ERROR",
                f"arrow at ({a.pts[0][0]:.0f},{a.pts[0][1]:.0f}) has "
                f"endArrowhead={a.el.get('endArrowhead')!r} — must be "
                f"\"triangle\" (0.18.0 export bug)", _pt_bbox(a.pts[-1])))
    # D10: diamond exits
    yesno = re.compile(r"^(yes|no)\b", re.IGNORECASE)
    for n in chart.nodes:
        if n.shape != "diamond":
            continue
        exits = [e for e in edges if e.src is n and not e.arrow.dashed]
        if len(exits) > 2:
            out.append(Finding(
                "D10", "ERROR",
                f"diamond \"{n.text}\" has {len(exits)} solid exits "
                f"(max 2, yes/no)", n.bbox))
        for e in exits:
            if not any(yesno.match(l.text.strip()) for l in e.labels):
                dst = e.dst.text if e.dst else "?"
                out.append(Finding(
                    "D10", "WARN",
                    f"diamond \"{n.text}\" exit toward \"{dst}\" has no "
                    f"yes/no label nearby", n.bbox))
    # D11: exactly one start, one end
    ellipses = [n for n in chart.nodes if n.shape == "ellipse"]
    starts = [n for n in ellipses
              if not any(e.dst is n and not e.arrow.dashed for e in edges)]
    ends = [n for n in ellipses
            if not any(e.src is n and not e.arrow.dashed for e in edges)]
    if len(ellipses) != 2 or len(starts) != 1 or len(ends) != 1:
        out.append(Finding(
            "D11", "ERROR",
            f"expected exactly 1 start + 1 end ellipse; found "
            f"{len(ellipses)} ellipses ({len(starts)} start-like, "
            f"{len(ends)} end-like)", chart.table))
    return out


def check_staleness(chart: Chart, png_size) -> list:
    bw, bh = chart.bbox[2], chart.bbox[3]
    if not bw or not bh or not png_size:
        return []
    scale = png_size[0] / (bw + 2 * EXPORT_PAD)
    expected_h = (bh + 2 * EXPORT_PAD) * scale
    if abs(expected_h - png_size[1]) > max(6.0, 0.015 * png_size[1]):
        return [Finding(
            "D12", "ERROR",
            f"PNG {png_size[0]}x{png_size[1]} does not match JSON bbox "
            f"{bw:.0f}x{bh:.0f} (expected height ~{expected_h:.0f}) — "
            f"stale render? Re-render before verifying.", chart.bbox)]
    return []


def _graph_notes(chart: Chart, edges: list) -> list:
    out = []
    solid = [(e.src, e.dst) for e in edges
             if not e.arrow.dashed and e.src and e.dst]
    ellipses = [n for n in chart.nodes if n.shape == "ellipse"]
    starts = [n for n in ellipses
              if not any(d is n for _, d in solid)]
    if starts:
        reach = set()
        frontier = [id(starts[0].el)]
        adj = {}
        for s, d in solid:
            adj.setdefault(id(s.el), []).append(id(d.el))
        while frontier:
            cur = frontier.pop()
            if cur in reach:
                continue
            reach.add(cur)
            frontier.extend(adj.get(cur, []))
        for n in chart.nodes:
            if id(n.el) not in reach and n.shape != "ellipse":
                has_dashed = any((e.src is n or e.dst is n) and e.arrow.dashed
                                 for e in edges)
                if not has_dashed:
                    out.append(Finding(
                        "D13", "WARN",
                        f"node \"{n.text}\" is unreachable from the start "
                        f"via solid arrows", n.bbox))
    for n in chart.nodes:
        if n.shape == "ellipse":
            continue
        outgoing = any(s is n for s, _ in solid)
        dashed_out = any(e.src is n and e.arrow.dashed for e in edges)
        if not outgoing and not dashed_out:
            incoming = any(d is n for _, d in solid)
            if incoming:
                out.append(Finding(
                    "D13", "WARN",
                    f"node \"{n.text}\" is a dead end — chain must reach the "
                    f"end ellipse or continue dashed", n.bbox))
    return out


def run_audit(chart: Chart, png_size=None):
    edges = make_edges(chart)
    findings = (check_endpoints(chart, edges)
                + check_label_collisions(chart)
                + check_arrow_crossings(chart, edges)
                + check_node_layout(chart)
                + check_escapes(chart)
                + check_conventions(chart, edges)
                + _graph_notes(chart, edges))
    if png_size:
        findings += check_staleness(chart, png_size)
    for u in chart.unclassified:
        findings.append(Finding(
            "D0", "INFO",
            f"unclassified {u.get('type')} at ({u.get('x', 0):.0f},"
            f"{u.get('y', 0):.0f}) — not a band, no bound text (legend "
            f"swatch is fine; a node missing its text is not)", el_bbox(u)))
    order = {"ERROR": 0, "WARN": 1, "INFO": 2}
    findings.sort(key=lambda f: (order[f.severity], f.code))
    return findings, edges


def write_report(chart: Chart, findings: list, edges: list, out_dir) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = ["# Geometric audit", ""]
    n_err = sum(1 for f in findings if f.severity == "ERROR")
    n_warn = sum(1 for f in findings if f.severity == "WARN")
    lines.append(f"**{n_err} ERROR / {n_warn} WARN / "
                 f"{len(findings) - n_err - n_warn} INFO** — fix every ERROR "
                 f"(and ideally every WARN) in the JSON, re-render, and "
                 f"re-run before the visual pass.")
    lines.append("")
    for sev in ("ERROR", "WARN", "INFO"):
        group = [f for f in findings if f.severity == sev]
        if not group:
            continue
        lines.append(f"## {sev}")
        for f in group:
            lines.append(f"- **{f.code}** {f.message}")
        lines.append("")
    lines.append("## As-drawn connections")
    lines.append("")
    lines.append("Diff this against your intended flow (the roles × phases "
                 "grid). Wrong source/target = fix the JSON.")
    lines.append("")
    for e in edges:
        src = f'"{e.src.text}"' if e.src else "∅ NOWHERE"
        dst = f'"{e.dst.text}"' if e.dst else "∅ NOWHERE"
        style = "dashed" if e.arrow.dashed else "solid"
        lab = (" [" + ", ".join(l.text.replace("\n", " ") for l in e.labels)
               + "]") if e.labels else ""
        lines.append(f"- {src} → {dst} ({style}){lab}")
    p = out_dir / "report.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p
```

- [ ] **Step 4: Run tests, verify pass.** Same calibration rule as Task 3 for `test_run_audit_real_files_zero_errors_and_warns`.
- [ ] **Step 5: Commit** — `git commit -am "Add convention checks, graph notes, and audit report writer"`

---

### Task 5: Layer 2 — transform, tiles, targeted crops, manifest, CLI

**Files:**
- Modify: `references/verify_flowchart.py` (append)
- Create: `tests/test_crops.py`

**Interfaces:**
- Produces: `infer_transform(chart, png_size) -> (scale, min_x, min_y)`, `to_px(pt, transform) -> (px, py)`, `generate_crops(chart, png_path, findings, edges, out_dir, tile_px=2200) -> dict` (returns `{"tiles": [(name, box_px)], "finding_crops": [names], "arrow_crops": [names]}`), `write_manifest(chart, edges, tiles, transform, out_dir) -> Path`, `main(argv=None) -> int`.

- [ ] **Step 1: Write failing tests**

`tests/test_crops.py`:
```python
import json
from pathlib import Path

from PIL import Image

from helpers import mk_band, mk_node, mk_arrow, mk_text, write_chart
import verify_flowchart as vf

REPO = Path(__file__).resolve().parent.parent


def _fake_png(chart, path, scale=2):
    bw, bh = chart.bbox[2], chart.bbox[3]
    w = int((bw + 2 * vf.EXPORT_PAD) * scale)
    h = int((bh + 2 * vf.EXPORT_PAD) * scale)
    Image.new("RGB", (w, h), "white").save(path)
    return path


def test_transform_roundtrip(tmp_path):
    band = mk_band(0, 0, 2000, 400)
    n = mk_node(100, 100, text="A")
    c = vf.load_chart(write_chart(tmp_path, band, n))
    png = _fake_png(c, tmp_path / "c.png", scale=3)
    im = Image.open(png)
    tr = vf.infer_transform(c, im.size)
    px, py = vf.to_px((0, 0), tr)          # chart origin = bbox min
    assert abs(px - 3 * vf.EXPORT_PAD) < 1 and abs(py - 3 * vf.EXPORT_PAD) < 1
    assert abs(tr[0] - 3) < 0.01


def test_crops_and_manifest(tmp_path):
    band = mk_band(0, 0, 3000, 400)
    a = mk_node(100, 100, text="A"); b = mk_node(2600, 100, text="B")
    lbl = mk_text(1500, 100, "yes")
    arr = mk_arrow([[280, 132], [2600, 132]])       # long arrow
    p = write_chart(tmp_path, band, a, b, lbl, arr)
    c = vf.load_chart(p)
    png = _fake_png(c, tmp_path / "c.png")
    findings, edges = vf.run_audit(c)
    out = tmp_path / "verify"
    crops = vf.generate_crops(c, png, findings, edges, out, tile_px=2200)
    assert len(crops["tiles"]) >= 2                  # 6000px wide → ≥2 tiles
    assert len(crops["arrow_crops"]) == 1            # long arrow gets a crop
    man = (out / "manifest.md").read_text()
    assert "tile-r0c0.png" in man
    assert '"A" → "B"' in man
    assert "yes" in man
    for name, _ in crops["tiles"]:
        assert (out / name).exists()


def test_cli_end_to_end(tmp_path, capsys):
    band = mk_band(0, 0, 1200, 400)
    a = mk_node(100, 100, text="A"); b = mk_node(600, 100, text="B")
    arr = mk_arrow([[280, 132], [540, 132]])         # dangling → ERROR
    p = write_chart(tmp_path, band, a, b, arr)
    c = vf.load_chart(p)
    png = _fake_png(c, tmp_path / "chart.png")
    rc = vf.main([str(p), str(png), "--out", str(tmp_path / "v")])
    assert rc == 1                                   # ERRORs present
    assert (tmp_path / "v" / "report.md").exists()
    assert list((tmp_path / "v").glob("finding-*.png"))

    clean = write_chart(tmp_path, band, a, b,
                        mk_arrow([[280, 132], [600, 132]]), name="ok.excalidraw")
    c2 = vf.load_chart(clean)
    png2 = _fake_png(c2, tmp_path / "ok.png")
    rc2 = vf.main([str(clean), str(png2), "--out", str(tmp_path / "v2")])
    assert rc2 == 0
```

- [ ] **Step 2: Run tests, verify new ones fail.**

- [ ] **Step 3: Append implementation**

```python
def infer_transform(chart: Chart, png_size):
    bx, by, bw, bh = chart.bbox
    scale = png_size[0] / (bw + 2 * EXPORT_PAD)
    return (scale, bx, by)


def to_px(pt, transform):
    scale, bx, by = transform
    return ((pt[0] - bx + EXPORT_PAD) * scale,
            (pt[1] - by + EXPORT_PAD) * scale)


def _bbox_px(bbox, transform, margin=0):
    x0, y0 = to_px((bbox[0], bbox[1]), transform)
    x1, y1 = to_px((bbox[0] + bbox[2], bbox[1] + bbox[3]), transform)
    return (x0 - margin, y0 - margin, x1 + margin, y1 + margin)


def _clamp_box(box, size):
    return (max(0, int(box[0])), max(0, int(box[1])),
            min(size[0], int(box[2])), min(size[1], int(box[3])))


def generate_crops(chart: Chart, png_path, findings, edges, out_dir,
                   tile_px=2200) -> dict:
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = None
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    im = Image.open(png_path)
    tr = infer_transform(chart, im.size)
    scale = tr[0]

    # element boxes in px, for content-aware tile skipping
    el_boxes = [_bbox_px(n.bbox, tr) for n in chart.nodes]
    el_boxes += [_bbox_px(l.bbox, tr) for l in chart.labels]
    for a in chart.arrows:
        xs = [p[0] for p in a.pts]; ys = [p[1] for p in a.pts]
        el_boxes.append(_bbox_px((min(xs), min(ys),
                                  max(xs) - min(xs), max(ys) - min(ys)), tr))

    step = int(tile_px * 0.88)
    cols = max(1, math.ceil(max(im.width - int(tile_px * 0.12), 1) / step))
    rows = max(1, math.ceil(max(im.height - int(tile_px * 0.12), 1) / step))
    tiles = []
    for r in range(rows):
        for c in range(cols):
            box = _clamp_box((c * step, r * step,
                              c * step + tile_px, r * step + tile_px),
                             im.size)
            if box[2] - box[0] < 40 or box[3] - box[1] < 40:
                continue
            has_content = any(not (b[2] <= box[0] or b[0] >= box[2]
                                   or b[3] <= box[1] or b[1] >= box[3])
                              for b in el_boxes)
            if not has_content:
                continue
            name = f"tile-r{r}c{c}.png"
            im.crop(box).save(out_dir / name)
            tiles.append((name, box))

    finding_crops = []
    for i, f in enumerate(findings):
        if f.severity == "INFO":
            continue
        box = _clamp_box(_bbox_px(f.bbox, tr, margin=150 * scale / 2),
                         im.size)
        if box[2] - box[0] < 10 or box[3] - box[1] < 10:
            continue
        name = f"finding-{i:02d}-{f.code}.png"
        im.crop(box).save(out_dir / name)
        finding_crops.append(name)

    arrow_crops = []
    for i, e in enumerate(edges):
        xs = [p[0] for p in e.arrow.pts]; ys = [p[1] for p in e.arrow.pts]
        length_px = (max(xs) - min(xs) + max(ys) - min(ys)) * scale
        if length_px <= tile_px:
            continue                     # fits in a tile; covered there
        box = _clamp_box(_bbox_px((min(xs), min(ys), max(xs) - min(xs),
                                   max(ys) - min(ys)), tr, margin=80 * scale),
                         im.size)
        name = f"arrow-{i:02d}.png"
        crop = im.crop(box)
        if max(crop.size) > 2600:        # keep corridor crops viewable
            k = 2600 / max(crop.size)
            crop = crop.resize((int(crop.width * k), int(crop.height * k)))
        crop.save(out_dir / name)
        arrow_crops.append(name)

    return {"tiles": tiles, "finding_crops": finding_crops,
            "arrow_crops": arrow_crops, "transform": tr}


def write_manifest(chart: Chart, edges, tiles, transform, out_dir) -> Path:
    out_dir = Path(out_dir)

    def center_px(bbox):
        return to_px((bbox[0] + bbox[2] / 2, bbox[1] + bbox[3] / 2),
                     transform)

    def home_tile(bbox):
        cx, cy = center_px(bbox)
        for name, box in tiles:
            if box[0] <= cx < box[2] and box[1] <= cy < box[3]:
                return name
        return tiles[0][0] if tiles else "?"

    per_tile: dict = {name: [] for name, _ in tiles}
    for n in chart.nodes:
        kind = {"rectangle": "step", "diamond": "decision",
                "ellipse": "terminal"}[n.shape]
        t = n.text.replace("\n", " ")
        per_tile.setdefault(home_tile(n.bbox), []).append(
            f'[{kind}] "{t}" — text fully inside? correct lane & column? '
            f'fill matches human(amber)/automated(white)?')
    for l in chart.labels:
        if l.kind != "flow":
            continue
        per_tile.setdefault(home_tile(l.bbox), []).append(
            f'[label] "{l.text}" — legible? not crossed by a line? clearly '
            f'attached to ONE arrow?')
    for e in edges:
        xs = [p[0] for p in e.arrow.pts]; ys = [p[1] for p in e.arrow.pts]
        mid = e.arrow.pts[len(e.arrow.pts) // 2]
        src = e.src.text.replace("\n", " ") if e.src else "?"
        dst = e.dst.text.replace("\n", " ") if e.dst else "?"
        style = "dashed" if e.arrow.dashed else "solid"
        per_tile.setdefault(home_tile((mid[0], mid[1], 0, 0)), []).append(
            f'[arrow] "{src}" → "{dst}" ({style}) — single clean triangle '
            f'head ON the target edge? no gap? nothing crossed?')

    lines = ["# Visual pass manifest", "",
             "View EVERY tile below and answer every question. Then view "
             "every arrow-*.png corridor crop. Record pass/fail per item.",
             ""]
    for name, _ in tiles:
        lines.append(f"## {name}")
        items = per_tile.get(name, [])
        if not items:
            lines.append("- (context only — check nothing is clipped at "
                         "tile edges)")
        for it in items:
            lines.append(f"- {it}")
        lines.append("")
    p = out_dir / "manifest.md"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("chart", type=Path)
    ap.add_argument("png", type=Path, nargs="?")
    ap.add_argument("--out", type=Path, default=Path("verify_out"))
    ap.add_argument("--no-crops", action="store_true")
    ap.add_argument("--tile-px", type=int, default=2200)
    args = ap.parse_args(argv)

    if not args.chart.exists():
        print(f"ERROR: {args.chart} not found", file=sys.stderr)
        return 2
    chart = load_chart(args.chart)
    png_size = None
    if args.png:
        if not args.png.exists():
            print(f"ERROR: {args.png} not found", file=sys.stderr)
            return 2
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = None
        with Image.open(args.png) as im:
            png_size = im.size

    findings, edges = run_audit(chart, png_size)
    report = write_report(chart, findings, edges, args.out)
    n_err = sum(1 for f in findings if f.severity == "ERROR")
    n_warn = sum(1 for f in findings if f.severity == "WARN")
    print(f"{n_err} ERROR / {n_warn} WARN — {report}")

    if args.png and not args.no_crops:
        crops = generate_crops(chart, args.png, findings, edges, args.out,
                               args.tile_px)
        write_manifest(chart, edges, crops["tiles"], crops["transform"],
                       args.out)
        print(f"{len(crops['tiles'])} tiles, "
              f"{len(crops['finding_crops'])} finding crops, "
              f"{len(crops['arrow_crops'])} arrow crops → {args.out}/")
    return 1 if n_err else 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run tests, verify pass.**
- [ ] **Step 5: Smoke-run on the real chart:**
Run: `cd <repo> && uv run references/verify_flowchart.py examples/hiring-process.excalidraw examples/hiring-process.png --out /tmp/verify-smoke` (use the scratchpad dir, not /tmp, when executing)
Expected: `0 ERROR / 0 WARN`, ~12–20 tiles listed. View 2 tiles with the Read tool to confirm they're legible crops of the chart.
- [ ] **Step 6: Commit** — `git commit -am "Add PNG tiling, targeted crops, manifest, and CLI"`

---

### Task 6: Calibration against both reference charts

**Files:**
- Modify: `references/verify_flowchart.py` (constants only)
- Modify: tests if a constant change breaks a synthetic expectation (adjust the synthetic fixture, not the assertion's intent)

- [ ] **Step 1:** Run the full suite + both real files through the CLI (Layer 1 only): `uv run references/verify_flowchart.py template.excalidraw --out /tmp/cal1` and the hiring example likewise.
- [ ] **Step 2:** If any ERROR/WARN fires on either reference, tune the responsible constant (`EDGE_TOL`, `AMBIG_RATIO`, `CHAR_W`, `LABEL_NEAR`, …) or fix the detection logic, keeping ALL synthetic defect tests green — the seeded defects must still be caught. Document each tuned value with a one-line comment stating what forced it.
- [ ] **Step 3:** Re-run everything: `uv run --with pytest --with pillow python -m pytest tests/ -q` → all pass; both CLIs → `0 ERROR / 0 WARN`.
- [ ] **Step 4: Commit** — `git commit -am "Calibrate detection constants against reference charts"`

---

### Task 7: The protocol guide

**Files:**
- Create: `references/visual-verification.md`

- [ ] **Step 1: Write the guide** with exactly these sections (full text below is the deliverable — adjust only if calibration changed tool behavior):

````markdown
# Visual Verification Protocol

Run this after EVERY render, before presenting a chart. Budget: one
geometric loop (cheap), ONE full visual pass, ONE targeted re-check.
Never more. If defects survive, present the chart WITH a known-issues
list and ask the user for feedback.

## Step 1 — Geometric gate (free, loop until clean)

```bash
uv run references/verify_flowchart.py chart.excalidraw chart.png --out verify_out
```

- Fix every ERROR in the JSON (report.md gives coordinates and a fix hint).
- WARNs: fix unless you can articulate why it's a false alarm.
- Re-render, re-run, repeat until `0 ERROR`. Do NOT look at crops yet —
  pixels are expensive, geometry is free.

## Step 2 — Connectivity diff (free)

`report.md` ends with the as-drawn connections. Compare line by line
against your intended flow (the markdown grid + route plan from the
design steps). Any wrong source, target, or missing edge = fix the JSON
and go back to Step 1. An edge shown as `∅ NOWHERE` is always a bug.

## Step 3 — ONE full visual pass (budgeted)

Open `verify_out/manifest.md`. View every `tile-*.png` and every
`arrow-*.png` ONCE, answering the manifest questions per element:

- **steps/decisions/terminals**: text fully inside the shape, right lane
  and column, amber = human / white = automated.
- **arrows**: ONE clean triangle head landing ON the target's edge — no
  gap (dangling), no doubled head, no pass-through, no missing segment.
- **labels**: legible, not crossed by any line, obviously belonging to
  exactly one arrow.
- **render-only defects** the JSON can't predict: clipped glyphs, font
  fallback, overlapping antialiased strokes, anything outside the bands.

Record a verdict table as you go:

| item | verdict | defect |
|---|---|---|
| arrow "Screen CV" → "Qualified?" | FAIL | head 20px short of diamond |

## Step 4 — Fix and targeted re-check (once)

Fix all FAILs in the JSON → re-render → re-run the script. Confirm the
geometric report is still clean, then view ONLY the tiles/finding crops
covering what you changed. Do not re-run a full pass.

## Step 5 — Present, disclose, ask

Present the PNG. If anything is still unresolved, say so explicitly in a
"Known issues" list. ALWAYS end with a feedback ask, e.g.:

> Please look at the PNG at full size — do all connections, labels, and
> lane placements look right? Point me at anything off and I'll fix it.

## Defect taxonomy → standard fix

| Defect (how it looks) | Standard fix |
|---|---|
| Arrowhead floating short of its target | Extend the last point to the target's edge coordinate |
| Arrow pointing into empty space | Re-route to the intended node's edge; check the edge list in report.md |
| Label crossed by a line | Move the label out of the corridor (hug its arrow's exit, 8–14px clear) |
| Label ambiguous between two arrows | Move it within ~15px of its own arrow, away from the rival |
| Line below/outside the bands | Re-route through an empty in-table corridor (top/bottom of a lane) |
| Text clipped by its box | Shorten the text (≤2 lines, ≤20 chars/line) or widen the node |
| Doubled/broken arrowhead | `endArrowhead: "triangle"` (0.18.0 export bug) |
| Node overlapping node / straddling lanes | Re-place into its cell; grow the canvas, never shrink gaps |
````

- [ ] **Step 2: Commit** — `git add references/visual-verification.md && git commit -m "Add visual verification protocol guide"`

---

### Task 8: Wire into SKILL.md, SETUP.md, README.md

**Files:**
- Modify: `SKILL.md` (the "Render & verify" section, lines 51–70, and the "Common mistakes" table)
- Modify: `SETUP.md` (step 1 copy command; Verify section)
- Modify: `README.md` (Verify row; "It checks its own work" bullet)

- [ ] **Step 1: Replace SKILL.md "Render & verify" section body** with:

```markdown
## Render & verify (mandatory before presenting)

Render with the excalidraw-diagram skill's renderer (installed per `SETUP.md`):

```bash
cd ~/.claude/skills/excalidraw-diagram/references && uv run python render_excalidraw.py <file.excalidraw>
```

Then run the verification protocol — **`references/visual-verification.md`, mandatory, no exceptions**:

```bash
uv run ~/.claude/skills/miro-flowchart/references/verify_flowchart.py <file.excalidraw> <file.png> --out verify_out
```

The script audits the geometry (dangling arrows, labels crossed by lines,
escaped routes, convention breaches), prints the as-drawn connection list to
diff against your grid, and slices the PNG into tiles + a per-element
checklist manifest. Protocol budget: loop the free geometric gate until
clean → ONE full visual pass over the tiles → fix → ONE targeted re-check →
present with a mandatory feedback ask. The Read tool downscales big PNGs and
hides defects — only ever judge the PNG through the generated crops.
```

Add one row to the Common mistakes table:

```markdown
| Skipping the verification protocol (or eyeballing the full PNG instead of the tiles) | Run `verify_flowchart.py`; follow `references/visual-verification.md` |
```

- [ ] **Step 2: Update SETUP.md step 1** to copy `references/` too:

```bash
mkdir -p ~/.claude/skills/miro-flowchart
cp -R SKILL.md template.excalidraw template.png examples references ~/.claude/skills/miro-flowchart/
```

And append to the Verify section:

```bash
uv run ~/.claude/skills/miro-flowchart/references/verify_flowchart.py \
  ~/.claude/skills/miro-flowchart/examples/hiring-process.excalidraw
```
Expected output: `0 ERROR / 0 WARN — ...`

- [ ] **Step 3: Update README.md** — Verify row of the "How It Works" table becomes:

```markdown
| **Verify** | Runs a geometric audit straight off the JSON (dangling arrows, labels crossed by lines, escaped routes, as-drawn connection list), then one budgeted visual pass over auto-generated native-resolution tiles with a per-element checklist — and always ends by asking you to confirm the result. |
```

And the "It checks its own work" bullet becomes:

```markdown
- **It checks its own work — deterministically.** A verification script audits the chart's geometry from the JSON (every connection, label, and route), then slices the PNG into native-resolution tiles the agent must inspect against a generated checklist. One budgeted pass, explicit known-issues disclosure, and a feedback ask at the end.
```

- [ ] **Step 4:** Re-read all three files start to finish for coherence (no stale references to the old free-form verify loop).
- [ ] **Step 5: Commit** — `git commit -am "Wire verification protocol into skill, setup, and readme"`

---

### Task 9: Eval harness — seed_defects.py

**Files:**
- Create: `eval/seed_defects.py`
- Create: `tests/test_seed_defects.py`

**Interfaces:**
- Produces CLI: `uv run eval/seed_defects.py <chart.excalidraw> --seed N --count K --out <case.excalidraw>` → writes mutated chart + `<case>.truth.json` (list of `{"mutator": str, "detail": str}`). Python API: `MUTATORS: dict[str, callable]`, `seed(data: dict, rng: random.Random, count: int) -> (data, truth: list)`.
- Mutators (each takes `(data, rng)`, mutates in place, returns a truth dict or `None` if not applicable): `dangling_arrow` (trim last segment 40–80px short), `arrow_to_nowhere` (move end point ≥150px into empty band space, ≥60px from every node), `label_onto_line` (center a flow label on a random arrow segment midpoint), `line_below_table` (reroute an arrow's mid-points 150px below the lowest band), `overlap_nodes` (shift a node 60% of its width toward its nearest same-lane neighbor), `text_overflow` (replace a bound text with `"Coordinate cross-functional alignment"`), `wrong_arrowhead` (set `endArrowhead: "arrow"`), `detach_label` (move a yes/no label to the midpoint between two arrows).

- [ ] **Step 1: Write failing tests**

`tests/test_seed_defects.py`:
```python
import json
import random
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "eval"))

import seed_defects as sd
import verify_flowchart as vf


def _load():
    return json.loads(
        (REPO / "examples/hiring-process.excalidraw").read_text())


def test_every_mutator_produces_a_detectable_defect(tmp_path):
    for name, fn in sd.MUTATORS.items():
        data = _load()
        truth = fn(data, random.Random(42))
        assert truth is not None, name
        p = tmp_path / f"{name}.excalidraw"
        p.write_text(json.dumps(data))
        chart = vf.load_chart(p)
        findings, edges = vf.run_audit(chart)
        bad = [f for f in findings if f.severity in ("ERROR", "WARN")]
        # every geometric mutator must trip the audit; visual-only ones may not
        if name != "detach_label":       # detach_label may be WARN-only D3
            assert bad, f"{name} produced no findings"


def test_seed_writes_truth(tmp_path):
    data = _load()
    data2, truth = sd.seed(data, random.Random(7), 4)
    assert len(truth) == 4
    assert all("mutator" in t and "detail" in t for t in truth)


def test_cli(tmp_path):
    import subprocess
    out = tmp_path / "case.excalidraw"
    r = subprocess.run(
        [sys.executable, str(REPO / "eval/seed_defects.py"),
         str(REPO / "examples/hiring-process.excalidraw"),
         "--seed", "3", "--count", "4", "--out", str(out)],
        capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert out.exists()
    truth = json.loads(out.with_suffix(".truth.json").read_text())
    assert len(truth) == 4
```

- [ ] **Step 2: Run tests, verify they fail.**

- [ ] **Step 3: Write `eval/seed_defects.py`**

```python
#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Inject known defects into a swimlane flowchart, for evaluating the
visual-verification protocol. Writes the mutated chart plus a sealed
ground-truth JSON — do NOT read the truth file until reviews are recorded.

Usage:
    uv run eval/seed_defects.py chart.excalidraw --seed 7 --count 4 --out case.excalidraw
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path


def _els(data):
    return [e for e in data["elements"] if not e.get("isDeleted")]


def _nodes(data):
    texts = {e.get("containerId") for e in _els(data)
             if e.get("type") == "text" and e.get("containerId")}
    return [e for e in _els(data)
            if e.get("type") in ("rectangle", "diamond", "ellipse")
            and e.get("id") in texts]


def _arrows(data, solid_only=False):
    out = [e for e in _els(data) if e.get("type") == "arrow"]
    if solid_only:
        out = [e for e in out if e.get("strokeStyle") != "dashed"]
    return out


def _flow_labels(data):
    """Free text likely to be a yes/no or edge label (short, small font)."""
    return [e for e in _els(data)
            if e.get("type") == "text" and not e.get("containerId")
            and len(e.get("text", "")) <= 25 and e.get("fontSize", 20) <= 14
            and e.get("y", 0) > 140]     # below title / header zone


def _bands(data):
    return [e for e in _els(data) if e.get("type") == "rectangle"
            and e.get("strokeColor") == "transparent"]


def _near_node(data, x, y, radius=60):
    for n in _nodes(data):
        if (n["x"] - radius <= x <= n["x"] + n["width"] + radius
                and n["y"] - radius <= y <= n["y"] + n["height"] + radius):
            return True
    return False


def dangling_arrow(data, rng):
    a = rng.choice(_arrows(data, solid_only=True))
    pts = a["points"]
    lx, ly = pts[-1]
    px, py = pts[-2]
    dx, dy = lx - px, ly - py
    d = (dx * dx + dy * dy) ** 0.5
    if d < 90:
        return None
    trim = rng.uniform(40, 80) / d
    pts[-1] = [lx - dx * trim, ly - dy * trim]
    return {"mutator": "dangling_arrow",
            "detail": f"arrow id={a['id']} end trimmed short of its target"}


def arrow_to_nowhere(data, rng):
    for _ in range(50):
        a = rng.choice(_arrows(data, solid_only=True))
        lx, ly = a["points"][-1]
        ox = a["x"] + lx + rng.choice([-1, 1]) * rng.uniform(150, 260)
        oy = a["y"] + ly + rng.uniform(40, 90)
        if not _near_node(data, ox, oy):
            a["points"][-1] = [ox - a["x"], oy - a["y"]]
            return {"mutator": "arrow_to_nowhere",
                    "detail": f"arrow id={a['id']} end moved to empty space "
                              f"({ox:.0f},{oy:.0f})"}
    return None


def label_onto_line(data, rng):
    labels = _flow_labels(data)
    if not labels:
        return None
    l = rng.choice(labels)
    a = rng.choice(_arrows(data))
    pts = a["points"]
    i = rng.randrange(len(pts) - 1)
    mx = a["x"] + (pts[i][0] + pts[i + 1][0]) / 2
    my = a["y"] + (pts[i][1] + pts[i + 1][1]) / 2
    l["x"] = mx - l.get("width", 30) / 2
    l["y"] = my - l.get("height", 16) / 2
    return {"mutator": "label_onto_line",
            "detail": f"label {l.get('text')!r} centered on arrow "
                      f"id={a['id']} segment {i}"}


def line_below_table(data, rng):
    bands = _bands(data)
    if not bands:
        return None
    bottom = max(b["y"] + b["height"] for b in bands)
    cands = [a for a in _arrows(data, solid_only=True)
             if len(a["points"]) >= 3]
    if not cands:
        return None
    a = rng.choice(cands)
    pts = a["points"]
    drop = bottom + 150 - a["y"]
    for p in pts[1:-1]:
        p[1] = drop
    return {"mutator": "line_below_table",
            "detail": f"arrow id={a['id']} rerouted 150px below the bands"}


def overlap_nodes(data, rng):
    nodes = [n for n in _nodes(data) if n["type"] == "rectangle"]
    for _ in range(50):
        n = rng.choice(nodes)
        same_lane = [m for m in nodes if m is not n
                     and abs(m["y"] - n["y"]) < 40]
        if not same_lane:
            continue
        m = min(same_lane, key=lambda m: abs(m["x"] - n["x"]))
        shift = (m["x"] - n["x"]) * 0.6
        # move the node AND its bound text
        for e in _els(data):
            if e is n or e.get("containerId") == n.get("id"):
                e["x"] += shift
        return {"mutator": "overlap_nodes",
                "detail": f"node id={n['id']} shifted {shift:.0f}px into "
                          f"id={m['id']}"}
    return None


def text_overflow(data, rng):
    nodes = [n for n in _nodes(data) if n["type"] == "rectangle"]
    n = rng.choice(nodes)
    for e in _els(data):
        if e.get("containerId") == n.get("id"):
            e["text"] = "Coordinate cross-functional alignment"
            e["originalText"] = e["text"]
            return {"mutator": "text_overflow",
                    "detail": f"node id={n['id']} text replaced with a "
                              f"37-char line"}
    return None


def wrong_arrowhead(data, rng):
    a = rng.choice(_arrows(data, solid_only=True))
    a["endArrowhead"] = "arrow"
    return {"mutator": "wrong_arrowhead",
            "detail": f"arrow id={a['id']} endArrowhead set to 'arrow'"}


def detach_label(data, rng):
    labels = [l for l in _flow_labels(data)
              if l.get("text", "").lower().startswith(("yes", "no"))]
    arrows = _arrows(data)
    if not labels or len(arrows) < 2:
        return None
    l = rng.choice(labels)
    a1, a2 = rng.sample(arrows, 2)
    m1 = (a1["x"] + a1["points"][-1][0], a1["y"] + a1["points"][-1][1])
    m2 = (a2["x"] + a2["points"][0][0], a2["y"] + a2["points"][0][1])
    l["x"] = (m1[0] + m2[0]) / 2
    l["y"] = (m1[1] + m2[1]) / 2
    return {"mutator": "detach_label",
            "detail": f"label {l.get('text')!r} moved between arrows "
                      f"id={a1['id']} and id={a2['id']}"}


MUTATORS = {
    "dangling_arrow": dangling_arrow,
    "arrow_to_nowhere": arrow_to_nowhere,
    "label_onto_line": label_onto_line,
    "line_below_table": line_below_table,
    "overlap_nodes": overlap_nodes,
    "text_overflow": text_overflow,
    "wrong_arrowhead": wrong_arrowhead,
    "detach_label": detach_label,
}


def seed(data, rng, count):
    truth = []
    names = list(MUTATORS)
    rng.shuffle(names)
    for name in names:
        if len(truth) >= count:
            break
        t = MUTATORS[name](data, rng)
        if t:
            truth.append(t)
    return data, truth


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("chart", type=Path)
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--count", type=int, default=4)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    data = json.loads(args.chart.read_text(encoding="utf-8"))
    data, truth = seed(data, random.Random(args.seed), args.count)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(data), encoding="utf-8")
    args.out.with_suffix(".truth.json").write_text(
        json.dumps(truth, indent=2), encoding="utf-8")
    print(f"{len(truth)} defects → {args.out} (truth sealed alongside — "
          f"do not read before reviewing)")


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run tests, verify pass.**
- [ ] **Step 5: Commit** — `git add eval/ tests/test_seed_defects.py && git commit -m "Add seeded-defect eval harness"`

---

### Task 10: Run the eval — A vs B, log results

**Files:**
- Create: `eval/README.md`
- Create: `eval/cases/` (gitignored artifacts OK to keep out; only README results are committed)

- [ ] **Step 1: Generate 3 cases** (seeds 11, 22, 33; 4 defects each) into the scratchpad, render each with the render engine.
- [ ] **Step 2: Blind A run per case:** WITHOUT running verify_flowchart.py and WITHOUT reading any `.truth.json`, review each rendered PNG following ONLY the old SKILL.md prose method (downscaled view + a few ad-hoc native crops). Write down every defect found per case BEFORE proceeding.
- [ ] **Step 3: Blind B run per case:** run the full protocol (`verify_flowchart.py` + manifest pass). Record every defect found.
- [ ] **Step 4: Unseal truths and score.** Detection = the recorded defect matches the mutator's element and category. Compute per-protocol detection rates.
- [ ] **Step 5: Write `eval/README.md`:** how to regenerate cases, the honesty protocol (truth stays sealed until both runs recorded), and the results table (per case: seeded defects, A found, B found, rates). State pass/fail against the acceptance criteria (B ≥ 90%, B > A, zero false positives on the two reference charts).
- [ ] **Step 6:** If B < 90% or B ≤ A: diagnose which defect class slipped through, strengthen the responsible detection or manifest question, and re-run the eval with NEW seeds (44, 55, 66) — never re-score on seeds you've already unsealed.
- [ ] **Step 7: Commit** — `git add eval/README.md && git commit -m "Add eval results: seeded-defect detection A vs B"`

---

## Self-Review

- **Spec coverage:** D1–D14 all implemented (Tasks 2–4); crops+manifest (Task 5); protocol guide with budget + feedback ask (Task 7); SKILL/SETUP/README (Task 8); eval with ≥90%/B>A/zero-false-positive criteria (Tasks 9–10); staleness D12 (Task 4); no-crash error handling via classification fallbacks + CLI exit code 2 (Tasks 1, 5). Label–node overlap from the user's image 3 is D14 (Task 3).
- **Placeholder scan:** all steps carry complete code or exact text; no TBDs.
- **Type consistency:** `load_chart → Chart`, `make_edges(chart) → list[Edge]`, `run_audit(chart, png_size) → (findings, edges)`, `generate_crops(...) → dict` with `transform` key consumed by `write_manifest` — signatures match across tasks.
