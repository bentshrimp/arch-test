"""모델 하나가 스스로 앞뒤가 맞는지 검사한다."""
from collections import Counter
from dataclasses import dataclass, replace

import ifcopenshell.validate
import numpy as np

TOUCH = 0.005  # 이만큼(m)까지는 맞닿은 것으로 본다.
GAP = 0.05  # 개구부가 창·문보다 이만큼 넘게 크면 알린다.
CASING = 0.2  # 문틀 장식이 표기 치수보다 넓어도 되는 한도.
SCHEMA_LIMIT = 10


@dataclass(frozen=True)
class Issue:
    code: str
    severity: str  # error는 새로 생기면 PR 검사를 실패시킨다. warning은 알리기만 한다.
    message: str
    guids: tuple = ()
    state: str = "new"  # new, existing, resolved

    @property
    def key(self):
        return self.code, self.guids or self.message


def length(value):
    return f"{round(value * 1000):,}mm"


def check(model):
    issues = []
    for rule in (duplicate_ids, schema, fillings, hosted_openings, wall_gaps, clashes, storeys):
        issues += rule(model)
    return issues


def compare_issues(before, after):
    old, new = Counter(i.key for i in before), {i.key for i in after}
    result = [replace(i, state="existing" if i.key in old else "new") for i in after]
    result += [replace(i, state="resolved") for i in before if i.key not in new]
    order = {"new": 0, "existing": 1, "resolved": 2}
    return sorted(result, key=lambda i: (order[i.state], i.severity))


def duplicate_ids(model):
    for guid, first, second in model.duplicates:
        yield Issue("duplicate_id", "error", f"'{first}'와 '{second}'의 고유 번호(GlobalId)가 같습니다.", (guid,))


def schema(model):
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(model.file, logger)
    messages = dict.fromkeys(str(s.get("message", "")).strip().replace("\n", " ") for s in logger.statements)
    for message in list(messages)[:SCHEMA_LIMIT]:
        yield Issue("schema", "error", f"IFC 규칙에 맞지 않습니다: {message[:300]}")
    if len(messages) > SCHEMA_LIMIT:
        yield Issue("schema", "error", f"IFC 규칙 위반이 {len(messages) - SCHEMA_LIMIT}가지 더 있습니다.")


def fillings(model):
    """창·문의 표기 치수, 형상, 개구부가 서로 맞는지."""
    for item in model:
        if item.cls not in ("IfcWindow", "IfcDoor"):
            continue
        if not item.opening:
            yield Issue("no_opening", "error", f"{item.label}이(가) 벽의 개구부에 연결되어 있지 않습니다.", (item.guid,))
            continue
        opening = model.get(item.opening)
        if not item.mesh or not opening.mesh:
            continue
        own_low, own_high = item.mesh.local_bounds
        for axis, nominal, word in ((0, item.width, "폭"), (2, item.height, "높이")):
            actual = own_high[axis] - own_low[axis]
            if nominal and not -TOUCH * 2 <= actual - nominal <= CASING:
                yield Issue("size_label", "error", f"{item.label}의 표기 {word}은(는) {length(nominal)}인데 "
                                                   f"형상은 {length(actual)}입니다.", (item.guid,))
        low, high = item.mesh.bounds_in(opening.mesh.matrix)
        hole_low, hole_high = opening.mesh.local_bounds
        over = gap = 0
        for axis, nominal in ((0, item.width), (2, item.height)):
            # 문틀 장식은 벽 위에 덮이므로 표기 치수만큼만 개구부에 들어가면 된다.
            trim = max(0, (high[axis] - low[axis] - nominal) / 2) if nominal else 0
            trim = trim if trim * 2 <= CASING else 0
            sides = (hole_low[axis] - low[axis] - trim, high[axis] - trim - hole_high[axis])
            over = max(over, *sides)
            gap = max(gap, -sum(sides))
        if over > TOUCH:
            yield Issue("opening_too_small", "error",
                        f"{item.label}이(가) 벽 개구부 밖으로 {length(over)} 나와 벽과 겹칩니다.", (item.guid,))
        elif gap > GAP:
            yield Issue("opening_too_big", "warning",
                        f"{item.label}의 개구부가 {length(gap)} 더 커서 틈이 생깁니다.", (item.guid,))


def hosted_openings(model):
    for opening in model:
        if opening.cls == "IfcOpeningElement" and not opening.host:
            yield Issue("opening_no_wall", "error", f"{opening.label}가 어느 벽에도 속하지 않습니다.", (opening.guid,))
    for host in model:
        if not host.body:
            continue
        flat = host.cls.startswith("IfcWall")
        boxes = []
        for guid in host.openings:
            opening = model.get(guid)
            if not opening.mesh:
                continue
            low, high = opening.mesh.bounds_in(host.body.matrix)
            shown = model.get(opening.filling) or opening
            if flat:
                wall_low, wall_high = host.body.local_bounds
                over = max(np.max((wall_low - low)[[0, 2]]), np.max((high - wall_high)[[0, 2]]))
                if over > TOUCH:
                    yield Issue("opening_outside", "error", f"{shown.label}의 개구부가 {host.label} 밖으로 "
                                                            f"{length(over)} 나갑니다.", (guid,))
            for other, other_low, other_high in boxes:
                if np.all(np.minimum(high, other_high) - np.maximum(low, other_low) > TOUCH):
                    yield Issue("openings_overlap", "error", f"{host.label}에서 {other.label}과(와) {shown.label}의 "
                                                             "개구부가 겹칩니다.", tuple(sorted((other.guid, shown.guid))))
            boxes.append((shown, low, high))
            for wall in map(model.get, host.connected if flat else ()):
                if not wall.body:
                    continue
                wall_low, wall_high = wall.body.bounds_in(host.body.matrix)
                shared = np.minimum(high, wall_high) - np.maximum(low, wall_low)
                if np.all(shared[[0, 2]] > TOUCH):
                    yield Issue("opening_at_junction", "error", f"{shown.label}의 개구부가 {wall.label}이(가) "
                                f"{host.label}에 붙는 자리와 {length(shared[0])} 겹칩니다.", tuple(sorted((guid, wall.guid))))


def _middle_section(item):
    low, high = item.body.bounds
    return item.body.section((low[2] + high[2]) / 2)


def wall_gaps(model):
    sections = {}
    for a in model:
        for guid in a.connected:
            b = model.get(guid)
            if a.guid >= b.guid or not a.body or not b.body:
                continue
            for item in (a, b):
                if item.guid not in sections:
                    sections[item.guid] = _middle_section(item)
            apart = sections[a.guid].distance(sections[b.guid])
            if apart > TOUCH:
                yield Issue("wall_gap", "error", f"이어져 있어야 할 {a.label}과(와) {b.label}이(가) {length(apart)} "
                                                 "떨어졌습니다.", (a.guid, b.guid))


def _overlap(a, b):
    """두 형상이 겹친 폭(m). 꼭짓점 높이 사이마다 잘라 단면끼리 비교한다."""
    (a_low, a_high), (b_low, b_high) = a.bounds, b.bounds
    bottom, top = max(a_low[2], b_low[2]), min(a_high[2], b_high[2])
    levels = np.unique(np.round(np.r_[bottom, a.world[:, 2], b.world[:, 2], top], 4))
    levels = levels[(levels >= bottom - 1e-6) & (levels <= top + 1e-6)]
    deepest = 0
    for low, high in zip(levels, levels[1:]):
        if high - low < 0.002:
            continue
        shared = a.section((low + high) / 2).intersection(b.section((low + high) / 2))
        for part in getattr(shared, "geoms", [shared]):
            if part.geom_type == "Polygon" and not part.buffer(-TOUCH / 2).is_empty:
                x0, y0, x1, y1 = part.bounds
                deepest = max(deepest, min(x1 - x0, y1 - y0))
    return deepest


def clashes(model):
    solids = [i for i in model if i.is_physical]
    rooms = [i for i in model if i.cls == "IfcSpace" and i.mesh]
    if not solids:
        return
    lows, highs = (np.array([i.mesh.bounds[side] for i in solids]) for side in (0, 1))
    for index, a in enumerate(solids + rooms):
        room = index >= len(solids)
        low, high = a.mesh.bounds
        near = np.all(np.minimum(highs, high) - np.maximum(lows, low) > TOUCH, axis=1)
        for other in np.flatnonzero(near if room else near[:index]):
            b = solids[other]
            if room and not b.cls.startswith("IfcWall"):
                continue
            opening = model.get(a.opening) or model.get(b.opening)
            if b.guid in a.connected or (opening and opening.host in (a.guid, b.guid)):
                continue  # 이어진 벽끼리, 창과 그 벽은 다른 규칙이 본다.
            depth = _overlap(a.mesh, b.mesh)
            if not depth:
                continue
            guids = tuple(sorted((a.guid, b.guid)))
            if room:
                yield Issue("room_boundary", "warning", f"{a.label}의 경계가 {b.label} 안으로 {length(depth)} "
                                                        "들어갑니다. 방 면적을 다시 맞춰야 합니다.", guids)
            else:
                yield Issue("clash", "error", f"{b.label}과(와) {a.label}이(가) {length(depth)} 겹칩니다.", guids)


def storeys(model):
    for item in model:
        if item.is_physical and not item.storey:
            yield Issue("no_storey", "warning", f"{item.label}이(가) 어느 층에도 속하지 않아 평면도에 나오지 않습니다.",
                        (item.guid,))
