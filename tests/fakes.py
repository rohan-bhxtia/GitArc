"""A scripted stand-in for the chat model, so graph tests need no API key."""

from __future__ import annotations

import itertools

from langchain_core.messages import AIMessage


class _Structured:
    def __init__(self, parent, schema):
        self.parent, self.schema = parent, schema

    async def ainvoke(self, msgs):
        self.parent.calls.append((self.schema.__name__, msgs))
        return self.parent.on_structured(self.schema, msgs)


class _Tools:
    def __init__(self, parent, tools):
        self.parent, self.tools = parent, tools

    async def ainvoke(self, msgs):
        self.parent.calls.append(("tools", msgs))
        self.parent.bound_tools = self.tools
        return self.parent.on_tools(msgs)


class FakeModel:
    """`on_structured(schema, msgs)` returns an instance of `schema`.
    `on_tools(msgs)` returns an AIMessage (use `ai(call(...))` below)."""

    def __init__(self, on_structured=None, on_tools=None):
        self.on_structured, self.on_tools = on_structured, on_tools
        self.calls, self.bound_tools = [], None

    def with_structured_output(self, schema, **_):
        return _Structured(self, schema)

    def bind_tools(self, tools, **_):
        return _Tools(self, tools)


_ids = itertools.count()


def call(name, **args):
    """One scripted tool call, e.g. call("show_commit", sha="abc1234")."""
    return {"name": name, "args": args, "id": f"call_{next(_ids)}", "type": "tool_call"}


def ai(*calls, content=""):
    """An AIMessage that makes these tool calls."""
    return AIMessage(content=content, tool_calls=list(calls))