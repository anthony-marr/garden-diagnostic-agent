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


@pytest.mark.parametrize("index", [-1, 2, True, "0"])
def test_bad_planting_index_writes_nothing(db, index):
    bad = data()
    bad["observations"][1]["planting_index"] = index
    with pytest.raises(IndexError):
        seed(db, bad)
    assert db.list_plantings() == []
    assert db.list_observations() == []


def test_bad_observation_writes_nothing(db):
    bad = data()
    bad["observations"][1]["observed_on"] = "June 2"
    with pytest.raises(ValidationError):
        seed(db, bad)
    assert db.list_plantings() == []
    assert db.list_observations() == []


def test_bundled_data_files_seed_cleanly(db, tmp_path):
    """The demo seeds data/garden_2026.json (falling back to
    data/sample_garden.json); both must stay loadable by the seeder."""
    import json
    from pathlib import Path
    from garden_mcp import demo

    assert json.loads(demo.SAMPLE_FILE.read_text())["plantings"]
    total = 0
    for path, plantings, observations in [
            (demo.DATA_FILE, 13, 11), (demo.SAMPLE_FILE, 3, 1)]:
        data = json.loads(path.read_text())
        counts = seed(db, data)
        assert counts == {"plantings_added": plantings,
                          "observations_added": observations}
        total += plantings
        assert len(db.list_plantings()) == total
