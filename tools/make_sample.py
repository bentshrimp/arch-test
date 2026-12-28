"""견본 주택 IFC를 만든다: python tools/make_sample.py models/house.ifc

단위는 IFC 안에서 mm, 이 스크립트 안에서는 m.
"""
import sys

import ifcopenshell
import ifcopenshell.util.placement
import numpy as np
from ifcopenshell.api import run

HEIGHT = 2.6


def matrix(x, y, z, turned=False):
    """turned이면 부재의 길이 방향이 +Y가 된다."""
    m = np.eye(4)
    if turned:
        m[:3, :3] = [[0, -1, 0], [1, 0, 0], [0, 0, 1]]
    m[:3, 3] = (x, y, z)
    return m


class House:
    def __init__(self):
        self.f = f = run("project.create_file", version="IFC4")
        project = run("root.create_entity", f, ifc_class="IfcProject", name="견본 주택")
        run("unit.assign_unit", f)
        model = run("context.add_context", f, context_type="Model")
        self.body = run("context.add_context", f, context_type="Model", context_identifier="Body",
                        target_view="MODEL_VIEW", parent=model)
        parent = project
        for cls, name in (("IfcSite", "대지"), ("IfcBuilding", "주택"), ("IfcBuildingStorey", "1층")):
            entity = run("root.create_entity", f, ifc_class=cls, name=name)
            run("aggregate.assign_object", f, products=[entity], relating_object=parent)
            parent = entity
        self.storey = parent
        self.colors = {}

    def place(self, entity, m):
        run("geometry.edit_object_placement", self.f, product=entity, matrix=m, is_si=True)

    def shape(self, entity, representation, color=None):
        run("geometry.assign_representation", self.f, product=entity, representation=representation)
        if color:
            if color not in self.colors:
                style = run("style.add_style", self.f, name="#%02x%02x%02x" % tuple(round(c * 255) for c in color))
                run("style.add_surface_style", self.f, style=style, ifc_class="IfcSurfaceStyleShading", attributes={
                    "SurfaceColour": {"Name": None, "Red": color[0], "Green": color[1], "Blue": color[2]},
                    "Transparency": 0.0})
                self.colors[color] = style
            run("style.assign_representation_styles", self.f, shape_representation=representation,
                styles=[self.colors[color]])

    def box(self, length, thickness, height):
        return run("geometry.add_wall_representation", self.f, context=self.body,
                   length=length, height=height, thickness=thickness)

    def contain(self, entity):
        run("spatial.assign_container", self.f, products=[entity], relating_structure=self.storey)

    def wall(self, name, x, y, length, thickness, turned=False, external=True):
        wall = run("root.create_entity", self.f, ifc_class="IfcWall", name=name, predefined_type="SOLIDWALL")
        # 돌린 벽은 두께가 -X로 자라므로 원점을 두께만큼 옮긴다.
        self.place(wall, matrix(x + (thickness if turned else 0), y, 0, turned))
        self.shape(wall, self.box(length, thickness, HEIGHT), (0.87, 0.87, 0.85))
        self.contain(wall)
        pset = run("pset.add_pset", self.f, product=wall, name="Pset_WallCommon")
        run("pset.edit_pset", self.f, pset=pset, properties={"IsExternal": external, "LoadBearing": external})
        return wall

    def fill(self, cls, name, wall, along, sill, width, height, **options):
        host = ifcopenshell.util.placement.get_local_placement(wall.ObjectPlacement).copy()
        host[:3, 3] /= 1000
        thickness = wall.Representation.Representations[0].Items[0].SweptArea
        depth = (max(p[1] for p in thickness.OuterCurve.Points.CoordList) if hasattr(thickness, "OuterCurve")
                 and hasattr(thickness.OuterCurve.Points, "CoordList") else
                 max(p.Coordinates[1] for p in thickness.OuterCurve.Points)) / 1000
        at = host @ matrix(along, 0, sill)
        opening = run("root.create_entity", self.f, ifc_class="IfcOpeningElement", name=f"{name} 개구부",
                      predefined_type="OPENING")
        self.place(opening, at @ matrix(0, -0.05, 0))
        self.shape(opening, self.box(width, depth + 0.1, height))
        run("feature.add_feature", self.f, feature=opening, element=wall)

        item = run("root.create_entity", self.f, ifc_class=cls, name=name)
        item.OverallWidth, item.OverallHeight = width * 1000, height * 1000
        if cls == "IfcDoor":
            item.OperationType = options["operation"]
            rep = run("geometry.add_door_representation", self.f, context=self.body, unit_scale=0.001,
                      overall_width=width * 1000, overall_height=height * 1000,
                      operation_type=options["operation"],
                      lining_properties={"LiningDepth": 100.0, "LiningThickness": 40.0, "CasingThickness": 0.0},
                      panel_properties={"PanelDepth": 40.0, "PanelWidth": 1.0})
            color = (0.55, 0.40, 0.28)
        else:
            item.PartitioningType = options["partition"]
            panels = 2 if options["partition"].startswith("DOUBLE") else 1
            rep = run("geometry.add_window_representation", self.f, context=self.body, unit_scale=0.001,
                      overall_width=width * 1000, overall_height=height * 1000,
                      partition_type=options["partition"],
                      lining_properties={"FirstMullionOffset": width * 500},
                      panel_properties=[{"FrameDepth": 35.0, "FrameThickness": 35.0}] * panels)
            color = (0.45, 0.62, 0.72)
        self.place(item, at)
        self.shape(item, rep, color)
        run("feature.add_filling", self.f, opening=opening, element=item)
        self.contain(item)
        return item

    def slab(self, name, x, y, z, w, d, t, kind):
        slab = run("root.create_entity", self.f, ifc_class="IfcSlab", name=name, predefined_type=kind)
        self.place(slab, matrix(x, y, z))
        self.shape(slab, self.box(w, d, t), (0.72, 0.72, 0.70))
        self.contain(slab)

    def space(self, name, x0, y0, x1, y1):
        space = run("root.create_entity", self.f, ifc_class="IfcSpace", name=name, predefined_type="INTERNAL")
        space.LongName = name
        self.place(space, matrix(x0, y0, 0))
        self.shape(space, self.box(x1 - x0, y1 - y0, HEIGHT))
        run("aggregate.assign_object", self.f, products=[space], relating_object=self.storey)

    def join(self, wall, end, *others):
        """others의 end(시작 또는 끝)가 wall의 옆면에 닿는다."""
        for other in others:
            run("geometry.connect_path", self.f, relating_element=wall, related_element=other,
                relating_connection="ATPATH", related_connection=end)


def build():
    h = House()
    south = h.wall("남측 외벽", 0, 0, 10, .2)
    north = h.wall("북측 외벽", 0, 6.8, 10, .2)
    west = h.wall("서측 외벽", 0, .2, 6.6, .2, turned=True)
    east = h.wall("동측 외벽", 9.8, .2, 6.6, .2, turned=True)
    middle = h.wall("거실 칸막이벽", 6.0, .2, 6.6, .12, turned=True, external=False)
    bedroom = h.wall("침실 칸막이벽", 6.12, 3.6, 3.68, .12, external=False)
    dress = h.wall("욕실 칸막이벽", 8.0, 3.72, 3.08, .12, turned=True, external=False)
    h.join(south, "ATSTART", west, east, middle)
    h.join(north, "ATEND", west, east, middle, dress)
    h.join(middle, "ATSTART", bedroom)
    h.join(east, "ATEND", bedroom)
    h.join(bedroom, "ATSTART", dress)

    h.fill("IfcWindow", "거실 창", south, 2.2, .9, 1.5, 1.5, partition="DOUBLE_PANEL_VERTICAL")
    h.fill("IfcWindow", "침실 창", south, 7.2, .9, 1.5, 1.2, partition="DOUBLE_PANEL_VERTICAL")
    h.fill("IfcWindow", "주방 창", north, 2.0, 1.0, 1.8, 1.1, partition="DOUBLE_PANEL_VERTICAL")
    h.fill("IfcWindow", "욕실 창", north, 6.8, 1.6, .6, .6, partition="SINGLE_PANEL")
    h.fill("IfcDoor", "현관문", west, 4.2, 0, 1.0, 2.1, operation="SINGLE_SWING_LEFT")
    h.fill("IfcDoor", "침실 문", middle, 2.2, 0, .9, 2.1, operation="SINGLE_SWING_LEFT")
    h.fill("IfcDoor", "욕실 문", middle, 4.4, 0, .8, 2.1, operation="SINGLE_SWING_LEFT")
    h.fill("IfcDoor", "드레스룸 문", bedroom, 2.4, 0, .8, 2.1, operation="SINGLE_SWING_LEFT")

    h.slab("바닥 슬래브", 0, 0, -.2, 10, 7, .2, "FLOOR")
    h.slab("지붕 슬래브", -.4, -.4, HEIGHT, 10.8, 7.8, .2, "ROOF")
    h.space("거실·주방", .2, .2, 6.0, 6.8)
    h.space("침실", 6.12, .2, 9.8, 3.6)
    h.space("욕실", 6.12, 3.72, 8.0, 6.8)
    h.space("드레스룸", 8.12, 3.72, 9.8, 6.8)
    return h.f


if __name__ == "__main__":
    build().write(sys.argv[1])
