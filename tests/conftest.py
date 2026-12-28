import sys
from pathlib import Path

import ifcopenshell
import pytest

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]


@pytest.fixture
def house():
    return ifcopenshell.open(ROOT / "models" / "house.ifc")


@pytest.fixture(scope="session")
def base():
    from archcheck.model import Model
    return Model(ifcopenshell.open(ROOT / "models" / "house.ifc"))
