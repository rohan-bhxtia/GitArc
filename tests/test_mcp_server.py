import json

from fastmcp import Client

from gitarc.mcp_server import mcp


def _data(res):
    if res.structured_content is not None:
        return res.structured_content
    return json.loads(res.content[0].text)


async def test_lists_tools():
    async with Client(mcp) as c:
        names = {t.name for t in await c.list_tools()}
    assert {"line_history", "show_commit", "fetch_pr", "fetch_issue"} <= names


async def test_line_history_and_show_commit(toy_repo):
    async with Client(mcp) as c:
        h = _data(await c.call_tool("line_history",
                                    {"repo": str(toy_repo), "file": "app.py", "start": 4}))
        assert len(h["commits"]) == 3
        sha = h["commits"][1]["sha"]

        s = _data(await c.call_tool("show_commit", {"repo": str(toy_repo), "sha": sha[:8]}))
        assert s["sha"] == sha and "race" in s["text"]

        bad = _data(await c.call_tool("show_commit",
                                      {"repo": str(toy_repo), "sha": "HEAD; rm -rf /"}))
        assert "Invalid commit SHA" in bad["error"]

        esc = _data(await c.call_tool("line_history",
                                      {"repo": "/etc", "file": "passwd", "start": 1}))
        assert "outside the allowed root" in esc["error"]