"""IFC 두 수정본을 갈라지기 전 원본과 견주어 객체 단위로 합친다.

글자나 줄이 아니라 '벽의 왼쪽 끝', '창의 폭'처럼 사람이 고치는 단위로 비교한다. 그래서 같은 벽이라도 서로 다른
끝을 고쳤으면 둘 다 살린다. 합친 결과는 두 번 확인한다. 한쪽만 고친 것이 그대로 남았는지, 새 오류가 생기지
않았는지. 하나라도 어긋나면 합치지 않고 MergeConflict로 이유를 알린다.
"""
import ifcopenshell.util.element as element
import numpy as np
from ifcopenshell.api import run

from archcheck.checks import check, compare_issues
from archcheck.diff import compare
from archcheck.model import Model
from archedit.edit import EditError, Editor, open_ifc

SAME = 0.0005  # m. 이보다 작은 차이는 고친 것으로 보지 않는다.
SIDES = {"main": "main", "pr": "이 PR"}


class MergeConflict(Exception):
    """사람이 골라야 하는 이유. 한 줄에 하나씩."""


class _Overlap(Exception):
    """양쪽이 같은 값을 다르게 고쳤다."""


def merge(base_path, main_path, pr_path, prefer=None):
    """합친 IFC를 돌려준다. prefer가 'main'이나 'pr'이면 겹친 값은 그쪽 것을 쓴다."""
    base, main, pr = (Model(open_ifc(p)) for p in (base_path, main_path, pr_path))
    attempts = []
    # 한쪽 파일 위에 다른 쪽이 고친 것을 옮긴다. 옮길 수 없는 종류의 변경이 있으면 방향을 바꿔 본다.
    for target_path, target, source, target_is in ((main_path, main, pr, "main"), (pr_path, pr, main, "pr")):
        editor = Editor(open_ifc(target_path))
        work = _Merge(base, target, source, editor, prefer and (prefer == target_is), target_is)
        work.run()
        if work.conflicts:
            raise MergeConflict(_explain(base, main, pr, work.conflicts))
        result = Model(editor.file)
        lost = _lost(base, target, source, result, work.settled)
        if not lost:
            known = check(main) + check(pr)
            broken = [i.message for i in compare_issues(known, check(result)) if i.state == "new" and i.severity == "error"]
            if broken:
                raise MergeConflict("\n".join(f"따로 보면 괜찮지만 합치면 어긋납니다: {m}" for m in broken))
            return editor.file
        attempts.append(lost)
    raise MergeConflict("\n".join(min(attempts, key=len)))


# 세 값 비교

def _same(a, b):
    if isinstance(a, (float, np.ndarray)) and isinstance(b, (float, int, np.ndarray)):
        return bool(np.all(np.abs(np.asarray(a) - np.asarray(b)) < SAME))
    return a == b


def _pick(base, target, source):
    if _same(source, base) or _same(source, target):
        return target
    if _same(target, base):
        return source
    raise _Overlap


# 한 축에서의 범위를 두 값으로 나타내는 방법들. 앞의 것부터 겹치지 않는 것을 고른다.
_FORMS = (
    (lambda a, b: (a, b), lambda p, q: (p, q)),  # 양 끝
    (lambda a, b: ((a + b) / 2, b - a), lambda p, q: (p - q / 2, p + q / 2)),  # 가운데와 크기
    (lambda a, b: (a, b - a), lambda p, q: (p, p + q)),  # 시작과 크기
    (lambda a, b: (b, b - a), lambda p, q: (p - q, p)),  # 끝과 크기
)


def _pick_span(base, target, source):
    for encode, decode in _FORMS:
        values = [encode(*map(float, span)) for span in (base, target, source)]
        try:
            low, high = decode(*(_pick(*three) for three in zip(*values)))
        except _Overlap:
            continue
        if high - low > SAME:
            return low, high
    raise _Overlap


def _pick_hole(base, target, source):
    """개구부는 창·문의 폭과 맞아야 하므로 크기를 늘 한 값으로 합친다."""
    found = []
    for encode, decode in _FORMS[1:]:
        values = [encode(*map(float, span)) for span in (base, target, source)]
        try:
            found.append(np.array(decode(*(_pick(*three) for three in zip(*values)))))
        except _Overlap:
            continue
    sizes = [float(span[1] - span[0]) for span in (base, target, source)]
    both = not _same(sizes[0], sizes[1]) and not _same(sizes[0], sizes[2])
    if not found or both and not all(_same(found[0], other) for other in found):
        raise _Overlap
    return tuple(found[0])


def _is_box(item):
    if not item.body:
        return False
    verts = np.unique(np.round(item.body.verts, 4), axis=0)
    return len(verts) == 8 and bool(np.all((np.abs(verts - verts.min(0)) < 1e-4) | (np.abs(verts - verts.max(0)) < 1e-4)))


def _turned(a, b):
    return not np.allclose(a.body.matrix[:3, :3], b.body.matrix[:3, :3], atol=1e-5)


class _Merge:
    def __init__(self, base, target, source, editor, prefer_target, target_is):
        self.base, self.target, self.source, self.editor = base, target, source, editor
        self.prefer = {True: "target", False: "source"}.get(prefer_target)
        self.target_is = target_is
        self.conflicts = {}  # guid: 겹친 항목들
        self.settled = set()  # prefer로 정한 객체
        self.deleted = set()
        self.frames = {}  # 상자의 최종 범위(원본 좌표계)
        self.places = {}  # 개구부와 창·문의 최종 위치

    def pick(self, guid, what, base, target, source, how=_pick):
        try:
            return how(base, target, source)
        except _Overlap:
            if not self.prefer:
                self.conflicts.setdefault(guid, []).append(what)
                return target
            self.settled.add(guid)
            return target if self.prefer == "target" else source

    def run(self):
        for item in self.editor.model:
            if item.cls == "IfcOpeningElement" or item.opening:
                self.places[item.guid] = self.editor.matrix(item)
        self.removals()
        common = [g for g in self.base.items if g in self.target.items and g in self.source.items
                  and g not in self.deleted]
        # 창·문의 위치는 개구부의 최종 위치에서 나오므로 개구부를 먼저 정한다.
        for guid in sorted(common, key=lambda g: self.base.get(g).opening is not None):
            self.item(guid)
        if self.conflicts:
            return
        self.additions()
        if self.conflicts:
            return
        self.carry()
        # 벽을 옮기거나 늘이는 동안 딸려 움직인 개구부와 창·문을 정한 자리에 놓는다.
        for wanted in ("IfcOpeningElement", None):
            for guid, matrix in self.places.items():
                item = self.editor.model.get(guid)
                if guid not in self.deleted and (item.cls == "IfcOpeningElement") == (wanted is not None):
                    self.editor.place(item, matrix)

    # 삭제

    def removals(self):
        for guid, item in self.base.items.items():
            in_target, in_source = guid in self.target.items, guid in self.source.items
            if in_target and in_source or not in_target and not in_source:
                continue
            kept = self.target if in_target else self.source
            if self.changed(kept, guid):
                if not self.prefer:
                    self.conflicts.setdefault(guid, []).append("삭제")
                    continue
                self.settled.add(guid)
                if (self.prefer == "target") != in_target:
                    pass  # 지운 쪽을 따른다.
                elif in_target:
                    continue
                else:
                    self.conflicts.setdefault(guid, []).append("삭제")  # 지운 객체를 되살리는 것은 지원하지 않는다.
                    continue
            if in_target:
                self.deleted.add(guid)
        for guid in sorted(self.deleted, key=lambda g: self.base.get(g).cls == "IfcOpeningElement"):
            item = self.editor.model.get(guid)
            filled = item.cls == "IfcOpeningElement"
            run("feature.remove_feature" if filled else "root.remove_product", self.editor.file,
                **{"feature" if filled else "product": self.editor.entity(item)})

    def changed(self, side, guid):
        """그쪽이 이 객체를 고쳤는지. 벽이 옮겨져 딸려 간 것은 고친 것이 아니다."""
        a, b = self.base.get(guid), side.get(guid)
        fields = [f for f in _changes(self.base, side).get(guid, ()) if f[0] != "위치"]
        if fields:
            return True
        if not a.body or not b.body:
            return False
        moved = b.body.bounds[0] - a.body.bounds[0]
        opening = a if a.cls == "IfcOpeningElement" else self.base.get(a.opening)
        host = opening and opening.host
        if host and host in side.items:
            moved = moved - self.sideways(self.base.get(host), side.get(host))
        return bool(np.any(np.abs(moved) >= SAME))

    @staticmethod
    def sideways(before, after):
        """벽이 두께 방향으로 옮겨진 만큼(건물 좌표)."""
        frame = before.body.matrix
        distance = after.body.bounds_in(frame)[0][1] - before.body.bounds_in(frame)[0][1]
        return frame[:3, 1] * distance

    # 양쪽에 다 있는 객체

    def item(self, guid):
        a, t, s = (m.get(guid) for m in (self.base, self.target, self.source))
        self.values(guid, a, t, s)
        if not (a.body and t.body and s.body):
            return
        if _turned(a, t) or _turned(a, s):
            return  # 돌린 부재는 옮기지 않는다. 필요하면 _lost가 알아챈다.
        if a.opening and a.opening in self.frames:
            self.filling(guid, a, t, s)
        elif all(map(_is_box, (a, t, s))):
            self.box(guid, a, t, s)
        else:
            self.solid(guid, a, t, s)

    def values(self, guid, a, t, s):
        entity = self.editor.entity(t)
        for key in a.attrs.keys() | t.attrs.keys() | s.attrs.keys():
            old = t.attrs.get(key)
            new = self.pick(guid, key, a.attrs.get(key), old, s.attrs.get(key))
            if new != old and hasattr(entity, key):
                setattr(entity, key, new)
        for key, attribute in (("width", "OverallWidth"), ("height", "OverallHeight")):
            old = getattr(t, key)
            new = self.pick(guid, attribute, getattr(a, key), old, getattr(s, key))
            if not _same(new, old):
                setattr(entity, attribute, new / self.target.scale if new else None)
        updates = {}
        for key in a.psets.keys() | t.psets.keys() | s.psets.keys():
            old = t.psets.get(key)
            new = self.pick(guid, key, a.psets.get(key), old, s.psets.get(key))
            if new != old:
                group, _, name = key.partition(".")
                updates.setdefault(group, {})[name] = new
        for group, properties in updates.items():
            found = element.get_psets(entity, psets_only=True, should_inherit=False).get(group)
            pset = (self.editor.file.by_id(found["id"]) if found
                    else run("pset.add_pset", self.editor.file, product=entity, name=group))
            run("pset.edit_pset", self.editor.file, pset=pset, properties=properties)

    def box(self, guid, a, t, s):
        frame = a.body.matrix
        spans = [np.array(i.body.bounds_in(frame)).T for i in (a, t, s)]
        final = np.array([self.pick(guid, "위치와 크기", *(x[axis] for x in spans),
                                    how=_pick_hole if a.cls == "IfcOpeningElement" else _pick_span)
                          for axis in range(3)])
        self.frames[guid] = final
        grown = final - spans[1]
        if np.all(np.abs(grown) < SAME):
            return
        item = self.editor.model.get(guid)
        if np.all(np.abs(grown[:, 0] - grown[:, 1]) < SAME):
            matrix = self.editor.matrix(item)
            matrix[:3, 3] += frame[:3, :3] @ grown[:, 0]
            self.editor.place(item, matrix)
        else:
            low, high = item.body.local_bounds
            self.editor.set_box(item, low + grown[:, 0], high + grown[:, 1])
        if guid in self.places:
            self.places[guid] = self.editor.matrix(item)

    def filling(self, guid, a, t, s):
        """창·문은 개구부에 대한 상대 위치를 합쳐 개구부의 최종 자리에 놓는다."""
        frame = self.base.get(a.opening).body.matrix
        turn = frame[:3, :3]
        offsets = []
        for model, item in ((self.base, a), (self.target, t), (self.source, s)):
            hole = model.get(item.opening)
            if not hole or not hole.body:
                return
            offsets.append(turn.T @ (item.body.matrix[:3, 3] - frame[:3, 3]) - hole.body.bounds_in(frame)[0])
        offset = np.array([self.pick(guid, "위치", *map(float, three)) for three in zip(*offsets)])
        self.shape(guid, a, t, s)
        matrix = self.places[guid]
        matrix[:3, 3] = frame[:3, 3] + turn @ (self.frames[a.opening][:, 0] + offset)

    def solid(self, guid, a, t, s):
        turn = a.body.matrix[:3, :3]
        origins = [turn.T @ i.body.matrix[:3, 3] for i in (a, t, s)]
        final = np.array([self.pick(guid, "위치", *map(float, three)) for three in zip(*origins)])
        self.shape(guid, a, t, s)
        if not _same(final, origins[1]):
            matrix = self.editor.matrix(t)
            matrix[:3, 3] = turn @ final
            self.editor.place(self.editor.model.get(guid), matrix)

    def shape(self, guid, a, t, s):
        if s.body.same_shape(a.body) or s.body.same_shape(t.body):
            return
        item = self.editor.model.get(guid)
        if t.body.same_shape(a.body):
            self.copy_shape(item)
            return
        # 양쪽이 크기를 바꾼 창·문은 합친 치수로 다시 그린다.
        entity = self.editor.entity(item)
        style = getattr(entity, "PartitioningType" if item.cls == "IfcWindow" else "OperationType", None)
        width, height = (getattr(entity, k, None) for k in ("OverallWidth", "OverallHeight"))
        if item.cls in ("IfcWindow", "IfcDoor") and width and height and guid not in self.conflicts:
            try:
                scale = self.target.scale
                self.editor.replace_shape(item, self.editor.fill_shape(
                    self.editor.context(item), item.cls, width * scale, height * scale, style))
                return
            except (EditError, KeyError):
                pass
        if self.prefer == "source":
            self.copy_shape(item)
        if self.prefer:
            self.settled.add(guid)
        else:
            self.conflicts.setdefault(guid, []).append("형상")

    def copy_shape(self, item):
        file = self.editor.file
        old = self.source.file.by_guid(item.guid).Representation.Representations[0]
        self.editor.replace_shape(item, file.create_entity(
            "IfcShapeRepresentation", self.editor.context(item), old.RepresentationIdentifier, old.RepresentationType,
            [file.add(i) for i in old.Items]))

    # 새 객체

    def follow(self, opening, side):
        """side에서 새로 뚫은 개구부가, 합치면서 옮겨진 벽을 따라가야 하는 만큼(건물 좌표)."""
        wall = self.frames.get(opening.host)
        if wall is None:
            return np.zeros(3)
        frame = self.base.get(opening.host).body.matrix
        return frame[:3, 1] * (wall[1][0] - side.get(opening.host).body.bounds_in(frame)[0][1])

    def carry(self):
        """target에서 새로 단 창·문도 벽을 따라간다."""
        for guid, matrix in self.places.items():
            item = self.target.get(guid)
            opening = item if item.cls == "IfcOpeningElement" else self.target.get(item.opening)
            if guid not in self.base.items and opening.host:
                matrix[:3, 3] += self.follow(opening, self.target)

    def additions(self):
        file, source = self.editor.file, self.source
        fresh = [i for g, i in source.items.items() if g not in self.base.items and g not in self.target.items]
        for item in fresh:
            if item.cls == "IfcOpeningElement" and (
                    item.host in self.deleted or item.host in self.base.items and item.host not in self.target.items):
                shown = source.get(item.filling) or item
                self.conflicts.setdefault(shown.guid, []).append("벽 삭제")
        if self.conflicts:
            return
        reuse = {}
        for item in fresh:
            run("project.append_asset", file, library=source.file, element=source.file.by_guid(item.guid),
                reuse_identities=reuse)
        for item in fresh:
            entity = file.by_guid(item.guid)
            matrix = item.mesh.matrix.copy() if item.mesh else None
            opening = item if item.cls == "IfcOpeningElement" else source.get(item.opening)
            if opening and opening.host and matrix is not None:
                matrix[:3, 3] += self.follow(opening, source)
            if item.cls == "IfcOpeningElement" and item.host:
                run("feature.add_feature", file, feature=entity, element=file.by_guid(item.host))
            elif item.storey and not element.get_container(entity) and not element.get_aggregate(entity):
                if item.cls == "IfcSpace":
                    run("aggregate.assign_object", file, products=[entity], relating_object=file.by_guid(item.storey))
                else:
                    run("spatial.assign_container", file, products=[entity],
                        relating_structure=file.by_guid(item.storey))
            if matrix is not None:
                run("geometry.edit_object_placement", file, product=entity, matrix=matrix, is_si=True)
        for item in fresh:
            if item.opening:
                run("feature.add_filling", file, opening=file.by_guid(item.opening), element=file.by_guid(item.guid))


# 확인과 설명

def _changes(before, after):
    return {c.guid: [f for f in c.fields if f[0] != "개구부"] or ([(c.status, "", "")] if c.status in ("added", "removed") else [])
            for c in compare(before, after)}


def _lost(base, target, source, result, settled):
    """한쪽만 고친 객체가 결과에 그대로 있는지 본다. 이 도구가 모르는 변경을 말없이 버리지 않기 위한 확인이다."""
    from_target, from_source = _changes(base, target), _changes(base, source)
    against_target, against_source = _changes(target, result), _changes(source, result)
    lost = []
    for guid in dict.fromkeys([*from_target, *from_source, *against_target, *against_source]):
        if guid in settled:
            continue
        mine, theirs = from_target.get(guid), from_source.get(guid)
        if mine and theirs:
            # 양쪽이 고친 객체는 항목마다 본다. 합쳐진 항목은 양쪽 모두와 다를 수 있다.
            wrong = [f for f in against_source.get(guid, ()) if f[0] not in {m[0] for m in mine}]
            wrong += [f for f in against_target.get(guid, ()) if f[0] not in {m[0] for m in theirs}]
        elif theirs:
            wrong = against_source.get(guid, ())
        else:
            wrong = against_target.get(guid, ())
        item = result.get(guid) or source.get(guid) or target.get(guid)
        host = source.get(item.opening) or target.get(item.opening) or item
        if host.host and guid not in base.items:
            wrong = [f for f in wrong if f[0] != "위치"]  # 새로 단 창·문은 옮겨진 벽을 따라간다.
        if wrong:
            what = ", ".join(dict.fromkeys({"added": "추가", "removed": "삭제"}.get(f[0], f[0]) for f in wrong))
            lost.append(f"{item.label}의 변경({what})은 자동으로 합칠 수 없습니다.")
    return lost


def _describe(base, side, guid, changes):
    if guid not in side.items:
        return "삭제"
    if guid not in base.items:
        return "추가"
    fields = [f"{name} {a} → {b}" if a else f"{name} {b}" for name, a, b in changes.get(guid, ())]
    return ", ".join(fields) or "그대로"


def _explain(base, main, pr, conflicts):
    from_main, from_pr = _changes(base, main), _changes(base, pr)
    def shown(guid):
        """개구부 대신 거기 끼워진 창·문을 보여 준다."""
        model = next(m for m in (base, main, pr) if m.get(guid))
        return model.get(guid).filling or guid

    conflicts = {g: v for guid, v in conflicts.items() for g in [shown(guid)]}
    label = lambda guid: next(m.get(guid) for m in (base, main, pr) if m.get(guid)).label
    walls = [g for g in conflicts if (base.get(g) or main.get(g) or pr.get(g)).cls.startswith("IfcWall")]
    moved = [g for g in walls if any(name == "위치" and "끝" not in b for name, _, b in from_main.get(g, ()))
             and any(name == "위치" and "끝" not in b for name, _, b in from_pr.get(g, ()))]
    # 같은 벽을 양쪽이 옮겼으면 그 벽이 원인이고, 이어진 벽과 문과 방은 딸려서 겹친 것이다.
    causes = moved or list(conflicts)
    lines = []
    for guid in causes:
        if conflicts[guid] == ["벽 삭제"]:
            lines.append(f"{label(guid)}: 다른 쪽에서 지운 벽에 달려 있습니다.")
            continue
        lines.append(f"{label(guid)}: {SIDES['main']}은 {_describe(base, main, guid, from_main)}, "
                     f"{SIDES['pr']}은 {_describe(base, pr, guid, from_pr)}.")
    rest = [label(g) for g in conflicts if g not in causes]
    if rest:
        lines.append(f"함께 겹친 객체: {', '.join(rest)}.")
    return "\n".join(lines)
