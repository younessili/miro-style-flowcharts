# Setup

About 5 minutes, done once. This skill is the swimlane *methodology*; it uses a separate open-source skill ([excalidraw-diagram](https://github.com/coleam00/excalidraw-diagram-skill) by [@coleam00](https://github.com/coleam00)) as its render engine. You install both into `~/.claude/skills/`.

> **Easiest path:** tell Claude Code *"read SETUP.md and set everything up for me."* It will run the steps below. Or do it manually:

## Prerequisites

- [Claude Code](https://claude.ai/download) (or any agent that reads skills from `~/.claude/skills/`)
- [git](https://git-scm.com)
- [uv](https://docs.astral.sh/uv/) — `curl -LsSf https://astral.sh/uv/install.sh | sh`

## 1. Install this skill

From your clone of this repo:

```bash
mkdir -p ~/.claude/skills/miro-flowchart
cp -R SKILL.md template.excalidraw template.png examples references ~/.claude/skills/miro-flowchart/
```

(The folder must be `miro-flowchart` so the `/miro-flowchart` command resolves.)

## 2. Install the render engine (coleam00's skill)

```bash
git clone https://github.com/coleam00/excalidraw-diagram-skill.git ~/.claude/skills/excalidraw-diagram
```

## 3. Pin Excalidraw to 0.18.0 (required)

The engine imports Excalidraw unpinned from a CDN; the current "latest" build 404s on a transitive dependency, so **every render times out** until you pin a known-good version — and this skill's arrowhead handling assumes 0.18.0.

```bash
sed -i.bak 's|@excalidraw/excalidraw?bundle|@excalidraw/excalidraw@0.18.0?bundle|' \
  ~/.claude/skills/excalidraw-diagram/references/render_template.html
```

Or edit `~/.claude/skills/excalidraw-diagram/references/render_template.html` by hand:

```diff
- import { exportToSvg } from "https://esm.sh/@excalidraw/excalidraw?bundle";
+ import { exportToSvg } from "https://esm.sh/@excalidraw/excalidraw@0.18.0?bundle";
```

## 4. Set up the renderer

```bash
cd ~/.claude/skills/excalidraw-diagram/references
uv sync
uv run playwright install chromium
```

(`playwright install chromium` downloads a headless browser, ~150 MB. One time.)

## Verify

```bash
cd ~/.claude/skills/excalidraw-diagram/references
uv run python render_excalidraw.py ~/.claude/skills/miro-flowchart/examples/hiring-process.excalidraw
```

A PNG next to the `.excalidraw` file = you're done. (If it times out, step 3 didn't take.)

Then check the verification script:

```bash
uv run ~/.claude/skills/miro-flowchart/references/verify_flowchart.py \
  ~/.claude/skills/miro-flowchart/examples/hiring-process.excalidraw
```

Expected output: `0 ERROR / 0 WARN — verify_out/report.md`

## Use it

In Claude Code: `/miro-flowchart`, or just *"make a swimlane flowchart of &lt;your process&gt;."*
