import xml.etree.ElementTree as ET

from archcheck.model import Model
from archcheck.plan import draw, storeys
from edits import named, resize_window


def plan(f):
    model = f if isinstance(f, Model) else Model(f)
    return draw(model, storeys(model)[0])


def texts(svg):
    return [t.text for t in ET.fromstring(svg).iter("{http://www.w3.org/2000/svg}text")]


def test_rooms_have_name_and_area(base):
    found = texts(plan(base))
    assert "거실·주방" in found and "38.3㎡" in found


def test_dimension_chain_follows_the_model(base, house):
    assert texts(plan(base)).count("1,800") == 1  # 주방 창
    resize_window(house, "거실 창", 1800)
    found = texts(plan(house))
    assert found.count("1,800") == 2
    assert "10,000" in found and "7,000" in found


def test_window_above_the_cut_is_drawn_dashed(base):
    svg = ET.fromstring(plan(base))
    groups = {g.get("data-name"): g for g in svg.iter("{http://www.w3.org/2000/svg}g") if g.get("data-name")}
    assert "above" in groups["욕실 창"].get("class")
    assert "above" not in groups["거실 창"].get("class")


def test_names_are_escaped(house):
    named(house, "침실").LongName = "<script>&"
    assert "<script>&" in texts(plan(house))
