"""git 브랜치에 main을 가져와 합친다. IFC는 archmerge로, 나머지는 git으로 합친다."""
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from archedit.edit import EditError, save_ifc

from .merge import MergeConflict, merge


@dataclass
class Outcome:
    status: str  # current(합칠 것이 없음), merged, conflict
    message: str = ""


def _git(*args, check=True, text=True):
    done = subprocess.run(["git", "-c", "core.quotePath=false", *args], capture_output=True, text=text)
    if check and done.returncode:
        raise RuntimeError(f"git {args[0]}: {done.stderr}")
    return done.stdout


def _changed_models(base, ref):
    names = _git("diff", "--name-only", "--no-renames", "--diff-filter=M", "-z", base, ref)
    return {n for n in names.split("\0") if n.lower().endswith(".ifc")}


def pull(ref, prefer=None):
    """양쪽이 같은 모델을 고쳤을 때만 ref를 지금 브랜치에 병합 커밋으로 합친다. 못 합치면 아무것도 바꾸지 않는다."""
    root = Path(_git("rev-parse", "--show-toplevel").strip())
    base = _git("merge-base", "HEAD", ref).strip()
    models = sorted(_changed_models(base, "HEAD") & _changed_models(base, ref))
    if not models:
        return Outcome("current")
    if _git("status", "--porcelain", "--untracked-files=no").strip():
        return Outcome("conflict", "커밋하지 않은 변경이 있습니다. 먼저 커밋하세요.")
    merged, problems = {}, []
    with tempfile.TemporaryDirectory() as folder:
        for index, name in enumerate(models):
            paths = []
            for side, commit in (("base", base), ("main", ref), ("pr", "HEAD")):
                path = Path(folder, f"{index}-{side}.ifc")
                path.write_bytes(_git("show", f"{commit}:{name}", text=False))
                paths.append(str(path))
            try:
                merged[name] = merge(*paths, prefer=prefer)
            except (MergeConflict, EditError) as error:
                problems += [f"{name}: {line}" if len(models) > 1 else line for line in str(error).splitlines()]
    if problems:
        return Outcome("conflict", "\n".join(problems))
    try:
        _git("merge", "--no-commit", "--no-ff", ref, check=False)
        for name, file in merged.items():
            path = root / name
            if not path.exists():
                path.write_bytes(b"")
            save_ifc(file, path)
            _git("-C", str(root), "add", "--", name)
        left = _git("diff", "--name-only", "--diff-filter=U", "-z").split("\0")[:-1]
        if left:
            _git("merge", "--abort")
            return Outcome("conflict", "모델이 아닌 파일이 겹쳤습니다: " + ", ".join(left))
        _git("commit", "-m", f"{ref}의 모델 변경을 객체 단위로 합침")
    except BaseException:
        _git("merge", "--abort", check=False)
        raise
    return Outcome("merged", ", ".join(models))
