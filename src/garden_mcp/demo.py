"""End-to-end demo: seeds the garden's real 2026 growing-season log
(data/garden_2026.json, falling back to a small synthetic sample), then runs
an agent garden check against live Open-Meteo weather. Prints the report as
JSON.

    python -m garden_mcp.demo
"""
from __future__ import annotations

import asyncio
import json
import tempfile
from pathlib import Path

from mcp.shared.memory import create_connected_server_and_client_session

from .agent import GardenAgent
from .db import GardenDB
from .seed import seed
from .server import create_server

_DATA_DIR = Path(__file__).resolve().parents[2] / "data"
DATA_FILE = _DATA_DIR / "garden_2026.json"
SAMPLE_FILE = _DATA_DIR / "sample_garden.json"


async def run() -> dict:
    source = DATA_FILE if DATA_FILE.exists() else SAMPLE_FILE
    data = json.loads(source.read_text())
    with tempfile.TemporaryDirectory() as tmp:
        db_path = str(Path(tmp) / "demo.db")
        db = GardenDB(db_path)
        seed(db, data)
        db.close()
        server = create_server(db_path=db_path)
        async with create_connected_server_and_client_session(server._mcp_server) as session:
            await session.initialize()
            agent = GardenAgent(session)
            report = await agent.garden_check()
            return report.model_dump()


def main() -> None:
    print(json.dumps(asyncio.run(run()), indent=2))


if __name__ == "__main__":
    main()
