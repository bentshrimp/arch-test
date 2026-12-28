import json
import re

import ifcopenshell
import pytest

from archcheck.cli import main
from edits import named, resize_window


def tree(tmp_path, side, f=None):
    root = tmp_path / side
    root.mkdir()
    if f:
        f.write(root / "house.ifc")
    return root


def compare(tmp_path, before, after):
    out = tmp_path / "out"
    code = main(["--before", str(tree(tmp_path, "a", before)), "--after", str(tree(tmp_path, "b", after)),
                 "--out", str(out), "house.ifc"])
    return code, (out / "summary.md").read_text(), (out / "report.html").read_text()


def data(html):
    return json.loads(re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S)[1])


@pytest.fixture
def original(house_path):
    return ifcopenshell.open(house_path)


def test_good_change_passes(tmp_path, house, original):
    resize_window(house, "거실 창", 1800)
    code, md, html = compare(tmp_path, original, house)
    assert code == 0
    assert "수정 1" in md and "1,500mm" in md and "1,800mm" in md and "새 문제 없음" in md
    assert {c["name"] for c in data(html)["models"][0]["changes"]} == {"거실 창", "남측 외벽"}


def test_bad_change_fails(tmp_path, house, original):
    resize_window(house, "거실 창", 1800, opening=False)
    code, md, _ = compare(tmp_path, original, house)
    assert code == 1
    assert "새 문제 1" in md


def test_problem_already_on_main_does_not_fail_the_pr(tmp_path, house):
    resize_window(house, "거실 창", 1800, opening=False)
    code, md, _ = compare(tmp_path, house, house)
    assert code == 0
    assert "이미 있던 문제 1" in md


def test_new_and_deleted_files(tmp_path, house):
    assert compare(tmp_path, None, house)[0] == 0
    (tmp_path / "2").mkdir()
    code, md, _ = compare(tmp_path / "2", house, None)
    assert code == 0 and "파일 삭제" in md


def test_unreadable_file_fails(tmp_path):
    before, after = tmp_path / "a", tmp_path / "b"
    before.mkdir(), after.mkdir()
    (after / "house.ifc").write_text("not ifc")
    out = tmp_path / "out"
    assert main(["--before", str(before), "--after", str(after), "--out", str(out), "house.ifc"]) == 1
    assert "읽을 수 없" in (out / "summary.md").read_text()


def test_model_names_cannot_inject_markup(tmp_path, house, original):
    named(house, "거실 창").Name = "</script><img src=x> @someone | `x`"
    _, md, html = compare(tmp_path, original, house)
    assert "<img" not in md and "@someone" not in md and "| `x`" not in md
    assert "</script><img" not in html


def test_quotes_in_messages_stay_readable(tmp_path, house, original):
    resize_window(house, "거실 창", 1800, opening=False)
    assert "창 '거실 창'" in compare(tmp_path, original, house)[1]
