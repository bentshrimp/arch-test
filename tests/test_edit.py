"""편집 도구: 한 가지를 고치면 딸린 것도 함께 고치고, 어긋나면 저장하지 않는다."""
import shutil

import pytest

from archcheck.checks import check
from archcheck.model import Model
from archedit import edit
from archedit.edit import EditError


@pytest.fixture
def path(house_path, tmp_path):
    return shutil.copy(house_path, tmp_path / "house.ifc")


def by_name(path):
    return {i.name: i for i in Model.open(str(path))}


def box(path, name):
    low, high = by_name(path)[name].mesh.bounds
    return [round(float(v) * 1000) for v in (*low, *high)]


def clean(path):
    return check(Model.open(str(path))) == []


def test_resizing_a_window_resizes_its_opening(path):
    text = edit.resize_opening(path, "거실 창", width=1800)
    assert box(path, "거실 창")[0::3] == [2050, 3850]
    assert "1,800mm" in text and "남측 외벽" in text
    assert clean(path)


def test_window_can_grow_from_one_side(path):
    edit.resize_opening(path, "거실 창", width=1800, keep="시작")
    assert box(path, "거실 창")[0::3] == [2200, 4000]


def test_window_height_and_sill(path):
    edit.resize_opening(path, "거실 창", height=1200, sill=1000)
    assert box(path, "거실 창")[2::3] == [1000, 2200]
    assert clean(path)


def test_door_in_a_turned_wall(path):
    edit.resize_opening(path, "현관문", width=1200)
    assert box(path, "현관문")[1::3] == [4300, 5500]
    assert clean(path)


def test_resized_window_keeps_its_color(path):
    before = by_name(path)["거실 창"].mesh.colors
    edit.resize_opening(path, "거실 창", width=1800)
    assert by_name(path)["거실 창"].mesh.colors == before


def test_window_across_a_partition_is_refused_and_not_saved(path):
    original = open(path, "rb").read()
    with pytest.raises(EditError, match="저장하지 않았습니다.*거실 칸막이벽"):
        edit.move_opening(path, "거실 창", "오른쪽", 2400)
    assert open(path, "rb").read() == original


def test_moving_a_window_moves_its_opening(path):
    edit.move_opening(path, "거실 창", "왼쪽", 500)
    assert box(path, "거실 창")[0::3] == [1700, 3200]
    assert clean(path)


def test_window_cannot_move_out_of_its_wall(path):
    with pytest.raises(EditError, match="벽을 따라"):
        edit.move_opening(path, "거실 창", "위쪽", 500)


def test_moving_a_partition_updates_rooms_and_joined_walls(path):
    text = edit.move_wall(path, "거실 칸막이벽", "왼쪽", 500)
    assert box(path, "침실 칸막이벽")[0::3] == [5620, 9800]
    assert box(path, "거실·주방")[0::3] == [200, 5500]
    assert box(path, "침실")[0::3] == [5620, 9800]
    assert box(path, "침실 문")[0::3] == [5515, 5635]  # 옮긴 벽의 문은 같이 간다
    assert box(path, "드레스룸 문")[0::3] == [8520, 9320]  # 이어진 벽의 문은 제자리
    assert "38.3㎡" in text and "35.0㎡" in text
    assert clean(path)


def test_moving_an_outer_wall_updates_corner_walls_and_slab(path):
    edit.move_wall(path, "동측 외벽", "오른쪽", 1000)
    assert box(path, "남측 외벽")[0::3] == [0, 11000]
    assert box(path, "북측 외벽")[0::3] == [0, 11000]
    assert box(path, "침실 칸막이벽")[0::3] == [6120, 10800]
    assert box(path, "바닥 슬래브")[0::3] == [0, 11000]
    assert box(path, "지붕 슬래브")[0::3] == [-400, 11400]
    assert box(path, "드레스룸")[0::3] == [8120, 10800]
    assert clean(path)


def test_moving_the_wall_at_the_start_keeps_windows_in_place(path):
    edit.move_wall(path, "서측 외벽", "왼쪽", 600)
    assert box(path, "남측 외벽")[0::3] == [-600, 10000]
    assert box(path, "거실 창")[0::3] == [2200, 3700]
    assert box(path, "바닥 슬래브")[0::3] == [-600, 10000]
    assert clean(path)


def test_wall_moved_onto_a_door_is_refused(path):
    with pytest.raises(EditError, match="저장하지 않았습니다"):
        edit.move_wall(path, "침실 칸막이벽", "위쪽", 1200)


def test_wall_moves_only_sideways(path):
    with pytest.raises(EditError, match="왼쪽"):
        edit.move_wall(path, "거실 칸막이벽", "위쪽", 300)


def test_adding_a_window(path):
    text = edit.add_opening(path, "창", "드레스룸 창", "동측 외벽", start=4500, width=900, height=600, sill=1500)
    assert box(path, "드레스룸 창")[1::3] == [4700, 5600]
    assert "추가" in text and clean(path)


def test_adding_a_door(path):
    edit.add_opening(path, "문", "뒷문", "북측 외벽", start=4500, width=900, height=2100)
    assert box(path, "뒷문")[2] == 0 and clean(path)


def test_deleting_a_window_closes_the_wall(path):
    edit.delete(path, "거실 창")
    items = by_name(path)
    assert "거실 창" not in items and "거실 창 개구부" not in items
    assert clean(path)


def test_wall_holding_doors_is_not_deleted_silently(path):
    with pytest.raises(EditError, match="침실 문"):
        edit.delete(path, "거실 칸막이벽")


def test_rename_and_property(path):
    edit.rename(path, "침실", "안방")
    edit.set_property(path, "안방", "Pset_SpaceCommon", "Reference", "R-01")
    assert by_name(path)["안방"].psets["Pset_SpaceCommon.Reference"] == "R-01"


def test_unknown_and_ambiguous_names(path):
    with pytest.raises(EditError, match="거실 창"):
        edit.resize_opening(path, "거실창", width=1800)
    edit.rename(path, "침실 창", "거실 창")
    with pytest.raises(EditError, match="2개"):
        edit.resize_opening(path, "거실 창", width=1800)


def test_listing_gives_what_an_edit_needs(path):
    text = edit.list_objects(path)
    line = next(l for l in text.splitlines() if "거실 창" in l)
    assert "남측 외벽" in line and "1,500" in line and "2,200" in line
    assert "38.3㎡" in text


def test_only_ifc_inside_the_project(path, tmp_path, monkeypatch):
    from archedit.server import inside
    monkeypatch.chdir(tmp_path)
    assert inside("house.ifc") == tmp_path / "house.ifc"
    for bad in ("../x.ifc", "/etc/passwd", "house.txt"):
        with pytest.raises(EditError):
            inside(bad)


def test_agent_can_edit_over_mcp(path, tmp_path):
    import asyncio
    import sys

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from conftest import ROOT

    async def talk():
        server = StdioServerParameters(command=sys.executable, args=["-m", "archedit"], cwd=str(tmp_path),
                                       env={"PYTHONPATH": str(ROOT)})
        async with stdio_client(server) as streams, ClientSession(*streams) as session:
            await session.initialize()
            names = {t.name for t in (await session.list_tools()).tools}
            good = await session.call_tool("resize_window_or_door", {"file": "house.ifc", "name": "거실 창", "width": 1800})
            bad = await session.call_tool("move_window_or_door", {"file": "house.ifc", "name": "거실 창",
                                                                 "direction": "오른쪽", "distance": 2400})
            return names, good, bad

    names, good, bad = asyncio.run(talk())
    assert {"list_objects", "move_wall", "check_model"} <= names
    assert "1,800mm" in good.content[0].text
    assert bad.model_dump().get("is_error", bad.model_dump().get("isError")) and "저장하지 않았습니다" in bad.content[0].text


def test_preview_reports_without_saving(path):
    original = open(path, "rb").read()
    text = edit.resize_opening(path, "거실 창", width=1800, preview=True)
    assert "저장하지 않은 미리보기" in text and "1,800mm" in text
    assert open(path, "rb").read() == original


def test_refusal_says_how_far_off_it_is(path):
    with pytest.raises(EditError, match="100mm"):
        edit.move_opening(path, "거실 창", "오른쪽", 2400)


def test_moving_a_load_bearing_wall_and_changed_rooms_are_pointed_out(path):
    outer = edit.move_wall(path, "동측 외벽", "오른쪽", 500)
    assert "내력벽" in outer
    inner = edit.move_wall(path, "거실 칸막이벽", "왼쪽", 440)
    assert "내력벽" not in inner
    assert "면적이 바뀐 방: 거실·주방, 욕실, 침실" in inner
    assert "내력벽" in next(l for l in edit.list_objects(path).splitlines() if l.startswith("- 동측 외벽"))
