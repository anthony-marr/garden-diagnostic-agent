import json

import pytest
from pydantic import ValidationError

from garden_mcp.seed import seed


def data():
    return {
        "plantings": [
            {"plant_name": "basil", "latitude": 38.9, "longitude": -77.0,
             "planted_on": "2026-05-01"},
            {"plant_name": "dill", "latitude": 38.9, "longitude": -77.0},
        ],
        "observations": [
            {"planting_index": 1, "observed_on": "2026-06-01", "note": "up"},
            {"planting_index": 0, "observed_on": "2026-06-02", "note": "wilt"},
        ],
    }


def test_seed_reports_counts(db):
    assert seed(db, data()) == {"plantings_added": 2, "observations_added": 2}


def test_planting_index_links_to_position_in_file(db):
    seed(db, data())
    basil, dill = db.list_plantings()
    assert [o.note for o in db.list_observations(dill.id)] == ["up"]
    assert [o.note for o in db.list_observations(basil.id)] == ["wilt"]


def test_empty_file_adds_nothing(db):
    assert seed(db, {}) == {"plantings_added": 0, "observations_added": 0}
    assert db.list_plantings() == []


def test_invalid_planting_is_rejected(db):
    bad = {"plantings": [{"plant_name": "x", "latitude": 99, "longitude": 0}]}
    with pytest.raises(ValidationError):
        seed(db, bad)


def test_observation_index_out_of_range_raises(db):
    bad = {"plantings": [], "observations": [
        {"planting_index": 0, "note": "orphan"}]}
    with pytest.raises(IndexError):
        seed(db, bad)
