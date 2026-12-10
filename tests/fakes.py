"""A scripted stand-in for the chat model, so graph tests need no API key."""

from __future__ import annotations

import itertools

from langchain_core.messages import AIMessage


# What llm.get_model().with_structured_output(schema) returns in tests.
# nodes.py uses it for the summary and story steps (SummaryOut, WriterOut).
# It logs the call on the parent FakeModel, then hands back whatever
# the test's on_structured callback returns.
class _Structured:
    def __init__(self, parent, schema):
        self.parent, self.schema = parent, schema

    async def ainvoke(self, msgs):
        self.parent.calls.append((self.schema.__name__, msgs))
        return self.parent.on_structured(self.schema, msgs)


# What llm.get_model().bind_tools(tools) returns in tests.
# nodes.py uses it in the investigator loop. It logs the call, remembers
# which tools were bound so tests can check them, and returns the test's
# scripted AIMessage from on_tools.
class _Tools:
    def __init__(self, parent, tools):
        self.parent, self.tools = parent, tools

    async def ainvoke(self, msgs):
        self.parent.calls.append(("tools", msgs))
        self.parent.bound_tools = self.tools
        return self.parent.on_tools(msgs)


# A stand-in for the real chat model, so graph and API tests run offline
# with no API key and give the same answers every time. Tests install it with
# llm.set_model(FakeModel(...)) and script the replies:
#   on_structured(schema, msgs) must return an instance of `schema`
#   on_tools(msgs) must return an AIMessage (build it with ai(call(...)))
# `calls` records every prompt it was sent, so tests can check what the
# nodes asked the model.
class FakeModel:

    def __init__(self, on_structured=None, on_tools=None):
        self.on_structured, self.on_tools = on_structured, on_tools
        self.calls, self.bound_tools = [], None

    def with_structured_output(self, schema, **_):
        return _Structured(self, schema)

    def bind_tools(self, tools, **_):
        return _Tools(self, tools)


# Shared counter that gives each scripted tool call a unique id, like real ones have.
_ids = itertools.count()


# Builds one tool call in the dict shape LangChain puts on AIMessage.tool_calls,
# e.g. call("show_commit", sha="abc1234"). Tests use it to script which
# investigator tool the "model" picks next.
def call(name, **args):
    return {"name": name, "args": args, "id": f"call_{next(_ids)}", "type": "tool_call"}


# Wraps one or more call(...) results in an AIMessage. This is what
# on_tools callbacks return, so nodes.py sees the same thing a real model sends.
def ai(*calls, content=""):
    return AIMessage(content=content, tool_calls=list(calls))