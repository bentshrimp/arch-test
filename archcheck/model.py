"""IFC 파일을 비교·검사·도면이 함께 쓰는 형태로 읽는다. 길이는 모두 m."""
from collections import defaultdict
from dataclasses import dataclass, field
from functools import cached_property

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.element as element
import ifcopenshell.util.unit
import numpy as np

from .section import section

KIND = {
    "IfcWall": "벽", "IfcWallStandardCase": "벽", "IfcWindow": "창", "IfcDoor": "문", "IfcSlab": "슬래브",
    "IfcSpace": "방", "IfcColumn": "기둥", "IfcBeam": "보", "IfcRoof": "지붕", "IfcStair": "계단",
    "IfcStairFlight": "계단", "IfcRailing": "난간", "IfcCovering": "마감", "IfcCurtainWall": "커튼월",
    "IfcFurniture": "가구", "IfcFurnishingElement": "가구", "IfcFooting": "기초", "IfcBuildingStorey": "층",
    "IfcBuilding": "건물", "IfcSite": "대지", "IfcProject": "프로젝트", "IfcOpeningElement": "개구부",
}
DEFAULT_COLOR = (0.75, 0.75, 0.74)


@dataclass
class Mesh:
    """verts는 부재 자신의 좌표계. matrix를 곱하면 건물 좌표가 된다."""
    verts: np.ndarray
    faces: np.ndarray
    matrix: np.ndarray
    colors: list = field(default_factory=lambda: [DEFAULT_COLOR])
    face_colors: np.ndarray | None = None

    @cached_property
    def world(self):
        return self.verts @ self.matrix[:3, :3].T + self.matrix[:3, 3]

    @cached_property
    def bounds(self):
        return self.world.min(0), self.world.max(0)

    @cached_property
    def local_bounds(self):
        return self.verts.min(0), self.verts.max(0)

    def bounds_in(self, matrix):
        """다른 부재의 좌표계에서 본 범위."""
        points = np.c_[self.world, np.ones(len(self.world))] @ np.linalg.inv(matrix).T
        return points[:, :3].min(0), points[:, :3].max(0)

    def section(self, z):
        return section(self.world, self.faces, z)

    def same_shape(self, other):
        return (self.verts.shape == other.verts.shape and self.faces.shape == other.faces.shape
                and np.allclose(self.verts, other.verts, atol=5e-5, rtol=0))


@dataclass
class Item:
    guid: str
    cls: str
    name: str
    kind: str
    attrs: dict
    psets: dict
    materials: list
    storey: str | None
    mesh: Mesh | None = None  # 개구부를 뺀 최종 형상
    body: Mesh | None = None  # 개구부를 빼기 전 형상
    width: float | None = None  # 창·문의 표기 치수
    height: float | None = None
    operation: str = ""
    host: str | None = None  # 개구부가 뚫린 부재
    opening: str | None = None  # 창·문이 끼워진 개구부
    openings: list = field(default_factory=list)
    filling: str | None = None  # 개구부에 끼워진 창·문
    connected: set = field(default_factory=set)

    @property
    def label(self):
        return f"{self.kind} '{self.name}'"

    @property
    def is_physical(self):
        return self.mesh is not None and self.cls not in ("IfcSpace", "IfcOpeningElement", "IfcSite", "IfcAnnotation",
                                                          "IfcGrid")


def _meshes(file, **options):
    settings = ifcopenshell.geom.settings()
    for key, value in options.pop("settings", {}).items():
        settings.set(key, value)
    iterator = ifcopenshell.geom.iterator(settings, file, 2, **options)
    if not iterator.initialize():
        return
    while True:
        shape = iterator.get()
        geometry = shape.geometry
        faces = np.array(geometry.faces, dtype=int).reshape(-1, 3)
        if len(faces):
            colors = [m.diffuse.components if m.name.startswith("IfcSurfaceStyle") else DEFAULT_COLOR
                      for m in geometry.materials] or [DEFAULT_COLOR]
            ids = np.maximum(np.array(geometry.material_ids, dtype=int), 0)
            yield shape.id, Mesh(np.array(geometry.verts).reshape(-1, 3), faces,
                                 np.array(shape.transformation.matrix).reshape(4, 4, order="F"),
                                 [tuple(c) for c in colors], ids if len(ids) == len(faces) else None)
        if not iterator.next():
            return


def _storey(entity):
    parent = entity
    if entity.is_a("IfcOpeningElement") and entity.VoidsElements:
        parent = entity.VoidsElements[0].RelatingBuildingElement
    seen = set()
    while parent is not None and parent.id() not in seen:
        if parent.is_a("IfcBuildingStorey"):
            return parent.GlobalId
        seen.add(parent.id())
        parent = element.get_container(parent) or element.get_aggregate(parent)
    return None


def _materials(entity):
    material = element.get_material(entity)
    if material is None:
        return []
    layers = element.get_material(entity, should_skip_usage=True)
    if layers.is_a("IfcMaterialLayerSet"):
        return [f"{l.Material.Name if l.Material else '이름 없음'} {l.LayerThickness:g}" for l in layers.MaterialLayers]
    return sorted(m.Name or "이름 없음" for m in element.get_materials(entity))


SKIPPED = {"id", "type", "GlobalId", "OwnerHistory", "ObjectPlacement", "Representation", "OverallWidth",
           "OverallHeight"}


class Model:
    def __init__(self, file):
        self.file = file
        self.scale = ifcopenshell.util.unit.calculate_unit_scale(file)
        self.items = {}
        self.duplicates = []
        by_id = {}
        for entity in file.by_type("IfcObjectDefinition"):
            guid = entity.GlobalId
            if guid in self.items:
                self.duplicates.append((guid, self.items[guid].name, entity.Name or "이름 없음"))
                guid = f"{guid}#{entity.id()}"
            self.items[guid] = by_id[entity.id()] = self._item(guid, entity)
        self._relations(by_id)

        for id, mesh in _meshes(file):
            if id in by_id:
                by_id[id].mesh = by_id[id].body = mesh
        hosts = [file.by_id(id) for id, item in by_id.items() if item.openings and item.mesh]
        if hosts:
            for id, mesh in _meshes(file, include=hosts, settings={"disable-opening-subtractions": True}):
                by_id[id].body = mesh

    @classmethod
    def open(cls, path):
        return cls(ifcopenshell.open(path))

    def _item(self, guid, entity):
        info = entity.get_info(recursive=False)
        attrs = {k: v for k, v in info.items() if k not in SKIPPED and not isinstance(v, ifcopenshell.entity_instance)
                 and not (isinstance(v, tuple) and any(isinstance(x, ifcopenshell.entity_instance) for x in v))}
        psets = {f"{name}.{key}": value for name, values in element.get_psets(entity).items()
                 for key, value in values.items() if key != "id"}
        cls = entity.is_a()
        name = (cls == "IfcSpace" and info.get("LongName")) or entity.Name or "이름 없음"
        size = [info.get(k) for k in ("OverallWidth", "OverallHeight")]
        return Item(guid, cls, name, KIND.get(cls, cls.removeprefix("Ifc")), attrs, psets,
                    _materials(entity), _storey(entity),
                    width=size[0] * self.scale if size[0] else None,
                    height=size[1] * self.scale if size[1] else None,
                    operation=info.get("OperationType") or "")

    def _relations(self, by_id):
        for rel in self.file.by_type("IfcRelVoidsElement"):
            host, opening = by_id[rel.RelatingBuildingElement.id()], by_id[rel.RelatedOpeningElement.id()]
            opening.host = host.guid
            host.openings.append(opening.guid)
        for rel in self.file.by_type("IfcRelFillsElement"):
            opening, filling = by_id[rel.RelatingOpeningElement.id()], by_id[rel.RelatedBuildingElement.id()]
            filling.opening = opening.guid
            opening.filling = filling.guid
        for rel in self.file.by_type("IfcRelConnectsPathElements"):
            a, b = by_id[rel.RelatingElement.id()], by_id[rel.RelatedElement.id()]
            a.connected.add(b.guid)
            b.connected.add(a.guid)

    def __iter__(self):
        return iter(self.items.values())

    def get(self, guid):
        return self.items.get(guid)

    def area(self, item):
        """방 바닥 면적(㎡)."""
        low, high = item.mesh.bounds
        return item.mesh.section((low[2] + high[2]) / 2).area
