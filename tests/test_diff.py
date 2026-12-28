from ifcopenshell.api import run

from archcheck.diff import compare
from archcheck.model import Model
from edits import named, resize_window, shift


def changes(base, f):
    return {c.name: c for c in compare(base, Model(f))}


def test_same_model_has_no_changes(base, house):
    assert compare(base, Model(house)) == []


def test_widened_window_is_modified_and_its_wall_only_affected(base, house):
    resize_window(house, "거실 창", 1800)
    found = changes(base, house)
    assert {n: c.status for n, c in found.items()} == {"거실 창": "modified", "남측 외벽": "affected"}
    assert ("폭", "1,500mm", "1,800mm") in found["거실 창"].fields
    assert found["남측 외벽"].fields == [("개구부", "거실 창 1,500×1,500", "거실 창 1,800×1,500")]


def test_moved_wall_reports_distance(base, house):
    shift(house, named(house, "욕실 칸막이벽"), dy=300)
    assert ("위치", "", "좌우 -300mm") in changes(base, house)["욕실 칸막이벽"].fields


def test_window_moved_without_its_opening_leaves_the_wall_alone(base, house):
    shift(house, named(house, "거실 창"), dx=200)
    assert set(changes(base, house)) == {"거실 창"}


def test_opening_moved_along_the_wall_affects_the_wall(base, house):
    shift(house, named(house, "거실 창 개구부"), dx=200)
    assert {n: c.status for n, c in changes(base, house).items()} == {"남측 외벽": "affected"}


def test_deleted_and_added_objects(base, house):
    run("root.remove_product", house, product=named(house, "지붕 슬래브"))
    run("root.create_entity", house, ifc_class="IfcColumn", name="새 기둥")
    found = changes(base, house)
    assert found["지붕 슬래브"].status == "removed"
    assert found["새 기둥"].status == "added"


def test_property_change_without_geometry_change(base, house):
    wall = named(house, "거실 칸막이벽")
    pset = wall.IsDefinedBy[0].RelatingPropertyDefinition
    run("pset.edit_pset", house, pset=pset, properties={"LoadBearing": True})
    assert changes(base, house)["거실 칸막이벽"].fields == [("Pset_WallCommon.LoadBearing", "아니요", "예")]


def test_storey_change_is_not_lost(base, house):
    named(house, "1층").Elevation = 100.0
    assert changes(base, house)["1층"].status == "modified"


def test_wall_extended_at_its_start_names_the_moved_end_only(base, house_path, tmp_path):
    import shutil

    from archedit.edit import move_wall
    path = shutil.copy(house_path, tmp_path / "house.ifc")
    move_wall(path, "거실 칸막이벽", "왼쪽", 440)
    found = {c.name: c for c in compare(base, Model.open(str(path)))}["침실 칸막이벽"]
    assert ("위치", "", "왼쪽 끝 -440mm") in found.fields
    assert "개구부" not in [name for name, *_ in found.fields]  # 문은 건물에서 제자리다
