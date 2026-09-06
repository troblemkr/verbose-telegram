import asyncio
import inspect
import json

from health_ledger import mcp_server
from health_ledger.sources import demo


def _run(x):
    return asyncio.run(x) if inspect.isawaitable(x) else x


def _payload(res):
    sc = getattr(res, "structured_content", None) or getattr(res, "structuredContent", None)
    return sc if sc else json.loads(res.content[0].text)


EXPECTED_TOOLS = {"health_overview", "daily_metrics", "sleep_detail", "activities", "activity_detail",
                  "body_composition", "trends", "correlate", "query_sql", "sync_status"}


def test_server_registers_tools_resources_prompts():
    tools = {t.name for t in _run(mcp_server.server.list_tools())}
    assert tools == EXPECTED_TOOLS
    resources = {str(r.uri) for r in _run(mcp_server.server.list_resources())}
    assert resources == {"health://schema", "health://glossary", "health://profile"}
    prompts = {p.name for p in _run(mcp_server.server.list_prompts())}
    assert prompts == {"weekly_review", "readiness_check", "weight_trend_review"}


def test_tool_without_db_returns_helpful_error():
    res = _run(mcp_server.server.call_tool("health_overview", {"days": 7}))
    payload = _payload(res)
    assert "No ledger database" in json.dumps(payload)


def test_tool_with_demo_db(conn):
    demo.load(conn, days=40, seed=3)
    conn.commit()
    res = _run(mcp_server.server.call_tool("health_overview", {"days": 7}))
    assert not (getattr(res, "is_error", False) or getattr(res, "isError", False))
    payload = _payload(res)
    text = json.dumps(payload)
    assert "sleep_score" in text and "trend_kg" in text
    res = _run(mcp_server.server.call_tool("query_sql", {"sql": "select count(*) as n from sleep"}))
    payload = _payload(res)
    assert json.dumps(payload).count("40") >= 1
    contents = _run(mcp_server.server.read_resource("health://schema"))
    body = list(contents)[0].content
    assert "v_daily" in body
