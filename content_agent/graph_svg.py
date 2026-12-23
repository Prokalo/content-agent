"""Turn a small directed graph (4 to 7 nodes) into an SVG diagram, deterministically.

Layout, top to bottom:
1. Edges that point back to an earlier node (found by depth-first search in the
   order the nodes are listed) are loops; they're drawn on the left and dashed.
2. The rest form a DAG; each node's layer is its longest distance from a start node.
3. Nodes in a layer keep the order they were listed in and are centred.
4. An edge between neighbouring layers is a straight or stepped line; an edge that
   skips layers runs down a lane on the right so it never crosses a node.

Every color, the font and the sizes come from brand_tokens.json. Labels are
measured with the monospace font's fixed advance (0.6 em), so the layout is the
same on every machine. If the graph can't fit, LayoutError is raised and the
caller asks Claude for a smaller one.
"""

from __future__ import annotations

from dataclasses import dataclass
from xml.sax.saxutils import escape

from .brand import tokens

WIDTH, HEIGHT = 1000, 760      # viewBox; the frame scales it into the diagram stage
CHAR_EM = 0.6                  # IBM Plex Mono advance width
NODE_H_MIN = 64
PAD_X = 28
GAP_X = 36
LANE_GAP = 22


class LayoutError(ValueError):
    """The graph does not fit the diagram area."""


@dataclass(frozen=True)
class GNode:
    id: str
    label: str
    type: str  # input | process | highlight | output


@dataclass(frozen=True)
class GEdge:
    src: str
    dst: str
    label: str = ""


def node_height() -> float:
    """Box height grows with the node font so the label keeps its padding."""
    return max(NODE_H_MIN, round(tokens()["typography"]["sizes"]["diagram_node_px"] * 2.4))


def text_width(s: str, size: float) -> float:
    return len(s) * size * CHAR_EM


def _back_edges(nodes: list[GNode], edges: list[GEdge]) -> set[int]:
    order = [n.id for n in nodes]
    out: dict[str, list[int]] = {n: [] for n in order}
    for i, e in enumerate(edges):
        out[e.src].append(i)
    state: dict[str, int] = {}  # 1 = on stack, 2 = done
    back: set[int] = set()

    def visit(u: str) -> None:
        state[u] = 1
        for i in out[u]:
            v = edges[i].dst
            if state.get(v) == 1:
                back.add(i)
            elif v not in state:
                visit(v)
        state[u] = 2

    for n in order:
        if n not in state:
            visit(n)
    return back


def layout(nodes: list[GNode], edges: list[GEdge]) -> dict:
    ids = [n.id for n in nodes]
    if len(set(ids)) != len(ids):
        raise LayoutError("node ids must be unique")
    for e in edges:
        if e.src not in ids or e.dst not in ids:
            raise LayoutError(f"edge {e.src} -> {e.dst} names an unknown node")
        if e.src == e.dst:
            raise LayoutError(f"edge {e.src} -> {e.dst} points to itself")
    back = _back_edges(nodes, edges)
    forward = [e for i, e in enumerate(edges) if i not in back]
    layer = {n: 0 for n in ids}
    for _ in ids:  # longest path by relaxation; the forward edges form a DAG
        for e in forward:
            layer[e.dst] = max(layer[e.dst], layer[e.src] + 1)
    n_layers = max(layer.values()) + 1
    size = tokens()["typography"]["sizes"]["diagram_node_px"]
    NODE_H = node_height()
    widths = {n.id: max(140.0, text_width(n.label, size) + 2 * PAD_X) for n in nodes}
    rows = [[n.id for n in nodes if layer[n.id] == k] for k in range(n_layers)]
    skip = [e for e in forward if layer[e.dst] - layer[e.src] > 1]
    lanes_right = len(skip) * LANE_GAP + (LANE_GAP if skip else 0)
    lanes_left = (len(back) * LANE_GAP + LANE_GAP) if back else 0
    usable = WIDTH - lanes_left - lanes_right
    for row in rows:
        need = sum(widths[i] for i in row) + GAP_X * (len(row) - 1)
        if need > usable:
            raise LayoutError(f"too many nodes side by side ({', '.join(row)}); use fewer or shorter labels")
    gap_y = (HEIGHT - n_layers * NODE_H) / max(1, n_layers - 1) if n_layers > 1 else 0
    if n_layers > 1 and gap_y < 40:
        raise LayoutError("too many steps in a row; use fewer layers")
    gap_y = min(gap_y, 120)
    top = (HEIGHT - (n_layers * NODE_H + (n_layers - 1) * gap_y)) / 2
    pos = {}
    for k, row in enumerate(rows):
        total = sum(widths[i] for i in row) + GAP_X * (len(row) - 1)
        x = lanes_left + (usable - total) / 2
        y = top + k * (NODE_H + gap_y)
        for i in row:
            pos[i] = (x, y, widths[i], NODE_H)
            x += widths[i] + GAP_X
    return {"pos": pos, "layer": layer, "back": back, "skip": skip, "gap_y": gap_y,
            "lane_right_x": WIDTH - lanes_right, "lane_left_x": lanes_left}


def render_svg(nodes: list[GNode], edges: list[GEdge]) -> str:
    t = tokens()
    c, dg = t["colors"], t["colors"]["diagram"]
    sizes = t["typography"]["sizes"]
    font = escape(t["typography"]["mono"]["family"], {'"': "&quot;"})
    radius = t["layout"]["linkedin"]["diagram_node_radius_px"]
    stroke_w = t["layout"]["linkedin"]["diagram_stroke_width_px"]
    L = layout(nodes, edges)
    pos, layer = L["pos"], L["layer"]
    types = {n.id: n.type for n in nodes}
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
           f'preserveAspectRatio="xMidYMid meet" font-family="{font}">',
           "<defs>"]
    for name, color in (("edge", dg["edge_stroke"]), ("hl", dg["edge_highlight_stroke"])):
        out.append(f'<marker id="arrow-{name}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" '
                   f'markerHeight="8" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{color}"/></marker>')
    out.append("</defs>")

    def edge_style(e: GEdge) -> tuple[str, str]:
        hl = "highlight" in (types[e.src], types[e.dst])
        return (dg["edge_highlight_stroke"] if hl else dg["edge_stroke"]), ("hl" if hl else "edge")

    labels = []

    def label_at(x: float, y: float, text: str, anchor: str = "middle") -> None:
        if not text:
            return
        size = sizes["diagram_edge_px"]
        w = text_width(text, size) + 12
        bx = x - w / 2 if anchor == "middle" else (x if anchor == "start" else x - w)
        bx = min(max(bx, 0.0), WIDTH - w)  # keep labels on lanes near the edges inside the picture
        labels.append(f'<rect x="{bx:.1f}" y="{y - size * 0.85:.1f}" width="{w:.1f}" height="{size * 1.5:.1f}" '
                      f'rx="4" fill="{c["surface"]}"/>')
        tx = bx + w / 2
        labels.append(f'<text x="{tx:.1f}" y="{y + size * 0.35:.1f}" font-size="{size}" fill="{c["text_secondary"]}" '
                      f'text-anchor="middle">{escape(text)}</text>')

    lane_r = L["lane_right_x"] + LANE_GAP / 2
    lane_l = L["lane_left_x"] - LANE_GAP / 2
    for i, e in enumerate(edges):
        x1, y1, w1, h1 = pos[e.src]
        x2, y2, w2, h2 = pos[e.dst]
        color, marker = edge_style(e)
        dash = ""
        if i in L["back"]:
            # loop back: leave the source's left side, run up the left lane, enter the target's left side
            lx = lane_l - LANE_GAP * sorted(L["back"]).index(i)
            sy, ty = y1 + h1 / 2, y2 + h2 / 2
            d = f"M{x1:.1f},{sy:.1f} H{lx:.1f} V{ty:.1f} H{x2:.1f}"
            dash = ' stroke-dasharray="8 6"'
            label_at(lx, (sy + ty) / 2, e.label)
        elif layer[e.dst] - layer[e.src] > 1:
            rx = lane_r + LANE_GAP * L["skip"].index(e)
            sy, ty = y1 + h1 / 2, y2 + h2 / 2
            d = f"M{x1 + w1:.1f},{sy:.1f} H{rx:.1f} V{ty:.1f} H{x2 + w2:.1f}"
            label_at(rx, (sy + ty) / 2, e.label)
        else:
            sx, sy = x1 + w1 / 2, y1 + h1
            tx, ty = x2 + w2 / 2, y2
            if abs(sx - tx) < 0.5:
                d = f"M{sx:.1f},{sy:.1f} V{ty:.1f}"
                label_at(sx, (sy + ty) / 2, e.label)
            else:
                my = sy + (ty - sy) / 2
                d = f"M{sx:.1f},{sy:.1f} V{my:.1f} H{tx:.1f} V{ty:.1f}"
                label_at((sx + tx) / 2, my, e.label)
        out.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{stroke_w}"{dash} '
                   f'marker-end="url(#arrow-{marker})"/>')

    for n in nodes:
        x, y, w, h = pos[n.id]
        fill = dg[f"node_{n.type}_fill"]
        stroke = dg[f"node_{n.type}_stroke"]
        glow = f' style="filter: drop-shadow(0 0 12px {dg["highlight_glow"]})"' if n.type == "highlight" else ""
        out.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{radius}" fill="{fill}" '
                   f'stroke="{stroke}" stroke-width="{stroke_w}"{glow}/>')
        weight = 500 if n.type in ("highlight", "output") else 400
        out.append(f'<text x="{x + w / 2:.1f}" y="{y + h / 2 + sizes["diagram_node_px"] * 0.35:.1f}" '
                   f'font-size="{sizes["diagram_node_px"]}" font-weight="{weight}" fill="{c["text_primary"]}" '
                   f'text-anchor="middle">{escape(n.label)}</text>')
    out += labels
    out.append("</svg>")
    return "\n".join(out)
