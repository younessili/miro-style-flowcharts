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
`arrow-*.png` corridor crop ONCE, answering the manifest questions per
element:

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
geometric report is still clean, then view ONLY the `tile-*.png` /
`finding-*.png` crops covering what you changed. Do not re-run a full
pass.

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
