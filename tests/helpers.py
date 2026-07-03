"""Builders for minimal synthetic excalidraw charts."""
import itertools

_ids = itertools.count(1)


def _base(type_, x, y, w, h, **kw):
    el = {
        "id": kw.pop("id", f"el{next(_ids)}"), "type": type_,
        "x": x, "y": y, "width": w, "height": h,
        "strokeColor": "#334155", "backgroundColor": "#ffffff",
        "strokeStyle": "solid", "strokeWidth": 2, "roughness": 0,
        "opacity": 100, "isDeleted": False, "angle": 0,
        "boundElements": None,
    }
    el.update(kw)
    return el


def mk_band(x, y, w, h, color="#dbeafe", **kw):
    return _base("rectangle", x, y, w, h, strokeColor="transparent",
                 backgroundColor=color, strokeWidth=1, **kw)


def mk_divider(x, y, h, **kw):
    return _base("line", x, y, 0, h, strokeColor="#cbd5e1", strokeWidth=1,
                 points=[[0, 0], [0, h]], **kw)


def mk_node(x, y, w=180, h=64, shape="rectangle", text="Do thing",
            fill="#ffffff", font=16, **kw):
    nid = kw.pop("id", f"el{next(_ids)}")
    tid = f"{nid}t"
    node = _base(shape, x, y, w, h, id=nid, backgroundColor=fill,
                 boundElements=[{"id": tid, "type": "text"}], **kw)
    txt = _base("text", x + 10, y + h / 2 - 10, w - 20, 20, id=tid,
                text=text, fontSize=font, fontFamily=3, containerId=nid,
                strokeWidth=1)
    return [node, txt]


def mk_text(x, y, text, font=13, **kw):
    w = len(max(text.split("\n"), key=len)) * font * 0.6
    h = font * 1.35 * len(text.split("\n"))
    return _base("text", x, y, w, h, text=text, fontSize=font, fontFamily=3,
                 containerId=None, strokeWidth=1, **kw)


def mk_arrow(pts, dashed=False, head="triangle", **kw):
    xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    rel = [[p[0] - pts[0][0], p[1] - pts[0][1]] for p in pts]
    return _base("arrow", pts[0][0], pts[0][1], max(xs) - min(xs),
                 max(ys) - min(ys),
                 points=rel, startArrowhead=None, endArrowhead=head,
                 strokeStyle="dashed" if dashed else "solid",
                 backgroundColor="transparent", **kw)


def chart_json(*element_groups):
    els = []
    for g in element_groups:
        els.extend(g if isinstance(g, list) else [g])
    return {"type": "excalidraw", "version": 2, "elements": els}


def write_chart(tmp_path, *groups, name="chart.excalidraw"):
    import json
    p = tmp_path / name
    p.write_text(json.dumps(chart_json(*groups)))
    return p
