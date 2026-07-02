# Miro-Style Flowcharts

A Claude Code skill that turns any process or business model into a clean, cross-functional **swimlane flowchart** — roles down the side, phases across the top — designed, rendered, and self-corrected for you in a single session.

<p align="center">
  <img src="examples/hiring-process.png" width="100%" alt="Hiring process swimlane — roles × phases, amber human steps and white AI-agent steps" />
</p>

> Every box, lane, and arrow above was generated from a plain description of a hiring process. No drag-and-drop, no manual layout. The skill places each step in the right role-and-phase cell, routes the connectors, renders to PNG, and fixes its own layout until it's clean.

---

## What makes it different

- **Table first, flow second.** It builds the roles × phases grid as scaffolding, then drops each action into the cell where its role and phase meet — the discipline that keeps swimlanes readable.
- **An opinionated visual language.** Amber = a human step, white = an automated / AI-agent step. Diamonds are strictly yes/no. One start, one end. The chart *argues* who does what, it doesn't just draw boxes.
- **It checks its own work — deterministically.** A verification script audits the chart's geometry from the JSON (every connection, label, and route), then slices the PNG into native-resolution tiles the agent must inspect against a generated checklist. One budgeted pass, explicit known-issues disclosure, and a feedback ask at the end.

---

## Quick Start

Open [Claude Code](https://claude.ai/download) anywhere and paste this:

```
Clone https://github.com/younessili/miro-style-flowcharts.git, cd into it,
read SETUP.md, and set up the skill and its render engine. Then make me a
swimlane flowchart of <your process — e.g. "our customer onboarding" or
paste a process doc>.
```

That's it. It handles the renderer setup, then designs, renders, and refines your chart.

**Requirements:** [Claude Code](https://claude.ai/download) · [git](https://git-scm.com) · [uv](https://docs.astral.sh/uv/) · the [excalidraw-diagram](https://github.com/coleam00/excalidraw-diagram-skill) render engine (installed in [SETUP.md](SETUP.md))

---

## How It Works

A 5-step method, not a template filler:

| Step | What happens |
|------|-------------|
| **Extract** | Pulls the roles (lanes) and phases (columns) out of your description — capped at ≤6 each so the chart stays legible. |
| **Grid** | Lays the roles × phases table first and walks every action into its cell. An action that fits no cell flags a missing role/phase or a step that's too granular. |
| **Route** | Plans connectors for zero crossings, ordering lanes so frequent hand-offs become short arrows, with empty corridors reserved for return loops. |
| **Build** | Emits the Excalidraw JSON in order — table, then nodes lane by lane, then connectors and yes/no labels. |
| **Verify** | Runs a geometric audit straight off the JSON (dangling arrows, labels crossed by lines, escaped routes, as-drawn connection list), then one budgeted visual pass over auto-generated native-resolution tiles with a per-element checklist — and always ends by asking you to confirm the result. |

The conventions it enforces — amber/white steps, yes/no-only diamonds, one start + one end, every line inside the table, plain-language labels — live in [`SKILL.md`](SKILL.md). Two reference files ship with it: [`template.excalidraw`](template.excalidraw) (a construction blueprint with every element pattern) and [`examples/hiring-process.excalidraw`](examples/hiring-process.excalidraw) (the worked example above).

---

## Customize

Edit the conventions table in [`SKILL.md`](SKILL.md) to match your house style — lane colors, fonts, what counts as a human vs. automated step. Everything else is universal swimlane methodology.

---

## Credits

The render pipeline is the open-source **[excalidraw-diagram](https://github.com/coleam00/excalidraw-diagram-skill)** skill by **[@coleam00](https://github.com/coleam00)** — this skill builds its swimlane methodology on top of it. Install it as described in [SETUP.md](SETUP.md); full credit for the renderer goes to Cole.

Swimlane skill built by [Ali Younessi](https://aliyounessi.com) / OperateU.

[YouTube](https://youtube.com/@Ali_Younessi) · [Instagram](https://instagram.com/ali_younessi) · [Newsletter](https://newsletter.aliyounessi.com)

---

## License

MIT — free to use, customize, and fork. See [LICENSE](LICENSE).

The render engine ([excalidraw-diagram](https://github.com/coleam00/excalidraw-diagram-skill)) is a separate project under its own terms — it is referenced and installed separately, not redistributed here.
