"""두 모델을 GlobalId로 짝지어 바뀐 객체와 바뀐 값을 찾는다."""
from dataclasses import dataclass, field

import numpy as np

ATTRIBUTES = {"Name": "이름", "LongName": "이름", "Description": "설명", "Elevation": "층 높이", "Tag": "태그",
              "PredefinedType": "종류", "OperationType": "여는 방식", "PartitioningType": "창 나눔"}
ORDER = {"added": 0, "removed": 1, "modified": 2, "affected": 3}


@dataclass
class Change:
    guid: str
    status: str  # added, removed, modified, affected(자신은 그대로인데 개구부 때문에 모양이 바뀜)
    name: str
    kind: str
    storey: str | None
    fields: list = field(default_factory=list)  # (항목, 전, 후)


def mm(value):
    return f"{round(value * 1000):,}"


def show(value):
    if value is None:
        return "없음"
    if isinstance(value, bool):
        return "예" if value else "아니요"
    if isinstance(value, float):
        return f"{value:g}"
    if isinstance(value, (list, tuple)):
        return ", ".join(map(show, value)) or "없음"
    return str(value)


def size(item):
    if item.width and item.height:
        return item.width, item.height
    if not item.mesh:
        return None
    low, high = item.mesh.local_bounds
    return high[0] - low[0], high[2] - low[2]


def openings(model, host):
    """(개구부 식별자, 벽에서의 범위, 건물에서의 범위, 설명) 목록."""
    result = []
    for guid in host.openings:
        opening = model.get(guid)
        if not opening.mesh or not host.body:
            result.append((guid, None, None, opening.name))
            continue
        low, high = opening.mesh.bounds_in(host.body.matrix)
        filling = model.get(opening.filling)
        text = f"{filling.name if filling else opening.name} {mm(high[0] - low[0])}×{mm(high[2] - low[2])}"
        result.append((guid, tuple(np.round([low[0], low[2], high[0], high[2]], 4)),
                       tuple(np.round(np.r_[opening.mesh.bounds], 3).ravel()), text))
    return result


def _fields(before, after, a, b):
    out = []

    def add(label, x, y, text=show):
        if x != y:
            out.append((label, text(x), text(y)))

    if a.cls != b.cls:
        out.append(("분류", a.kind, b.kind))
    length = lambda v: "없음" if v is None else f"{mm(v)}mm"
    add("폭", a.width and round(a.width, 5), b.width and round(b.width, 5), length)
    add("높이", a.height and round(a.height, 5), b.height and round(b.height, 5), length)
    labelled = bool(out)

    if a.body is None or b.body is None:
        add("형상", a.body is not None, b.body is not None, lambda v: "있음" if v else "없음")
    else:
        if not a.body.same_shape(b.body) and not labelled:
            (l0, h0), (l1, h1) = a.body.local_bounds, b.body.local_bounds
            names = ("폭", "깊이", "높이") if a.cls in ("IfcWindow", "IfcDoor") else ("길이", "두께", "높이")
            resized = False
            for i, name in enumerate(names):
                if mm(h0[i] - l0[i]) != mm(h1[i] - l1[i]):
                    out.append((f"형상 {name}", f"{mm(h0[i] - l0[i])}mm", f"{mm(h1[i] - l1[i])}mm"))
                    resized = True
            if a.cls == "IfcSpace":
                out.append(("면적", f"{before.area(a):.1f}㎡", f"{after.area(b):.1f}㎡"))
            elif not resized:
                out.append(("형상", "", "모양이 바뀜"))
        delta = sum(b.body.bounds) / 2 - sum(a.body.bounds) / 2
        shifts = zip(("좌우", "앞뒤", "높이"), delta)
        if np.any(np.abs(delta) >= 0.0005) and not a.body.same_shape(b.body):
            # 크기가 바뀐 부재는 가운데가 아니라 움직인 끝을 알려 준다.
            ends = (("왼쪽 끝", "아래쪽 끝", "바닥"), ("오른쪽 끝", "위쪽 끝", "꼭대기"))
            shifts = [(name, d) for names, old, new in zip(ends, a.body.bounds, b.body.bounds)
                      for name, d in zip(names, new - old)]
        moved = [f"{name} {'+' if d > 0 else '-'}{mm(abs(d))}mm" for name, d in shifts if abs(d) >= 0.0005]
        if moved:
            out.append(("위치", "", ", ".join(moved)))
        turn = a.body.matrix[:3, :3].T @ b.body.matrix[:3, :3]
        angle = np.degrees(np.arccos(np.clip((np.trace(turn) - 1) / 2, -1, 1)))
        if angle > 0.01:
            out.append(("회전", "", f"{angle:.1f}°"))

    names = lambda model: lambda guid: model.items[guid].name if guid in model.items else "없음"
    if a.storey != b.storey:
        out.append(("층", names(before)(a.storey), names(after)(b.storey)))
    if a.opening != b.opening:
        out.append(("끼워진 개구부", names(before)(a.opening), names(after)(b.opening)))
    if a.connected != b.connected:
        out.append(("연결된 벽", show(sorted(map(names(before), a.connected))),
                    show(sorted(map(names(after), b.connected)))))
    add("재료", a.materials, b.materials)
    for key in sorted(a.attrs.keys() | b.attrs.keys()):
        add(ATTRIBUTES.get(key, key), a.attrs.get(key), b.attrs.get(key))
    for key in sorted(a.psets.keys() | b.psets.keys()):
        add(key, a.psets.get(key), b.psets.get(key))
    if a.mesh and b.mesh and a.mesh.colors != b.mesh.colors:
        out.append(("색", "", "바뀜"))
    # IFC 속성 두 개가 같은 이름표를 쓰는 경우(방의 Name, LongName)를 하나로 줄인다.
    return list(dict.fromkeys(out))


def _opening_fields(before, after, a, b):
    old, new = openings(before, a), openings(after, b)
    # 벽과 함께 움직였거나, 벽만 길어지고 건물에서 제자리인 개구부는 바뀐 것이 아니다.
    places = [{(g, box) for g, *boxes, _ in side for box in boxes} for side in (old, new)]
    kept = {g for g, _ in places[0] & places[1]}
    old, new = ([o for o in side if o[0] not in kept] for side in (old, new))
    if not old and not new:
        return []
    left, right = (", ".join(t for *_, t in side) or "없음" for side in (old, new))
    return [("개구부", left, right if left != right else f"{right} (위치 옮김)")]


def compare(before, after):
    changes = []
    for guid in dict.fromkeys([*before.items, *after.items]):
        a, b = before.get(guid), after.get(guid)
        item = b or a
        if item.cls == "IfcOpeningElement" and item.host:
            continue  # 뚫린 벽의 '개구부' 항목으로 보여 준다.
        if a and b:
            fields = _fields(before, after, a, b)
            status = "modified" if fields else "affected"
            fields += _opening_fields(before, after, a, b)
            if not fields:
                continue
        else:
            status, fields = ("added" if b else "removed"), []
        changes.append(Change(guid, status, item.name, item.kind, item.storey, fields))
    return sorted(changes, key=lambda c: ORDER[c.status])
