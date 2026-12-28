"""에이전트가 연결해서 쓰는 MCP 서버: python -m archedit"""
from pathlib import Path
from typing import Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import edit

INSTRUCTIONS = """IFC 건축 모델을 고치는 도구입니다.
먼저 list_objects로 이름과 치수를 확인하세요. 길이는 모두 mm이고, 방향은 평면도에서 본 방향입니다.
창이나 문을 고치면 벽의 개구부가, 벽을 옮기면 이어진 벽과 방과 슬래브가 함께 바뀝니다. 따로 고치지 마세요.
모델이 어긋나는 수정은 저장되지 않고 이유가 돌아옵니다. 이유를 읽고 값을 바꾸거나, 요청대로 할 수 없다고 사람에게 알리세요.
preview를 true로 주면 저장하지 않고 결과만 봅니다. 가능한 값을 찾을 때 쓰세요.
IFC 파일을 글자로 직접 고치지 마세요."""

server = MCPServer("archedit", instructions=INSTRUCTIONS)
Direction = Literal["왼쪽", "오른쪽", "위쪽", "아래쪽"]


def inside(file):
    """작업 폴더 안의 IFC만 다룬다."""
    root = Path.cwd().resolve()
    path = (root / file).resolve()
    if not path.is_relative_to(root) or path.suffix.lower() != ".ifc" or not path.is_file():
        raise edit.EditError(f"'{file}'은(는) 작업 폴더 안에 있는 IFC 파일이 아닙니다.")
    return path


def _run(action, file, *args, **options):
    try:
        return action(inside(file), *args, **options)
    except edit.EditError as error:
        raise ToolError(str(error)) from error


@server.tool()
def list_objects(file: str) -> str:
    """모델의 벽, 창, 문, 방과 치수, 위치, 이어진 벽을 보여 준다. 고치기 전에 먼저 부른다."""
    return _run(edit.list_objects, file)


@server.tool()
def check_model(file: str) -> str:
    """모델이 앞뒤가 맞는지 검사한다. 편집 도구는 저장 전에 스스로 검사하므로 확인용이다."""
    return _run(edit.check_model, file)


@server.tool()
def resize_window_or_door(file: str, name: str, width: float | None = None, height: float | None = None,
                          sill: float | None = None, keep: Literal["가운데", "시작", "끝"] = "가운데",
        preview: bool = False) -> str:
    """창이나 문의 크기를 바꾸고 벽 개구부도 맞춘다. 바꿀 값만 준다(mm).
    sill은 바닥에서 창 아래까지의 높이. keep은 폭을 바꿀 때 제자리에 둘 곳으로, 시작은 벽의 시작점 쪽이다."""
    return _run(edit.resize_opening, file, name, width, height, sill, keep, preview=preview)


@server.tool()
def move_window_or_door(file: str, name: str, direction: Direction, distance: float,
        preview: bool = False) -> str:
    """창이나 문을 벽을 따라 옮긴다(mm). 벽 개구부도 함께 옮긴다."""
    return _run(edit.move_opening, file, name, direction, distance, preview=preview)


@server.tool()
def add_window_or_door(file: str, kind: Literal["창", "문"], name: str, wall: str, start: float, width: float,
                       height: float, sill: float = 0,
                       style: Literal["한 짝", "두 짝", "왼쪽 여닫이", "오른쪽 여닫이"] | None = None,
        preview: bool = False) -> str:
    """벽에 창이나 문을 새로 단다(mm). start는 벽의 시작점에서 창·문의 가까운 끝까지의 거리다.
    style은 창이면 한 짝이나 두 짝, 문이면 왼쪽 여닫이나 오른쪽 여닫이."""
    return _run(edit.add_opening, file, kind, name, wall, start, width, height, sill, style, preview=preview)


@server.tool()
def move_wall(file: str, name: str, direction: Direction, distance: float,
        preview: bool = False) -> str:
    """벽을 두께 방향으로 옮긴다(mm). 그 벽의 창과 문은 같이 가고, 이어진 벽의 길이, 방 경계, 외벽 쪽 슬래브 끝도 맞춘다."""
    return _run(edit.move_wall, file, name, direction, distance, preview=preview)


@server.tool()
def delete_object(file: str, name: str,
        preview: bool = False) -> str:
    """객체를 지운다. 창이나 문을 지우면 벽 개구부도 메운다."""
    return _run(edit.delete, file, name, preview=preview)


@server.tool()
def rename_object(file: str, name: str, new_name: str,
        preview: bool = False) -> str:
    """객체의 이름을 바꾼다."""
    return _run(edit.rename, file, name, new_name, preview=preview)


@server.tool()
def set_property(file: str, name: str, group: str, key: str, value: str | float | bool,
        preview: bool = False) -> str:
    """객체의 속성을 바꾼다. 예: group=Pset_WallCommon, key=FireRating, value=1시간"""
    return _run(edit.set_property, file, name, group, key, value, preview=preview)
