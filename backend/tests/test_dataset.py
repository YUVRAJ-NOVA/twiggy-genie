import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from twiggy.dataset import load_dataset
from twiggy.settings import REPO_ROOT, Settings

DATA = REPO_ROOT / "data"


def test_real_dataset_passes_every_check() -> None:
    data = load_dataset(DATA)
    assert data.restaurants[0].id == "R001"
    assert data.dishes[0].id == "D0001"


def _unknown_allergen(d: dict[str, Any]) -> None:
    d["allergens"] = ["mystery"]


def _missing_allergens(d: dict[str, Any]) -> None:
    del d["allergens"]


def _veg_with_egg(d: dict[str, Any]) -> None:
    d["veg_type"], d["allergens"] = "veg", ["egg"]


def _jain_chicken(d: dict[str, Any]) -> None:
    d["veg_type"], d["jain_friendly"] = "nonveg", True


def _unknown_restaurant(d: dict[str, Any]) -> None:
    d["restaurant_id"] = "R999"


@pytest.mark.parametrize(
    "damage",
    [_unknown_allergen, _missing_allergens, _veg_with_egg, _jain_chicken, _unknown_restaurant],
)
def test_unsafe_data_is_rejected(tmp_path: Path, damage: Callable[[dict[str, Any]], None]) -> None:
    shutil.copy(DATA / "restaurants.json", tmp_path)
    dishes = json.loads((DATA / "dishes.json").read_text(encoding="utf-8"))
    damage(dishes[0])
    (tmp_path / "dishes.json").write_text(json.dumps(dishes), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_dataset(tmp_path)


def test_secrets_never_show_up_when_printed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TWIGGY_GEMINI_API_KEY", "super-secret")
    assert "super-secret" not in repr(Settings())
