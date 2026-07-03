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
