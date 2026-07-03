# Verification eval — does the protocol beat eyeballing?

This folder holds the harness that proves the visual-verification protocol
(`references/visual-verification.md` + `references/verify_flowchart.py`,
"protocol B") catches more real defects than the prose-only inspection loop
it replaced ("protocol A").

## How it works

`seed_defects.py` injects randomized, categorized defects into a known-good
chart and writes a **sealed ground truth** next to the mutated file:

```bash
uv run eval/seed_defects.py examples/hiring-process.excalidraw \
  --seed 11 --count 4 --out /tmp/cases/case-11.excalidraw
# → case-11.excalidraw + case-11.truth.json (do NOT read before reviewing)
```

Render each case with the excalidraw-diagram renderer, then run two **blind**
reviews per case — one following only the old SKILL.md prose method (A), one
following the new protocol (B) — and only unseal the truth files after both
reviews are recorded. Blind = the reviewer never sees the truth JSON, the
pristine source chart, this harness, or the other reviewer's report.

## Results — 2026-07-03, seeds 11/22/33, 4 defects each, reviewers on Opus

| Case | Seeded defects | A found | B found |
|---|---|---|---|
| 11 | arrow_to_nowhere, dangling_arrow, label_onto_line, text_overflow | 4/4 | 4/4 |
| 22 | wrong_arrowhead, detach_label, text_overflow, line_below_table | 4/4 | 4/4 |
| 33 | wrong_arrowhead, dangling_arrow, overlap_nodes*, line_below_table | 3/4 | 4/4 |
| **Total** | | **11/12 (91.7%)** | **12/12 (100%)** |

False positives: A **1** (flagged the double "no" label on a long return edge
— the skill's conventions *require* labels at both ends), B **0** (every extra
audit line was correctly triaged as a false alarm or a cascade symptom).

Reference-chart calibration: the untouched `examples/hiring-process.excalidraw`
and `template.excalidraw` both audit **0 ERROR / 0 WARN** (enforced by
`tests/test_detections.py`), so the audit is not trading detection for noise.

**Acceptance criteria (from the design spec): all met.** B ≥ 90% ✓ (100%),
B strictly > A ✓ (12 > 11), zero false positives on the references ✓.

## What the numbers hide

- **Every seeded defect B found was flagged by the free geometric audit
  before a single image was viewed.** The visual pass confirmed them and
  added one finding the audit structurally cannot see (a line passing through
  its *own* source diamond). That layering is the point: geometry first,
  pixels second.
- **A's 91.7% overstates the old method.** The blind A-reviewers were told to
  hunt for defects with a checklist and unlimited native crops — a much
  stronger setup than real authoring, where the agent reviews its own chart
  under confirmation bias (the failure mode that motivated this feature). The
  defect A missed (`wrong_arrowhead`) is exactly the render-only class that
  eyeballing tends to miss; A caught it in case 22 only because comparison
  arrowheads happened to sit adjacent.
- **B's determinism is the real win**: `report.md` names each defect with
  element ids and coordinates, so the fix loop needs no judgment about where
  to look, and an arrow can't be forgotten because it has its own manifest
  line.
- Cost per case (Opus): A ~75–90k tokens, B ~113–162k. B pays roughly 1.5×
  for guaranteed coverage plus exact fix locations.

\* `overlap_nodes` note: with far-apart same-lane neighbors the 60% shift can
displace the node without producing a literal overlap (case 33 moved
"Interview candidate" 1212px, severing its connections instead). The audit
still fires (D1 dangling + D13 orphan) and both reviewers caught it, but the
mutator name is approximate for wide charts.

## Re-running

Use fresh seeds every time truths from a previous round have been unsealed —
never re-score on seeds you've already looked at. Keep A and B reviewers on
the same model, or the comparison measures the model, not the method.
