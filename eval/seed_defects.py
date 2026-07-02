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
    # only arrows whose last segment is long enough to trim 40-80px from
    cands = []
    for a in _arrows(data, solid_only=True):
        pts = a["points"]
        lx, ly = pts[-1]
        px, py = pts[-2]
        d = ((lx - px) ** 2 + (ly - py) ** 2) ** 0.5
        if d >= 90:
            cands.append((a, d))
    if not cands:
        return None
    a, d = rng.choice(cands)
    pts = a["points"]
    lx, ly = pts[-1]
    px, py = pts[-2]
    dx, dy = lx - px, ly - py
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
    # A strike-through only buries text when the line runs a long way
    # through the box (the audit's D2 needs >40px), so a tiny yes/no tag
    # on a vertical segment is invisible to it. Pick a WIDE label and a
    # long HORIZONTAL segment, landing right of the lane rail so the
    # label still classifies as flow text.
    labels = [e for e in _els(data)
              if e.get("type") == "text" and not e.get("containerId")
              and e.get("width", 0) >= 60 and e.get("y", 0) > 140]
    if not labels:
        return None
    l = rng.choice(labels)
    segs = []
    for a in _arrows(data):
        pts = a["points"]
        for i in range(len(pts) - 1):
            dx = pts[i + 1][0] - pts[i][0]
            dy = pts[i + 1][1] - pts[i][1]
            if abs(dy) <= 2 and abs(dx) >= 80:
                segs.append((a, i))
    if not segs:
        return None
    rail = min((e.get("x", 0) for e in _els(data) if e.get("type") == "line"),
               default=0)
    rng.shuffle(segs)
    for a, i in segs:
        pts = a["points"]
        mx = a["x"] + (pts[i][0] + pts[i + 1][0]) / 2
        my = a["y"] + (pts[i][1] + pts[i + 1][1]) / 2
        if mx <= rail + 60:      # would land in the lane rail
            continue
        l["x"] = mx - l.get("width", 30) / 2
        l["y"] = my - l.get("height", 16) / 2
        return {"mutator": "label_onto_line",
                "detail": f"label {l.get('text')!r} centered on arrow "
                          f"id={a['id']} segment {i}"}
    return None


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
