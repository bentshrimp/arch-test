from ifcopenshell.api import run

from archcheck.checks import check, compare_issues
from archcheck.model import Model
from edits import named, resize_opening, resize_window, shift


def codes(f):
    return {(i.code, i.severity) for i in check(Model(f))}


def test_sample_house_is_clean(base):
    assert check(base) == []


def test_properly_widened_window_is_clean(house):
    resize_window(house, "거실 창", 1800)
    assert check(Model(house)) == []


def test_window_wider_than_its_opening(house):
    resize_window(house, "거실 창", 1800, opening=False)
    issues = check(Model(house))
    assert [(i.code, i.severity) for i in issues] == [("opening_too_small", "error")]
    assert "150mm" in issues[0].message


def test_opening_much_wider_than_window(house):
    resize_opening(house, named(house, "거실 창 개구부"), 1800, 1500)
    assert codes(house) == {("opening_too_big", "warning")}


def test_width_label_changed_without_shape(house):
    resize_window(house, "거실 창", 1800, shape=False)
    assert ("size_label", "error") in codes(house)


def test_window_pushed_into_partition(house):
    shift(house, named(house, "침실 창"), dx=-1300, dy=200)
    issues = [i for i in check(Model(house)) if i.code == "clash"]
    assert len(issues) == 1 and "침실 창" in issues[0].message and "거실 칸막이벽" in issues[0].message


def test_opening_across_the_partition_junction(house):
    shift(house, named(house, "거실 창 개구부"), dx=2400)
    messages = [i.message for i in check(Model(house)) if i.code == "opening_at_junction"]
    assert len(messages) == 1 and "거실 칸막이벽" in messages[0]


def test_opening_past_the_end_of_the_wall(house):
    shift(house, named(house, "거실 창 개구부"), dx=-2500)
    assert ("opening_outside", "error") in codes(house)


def test_two_openings_overlapping(house):
    shift(house, named(house, "거실 창 개구부"), dx=4000)
    assert ("openings_overlap", "error") in codes(house)


def test_moved_wall_breaks_connection_and_room(house):
    shift(house, named(house, "거실 칸막이벽"), dy=300)
    found = codes(house)
    assert ("wall_gap", "error") in found
    assert ("room_boundary", "warning") in found


def test_wall_pushed_through_unconnected_wall(house):
    shift(house, named(house, "욕실 칸막이벽"), dy=2100)
    assert ("clash", "error") in codes(house)


def test_window_without_opening(house):
    window = named(house, "거실 창")
    run("feature.remove_filling", house, element=window)
    assert ("no_opening", "error") in codes(house)


def test_element_without_storey(house):
    run("spatial.unassign_container", house, products=[named(house, "욕실 칸막이벽")])
    assert ("no_storey", "warning") in codes(house)


def test_duplicate_global_id(house):
    named(house, "거실 창").GlobalId = named(house, "침실 창").GlobalId
    assert ("duplicate_id", "error") in codes(house)


def test_invalid_value_is_reported(house):
    named(house, "거실 창").GlobalId = "짧은 값"
    assert ("schema", "error") in codes(house)


def test_issues_are_split_into_new_existing_resolved(house, base):
    shift(house, named(house, "거실 칸막이벽"), dy=300)
    broken = check(Model(house))
    assert {i.state for i in compare_issues([], broken)} == {"new"}
    assert {i.state for i in compare_issues(broken, broken)} == {"existing"}
    assert {i.state for i in compare_issues(broken, [])} == {"resolved"}
