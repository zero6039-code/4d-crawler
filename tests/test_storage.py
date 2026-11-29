import json
import pytest
import crawler_utils as cu

GOOD = {"draw_date": "27-11-2026", "draw_no": "1/26", "1st": "1111", "2nd": "2222",
        "3rd": "3333", "special": ["1234"] * 10, "consolation": ["5678"] * 10}

@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("ALLOW_OVERWRITE", raising=False)
    monkeypatch.delenv("ALLOW_DOWNGRADE", raising=False)

def test_rejects_malformed_4d(tmp_path):
    assert cu.save_json("magnum", {**GOOD, "1st": "12AB"}, str(tmp_path)) is False
    assert not (tmp_path / "magnum.json").exists()

def test_rejects_missing_date_instead_of_guessing_today(tmp_path):
    assert cu.save_json("magnum", {**GOOD, "draw_date": ""}, str(tmp_path)) is False

def test_rejects_future_date(tmp_path):
    assert cu.save_json("magnum", {**GOOD, "draw_date": "01-01-2099"}, str(tmp_path)) is False

def test_first_prize_conflict_is_rejected(tmp_path):
    assert cu.save_json("magnum", GOOD, str(tmp_path)) is True
    assert cu.save_json("magnum", {**GOOD, "1st": "9999"}, str(tmp_path)) is False
    root = json.loads((tmp_path / "magnum.json").read_text("utf-8"))
    assert root["1st"] == "1111"

def test_less_complete_data_does_not_downgrade(tmp_path):
    cu.save_json("magnum", GOOD, str(tmp_path))
    thin = {**GOOD, "special": [], "consolation": []}
    assert cu.save_json("magnum", thin, str(tmp_path)) is False

def test_older_draw_does_not_overwrite_root_but_lands_in_archive(tmp_path):
    cu.save_json("magnum", GOOD, str(tmp_path))
    cu.save_json("magnum", {**GOOD, "draw_date": "25-11-2026"}, str(tmp_path))
    root = json.loads((tmp_path / "magnum.json").read_text("utf-8"))
    assert root["draw_date"] == "27-11-2026"
    arch = json.loads((tmp_path / "archive" / "2026-11.json").read_text("utf-8"))
    assert "magnum" in arch["2026-11-25"]

def test_corrupt_archive_is_never_overwritten(tmp_path):
    (tmp_path / "archive").mkdir()
    p = tmp_path / "archive" / "2026-11.json"
    p.write_text("{broken", "utf-8")
    assert cu.save_json("magnum", GOOD, str(tmp_path)) is False
    assert p.read_text("utf-8") == "{broken"

def test_clean_prizes_filters_placeholders_and_bad_items():
    out = cu.clean_prizes(["1234", "----", "", "abcd", 12, " 5678 "], cu.NUM_RE["default"])
    assert out == ["1234", "5678"]

def test_atomic_write_is_idempotent(tmp_path):
    p = str(tmp_path / "x.json")
    assert cu.atomic_write_json(p, {"a": 1}) is True
    assert cu.atomic_write_json(p, {"a": 1}) is False
