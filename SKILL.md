---
name: miro-flowchart
description: Use when the user asks for a swimlane or cross-functional process flowchart (roles × phases, "miro-style" workflow chart, business process diagram), wants a process doc or business model visualized as a flow, or runs /miro-flowchart.
---

# Miro-Style Swimlane Flowchart

Build cross-functional swimlane flowcharts as Excalidraw JSON: **phases on the X axis, roles on the Y axis, table first, flow second.** Output is a `.excalidraw` file plus a rendered PNG, verified at native resolution before presenting.

**Two reference files ship with this skill — use both before designing:**

- `examples/hiring-process.png` — the gold-standard *look*: airy spacing, short box labels, thin orthogonal lines, full-width pastel lane bands, small start/end circles, one decision per diamond. Read it first. (`examples/hiring-process.excalidraw` is its editable source — a complete worked example with loop-backs.)
- `template.excalidraw` — the *construction blueprint*: a generic chart with working element JSON for every pattern (lane bands, header row, dividers, all node types with bound text, yes/no branches, loop-backs, dashed feeds, side outputs, legend). Copy element structures from it instead of writing JSON from scratch; `template.png` shows what it renders to.

**Iron rule: never build the chart and the background table together.** The table is scaffolding; the flow is placed into it cell by cell. Mixing the two steps is the #1 cause of unreadable charts.

## The Algorithm

1. **Extract roles and phases** from the source material. Roles = who/what acts (lanes, top→bottom roughly in order of appearance). Phases = lifecycle stages (columns, left→right). Aim for ≤6 lanes, ≤6 phases.
2. **Write the grid as a markdown table first** (roles × phases) and place every action into a cell: walk each action through the cells top-left onward until role AND phase match. No match → you're missing a role/phase, or the action is too detailed — abstract it.
3. **Plan connector routes on paper before any JSON.** Target zero line crossings. Keep corridors empty for return loops (top of a lane, bottom of a lane). One crossing is acceptable; two means re-route or re-order lanes. **Order lanes so roles that hand off frequently sit adjacent** — it turns long jumps into short arrows.
4. **Build the JSON in sections, in this order:** (a) title + table (bands, header row, dividers, lane/phase labels, legend), (b) nodes lane by lane, (c) connectors + yes/no labels. Namespace seeds per section (100xxx, 200xxx…).
5. **Render → verify → fix** until the geometric audit is clean, then one budgeted visual pass (see Render & verify below).

## Conventions (non-negotiable)

| Element | Rule |
|---|---|
| Start / end | Ellipses. Exactly one start event, one end state. No other terminal shapes — a chain that "just stops" must be dashed (info) or rerouted. |
| Decision | Diamond, **yes/no only, max 2 outputs** (inputs unlimited). Amber when a human decides, white when an automated step / agent checks. Can't reduce to yes/no? Abstract it and note the hidden complexity for a later sub-chart. |
| Human step | Amber fill `#fde68a`, stroke `#b45309`. |
| Automated / agent step | White fill, stroke `#334155`. |
| Main flow line | Solid, strokeWidth 2, `#334155`. |
| Secondary (data, info, learning) | Dashed, strokeWidth 1, `#64748b`. Never main flow. |
| Node text | ≤2 lines, ≤20 chars/line, verb-first, plain words a new employee understands (no internal jargon). |
| Labels | "yes"/"no" at every diamond exit. Long return edges get a label at BOTH ends. Never place labels inside arrow corridors. |
| Stay inside the table | Every flow line and label lives inside the table. Route long returns through an empty corridor at the top or bottom of a lane — never above or outside the bands. |
| Chart label | Title + small caption: zoom level (e.g. "MACRO-LEVEL FLOW"), version, date. Legend line under the table. |

Lane bands: light pastels, full width, `strokeColor: "transparent"` (e.g. `#ffedd5`, `#ede9fe`, `#e2e8f0`, `#fce7f3`, `#dbeafe`, `#d1fae5`). Header row `#f1f5f9`. Column dividers `#cbd5e1` sw1. Avoid a yellow/orange lane if amber human-boxes will sit on it.

## Excalidraw technicals

- `fontFamily: 3`, `roughness: 0`, `opacity: 100` everywhere; bound text inside nodes (`containerId` + `boundElements`).
- **`endArrowhead: "triangle"` on every arrow — never the default `"arrow"`.** Excalidraw 0.18.0's exporter renders default arrowheads doubled/broken on horizontal arrows.
- Working geometry: lane height 175, node 180×64, diamond 190×100, ellipse 120×84, header row 52, role column 160–220 wide, phase columns 360–1200. Whitespace is a feature — grow the canvas, never shrink gaps.
- Orthogonal multi-point arrows (`points` arrays), unbound (`startBinding`/`endBinding: null`) so routes render exactly as authored.
- Element templates: see the excalidraw-diagram skill's `references/element-templates.md`.
- For non-trivial charts, generating the JSON from a small script (nodes + arrow point-lists as data) is far less error-prone than writing element JSON by hand, and makes the render→fix loop fast.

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

## Common mistakes

| Mistake | Fix |
|---|---|
| Building chart + table together | Table first, then walk cells |
| Decision with 3+ outputs or non-yes/no | Abstract to yes/no; note hidden complexity for a sub-chart |
| Default `"arrow"` arrowheads | Always `"triangle"` (0.18.0 export bug) |
| Skipping the verification protocol (or eyeballing the full PNG instead of the tiles) | Run `verify_flowchart.py`; follow `references/visual-verification.md` |
| A flow line leaving the table | Route returns through an internal corridor; keep everything inside the bands |
| Labels/captions in arrow corridors | Plan corridors in step 3; labels hug their element |
| Jargon in nodes (internal codenames) | Plain words; rename before drawing |
| Second unmarked end point | Only one end ellipse; side-chains end dashed |
| Long return edge readable only at one end | Label at exit AND landing |
