"""같은 모델에서 갈라진 두 수정본을 합친다. 겹치지 않으면 둘 다 살리고, 겹치면 무엇이 겹쳤는지 알린다."""
import shutil

import pytest

from archcheck.checks import check
from archcheck.diff import compare
from archcheck.model import Model
from archedit import edit
from archmerge.merge import MergeConflict, merge


@pytest.fixture
def three(house_path, tmp_path):
    """main과 PR의 편집 목록을 받아 세 파일의 경로를 돌려준다."""
    def make(main, pr):
        paths = [str(house_path)]
        for name, edits in (("main", main), ("pr", pr)):
            path = tmp_path / f"{name}.ifc"
            shutil.copy(house_path, path)
            for action, *args in edits:
                action(path, *args)
            paths.append(str(path))
        return paths
    return make


class Merged:
    def __init__(self, file):
        self.model = Model(file)
        self.items = {i.name: i for i in self.model}

    def x(self, name):
        return self._span(name, 0)

    def y(self, name):
        return self._span(name, 1)

    def _span(self, name, axis):
        low, high = self.items[name].mesh.bounds
        return [round(float(low[axis]) * 1000), round(float(high[axis]) * 1000)]


def merged(paths, **options):
    result = Merged(merge(*paths, **options))
    assert check(result.model) == []
    return result


def test_two_different_windows(three):
    m = merged(three([(edit.resize_opening, "주방 창", 1500)], [(edit.resize_opening, "침실 창", 1800)]))
    assert m.x("주방 창") == [2150, 3650] and m.x("침실 창") == [7050, 8850]


def test_result_is_the_same_whichever_side_comes_first(three):
    base, a, b = three([(edit.move_wall, "거실 칸막이벽", "왼쪽", 440)],
                       [(edit.resize_opening, "침실 창", 1800), (edit.move_wall, "동측 외벽", "오른쪽", 300)])
    assert compare(Model(merge(base, a, b)), Model(merge(base, b, a))) == []


def test_both_ends_of_the_same_wall(three):
    """남측 외벽, 북측 외벽, 슬래브를 양쪽이 모두 고친다."""
    m = merged(three([(edit.move_wall, "동측 외벽", "오른쪽", 1000)], [(edit.move_wall, "서측 외벽", "왼쪽", 600)]))
    assert m.x("남측 외벽") == [-600, 11000] and m.x("바닥 슬래브") == [-600, 11000]
    assert m.x("거실·주방") == [-400, 6000] and m.x("거실 창") == [2200, 3700]


def test_wall_moved_while_its_door_slides_along_it(three):
    m = merged(three([(edit.move_wall, "거실 칸막이벽", "왼쪽", 440)], [(edit.move_opening, "침실 문", "아래쪽", 300)]))
    assert m.x("침실 문") == [5575, 5695] and m.y("침실 문") == [2100, 3000]


def test_window_widened_on_one_side_and_moved_on_the_other(three):
    m = merged(three([(edit.resize_opening, "거실 창", 1800)], [(edit.move_opening, "거실 창", "왼쪽", 500)]))
    assert m.x("거실 창") == [1550, 3350]


def test_window_width_and_height(three):
    m = merged(three([(edit.resize_opening, "거실 창", 1800)], [(edit.resize_opening, "거실 창", None, 1200)]))
    window = m.items["거실 창"]
    assert (round(window.width, 3), round(window.height, 3)) == (1.8, 1.2)


def test_door_added_to_a_wall_that_moved(three):
    added = (edit.add_opening, "문", "보조문", "거실 칸막이벽", 5600, 700, 2100)
    for sides in (([(edit.move_wall, "거실 칸막이벽", "왼쪽", 440)], [added]),
                  ([added], [(edit.move_wall, "거실 칸막이벽", "왼쪽", 440)])):
        m = merged(three(*sides))
        assert m.x("보조문") == [5575, 5695] and m.y("보조문") == [5800, 6500]


def test_crossing_walls(three):
    m = merged(three([(edit.move_wall, "거실 칸막이벽", "왼쪽", 440)], [(edit.move_wall, "침실 칸막이벽", "위쪽", 300)]))
    assert m.x("침실") == [5680, 9800] and m.y("침실") == [200, 3900]
    assert m.y("욕실 칸막이벽") == [4020, 6800]


def test_deleted_window_stays_deleted_when_its_wall_moved(three):
    m = merged(three([(edit.move_wall, "거실 칸막이벽", "왼쪽", 440)], [(edit.delete, "욕실 문")]))
    assert "욕실 문" not in m.items and "욕실 문 개구부" not in m.items


def test_names_and_properties(three):
    m = merged(three([(edit.rename, "침실", "안방")],
                     [(edit.set_property, "침실", "Pset_SpaceCommon", "Reference", "R-01"),
                      (edit.set_property, "거실 칸막이벽", "Pset_WallCommon", "LoadBearing", True)]))
    assert m.items["안방"].psets["Pset_SpaceCommon.Reference"] == "R-01"
    assert m.items["거실 칸막이벽"].psets["Pset_WallCommon.LoadBearing"] is True


def test_same_edit_on_both_sides(three):
    same = [(edit.resize_opening, "거실 창", 1800)]
    assert merged(three(same, same)).x("거실 창") == [2050, 3850]


def test_same_wall_moved_differently_is_a_conflict(three):
    paths = three([(edit.move_wall, "거실 칸막이벽", "왼쪽", 440)], [(edit.move_wall, "거실 칸막이벽", "오른쪽", 300)])
    with pytest.raises(MergeConflict) as error:
        merge(*paths)
    text = str(error.value)
    first = text.splitlines()[0]
    assert "거실 칸막이벽" in first and "-440mm" in first and "+300mm" in first
    assert "침실 문" in text  # 딸려서 겹친 것은 따로 묶는다
    assert merged(paths, prefer="main").x("거실 칸막이벽") == [5560, 5680]
    assert merged(paths, prefer="pr").x("거실 칸막이벽") == [6300, 6420]


def test_prefer_keeps_the_rest_of_the_other_side(three):
    paths = three([(edit.move_wall, "거실 칸막이벽", "왼쪽", 440)],
                  [(edit.move_wall, "거실 칸막이벽", "오른쪽", 300), (edit.resize_opening, "거실 창", 1800)])
    m = merged(paths, prefer="main")
    assert m.x("거실 칸막이벽") == [5560, 5680] and m.x("거실 창") == [2050, 3850]


def test_deleted_here_but_changed_there_is_a_conflict(three):
    for sides in (([(edit.delete, "거실 창")], [(edit.resize_opening, "거실 창", 1800)]),
                  ([(edit.resize_opening, "거실 창", 1800)], [(edit.delete, "거실 창")])):
        paths = three(*sides)
        with pytest.raises(MergeConflict, match="거실 창.*삭제"):
            merge(*paths)


def test_edits_that_only_clash_together_are_refused(three):
    """각각은 문제없지만 합치면 창이 칸막이벽 자리에 걸린다."""
    paths = three([(edit.move_wall, "거실 칸막이벽", "왼쪽", 440)], [(edit.move_opening, "거실 창", "오른쪽", 2200)])
    with pytest.raises(MergeConflict, match="거실 창.*거실 칸막이벽"):
        merge(*paths)


def test_change_it_cannot_carry_is_never_dropped_silently(three):
    import ifcopenshell
    from ifcopenshell.api import run
    paths = three([(edit.resize_opening, "침실 창", 1800)], [(edit.resize_opening, "주방 창", 1500)])
    for path, name in zip(paths[1:], ("콘크리트", "벽돌")):
        f = ifcopenshell.open(path)
        material = run("material.add_material", f, name=name)
        wall = next(w for w in f.by_type("IfcWall") if w.Name == {"콘크리트": "남측 외벽", "벽돌": "북측 외벽"}[name])
        run("material.assign_material", f, products=[wall], material=material)
        f.write(path)
    with pytest.raises(MergeConflict, match="재료"):
        merge(*paths)


def test_same_door_width_but_grown_to_opposite_sides_is_a_conflict(three):
    """양 끝을 따로 합치면 문보다 넓은 구멍이 생긴다."""
    paths = three([(edit.resize_opening, "드레스룸 문", 1000, None, None, "시작")],
                  [(edit.resize_opening, "드레스룸 문", 1000, None, None, "끝")])
    with pytest.raises(MergeConflict, match="드레스룸 문"):
        merge(*paths)
