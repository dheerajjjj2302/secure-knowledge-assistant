"""LangGraph StateGraph construction."""

from __future__ import annotations

from typing import Literal

from langgraph.graph import END, START, StateGraph

from app.agent.deps import AgentDependencies
from app.agent.nodes import make_nodes
from app.agent.state import AgentState
from app.config import Settings, get_settings


def build_agent_graph(
    deps: AgentDependencies,
    settings: Settings | None = None,
):
    settings = settings or get_settings()
    nodes = make_nodes(deps, settings)
    graph = StateGraph(AgentState)

    for name, fn in nodes.items():
        if name != "guard_principal":
            graph.add_node(name, fn)

    graph.add_edge(START, "route_question")

    graph.add_conditional_edges(
        "route_question",
        _route_after_intent,
        {
            "search": "retrieve",
            "list_sources": "list_sources_node",
            "get_document_section": "get_document_section_node",
            "unsupported": "unsupported",
        },
    )

    graph.add_edge("list_sources_node", END)
    graph.add_edge("get_document_section_node", END)
    graph.add_edge("unsupported", END)

    graph.add_edge("retrieve", "grade_evidence")
    graph.add_conditional_edges(
        "grade_evidence",
        _route_after_grade,
        {
            "generate": "generate_answer",
            "rewrite": "rewrite_query",
            "refuse": "refuse",
        },
    )
    graph.add_edge("generate_answer", END)
    graph.add_edge("refuse", END)

    graph.add_edge("rewrite_query", "retrieve")

    return graph.compile()


def _route_after_intent(state: AgentState) -> Literal["search", "list_sources", "get_document_section", "unsupported"]:
    intent = state.get("intent", "search")
    if intent == "list_sources":
        return "list_sources"
    if intent == "get_document_section":
        return "get_document_section"
    if intent == "unsupported":
        return "unsupported"
    return "search"


def _route_after_grade(state: AgentState) -> Literal["generate", "rewrite", "refuse"]:
    if state.get("evidence_relevant"):
        return "generate"
    rewrite_count = int(state.get("rewrite_count", 0))
    if rewrite_count < 1:
        return "rewrite"
    return "refuse"