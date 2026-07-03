import json
from pathlib import Path

from PIL import Image

from helpers import mk_band, mk_node, mk_arrow, mk_text, write_chart
import verify_flowchart as vf

REPO = Path(__file__).resolve().parent.parent


def _fake_png(chart, path, scale=2):
    bw, bh = chart.bbox[2], chart.bbox[3]
    w = int((bw + 2 * vf.EXPORT_PAD) * scale)
    h = int((bh + 2 * vf.EXPORT_PAD) * scale)
    Image.new("RGB", (w, h), "white").save(path)
    return path


def test_transform_roundtrip(tmp_path):
    band = mk_band(0, 0, 2000, 400)
    n = mk_node(100, 100, text="A")
    c = vf.load_chart(write_chart(tmp_path, band, n))
    png = _fake_png(c, tmp_path / "c.png", scale=3)
    im = Image.open(png)
    tr = vf.infer_transform(c, im.size)
    px, py = vf.to_px((0, 0), tr)          # chart origin = bbox min
    assert abs(px - 3 * vf.EXPORT_PAD) < 1 and abs(py - 3 * vf.EXPORT_PAD) < 1
    assert abs(tr[0] - 3) < 0.01


def test_crops_and_manifest(tmp_path):
    header = mk_band(0, 0, 3000, 52, "#f1f5f9")
    lane = mk_band(0, 52, 3000, 348)
    a = mk_node(100, 100, text="A"); b = mk_node(2600, 100, text="B")
    lbl = mk_text(1500, 100, "yes")
    arr = mk_arrow([[280, 132], [2600, 132]])       # long arrow
    p = write_chart(tmp_path, header, lane, a, b, lbl, arr)
    c = vf.load_chart(p)
    png = _fake_png(c, tmp_path / "c.png")
    findings, edges = vf.run_audit(c)
    out = tmp_path / "verify"
    crops = vf.generate_crops(c, png, findings, edges, out, tile_px=2200)
    assert len(crops["tiles"]) >= 2                  # 6000px wide → ≥2 tiles
    assert len(crops["arrow_crops"]) == 1            # long arrow gets a crop
    vf.write_manifest(c, edges, crops["tiles"], crops["transform"], out)
    man = (out / "manifest.md").read_text()
    assert "tile-r0c0.png" in man
    assert '"A" → "B"' in man
    assert "yes" in man
    for name, _ in crops["tiles"]:
        assert (out / name).exists()


def test_cli_end_to_end(tmp_path, capsys):
    header = mk_band(0, 0, 1200, 52, "#f1f5f9")
    lane = mk_band(0, 52, 1200, 348)
    start = mk_node(60, 100, w=120, h=64, shape="ellipse", text="Start")
    a = mk_node(300, 100, text="A"); b = mk_node(600, 100, text="B")
    end = mk_node(900, 100, w=120, h=64, shape="ellipse", text="End")
    a_in = mk_arrow([[180, 132], [300, 132]])
    b_out = mk_arrow([[780, 132], [900, 132]])
    arr = mk_arrow([[480, 132], [540, 132]])         # dangling → ERROR
    p = write_chart(tmp_path, header, lane, start, a, b, end,
                    a_in, b_out, arr)
    c = vf.load_chart(p)
    png = _fake_png(c, tmp_path / "chart.png")
    rc = vf.main([str(p), str(png), "--out", str(tmp_path / "v")])
    assert rc == 1                                   # ERRORs present
    assert (tmp_path / "v" / "report.md").exists()
    assert list((tmp_path / "v").glob("finding-*.png"))

    clean = write_chart(tmp_path, header, lane, start, a, b, end,
                        a_in, b_out, mk_arrow([[480, 132], [600, 132]]),
                        name="ok.excalidraw")
    c2 = vf.load_chart(clean)
    png2 = _fake_png(c2, tmp_path / "ok.png")
    rc2 = vf.main([str(clean), str(png2), "--out", str(tmp_path / "v2")])
    assert rc2 == 0
