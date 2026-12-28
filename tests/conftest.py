import sys
from pathlib import Path

import ifcopenshell
import pytest

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "tools")]


@pytest.fixture(scope="session")
def house_path(tmp_path_factory):
    """models/의 모델은 PR마다 바뀌므로 시험은 늘 새로 만든 견본을 쓴다."""
    from make_sample import build
    path = tmp_path_factory.mktemp("sample") / "house.ifc"
    build().write(str(path))
    return path


@pytest.fixture
def house(house_path):
    return ifcopenshell.open(house_path)


@pytest.fixture(scope="session")
def base(house_path):
    from archcheck.model import Model
    return Model(ifcopenshell.open(house_path))
