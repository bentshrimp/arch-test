"""git 저장소에서 main을 PR 브랜치로 가져와 합친다."""
import subprocess

import pytest

from archedit import edit
from archcheck.model import Model
from archmerge.repo import pull


@pytest.fixture
def repo(tmp_path, house_path, monkeypatch):
    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.chdir(root)

    def git(*args):
        return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q", "-b", "main")
    git("config", "user.name", "t"), git("config", "user.email", "t@example.com")
    (root / "house.ifc").write_bytes(house_path.read_bytes())
    (root / "notes.txt").write_text("a\n")
    git("add", "."), git("commit", "-qm", "시작"), git("branch", "pr")
    return root, git


def commit(git, action, *args):
    action("house.ifc", *args)
    git("commit", "-qam", "수정")


def names(root):
    return {i.name: i for i in Model.open(str(root / "house.ifc"))}


def test_pull_makes_a_merge_commit_with_both_edits(repo):
    root, git = repo
    commit(git, edit.resize_opening, "주방 창", 1500)
    git("switch", "-q", "pr")
    commit(git, edit.resize_opening, "침실 창", 1800)
    assert pull("main").status == "merged"
    items = names(root)
    assert round(items["주방 창"].width, 3) == 1.5 and round(items["침실 창"].width, 3) == 1.8
    assert len(git("log", "-1", "--format=%P").split()) == 2
    assert git("status", "--porcelain") == ""


def test_nothing_to_do(repo):
    root, git = repo
    git("switch", "-q", "pr")
    commit(git, edit.resize_opening, "침실 창", 1800)
    assert pull("main").status == "current"


def test_model_changed_on_one_side_only_is_left_alone(repo):
    root, git = repo
    (root / "notes.txt").write_text("b\n")
    git("commit", "-qam", "글"), git("switch", "-q", "pr")
    commit(git, edit.resize_opening, "침실 창", 1800)
    head = git("rev-parse", "HEAD")
    assert pull("main").status == "current"
    assert git("rev-parse", "HEAD") == head


def test_conflict_leaves_the_branch_untouched(repo):
    root, git = repo
    commit(git, edit.move_wall, "거실 칸막이벽", "왼쪽", 440)
    git("switch", "-q", "pr")
    commit(git, edit.move_wall, "거실 칸막이벽", "오른쪽", 300)
    head = git("rev-parse", "HEAD")
    result = pull("main")
    assert result.status == "conflict" and "거실 칸막이벽" in result.message
    assert git("rev-parse", "HEAD") == head and git("status", "--porcelain") == ""
    assert pull("main", prefer="pr").status == "merged"


def test_conflict_in_another_file_is_reported(repo):
    root, git = repo
    (root / "notes.txt").write_text("b\n")
    commit(git, edit.resize_opening, "주방 창", 1500)
    git("switch", "-q", "pr")
    (root / "notes.txt").write_text("c\n")
    commit(git, edit.resize_opening, "침실 창", 1800)
    result = pull("main")
    assert result.status == "conflict" and "notes.txt" in result.message
    assert git("status", "--porcelain") == ""
