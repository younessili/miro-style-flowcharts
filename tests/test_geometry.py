from pathlib import Path

from helpers import mk_band, mk_node, mk_arrow, write_chart
import verify_flowchart as vf

REPO = Path(__file__).resolve().parent.parent


def _mini(tmp_path, arrow_pts):
    band = mk_band(0, 0, 1200, 400)
    a = mk_node(100, 100, text="A")          # bbox 100..280 x, 100..164 y
    b = mk_node(600, 100, text="B")
    arr = mk_arrow(arrow_pts)
    p = write_chart(tmp_path, band, a, b, arr)
    return vf.load_chart(p)


def test_signed_dist_rectangle():
    n = vf.Node({}, "rectangle", "", (100, 100, 180, 64))
    assert abs(vf.signed_dist((280, 132), n)) < 1e-9      # on right edge
    assert vf.signed_dist((300, 132), n) == 20            # 20px outside
    assert vf.signed_dist((190, 132), n) < -20            # deep inside


def test_signed_dist_diamond_tip():
    n = vf.Node({}, "diamond", "", (0, 0, 190, 100))
    assert abs(vf.signed_dist((190, 50), n)) < 3          # right tip
    assert vf.signed_dist((190, 0), n) > 30               # bbox corner is far


def test_edges_attach_to_nodes(tmp_path):
    c = _mini(tmp_path, [[280, 132], [600, 132]])         # A right → B left
    edges = vf.make_edges(c)
    assert edges[0].src.text == "A" and edges[0].dst.text == "B"
    assert vf.check_endpoints(c, edges) == []


def test_dangling_endpoint_flagged(tmp_path):
    c = _mini(tmp_path, [[280, 132], [540, 132]])         # stops 60px short
    edges = vf.make_edges(c)
    findings = vf.check_endpoints(c, edges)
    assert any(f.code == "D1" and f.severity == "ERROR" for f in findings)
    assert edges[0].dst is None


def test_arrow_to_nowhere_flagged(tmp_path):
    c = _mini(tmp_path, [[280, 132], [400, 300]])         # empty band space
    findings = vf.check_endpoints(c, vf.make_edges(c))
    assert any(f.code == "D1" for f in findings)


def test_real_hiring_all_edges_resolve():
    c = vf.load_chart(REPO / "examples/hiring-process.excalidraw")
    edges = vf.make_edges(c)
    assert len(edges) == 22
    assert all(e.src is not None and e.dst is not None for e in edges)
    assert vf.check_endpoints(c, edges) == []
