"""IFC 편집. 한 가지를 고치면 딸린 개구부, 이어진 벽, 방, 슬래브를 함께 고친다.

모든 편집은 저장하기 전에 archcheck로 검사하고, 새 오류가 생기면 저장하지 않는다.
길이 인자는 mm, 방향은 평면도에서 본 방향이다. 모듈 안의 계산은 m로 한다.
"""
import os
import tempfile
from pathlib import Path

import ifcopenshell
import ifcopenshell.util.element as element
import ifcopenshell.util.placement as placement
import numpy as np
from ifcopenshell.api import run

from archcheck.checks import check, compare_issues
from archcheck.diff import compare, mm
from archcheck.model import Model
from archcheck.report import STATUS

DIRECTIONS = {"왼쪽": (-1, 0, 0), "오른쪽": (1, 0, 0), "위쪽": (0, 1, 0), "아래쪽": (0, -1, 0)}
FLUSH = 0.01  # 두 면이 맞닿은 것으로 보는 거리
OVERHANG = 1.0  # 외벽에서 이만큼까지 나온 슬래브 끝은 외벽을 따라간다


class EditError(Exception):
    """에이전트에게 그대로 보여 줄 수 있는 거절 이유."""


# 저장과 검사

def open_ifc(path):
    try:
        return ifcopenshell.open(str(path))
    except Exception as error:
        raise EditError(f"'{path}'를 읽을 수 없습니다: {error}") from error


def _apply(path, change, preview=False):
    """change(편집기)를 적용하고, 새 오류가 없을 때만 저장한 뒤 바뀐 점을 글로 돌려준다."""
    before = Model(open_ifc(path))
    editor = Editor(open_ifc(path))
    change(editor)
    after = Model(editor.file)
    issues = [i for i in compare_issues(check(before), check(after)) if i.state == "new"]
    errors = [i.message for i in issues if i.severity == "error"]
    if errors:
        raise EditError("저장하지 않았습니다. 이대로 고치면 모델이 어긋납니다. " + " ".join(errors))
    changes = compare(before, after)
    if not changes:
        return "바뀐 것이 없습니다. 이미 요청한 상태입니다."
    if not preview:
        save_ifc(editor.file, path)
    lines = ["저장하지 않은 미리보기입니다. 바뀔 객체:" if preview else "저장했습니다. 바뀐 객체:"]
    for c in changes:
        fields = "; ".join(f"{n} {a} → {b}" if a else f"{n} {b}" for n, a, b in c.fields)
        lines.append(f"- {STATUS[c.status]}: {c.kind} '{c.name}'{f' ({fields})' if fields else ''}")
    rooms = sorted(c.name for c in changes if any(name == "면적" for name, *_ in c.fields))
    if rooms:
        editor.notes.append(f"면적이 바뀐 방: {', '.join(rooms)}")
    lines += [f"- 알림: {m}" for m in [i.message for i in issues] + editor.notes]
    return "\n".join(lines)


def save_ifc(file, path):
    # 쓰다가 멈춰도 원본이 반쯤 잘린 채 남지 않게 한다.
    handle, name = tempfile.mkstemp(suffix=".ifc", dir=Path(path).parent)
    os.close(handle)
    try:
        file.write(name)
        os.chmod(name, os.stat(path).st_mode)
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


class Editor:
    def __init__(self, file):
        self.file = file
        self.model = Model(file)
        self.notes = []

    # 찾기

    def find(self, name, *classes):
        exact = self.model.get(name)
        found = [exact] if exact else [i for i in self.model if i.name == name and i.cls != "IfcOpeningElement"]
        if classes:
            found = [i for i in found if i.cls in classes] or found
        if len(found) > 1:
            raise EditError(f"'{name}'이(가) {len(found)}개 있습니다. 이름 대신 고유 번호를 쓰세요: "
                            + ", ".join(f"{i.guid}({i.kind})" for i in found))
        if not found:
            names = sorted({i.name for i in self.model if (i.is_physical or i.cls == "IfcSpace")
                            and (not classes or i.cls in classes)})
            raise EditError(f"'{name}'을(를) 찾을 수 없습니다. 있는 이름: {', '.join(names[:60])}")
        if classes and found[0].cls not in classes:
            raise EditError(f"{found[0].label}에는 이 도구를 쓸 수 없습니다.")
        return found[0]

    def entity(self, item):
        return self.file.by_guid(item.guid)

    # 형상과 위치

    def matrix(self, item):
        m = placement.get_local_placement(self.entity(item).ObjectPlacement)
        m[:3, 3] *= self.model.scale
        return m

    def place(self, item, matrix):
        run("geometry.edit_object_placement", self.file, product=self.entity(item), matrix=matrix.copy(), is_si=True)

    def require_box(self, item, why):
        entity = self.entity(item)
        shapes = entity.Representation.Representations if entity.Representation else ()
        verts = item.body.verts if item.body else np.empty((0, 3))
        corners = len(verts) and np.all((np.abs(verts - verts.min(0)) < 1e-4) | (np.abs(verts - verts.max(0)) < 1e-4))
        if not corners or len(np.unique(np.round(verts, 4), axis=0)) != 8 or len(shapes) != 1:
            raise EditError(f"{item.label}은(는) 단순한 직육면체가 아니어서 {why} 이 도구로 고칠 수 없습니다.")

    def replace_shape(self, item, shape):
        entity = self.entity(item)
        old = entity.Representation.Representations[0]
        styles = [s for i in old.Items for by in i.StyledByItem for s in by.Styles]
        entity.Representation.Representations = [shape]
        element.remove_deep2(self.file, old)
        self.color(shape, styles[:1])

    def color(self, shape, styles):
        if styles:
            run("style.assign_representation_styles", self.file, shape_representation=shape, styles=styles)

    def context(self, item):
        return self.entity(item).Representation.Representations[0].ContextOfItems

    def box(self, context, size):
        return run("geometry.add_wall_representation", self.file, context=context, length=float(size[0]),
                   thickness=float(size[1]), height=float(size[2]))

    def set_box(self, item, low, high):
        """item을 자기 좌표계의 low~high를 채우는 직육면체로 바꾼다. 딸린 창·문은 제자리에 둔다."""
        children = [self.model.get(g) for g in item.openings]
        children += [self.model.get(o.filling) for o in children if o.filling]
        kept = [(child, self.matrix(child)) for child in children]
        self.replace_shape(item, self.box(self.context(item), high - low))
        m = self.matrix(item)
        m[:3, 3] += m[:3, :3] @ low
        self.place(item, m)
        for child, matrix in kept:
            self.place(child, matrix)

    def fill_shape(self, context, cls, width, height, style):
        """style은 창이면 나눔, 문이면 여는 방식."""
        size = {"context": context, "unit_scale": self.model.scale, "overall_width": width / self.model.scale,
                "overall_height": height / self.model.scale}
        unit = 0.001 / self.model.scale
        if cls == "IfcDoor":
            return run("geometry.add_door_representation", self.file, **size, operation_type=style,
                       lining_properties={"LiningDepth": 100 * unit, "LiningThickness": 40 * unit,
                                          "CasingThickness": 0.0},
                       panel_properties={"PanelDepth": 40 * unit, "PanelWidth": 1.0})
        panels = {"SINGLE_PANEL": 1, "DOUBLE_PANEL_VERTICAL": 2}[style]
        return run("geometry.add_window_representation", self.file, **size, partition_type=style,
                   lining_properties={"FirstMullionOffset": width / 2 / self.model.scale},
                   panel_properties=[{"FrameDepth": 35 * unit, "FrameThickness": 35 * unit}] * panels)

    def host(self, item):
        opening = self.model.get(item.opening)
        if not opening or not opening.host:
            raise EditError(f"{item.label}이(가) 벽의 개구부에 연결되어 있지 않아 고칠 수 없습니다.")
        return opening, self.model.get(opening.host)


# 창과 문

FILLINGS = ("IfcWindow", "IfcDoor")
WALLS = ("IfcWall", "IfcWallStandardCase")


def _positive(**values):
    names = {"width": "폭", "height": "높이", "distance": "거리"}
    for key, value in values.items():
        if value is not None and not (np.isfinite(value) and value > 0):
            raise EditError(f"{names[key]}은(는) 0보다 커야 합니다.")


def resize_opening(path, name, width=None, height=None, sill=None, keep="가운데", preview=False):
    _positive(width=width, height=height)
    if width is None and height is None and sill is None:
        raise EditError("바꿀 폭, 높이, 창대 높이 중 하나는 있어야 합니다.")
    if keep not in ("가운데", "시작", "끝"):
        raise EditError("keep은 가운데, 시작, 끝 중 하나입니다.")

    def change(e):
        item = e.find(name, *FILLINGS)
        opening, wall = e.host(item)
        e.require_box(opening, "크기를")
        entity = e.entity(item)
        kind = element.get_type(entity)
        if kind and getattr(kind, "RepresentationMaps", None):
            raise EditError(f"{item.label}은(는) 유형 '{kind.Name}'의 모양을 함께 쓰고 있어 하나만 고칠 수 없습니다.")
        if not item.width or not item.height or not item.mesh:
            raise EditError(f"{item.label}에 표기 치수나 형상이 없어 크기를 바꿀 수 없습니다.")
        new_width = item.width if width is None else width / 1000
        new_height = item.height if height is None else height / 1000
        style = (item.operation or "SINGLE_SWING_LEFT") if item.cls == "IfcDoor" else entity.PartitioningType
        supported = ("SINGLE_PANEL", "DOUBLE_PANEL_VERTICAL") if item.cls == "IfcWindow" else (
            "SINGLE_SWING_LEFT", "SINGLE_SWING_RIGHT")
        if style not in supported:
            raise EditError(f"{item.label}의 모양({style})은 아직 다시 그릴 수 없습니다.")
        along = {"가운데": -(new_width - item.width) / 2, "시작": 0, "끝": -(new_width - item.width)}[keep]
        up = 0 if sill is None else sill / 1000 - (opening.mesh.bounds_in(wall.body.matrix)[0][2]
                                                  - wall.body.local_bounds[0][2])
        low, high = opening.mesh.local_bounds
        hole = high + (new_width - item.width, 0, new_height - item.height)
        shift = np.array([along, 0, up])
        targets = [(x, _shifted(e.matrix(x), shift)) for x in (opening, item)]
        e.set_box(opening, low, hole)
        # set_box가 원점을 low로 옮겼으므로 그만큼 더한다.
        targets[0][1][:3, 3] += targets[0][1][:3, :3] @ low
        if new_width != item.width or new_height != item.height:
            e.replace_shape(item, e.fill_shape(e.context(item), item.cls, new_width, new_height, style))
        entity.OverallWidth, entity.OverallHeight = new_width / e.model.scale, new_height / e.model.scale
        for target, matrix in targets:
            e.place(target, matrix)

    return _apply(path, change, preview)


def _shifted(matrix, local):
    out = matrix.copy()
    out[:3, 3] += out[:3, :3] @ np.asarray(local, float)
    return out


def _direction(direction, distance):
    if direction not in DIRECTIONS:
        raise EditError("방향은 왼쪽, 오른쪽, 위쪽, 아래쪽 중 하나입니다(평면도 기준).")
    _positive(distance=distance)
    return np.array(DIRECTIONS[direction], float) * distance / 1000


def _along(matrix, axis, wanted):
    """부재의 axis 방향과 나란하면 그 방향의 이동을, 아니면 None을 돌려준다."""
    unit = matrix[:3, axis]
    size = float(unit @ wanted)
    return unit * np.sign(size) * np.linalg.norm(wanted) if abs(size) > 0.9 * np.linalg.norm(wanted) else None


def _ways(matrix, axis):
    unit = matrix[:3, axis]
    return "왼쪽이나 오른쪽" if abs(unit[0]) > abs(unit[1]) else "위쪽이나 아래쪽"


def move_opening(path, name, direction, distance, preview=False):
    wanted = _direction(direction, distance)

    def change(e):
        item = e.find(name, *FILLINGS)
        opening, wall = e.host(item)
        moved = _along(wall.body.matrix, 0, wanted)
        if moved is None:
            raise EditError(f"{item.label}은(는) 벽을 따라 {_ways(wall.body.matrix, 0)}으로만 옮길 수 있습니다.")
        targets = [(x, e.matrix(x)) for x in (opening, item)]
        for target, matrix in targets:
            matrix[:3, 3] += moved
            e.place(target, matrix)

    return _apply(path, change, preview)


def add_opening(path, kind, name, wall, start, width, height, sill=0, style=None, preview=False):
    _positive(width=width, height=height)
    choices = {"창": ("IfcWindow", {"한 짝": "SINGLE_PANEL", "두 짝": "DOUBLE_PANEL_VERTICAL"}, "두 짝"),
               "문": ("IfcDoor", {"왼쪽 여닫이": "SINGLE_SWING_LEFT", "오른쪽 여닫이": "SINGLE_SWING_RIGHT"}, "왼쪽 여닫이")}
    if kind not in choices:
        raise EditError("종류는 창이나 문입니다.")
    cls, styles, default = choices[kind]
    if (style or default) not in styles:
        raise EditError(f"{kind}의 모양은 {', '.join(styles)} 중 하나입니다.")

    def change(e):
        if any(i.name == name for i in e.model):
            raise EditError(f"'{name}'이라는 이름이 이미 있습니다. 다른 이름을 쓰세요.")
        host = e.find(wall, *WALLS)
        e.require_box(host, "창이나 문을")
        low, high = host.body.local_bounds
        at = _shifted(e.matrix(host), low + (start / 1000, 0, sill / 1000))
        w, h, depth = width / 1000, height / 1000, high[1] - low[1]
        context = e.context(host)
        file, entity = e.file, e.entity(host)
        hole = run("root.create_entity", file, ifc_class="IfcOpeningElement", name=f"{name} 개구부",
                   predefined_type="OPENING")
        item = run("root.create_entity", file, ifc_class=cls, name=name)
        shape = e.fill_shape(context, cls, w, h, styles[style or default])
        for product, matrix, representation in ((hole, _shifted(at, (0, -.05, 0)), e.box(context, (w, depth + .1, h))),
                                                (item, at, shape)):
            run("geometry.edit_object_placement", file, product=product, matrix=matrix, is_si=True)
            run("geometry.assign_representation", file, product=product, representation=representation)
        run("feature.add_feature", file, feature=hole, element=entity)
        run("feature.add_filling", file, opening=hole, element=item)
        item.OverallWidth, item.OverallHeight = w / e.model.scale, h / e.model.scale
        setattr(item, "PartitioningType" if cls == "IfcWindow" else "OperationType", styles[style or default])
        run("spatial.assign_container", file, products=[item], relating_structure=file.by_guid(host.storey))
        for other in e.model:  # 같은 종류의 색을 따른다.
            if other.cls == cls and other.mesh:
                old = e.entity(other).Representation.Representations[0]
                e.color(shape, [s for i in old.Items for by in i.StyledByItem for s in by.Styles][:1])
                break

    return _apply(path, change, preview)


# 벽

def move_wall(path, name, direction, distance, preview=False):
    wanted = _direction(direction, distance)

    def change(e):
        wall = e.find(name, *WALLS)
        e.require_box(wall, "옮길 때 모양을")
        moved = _along(wall.body.matrix, 1, wanted)
        if moved is None:
            raise EditError(f"{wall.label}은(는) {_ways(wall.body.matrix, 1)}으로만 옮길 수 있습니다.")
        if _load_bearing(wall):
            e.notes.append(f"{wall.label}은(는) 내력벽입니다. 옮겨도 되는지 구조 검토가 필요합니다.")
        # 먼저 다른 부재를 모두 원래 벽 위치를 기준으로 계산한다.
        joined = [(w, *_follow(e, w, wall, moved)) for w in map(e.model.get, wall.connected) if w.body]
        rooms = [(r, *_room(e, r, wall, moved)) for r in e.model if r.cls == "IfcSpace" and r.mesh]
        slabs = [(s, *_slab(e, s, wall, moved)) for s in e.model if s.cls == "IfcSlab" and s.mesh]
        children = [e.model.get(g) for g in wall.openings]
        children += [e.model.get(o.filling) for o in children if o.filling]
        targets = [(x, e.matrix(x)) for x in (wall, *children)]
        for target, matrix in targets:
            matrix[:3, 3] += moved
            e.place(target, matrix)
        for item, low, high in joined + rooms + slabs:
            old = item.body.local_bounds
            if low is None or np.allclose((low, high), old, atol=1e-6):
                continue
            if np.any(high - low < 0.05):
                raise EditError(f"그만큼 옮기면 {item.label}이(가) 없어집니다. 거리를 줄이세요.")
            e.require_box(item, "함께")
            e.set_box(item, low, high)

    return _apply(path, change, preview)


def _load_bearing(wall):
    return wall.psets.get("Pset_WallCommon.LoadBearing") is True


def _follow(e, other, wall, moved):
    """이어진 벽의 새 범위. 끝이 옮기는 벽에 닿거나 모서리에 맞춰져 있으면 그 끝이 따라간다."""
    low, high = (v.copy() for v in other.body.local_bounds)
    delta = (other.body.matrix[:3, :3].T @ moved)[0]
    if abs(delta) < 1e-6:
        return low, high
    wall_low, wall_high = wall.body.bounds_in(other.body.matrix)
    if min(abs(wall_high[0] - low[0]), abs(wall_low[0] - low[0])) < FLUSH:
        low[0] += delta
    elif min(abs(wall_low[0] - high[0]), abs(wall_high[0] - high[0])) < FLUSH:
        high[0] += delta
    return low, high


def _edge(item, wall, moved):
    """item의 좌표계에서 (움직이는 축, 이동량, 벽의 범위). 비스듬하면 None."""
    delta = item.body.matrix[:3, :3].T @ moved
    axis = int(np.argmax(np.abs(delta)))
    if abs(delta[axis]) < 0.999 * np.linalg.norm(delta) or axis == 2:
        return None
    return axis, delta[axis], *wall.body.bounds_in(item.body.matrix)


def _room(e, room, wall, moved):
    low, high = (v.copy() for v in room.body.local_bounds)
    found = _edge(room, wall, moved)
    if not found or room.storey != wall.storey:
        return None, None
    axis, delta, wall_low, wall_high = found
    side = 1 - axis
    shared = min(high[side], wall_high[side]) - max(low[side], wall_low[side])
    if shared <= FLUSH:
        return None, None
    at_low, at_high = abs(wall_high[axis] - low[axis]) < FLUSH, abs(wall_low[axis] - high[axis]) < FLUSH
    if not at_low and not at_high:
        return None, None
    if shared < high[side] - low[side] - FLUSH:
        raise EditError(f"{wall.label}이(가) {room.label}의 한 면 일부만 막고 있어, 옮기면 방이 직사각형이 아니게 됩니다. "
                        "이 도구로는 고칠 수 없습니다.")
    (low if at_low else high)[axis] += delta
    return low, high


def _slab(e, slab, wall, moved):
    """외벽을 옮기면 그쪽 슬래브 끝도 같은 만큼 옮긴다."""
    low, high = (v.copy() for v in slab.body.local_bounds)
    found = _edge(slab, wall, moved)
    if not found:
        return None, None
    axis, delta, wall_low, wall_high = found
    side = 1 - axis
    # 이 층 위아래에 닿은 슬래브만 대상이다.
    touching = min(high[2], wall_high[2]) - max(low[2], wall_low[2]) > -FLUSH
    ends = [wall_low[axis] - low[axis], high[axis] - wall_high[axis]]
    near = [i for i in (0, 1) if -FLUSH <= ends[i] <= OVERHANG]
    others = [w for w in e.model if w.cls in WALLS and w.body and w.guid != wall.guid and w.storey == wall.storey]
    for end in near if touching else ():
        beyond = []
        for other in others:
            other_low, other_high = other.body.bounds_in(slab.body.matrix)
            past = wall_low[axis] - other_low[axis] if end == 0 else other_high[axis] - wall_high[axis]
            beyond.append(past > FLUSH)
        if any(beyond):
            continue  # 바깥에 다른 벽이 있으면 외벽이 아니다.
        if (high[side] - low[side]) - (wall_high[side] - wall_low[side]) > 2 * OVERHANG:
            e.notes.append(f"{wall.label}이(가) {slab.label}의 한 변 전체를 받치지 않아 슬래브는 그대로 두었습니다.")
            continue
        (low if end == 0 else high)[axis] += delta
    return low, high


# 그 밖

def delete(path, name, preview=False):
    def change(e):
        item = e.find(name)
        if not item.is_physical and item.cls != "IfcSpace":
            raise EditError(f"{item.label}은(는) 지울 수 없습니다.")
        held = [e.model.get(e.model.get(g).filling) or e.model.get(g) for g in item.openings]
        if held:
            raise EditError(f"{item.label}에 {', '.join(h.label for h in held)}이(가) 있습니다. 먼저 옮기거나 지우세요.")
        opening = e.model.get(item.opening)
        run("root.remove_product", e.file, product=e.entity(item))
        if opening:
            run("feature.remove_feature", e.file, feature=e.entity(opening))

    return _apply(path, change, preview)


def rename(path, name, new_name, preview=False):
    if not new_name.strip():
        raise EditError("새 이름이 비어 있습니다.")

    def change(e):
        item = e.find(name)
        entity = e.entity(item)
        entity.Name = new_name
        if item.cls == "IfcSpace" and entity.LongName:
            entity.LongName = new_name
        if item.opening and e.model.get(item.opening).name == f"{item.name} 개구부":
            e.entity(e.model.get(item.opening)).Name = f"{new_name} 개구부"

    return _apply(path, change, preview)


def set_property(path, name, group, key, value, preview=False):
    def change(e):
        entity = e.entity(e.find(name))
        found = element.get_psets(entity, psets_only=True, should_inherit=False).get(group)
        pset = e.file.by_id(found["id"]) if found else run("pset.add_pset", e.file, product=entity, name=group)
        run("pset.edit_pset", e.file, pset=pset, properties={key: value})

    return _apply(path, change, preview)


# 읽기

def _span(item):
    low, high = item.mesh.bounds
    return f"가로 {mm(low[0])}~{mm(high[0])}, 세로 {mm(low[1])}~{mm(high[1])}"


def list_objects(path):
    model = Model(open_ifc(path))
    out = ["길이는 mm. 평면도에서 가로는 오른쪽, 세로는 위쪽으로 커진다. '시작에서'는 벽의 시작점에서 잰 거리다."]
    groups = {"벽": WALLS, "창과 문": FILLINGS, "방": ("IfcSpace",)}
    for title, classes in groups.items():
        items = [i for i in model if i.cls in classes and i.mesh]
        if items:
            out += ["", f"## {title}"]
        for i in items:
            text = f"- {i.name}: "
            if title == "벽":
                low, high = i.body.local_bounds
                start = i.body.matrix[:3, :3] @ low + i.body.matrix[:3, 3]
                joined = ", ".join(sorted(model.get(g).name for g in i.connected)) or "없음"
                text += (f"길이 {mm(high[0] - low[0])}, 두께 {mm(high[1] - low[1])}, 높이 {mm(high[2] - low[2])}. "
                         f"{_span(i)}. 시작점 ({mm(start[0])}, {mm(start[1])}). 이어진 벽: {joined}"
                         f"{'. 내력벽' if _load_bearing(i) else ''}")
            elif title == "방":
                text += f"{model.area(i):.1f}㎡. {_span(i)}"
            else:
                opening = model.get(i.opening)
                host = opening and model.get(opening.host)
                size = f"{mm(i.width)}×{mm(i.height)}" if i.width and i.height else "표기 치수 없음"
                text += f"{i.kind} {size}. {_span(i)}"
                if host and host.body and opening.mesh:
                    low, _ = opening.mesh.bounds_in(host.body.matrix) - host.body.local_bounds[0]
                    text += f". {host.name}의 시작에서 {mm(low[0])}, 바닥에서 {mm(low[2])}"
            out.append(text)
    rest = [i for i in model if i.is_physical and i.cls not in WALLS + FILLINGS]
    if rest:
        out += ["", "## 그 밖"] + [f"- {i.name}: {i.kind}. {_span(i)}" for i in rest]
    return "\n".join(out)


def check_model(path):
    issues = check(Model(open_ifc(path)))
    return "\n".join(f"- {'오류' if i.severity == 'error' else '알림'}: {i.message}" for i in issues) or "문제를 찾지 못했습니다."
