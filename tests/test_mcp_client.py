import pytest

from gitarc import mcp_client


@pytest.fixture
def memory(monkeypatch):
    monkeypatch.setenv("GITARC_MCP_TRANSPORT", "memory")


async def test_agent_tools_hide_injected_params(memory):
    specs = {t["function"]["name"]: t["function"] for t in await mcp_client.list_agent_tools(True)}
    assert set(specs) == {"show_commit", "fetch_pr", "fetch_issue", "read_code", "find_usages", "finish"}
    assert list(specs["read_code"]["parameters"]["properties"]) == ["path", "start", "end"]  # repo hidden
    assert list(specs["show_commit"]["parameters"]["properties"]) == ["sha"]
    assert list(specs["fetch_pr"]["parameters"]["properties"]) == ["number"]


async def test_no_github_means_no_pr_tools(memory):
    names = {t["function"]["name"] for t in await mcp_client.list_agent_tools(False)}
    assert names == {"show_commit", "read_code", "find_usages", "finish"}


def test_inject_uses_state_not_llm():
    state = {"repo": "/r", "file": "app.py", "github": {"owner": "acme", "repo": "toy"}}
    # even if the LLM sneaks in a repo, our values win
    assert mcp_client.inject("show_commit", {"sha": "abc1234", "repo": "/etc"}, state) == \
        {"repo": "/r", "sha": "abc1234", "file": "app.py"}
    assert mcp_client.inject("fetch_pr", {"number": "212"}, state) == \
        {"owner": "acme", "repo": "toy", "number": 212}
    with pytest.raises(ValueError):
        mcp_client.inject("rm_rf", {}, state)


async def test_call_over_real_stdio(toy_repo, git, monkeypatch):
    monkeypatch.delenv("GITARC_MCP_TRANSPORT", raising=False)   # real subprocess server
    sha = git(toy_repo, "rev-parse", "HEAD~1")                  # the "race" commit
    async with mcp_client.make_client() as c:
        ok = await mcp_client.call(c, "show_commit", {"repo": str(toy_repo), "sha": sha})
        bad = await mcp_client.call(c, "show_commit", {"repo": str(toy_repo), "sha": "nope; ls"})
    assert "race" in ok["text"]
    assert "error" in bad