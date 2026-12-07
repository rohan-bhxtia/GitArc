"""StateGraph wiring. B3: validate -> history -> parallel summaries -> timeline."""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from gitarc import nodes
from gitarc.state import State


def build_graph(checkpointer=None):
# these are the nodes we are defining. nodes of workflow
    g = StateGraph(State)
    g.add_node("validate_target", nodes.validate_target)
    g.add_node("line_history", nodes.line_history)
    g.add_node("summarize_commit", nodes.summarize_commit)
    g.add_node("build_timeline", nodes.build_timeline)

 #the structure of wf , where its starting and where ending   
    g.add_edge(START, "validate_target")
    g.add_conditional_edges("validate_target", nodes.route_after_validate,
                            {"end": END, "line_history": "line_history"})
    #  below, this is good part, if we get multiple commit msgs, it'll get fan out and get summazrized
    # Because u don't want Gemini to finish summarizing commit 1 before it even starts commit 2.
    # u want all three summaries done together.
    # this is called parallel execution.
    g.add_conditional_edges("line_history", nodes.fan_out, ["summarize_commit", "build_timeline"])
    g.add_edge("summarize_commit", "build_timeline")
    g.add_edge("build_timeline", END)  # B4 will continue to the investigator
    return g.compile(checkpointer=checkpointer)