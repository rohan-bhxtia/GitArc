# MCP client: the side that talks to our MCP server (mcp_server.py).
# It gets the server's tools, turns them into tools the LLM agent can call,
# fills in safe arguments the LLM must not control, and runs the tool calls.

from __future__ import annotations

import json
import os
import sys
from typing import Any

from fastmcp import Client
from fastmcp.client.transports import StdioTransport


# Server tools the agent may call (line_history is run directly by the pipeline, not the agent).
AGENT_TOOLS = ("show_commit", "fetch_pr", "fetch_issue", "read_code", "find_usages")

# Params hidden from the LLM: filled from pipeline state by inject() so the model
# cannot point a tool at another repo/file or raise the output limit.
INJECTED = {"repo", "owner", "file", "max_lines"}


# Creates the connection to the MCP server (mcp_server.py).
# Default: starts the server as a separate process and talks over stdio.
# If GITARC_MCP_TRANSPORT=memory: runs the server in the same process (used by tests).
# Used by: list_agent_tools() below, and whoever runs the agent's tool calls via call().
def make_client() -> Client:
    if os.getenv("GITARC_MCP_TRANSPORT", "stdio") == "memory":
        from gitarc.mcp_server import mcp
        return Client(mcp)

    return Client(
        StdioTransport(
            command=sys.executable,
            args=["-m", "gitarc.mcp_server"],
            env=dict(os.environ),
        )
    )


# Converts one MCP server tool into the tool format the LLM understands
# (the format bind_tools in llm.py expects).
# Removes the INJECTED params (repo, file, ...) so the LLM never sees or sets them.
# Used by: list_agent_tools().
def to_tool_spec(tool: Any) -> dict:
    schema = tool.input_schema or {}
    props = {
        k: v for k, v in schema.get("properties", {}).items()
        if k not in INJECTED
    }
    required = [r for r in schema.get("required", []) if r in props]

    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": (tool.description or "").strip(),
            "parameters": {
                "type": "object",
                "properties": props,
                "required": required,
            },
        },
    }


# Client-only tool (not on the server): the agent calls it to end its loop and
# report whether the evidence explains the lines.
FINISH_TOOL = {
    "type": "function",
    "function": {
        "name": "finish",
        "description": (
            "Stop investigating. resolved=true if the evidence "
            "explains why the lines exist."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "resolved": {"type": "boolean"},
                "note": {
                    "type": "string",
                    "description": "What is known or still missing",
                },
            },
            "required": ["resolved"],
        },
    },
}


# Builds the list of tools to give the agent LLM.
# Asks the MCP server for its tools, keeps show_commit always,
# adds fetch_pr / fetch_issue only if the repo has a GitHub remote,
# then adds FINISH_TOOL so the agent can stop.
# Connects to: make_client() -> mcp_server.py, and to_tool_spec().
async def list_agent_tools(has_github: bool) -> list[dict]:
    async with make_client() as c:
        tools = await c.list_tools()

    allowed = {"show_commit", "read_code", "find_usages"}
    if has_github:
        allowed |= {"fetch_pr", "fetch_issue"}

    return [
        to_tool_spec(t) for t in tools if t.name in allowed
    ] + [FINISH_TOOL]


# Builds the real arguments for a tool call before it goes to the server.
# From the LLM it keeps only the sha (show_commit) or number (fetch_pr / fetch_issue);
# repo, file and owner come from the pipeline state (State in state.py).
# Raises an error for any tool name the agent is not allowed to call.
# Its output is what gets passed to call().
def inject(name: str, args: dict, state: dict) -> dict:
    gh = state.get("github") or {}

    if name == "show_commit":
        return {
            "repo": state["repo"],
            "sha": str(args.get("sha", "")),
            "file": state["file"],
        }

    if name in ("fetch_pr", "fetch_issue"):
        return {
            "owner": gh.get("owner", ""),
            "repo": gh.get("repo", ""),
            "number": int(args.get("number", 0)),
        }

    if name == "read_code":
        return {"repo": state["repo"], "path": str(args.get("path", "")),
                "start": int(args.get("start", 1)), "end": int(args.get("end", 1))}

    if name == "find_usages":
        return {"repo": state["repo"], "name": str(args.get("name", ""))}

    raise ValueError(f"Unknown tool {name}")


# Runs one tool on the MCP server (mcp_server.py) and returns the result as a dict.
# Never crashes: if the tool or the connection fails, it returns {"error": ...}
# so the agent can read the error and keep going.
# Takes the client from make_client() and the arguments from inject().
async def call(client: Client, name: str, args: dict) -> dict:
    try:
        res = await client.call_tool(
            name, args, raise_on_error=False
        )

        if res.is_error:
            return {
                "error": res.content[0].text
                if res.content else "tool error"
            }

        return res.structured_content or json.loads(
            res.content[0].text
        )

    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}
