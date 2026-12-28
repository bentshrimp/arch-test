"""모델에서 층 평면도를 SVG로 뽑는다. 도면을 따로 저장하지 않으므로 모델과 어긋날 수 없다."""
from html import escape

import ifcopenshell.util.placement
import numpy as np

from .diff import mm

CUT = 1.2  # 층 바닥에서 자르는 높이(m)
SCALE = 100  # 1m = 100 단위
MARGIN = 2.3
STYLE = """
.plan{background:#fff;font-family:Pretendard,'Apple SD Gothic Neo','Malgun Gothic','Noto Sans KR','Noto Sans CJK KR',sans-serif}
.plan path,.plan line{fill:none;stroke:#1c2b36;stroke-width:1.5;vector-effect:non-scaling-stroke}
.plan .solid path{fill:#1c2b36}.plan .window path{fill:#fff}
.plan .door .swing{stroke-width:1}.plan .above path{fill:none;stroke:#fff;stroke-dasharray:5 4}
.plan .room path{fill:#fff;stroke:none}.plan text{fill:#1c2b36;text-anchor:middle;font-size:27px}
.plan .area{font-size:22px;fill:#53636f}.plan .dim line{stroke:#7b8a95;stroke-width:1}
.plan .dim text{font-size:22px;fill:#3c4c58}
.plan .modified path{stroke:#c46a00;stroke-width:2.5}.plan .solid.modified path{fill:#e08a1a}
.plan .affected path{stroke:#c46a00}
.plan .added path{stroke:#157a4e;stroke-width:2.5}.plan .solid.added path{fill:#2a9d6a}
.plan .removed path{stroke:#c0343a;stroke-width:2.5}.plan .solid.removed path{fill:#d9595e}
"""


def storeys(model):
    found = [i for i in model if i.cls == "IfcBuildingStorey" and any(x.mesh and x.storey == i.guid for x in model)]
    return sorted(found, key=lambda s: elevation(model, s))


def elevation(model, storey):
    placement = model.file.by_guid(storey.guid).ObjectPlacement
    if placement:
        return ifcopenshell.util.placement.get_local_placement(placement)[2, 3] * model.scale
    return (storey.attrs.get("Elevation") or 0) * model.scale


def extent(models_and_storeys):
    """여러 버전을 같은 자리에 겹쳐 그리기 위한 공통 범위."""
    boxes = [i.mesh.bounds for model, storey in models_and_storeys for i in model
             if i.mesh and i.storey == storey.guid and i.is_physical and i.cls not in ("IfcSlab", "IfcRoof")]
    if not boxes:
        return 0, 0, 1, 1
    low, high = np.min([b[0] for b in boxes], 0), np.max([b[1] for b in boxes], 0)
    return low[0], low[1], high[0], high[1]


class _Drawing:
    def __init__(self, box):
        self.box = box
        self.out = []

    def point(self, x, y):
        return (x - self.box[0] + MARGIN) * SCALE, (self.box[3] + MARGIN - y) * SCALE

    def path(self, points, closed=True, cls=""):
        d = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in (self.point(*p) for p in points))
        return f'<path{f" class={chr(34)}{cls}{chr(34)}" if cls else ""} d="{d}{"Z" if closed else ""}"/>'

    def shape(self, geometry):
        d = ""
        for part in getattr(geometry, "geoms", [geometry]):
            if part.geom_type != "Polygon" or part.is_empty:
                continue
            for ring in (part.exterior, *part.interiors):
                d += "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in (self.point(*p) for p in ring.coords[:-1])) + "Z"
        return f'<path fill-rule="evenodd" d="{d}"/>' if d else ""

    def text(self, x, y, value, cls="", dy=0, turn=False):
        px, py = self.point(x, y)
        rotate = f' transform="rotate(-90 {px:.1f} {py:.1f})"' if turn else ""
        return f'<text x="{px:.1f}" y="{py + dy:.1f}"{f" class={chr(34)}{cls}{chr(34)}" if cls else ""}{rotate}>{escape(value)}</text>'

    def group(self, item, cls, mark, body):
        if body:
            self.out.append(f'<g class="{" ".join(filter(None, (cls, mark)))}" data-guid="{escape(item.guid)}" '
                            f'data-name="{escape(item.name)}">{body}</g>')


def draw(model, storey, marks=None, box=None):
    marks = marks or {}
    box = box or extent([(model, storey)])
    drawing = _Drawing(box)
    level = elevation(model, storey) + CUT
    items = [i for i in model if i.mesh and i.storey == storey.guid]
    for item in items:
        if item.cls == "IfcSpace":
            _room(drawing, model, item, marks.get(item.guid))
    for item in items:
        low, high = item.mesh.bounds
        mark = marks.get(item.guid)
        if item.cls == "IfcDoor":
            _door(drawing, model, item, mark)
        elif item.cls == "IfcWindow" and not low[2] < level < high[2]:
            drawing.group(item, "window above", mark, drawing.path(_wall_gap(model, item)))
        elif item.is_physical and low[2] < level < high[2]:
            cls = "window" if item.cls == "IfcWindow" else "solid"
            sill = drawing.path(_wall_gap(model, item)) if item.cls == "IfcWindow" else ""
            drawing.group(item, cls, mark, sill + drawing.shape(item.mesh.section(level)))
    _dimensions(drawing, model, items, box)
    width, height = (box[2] - box[0] + MARGIN * 2) * SCALE, (box[3] - box[1] + MARGIN * 2) * SCALE
    return (f'<svg xmlns="http://www.w3.org/2000/svg" class="plan" viewBox="0 0 {width:.0f} {height:.0f}" role="img" '
            f'aria-label="{escape(storey.name)} 평면도"><style>{STYLE}</style>{"".join(drawing.out)}</svg>')


def _wall_gap(model, item):
    """창이 차지하는 자리를 벽 두께만큼 늘린 네 꼭짓점."""
    low, high = (corner.copy() for corner in item.mesh.local_bounds)
    opening = model.get(item.opening)
    host = opening and model.get(opening.host)
    if host and host.body:
        wall_low, wall_high = host.body.bounds_in(item.mesh.matrix)
        low[1], high[1] = wall_low[1], wall_high[1]
    corners = np.array([(low[0], low[1], 0), (high[0], low[1], 0), (high[0], high[1], 0), (low[0], high[1], 0)])
    return (corners @ item.mesh.matrix[:3, :3].T + item.mesh.matrix[:3, 3])[:, :2]


def _room(drawing, model, item, mark):
    low, high = item.mesh.bounds
    shape = item.mesh.section((low[2] + high[2]) / 2)
    at = shape.centroid if shape.contains(shape.centroid) else shape.representative_point()
    drawing.group(item, "room", mark, drawing.shape(shape) + drawing.text(at.x, at.y, item.name)
                  + drawing.text(at.x, at.y, f"{model.area(item):.1f}㎡", "area", dy=28))


def _door(drawing, model, item, mark):
    """문은 자른 단면 대신 문짝과 여는 방향을 그린다."""
    low, high = item.mesh.local_bounds
    left, right = low[0], high[0]
    axes, origin = item.mesh.matrix[:3, :3], item.mesh.matrix[:3, 3]
    place = lambda x, y: (axes @ (x, y, 0) + origin)[:2]
    body = "".join(drawing.path([place(x, low[1]), place(x, high[1])], closed=False) for x in (left, right))
    operation = item.operation
    if operation.startswith("DOUBLE") and "SWING" in operation:
        leaves = [(left, (right - left) / 2, 1), (right, (right - left) / 2, -1)]
    elif "SWING" in operation:
        leaves = [(right, right - left, -1)] if operation.endswith("RIGHT") else [(left, right - left, 1)]
    else:
        leaves = []
        body += drawing.path([place(left, (low[1] + high[1]) / 2), place(right, (low[1] + high[1]) / 2)], closed=False)
    for hinge, radius, side in leaves:
        body += drawing.path([place(hinge, high[1]), place(hinge, high[1] + radius)], closed=False)
        arc = [place(hinge + side * radius * np.sin(t), high[1] + radius * np.cos(t))
               for t in np.linspace(0, np.pi / 2, 17)]
        body += drawing.path(arc, closed=False, cls="swing")
    drawing.group(item, "door", mark, body)


def _dimensions(drawing, model, items, box):
    """건물 네 면에 창·문 치수와 전체 치수를 두 줄로 적는다."""
    for axis, at_high in ((0, False), (0, True), (1, False), (1, True)):
        across = 1 - axis
        face = box[across + 2] if at_high else box[across]
        ticks = {round(box[axis], 4), round(box[axis + 2], 4)}
        for item in items:
            host = model.get(item.opening) and model.get(model.get(item.opening).host)
            if item.cls not in ("IfcWindow", "IfcDoor") or not host or not host.body:
                continue
            low, high = host.body.bounds
            if abs((high if at_high else low)[across] - face) > 0.01 or high[axis] - low[axis] < high[across] - low[across]:
                continue
            low, high = item.mesh.bounds
            ticks |= {round(low[axis], 4), round(high[axis], 4)}
        ticks = sorted(ticks)
        rows = [([ticks[0], ticks[-1]], 1.75)] + ([(ticks, 1.2)] if len(ticks) > 2 else [])
        for values, away in rows:
            _dimension_row(drawing, axis, face + (away if at_high else -away), values)


def _dimension_row(drawing, axis, line, values):
    point = lambda along, off=0: (along, line + off) if axis == 0 else (line + off, along)

    def stroke(a, b):
        (x1, y1), (x2, y2) = drawing.point(*a), drawing.point(*b)
        return f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}"/>'

    body = stroke(point(values[0]), point(values[-1]))
    body += "".join(stroke(point(v, -0.08), point(v, 0.08)) for v in values)
    for a, b in zip(values, values[1:]):
        if b - a > 0.001:
            body += drawing.text(*point((a + b) / 2, 0.1 if axis == 0 else -0.1), mm(b - a), turn=axis == 1)
    drawing.out.append(f'<g class="dim">{body}</g>')
