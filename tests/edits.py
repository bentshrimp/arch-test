"""시험용 편집: 에이전트나 사람이 모델에 할 법한 수정을 흉내 낸다. 길이는 mm."""
import ifcopenshell.util.element as element
import ifcopenshell.util.placement as placement
from ifcopenshell.api import run


def named(f, name):
    return next(e for e in f.by_type("IfcObject") if e.Name == name)


def shift(f, item, dx=0, dy=0, dz=0):
    """item을 자기 축 방향으로 옮긴다."""
    m = placement.get_local_placement(item.ObjectPlacement)
    m[:3, 3] += m[:3, :3] @ (dx, dy, dz)
    run("geometry.edit_object_placement", f, product=item, matrix=m, is_si=False, should_transform_children=False)


def _replace_shape(f, item, new):
    old = item.Representation.Representations[0]
    styles = [s for i in old.Items for by in i.StyledByItem for s in by.Styles]
    item.Representation.Representations = [new]
    element.remove_deep2(f, old)
    if styles:
        run("style.assign_representation_styles", f, shape_representation=new, styles=styles[:1])


def resize_opening(f, opening, width, height, depth=300):
    context = opening.Representation.Representations[0].ContextOfItems
    _replace_shape(f, opening, run("geometry.add_wall_representation", f, context=context,
                                   length=width / 1000, height=height / 1000, thickness=depth / 1000))


def resize_window(f, name, width, shape=True, opening=True):
    """창 폭을 가운데 기준으로 바꾼다. shape/opening을 끄면 그 부분을 빠뜨린 잘못된 수정이 된다."""
    window = named(f, name)
    dx = (window.OverallWidth - width) / 2
    height = window.OverallHeight
    hole = window.FillsVoids[0].RelatingOpeningElement
    window.OverallWidth = width
    if shape:
        context = window.Representation.Representations[0].ContextOfItems
        _replace_shape(f, window, run(
            "geometry.add_window_representation", f, context=context, unit_scale=0.001, overall_width=width,
            overall_height=height, partition_type="DOUBLE_PANEL_VERTICAL",
            lining_properties={"FirstMullionOffset": width / 2},
            panel_properties=[{"FrameDepth": 35.0, "FrameThickness": 35.0}] * 2))
        shift(f, window, dx)
    if opening:
        resize_opening(f, hole, width, height)
        shift(f, hole, dx)
