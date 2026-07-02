# Visual Verification of Rendered Flowchart PNGs — Design

**Date:** 2026-07-02
**Status:** Approved (approach B chosen by user; token budget and eval requirement set by user)

## Problem

The miro-flowchart skill renders Excalidraw JSON to PNG and asks the agent to "inspect at native resolution" — but the instruction is loose prose. Nothing forces the agent to look at *every* node, arrow, and label, and nothing verifies the drawn connections match the intended flow. Result: charts that look fine in the Excalidraw editor ship with broken PNGs. Observed failure modes (user-provided examples):

1. **Dangling arrowhead** — arrow stops short of its target node, arrowhead floating in empty space.
2. **Label buried by a line** — an arrow polyline passes through a label's text, making it illegible.
3. **Arrow to nowhere** — an arrow whose endpoint sits in an empty cell, connected to nothing.
4. **Label misplacement/ambiguity** — a yes/no label overlapping a shape edge or equidistant from two arrows.
5. **Line escaping the table** — a connector routed below/outside the lane bands.

These are examples, not a definitive list — the verification must find these *and other* failures on its own.

## Solution overview

Two new files under `references/`, installed with the skill, plus doc updates and a dev-time eval harness:

```
references/verify_flowchart.py      # geometric audit + crop generator (self-contained, PEP 723)
references/visual-verification.md   # the protocol the agent follows
eval/seed_defects.py                # dev-time: injects known failures into a good chart
eval/README.md                      # eval protocol + results log
SKILL.md                            # Render & verify section rewritten to mandate the protocol
SETUP.md                            # install copies references/
README.md                           # Verify row updated
```

Design principle: **catch everything computable from geometry before spending any vision tokens; use the visual pass only for what geometry can't predict** (font-metric clipping, arrowhead rendering, visual ambiguity).

## Component 1: `verify_flowchart.py`

Self-contained script, PEP 723 inline metadata (dependency: Pillow only), run as:

```bash
uv run references/verify_flowchart.py chart.excalidraw chart.png --out <dir>
```

No modifications to the excalidraw-diagram render engine or its venv.

### Layer 1 — geometric audit (automated, zero vision tokens)

Parses the `.excalidraw`, classifies elements:

- **Nodes**: rectangles / diamonds / ellipses with bound text (via `boundElements`/`containerId`).
- **Arrows**: solid (main flow) vs dashed (secondary), with absolute polylines from `x, y + points`.
- **Free labels**: unbound text elements (yes/no, edge labels, captions).
- **Table furniture**: lane bands (wide transparent-stroke rectangles), header row, dividers, title/legend — excluded from node checks, used to compute table bounds.

Detections (severity in parentheses):

| # | Check | Catches |
|---|-------|---------|
| D1 | Arrow endpoint not within tolerance (~15 px) of a node boundary (ERROR) | dangling arrowheads, arrows to nowhere |
| D2 | Label bbox intersects an arrow polyline (ERROR) | labels buried by lines |
| D3 | Label nearly equidistant from two arrows — nearest vs. 2nd-nearest distance ratio > 0.6 (WARN) | ambiguous label attachment |
| D4 | Arrow polyline crosses a node's interior, excluding its own endpoints' nodes (ERROR) | arrows through shapes |
| D5 | Node bbox intersects another node bbox (ERROR) | overlapping nodes |
| D6 | Node bbox straddles a lane-band boundary (WARN) | ambiguous lane membership |
| D7 | Any polyline point / element bbox outside the union of lane bands + header (ERROR) | lines escaping the table |
| D8 | Bound-text width estimate exceeds container width, or > 2 lines (WARN) | text overflow risk |
| D9 | `endArrowhead != "triangle"` (ERROR) | the 0.18.0 doubled-arrowhead export bug |
| D10 | Diamond with > 2 outgoing solid arrows, or an exit missing a nearby yes/no label (ERROR/WARN) | convention breaches |
| D11 | More than one start or end ellipse (ERROR) | convention breach |
| D12 | PNG dimensions inconsistent with JSON bbox × scale (ERROR) | inspecting a stale render |
| D13 | **As-drawn edge list**: nearest node to each arrow endpoint, printed as `A → B [label]`; plus unreachable nodes and non-terminal dead ends (INFO/WARN) | wrong connections — agent diffs against intended grid |

Output: `report.md` in the out-dir — findings grouped ERROR → WARN → INFO, each with element ids, coordinates, and a one-line suggested fix; the as-drawn edge list at the end.

**Loop rule:** the agent fixes all geometric ERRORs and re-runs Layer 1 until clean *before* generating crops. This is cheap (no rendering, no vision) and catches most observed failure modes.

### Layer 2 — crop generation (PNG-side)

Recomputes the renderer's exact coordinate transform (bounding box over non-deleted elements, +80 px padding, scale inferred from `png_width / diagram_width` — never assumed). Emits into the out-dir:

- **Content-aware tiles** — overlapping crops (~2000 px long edge, ≥10% overlap), skipping tiles that contain no elements. Target ~15–25 tiles for a full chart. Named `tile-r{row}c{col}.png`.
- **Targeted crops** — one per Layer-1 finding (`finding-{NN}.png`), with context margin, for verifying fixes after a re-render.
- **`manifest.md`** — per tile: the elements whose bboxes intersect it (node texts, arrows as `from → to`, labels) and the per-element yes/no checks. An element appearing in multiple tiles is assigned to one primary tile (checked once).

## Component 2: `references/visual-verification.md` (the protocol)

Mandatory after every render, before presenting. Steps:

1. **Geometric gate:** run the script; fix all ERRORs in the JSON; re-render; re-run until geometrically clean.
2. **Diff connectivity:** compare the as-drawn edge list against the intended roles × phases grid and route plan. Any mismatch = fix before looking at pixels.
3. **One full visual pass:** view every tile once; for each manifest item answer the fixed checks — arrowhead lands ON the target's edge (not short, not inside); label legible, not crossed by any line, unambiguously attached; text fully inside its box, ≤2 lines; nothing outside the bands; node colors match human/automated semantics. Record a verdict table (element → pass/fail + defect).
4. **Fix & targeted re-check:** fix failures, re-render, re-run the script, view **only the affected tiles/targeted crops**.
5. **Stop.** No further full passes. Present the chart; if anything remains unresolved, list it explicitly as known issues.
6. **Mandatory feedback ask:** always end by asking the user to look at the PNG at full size and point out anything off — the escape valve instead of an endless loop.

**Token budget (user requirement):** one full visual pass + one targeted re-check, then hand off to the user. The skill must not iterate indefinitely.

Includes a defect taxonomy table (the five observed failure modes + render-only defects like font-metric clipping and doubled arrowheads) with the standard fix for each.

## Component 3: doc updates

- **SKILL.md** — the "Render & verify" section shrinks to: render command + "run the visual-verification protocol (`references/visual-verification.md`) — mandatory before presenting" + the budget rule. Detail moves to the guide. Common-mistakes table gains "trusting geometry without the visual pass / trusting eyes without the geometric audit".
- **SETUP.md** — step 1 copies `references/` too; verify step optionally runs the script on the example.
- **README.md** — "Verify" row describes deterministic verification (geometric audit + budgeted visual pass); "It checks its own work" bullet updated.

## Component 4: eval harness (user requirement — prove B > A)

`eval/seed_defects.py` takes `examples/hiring-process.excalidraw` and injects randomized defects drawn from the failure categories (seeded RNG, `--seed N --count K`): retarget an arrow endpoint into empty space, shift a label onto a polyline, route a line below the bands, overlap two nodes, overflow a label's text, un-triangle an arrowhead, detach a yes/no label. Writes the mutated `.excalidraw` + a **sealed ground-truth JSON** (not read until scoring).

Protocol per case: render → **blind A run** (review the PNG following only the current SKILL.md prose method) → **blind B run** (full new protocol) → unseal ground truth → score.

Success criteria:

- B detects **≥ 90%** of seeded defects across cases.
- B strictly outperforms A on the same cases.
- **Zero false positives** on the two untouched reference files: `examples/hiring-process.excalidraw` and `template.excalidraw` must both pass clean (calibration against noise — dashed feeds, side outputs, and loop-backs are legitimate patterns and must not trigger findings).

Results logged in `eval/README.md`. The harness stays in the repo (top-level `eval/`, not installed to `~/.claude/skills/`) for regression when the skill changes.

## Error handling

- Script never crashes on odd JSON: missing fields default, unknown element types are listed as "unclassified" INFO findings.
- Missing/empty PNG, or PNG–JSON dimension mismatch → clear ERROR message, still runs Layer 1.
- Classification uncertainty (e.g., a rectangle that might be a band or a node) resolved by heuristics (bands: width ≈ table width, `strokeColor: "transparent"`); misclassifications surface as INFO so the agent can judge.

## Out of scope

- No subagent dispatch (user decision — works on any agent runtime, no Claude Code dependency).
- No changes to the excalidraw-diagram render engine.
- No automatic fixing — the script reports; the agent edits the JSON.
