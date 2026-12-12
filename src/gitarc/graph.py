"""StateGraph wiring. B3: validate -> history -> parallel summaries -> timeline.
B4: -> investigator <-> tools (ReAct loop, step budget) -> write_story."""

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
    g.add_node("code_context", nodes.code_context)
    g.add_node("investigator", nodes.investigator)
    g.add_node("tools", nodes.tools)
    g.add_node("write_story", nodes.write_story)
    g.add_node("verify_citations", nodes.verify_citations)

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
     
    # B4: the ReAct loop. investigator decides; tools fetches; repeat until done or out of budget.
    # C4: read the code (no LLM) before the agent starts.
    g.add_edge("build_timeline", "code_context")
    g.add_edge("code_context", "investigator")
    g.add_conditional_edges("investigator", nodes.route_after_investigator, ["tools", "write_story"])
    g.add_conditional_edges("tools", nodes.route_after_tools, ["investigator", "write_story"])
    
    # B5: check every citation; send the story back to the writer if any is fake.
    g.add_edge("write_story", "verify_citations")
    g.add_conditional_edges("verify_citations", nodes.route_after_verify,
                            {"write_story": "write_story", "end": END})
    return g.compile(checkpointer=checkpointer)