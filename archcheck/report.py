"""비교 결과를 PR 댓글(Markdown)과 비교 화면(HTML 한 파일)으로 만든다."""
import base64
import html
import json
from pathlib import Path

import numpy as np

from .plan import draw, extent, storeys

ASSETS = Path(__file__).parent / "assets"
STATUS = {"added": "추가", "removed": "삭제", "modified": "수정", "affected": "영향받음"}
STATE = {"new": "새 문제", "existing": "이미 있던 문제", "resolved": "해결된 문제"}
ROWS = 30


def text(value):
    """모델에 적힌 이름이 댓글의 서식, 링크, 알림으로 바뀌지 않게 한다."""
    escaped = html.escape(str(value), quote=False).replace("\n", " ").replace("@", "@\u200b")
    return "".join(f"&#{ord(c)};" if c in "|`*_[]~#\\" else c for c in escaped)


def field(name, before, after):
    return f"{text(name)} {text(before)} → **{text(after)}**" if before else f"{text(name)} **{text(after)}**"


def counts(result):
    parts = [f"{label} {n}" for key, label in STATUS.items()
             if (n := sum(c.status == key for c in result.changes))]
    return ", ".join(parts) or "바뀐 객체 없음"


def verdict(result):
    if result.error:
        return result.error
    new = [i for i in result.issues if i.state == "new"]
    parts = [f"새 문제 {len(new)}" if new else "새 문제 없음"]
    parts += [f"{STATE[state]} {n}" for state in ("existing", "resolved")
              if (n := sum(i.state == state for i in result.issues))]
    return ", ".join(parts)


def markdown(results):
    failed = any(r.failed for r in results)
    out = [f"## {'❌ 고칠 곳이 있습니다' if failed else '✅ 병합해도 모델이 맞습니다'}", ""]
    for result in results:
        out += [f"### {text(result.path)}", "", f"{counts(result)}. {verdict(result)}." if not result.error
                else f"{text(result.error)}", ""]
        if result.note:
            out += [text(result.note), ""]
        shown = [i for i in result.issues if i.state != "existing"]
        out += [f"- {'🔴' if i.severity == 'error' else '🟡'} {text(i.message)}" if i.state == "new"
                else f"- 🟢 해결됨: {text(i.message)}" for i in shown[:ROWS]]
        if shown:
            out.append("")
        if result.changes:
            out += ["| 상태 | 객체 | 바뀐 내용 |", "| --- | --- | --- |"]
            out += [f"| {STATUS[c.status]} | {text(c.kind)} {text(c.name)} | "
                    f"{'<br>'.join(field(*f) for f in c.fields[:8])} |" for c in result.changes[:ROWS]]
            if len(result.changes) > ROWS:
                out.append(f"\n나머지 {len(result.changes) - ROWS}개는 비교 화면에서 볼 수 있습니다.")
            out.append("")
    return "\n".join(out)


def _pack(array, kind):
    return base64.b64encode(array.astype(kind).tobytes()).decode()


def _mesh(mesh):
    faces, groups = mesh.faces, [[*mesh.colors[0], len(mesh.faces)]]
    if mesh.face_colors is not None:
        order = np.argsort(mesh.face_colors, kind="stable")
        faces = faces[order]
        ids, sizes = np.unique(mesh.face_colors, return_counts=True)
        groups = [[*mesh.colors[i], int(n)] for i, n in zip(ids, sizes)]
    return {"v": _pack(mesh.world, "<f4"), "f": _pack(faces, "<u4"), "c": groups}


def _objects(result, marks):
    objects = []
    guids = dict.fromkeys([*(result.before.items if result.before else ()), *(result.after.items if result.after else ())])
    for guid in guids:
        a, b = (m and m.get(guid) for m in (result.before, result.after))
        item = b or a
        if not any(i and i.is_physical for i in (a, b)):
            continue
        old, new = (i.mesh if i else None for i in (a, b))
        same = old and new and old.same_shape(new) and np.allclose(old.matrix, new.matrix, atol=5e-5)
        entry = {"guid": guid, "name": item.label, "status": marks.get(guid),
                 "roof": item.cls == "IfcRoof" or item.attrs.get("PredefinedType") == "ROOF"}
        if same:
            entry["both"] = _mesh(new)
        else:
            entry |= {key: _mesh(m) for key, m in (("before", old), ("after", new)) if m}
        objects.append(entry)
    return objects


def _plans(result, marks):
    sides = [(key, m, {s.guid: s for s in storeys(m)}) for key, m in (("before", result.before),
                                                                     ("after", result.after)) if m]
    plans = []
    for guid in dict.fromkeys(g for _, _, found in reversed(sides) for g in found):
        present = [(key, m, found[guid]) for key, m, found in sides if guid in found]
        box = extent([(m, s) for _, m, s in present])
        plans.append({"guid": guid, "name": present[-1][2].name,
                      **{key: draw(m, s, marks, box) for key, m, s in present}})
    return plans


def _data(result):
    marks = {c.guid: c.status for c in result.changes}
    return {
        "path": result.path, "summary": f"{counts(result)}. {verdict(result)}" if not result.error else result.error,
        "note": result.note, "failed": result.failed,
        "changes": [vars(c) for c in result.changes],
        "issues": [{"severity": i.severity, "message": i.message, "guids": i.guids, "state": i.state}
                   for i in result.issues],
        "objects": _objects(result, marks), "plans": _plans(result, marks),
    }


def page(results):
    data = json.dumps({"models": [_data(r) for r in results]}, ensure_ascii=False).replace("<", "\\u003c")
    out = (ASSETS / "page.html").read_text()
    for name, content in (("STYLE", (ASSETS / "viewer.css").read_text()), ("THREE", (ASSETS / "three.js").read_text()),
                          ("VIEWER", (ASSETS / "viewer.js").read_text()), ("DATA", data)):
        out = out.replace(f"/*{name}*/", content, 1)
    return out
