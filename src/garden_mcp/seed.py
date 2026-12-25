"""Load plantings and observations from a JSON file into the log.

Format:
{
  "plantings": [{"plant_name": "...", "latitude": ..., "longitude": ...,
                 "planted_on": "YYYY-MM-DD", "variety": "...", "notes": "..."}],
  "observations": [{"planting_index": 0, "observed_on": "YYYY-MM-DD", "note": "..."}]
}
`planting_index` refers to the position of the planting in the same file.
"""
from __future__ import annotations

import argparse
import json

from .db import DEFAULT_DB_PATH, GardenDB
from .schemas import ObservationCreate, PlantingCreate


def seed(db: GardenDB, data: dict) -> dict:
    # Check the whole file before writing, so a bad entry leaves the log as it
    # was and fixing the file and re-running does not duplicate plantings.
    plantings = [PlantingCreate(**raw) for raw in data.get("plantings", [])]
    observations = []
    for raw in data.get("observations", []):
        raw = dict(raw)
        idx = raw.pop("planting_index")
        # A negative index would silently pick a planting from the end.
        if type(idx) is not int or not 0 <= idx < len(plantings):
            raise IndexError(
                f"planting_index {idx!r} does not match a planting in this file")
        # planting_id is a placeholder until the planting has been stored.
        observations.append((idx, ObservationCreate(planting_id=1, **raw)))

    ids = [db.add_planting(planting).id for planting in plantings]
    for idx, observation in observations:
        db.add_observation(observation.model_copy(update={"planting_id": ids[idx]}))
    return {"plantings_added": len(ids),
            "observations_added": len(observations)}


def main() -> None:
    parser = argparse.ArgumentParser(prog="garden-seed")
    parser.add_argument("json_path")
    parser.add_argument("--db", default=DEFAULT_DB_PATH)
    args = parser.parse_args()
    with open(args.json_path) as fh:
        data = json.load(fh)
    db = GardenDB(args.db)
    try:
        print(seed(db, data))
    finally:
        db.close()


if __name__ == "__main__":
    main()
