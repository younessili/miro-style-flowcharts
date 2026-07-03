from pathlib import Path

from helpers import mk_band, mk_node, mk_text, mk_arrow, write_chart
import verify_flowchart as vf

REPO = Path(__file__).resolve().parent.parent


def _codes(findings):
    return {f.code for f in findings}


def test_label_buried_by_line(tmp_path):
    header = mk_band(0, 0, 1200, 52, "#f1f5f9")
    lane = mk_band(0, 52, 1200, 348)
    a = mk_node(100, 100, text="A"); b = mk_node(600, 100, text="B")
    lbl = mk_text(400, 124, "feeds the next confirm")   # sits ON the line y=132
    arr = mk_arrow([[280, 132], [600, 132]])
    c = vf.load_chart(write_chart(tmp_path, header, lane, a, b, lbl, arr))
    assert "D2" in _codes(vf.check_label_collisions(c))


def test_label_overlapping_node(tmp_path):
    header = mk_band(0, 0, 1200, 52, "#f1f5f9")
    lane = mk_band(0, 52, 1200, 348)
    d = mk_node(100, 100, w=190, h=100, shape="diamond", text="Fix?")
    lbl = mk_text(270, 140, "yes")                       # inside diamond bbox tip
    arr = mk_arrow([[290, 150], [400, 150]])
    c = vf.load_chart(write_chart(tmp_path, header, lane, d, lbl, arr))
    assert "D14" in _codes(vf.check_label_collisions(c))


def test_clean_label_no_findings(tmp_path):
    header = mk_band(0, 0, 1200, 52, "#f1f5f9")
    lane = mk_band(0, 52, 1200, 348)
    a = mk_node(100, 100, text="A"); b = mk_node(600, 100, text="B")
    lbl = mk_text(420, 106, "yes")                       # 12px above the line
    arr = mk_arrow([[280, 132], [600, 132]])
    c = vf.load_chart(write_chart(tmp_path, header, lane, a, b, lbl, arr))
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
    a = mk_node(100, 80, text="A")       # y 80..144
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
        assert bad == [], f"{f}: {[(b.code, b.message) for b in bad]}"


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
