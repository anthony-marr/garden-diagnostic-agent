import asyncio

import httpx
import pytest
from mcp.shared.memory import create_connected_server_and_client_session

from conftest import build_openmeteo_payload, make_client
from garden_mcp.agent import GardenAgent
from garden_mcp.schemas import StressKind
from garden_mcp.server import create_server
from garden_mcp.weather import OpenMeteoClient


def run(coro):
    return asyncio.run(coro)


async def with_agent(server, fn):
    async with create_connected_server_and_client_session(server._mcp_server) as session:
        await session.initialize()
        return await fn(GardenAgent(session))


def test_agent_lists_tools(tmp_path):
    server = create_server(db_path=str(tmp_path / "a.db"), weather_client=make_client())
    names = run(with_agent(server, lambda agent: agent.list_tool_names()))
    assert "diagnose_planting" in names


def test_garden_check_chains_tools(tmp_path):
    server = create_server(db_path=str(tmp_path / "b.db"),
                           weather_client=make_client(precip=0.0, et0=4.0))

    async def go(agent):
        await agent.call("log_planting", {
            "plant_name": "tomato", "latitude": 38.9, "longitude": -77.03,
            "planted_on": "2026-04-15"})
        await agent.call("log_planting", {
            "plant_name": "basil", "latitude": 38.9, "longitude": -77.03,
            "planted_on": "2026-05-01"})
        return await agent.garden_check()

    report = run(with_agent(server, go))
    assert report.checked_plantings == 2
    assert {d.plant_name for d in report.diagnoses} == {"tomato", "basil"}
    assert all(StressKind.DRY in {f.kind for f in d.flags} for d in report.diagnoses)
    assert "2 planting(s)" in report.summary


def test_garden_check_keeps_going_when_one_lookup_fails(tmp_path):
    good = build_openmeteo_payload()

    def handler(request):
        if request.url.params["latitude"] == "10.0":
            return httpx.Response(503, text="busy")
        return httpx.Response(200, json=good)

    server = create_server(
        db_path=str(tmp_path / "partial.db"),
        weather_client=OpenMeteoClient(transport=httpx.MockTransport(handler)))

    async def go(agent):
        for name, latitude in (("tomato", 38.9), ("basil", 10.0), ("dill", 38.9)):
            await agent.call("log_planting", {
                "plant_name": name, "latitude": latitude, "longitude": -77.03})
        return await agent.garden_check()

    report = run(with_agent(server, go))
    assert report.checked_plantings == 2
    assert [d.plant_name for d in report.diagnoses] == ["tomato", "dill"]
    failure, = report.failures
    assert (failure.planting_id, failure.plant_name) == (2, "basil")
    assert "HTTP 503" in failure.error
    assert report.summary.endswith("1 could not be checked.")


def test_garden_check_empty_garden(tmp_path):
    server = create_server(db_path=str(tmp_path / "c.db"), weather_client=make_client())
    report = run(with_agent(server, lambda agent: agent.garden_check()))
    assert report.checked_plantings == 0
    assert report.diagnoses == []


def test_agent_surfaces_tool_errors(tmp_path):
    server = create_server(db_path=str(tmp_path / "d.db"), weather_client=make_client())

    async def go(agent):
        with pytest.raises(RuntimeError, match="no planting"):
            await agent.call("diagnose_planting", {"planting_id": 7})

    run(with_agent(server, go))


def test_end_to_end_over_stdio(tmp_path):
    """The host spawns the real server subprocess and chains tools over stdio."""
    import os
    import sys
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    db_path = str(tmp_path / "stdio.db")
    env = dict(os.environ, GARDEN_DB_PATH=db_path)
    src = str(__import__("pathlib").Path(__file__).resolve().parents[1] / "src")
    env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")

    async def go():
        params = StdioServerParameters(command=sys.executable,
                                       args=["-m", "garden_mcp.server"], env=env)
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                agent = GardenAgent(session)
                await agent.call("log_planting", {
                    "plant_name": "kale", "latitude": 38.9, "longitude": -77.03,
                    "planted_on": "2026-03-20"})
                names = await agent.list_tool_names()
                assert "get_weather" in names
                # stdio server hits live Open-Meteo only in diagnose; skip network here
                listed = await agent.call("list_plantings")
                assert [p["plant_name"] for p in listed] == ["kale"]

    run(go())


class _FakeBlock:
    def __init__(self, text=None):
        self.text = text


class _FakeResult:
    def __init__(self, structured=None, blocks=()):
        self.structuredContent = structured
        self.content = list(blocks)


def test_payload_unwraps_single_result_wrapper():
    from garden_mcp.agent import _payload
    result = _FakeResult(structured={"result": [1, 2, 3]})
    assert _payload(result) == [1, 2, 3]


def test_payload_keeps_other_structured_dicts():
    from garden_mcp.agent import _payload
    result = _FakeResult(structured={"result": 1, "extra": 2})
    assert _payload(result) == {"result": 1, "extra": 2}


def test_payload_parses_json_text_block():
    from garden_mcp.agent import _payload
    result = _FakeResult(blocks=[_FakeBlock('{"a": 1}')])
    assert _payload(result) == {"a": 1}


def test_payload_returns_plain_text_and_none_when_empty():
    from garden_mcp.agent import _payload
    assert _payload(_FakeResult(blocks=[_FakeBlock("not json")])) == "not json"
    assert _payload(_FakeResult(blocks=[_FakeBlock(None)])) is None
    assert _payload(_FakeResult()) is None
