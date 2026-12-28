"""python -m archcheck --before 기준폴더 --after 수정본폴더 --out 결과폴더 models/house.ifc ...

결과 폴더에 summary.md와 report.html을 쓴다. 새로 생긴 오류가 있으면 1로 끝난다.
"""
import argparse
from dataclasses import dataclass, field
from pathlib import Path

from .checks import check, compare_issues
from .diff import compare
from .model import Model
from .report import markdown, page


@dataclass
class Result:
    path: str
    before: Model | None = None
    after: Model | None = None
    changes: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    note: str = ""
    error: str = ""

    @property
    def failed(self):
        return bool(self.error) or any(i.state == "new" and i.severity == "error" for i in self.issues)


class Empty:
    """파일이 없던 쪽. 모든 객체가 추가되거나 삭제된 것으로 비교된다."""
    items = {}

    def get(self, guid):
        return None


def examine(path, before_root, after_root):
    result = Result(path)
    before, after = Path(before_root, path), Path(after_root, path)
    if after.exists():
        try:
            result.after = Model.open(str(after))
        except Exception as error:
            result.error = f"수정본을 읽을 수 없습니다: {error}"
            return result
    if before.exists():
        try:
            result.before = Model.open(str(before))
        except Exception as error:
            result.note = f"기준 파일을 읽을 수 없어 전체를 새 파일로 보았습니다: {error}"
    if not result.after:
        result.note = "파일 삭제"
    elif not before.exists():
        result.note = "새 파일"
    result.changes = compare(result.before or Empty(), result.after or Empty())
    if result.after:
        result.issues = compare_issues(check(result.before) if result.before else [], check(result.after))
        if not result.changes and before.exists() and before.read_bytes() != after.read_bytes():
            result.note = "객체의 형상과 속성은 그대로이고 파일 내용만 다릅니다."
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(prog="archcheck", description=__doc__)
    parser.add_argument("--before", required=True)
    parser.add_argument("--after", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("files", nargs="+")
    args = parser.parse_args(argv)
    results = [examine(path, args.before, args.after) for path in args.files]
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.md").write_text(markdown(results))
    (out / "report.html").write_text(page(results))
    return int(any(r.failed for r in results))
