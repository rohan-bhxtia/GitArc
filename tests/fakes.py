"""A scripted stand-in for the chat model, so graph tests need no API key."""

from __future__ import annotations


class _Structured:
    def __init__(self, parent, schema):
        self.parent, self.schema = parent, schema

    async def ainvoke(self, msgs):
        self.parent.calls.append((self.schema.__name__, msgs))
        return self.parent.on_structured(self.schema, msgs)


class FakeModel:
    """`on_structured(schema, msgs)` returns an instance of `schema`."""

    def __init__(self, on_structured):
        self.on_structured = on_structured
        self.calls = []

    def with_structured_output(self, schema, **_):
        return _Structured(self, schema)