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
