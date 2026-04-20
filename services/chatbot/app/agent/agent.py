"""Agentic RAG loop built with LangGraph.

The graph implements the canonical ReAct pattern:

    START -> agent -> (tool_calls?) -> tools -> agent -> ... -> END

Latency design:
  - The compiled graph + the ``ChatGroq`` instance are **singletons**
    (``@lru_cache(maxsize=1)``). Rebuilding a graph per turn costs ~200-400 ms
    from Python+pydantic overhead - we skip it entirely after the first turn.
  - Streaming uses ``stream_mode=["updates", "messages"]`` so we emit
    ``AssistantTokenEvent`` deltas *as the model types* (time-to-first-token
    drops from whole-response latency to ~100 ms on Groq).
  - Conversation history is trimmed to ``HISTORY_MAX_MESSAGES`` to keep the
    prompt (and therefore time-to-first-token) bounded in long chats.
  - Errors from Groq (auth, rate-limit, network, API) are mapped to a single
    ``AgentErrorEvent`` instead of crashing the Streamlit loop.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Generator, Iterable

from groq import APIConnectionError, APIError, AuthenticationError, RateLimitError
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_groq import ChatGroq
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from ..config import settings
from .prompts import SYSTEM_PROMPT, build_context_message
from .tools import (
    ALL_TOOLS,
    CustomerContext,
    reset_customer_context,
    set_customer_context,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Trace events (shape unchanged for UI compatibility)
# ---------------------------------------------------------------------------

@dataclass
class ToolCallEvent:
    name: str
    arguments: dict
    result_preview: str


@dataclass
class AssistantTokenEvent:
    delta: str


@dataclass
class AssistantMessageEvent:
    content: str


@dataclass
class AgentErrorEvent:
    kind: str  # auth | rate_limit | connection | api | internal
    message: str


@dataclass
class AgentFinishedEvent:
    stop_reason: str


Event = (
    ToolCallEvent
    | AssistantTokenEvent
    | AssistantMessageEvent
    | AgentErrorEvent
    | AgentFinishedEvent
)


# ---------------------------------------------------------------------------
# Graph construction (compiled once per process)
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _build_llm() -> ChatGroq:
    """Singleton LLM instance bound to all tools."""
    return ChatGroq(
        api_key=settings.groq_api_key,
        model=settings.llm_model,
        temperature=settings.agent_temperature,
        max_tokens=settings.llm_max_tokens,
        streaming=True,
        model_kwargs={"parallel_tool_calls": False},
    )


@lru_cache(maxsize=1)
def get_graph():
    """Compile the ReAct StateGraph once and reuse across all turns."""
    llm_with_tools = _build_llm().bind_tools(ALL_TOOLS)
    tool_node = ToolNode(ALL_TOOLS)

    def agent_node(state: MessagesState) -> dict:
        response = llm_with_tools.invoke(state["messages"])
        return {"messages": [response]}

    graph = StateGraph(MessagesState)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", tool_node)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges(
        "agent",
        tools_condition,
        {"tools": "tools", END: END},
    )
    graph.add_edge("tools", "agent")

    compiled = graph.compile()
    logger.info("LangGraph ReAct graph compiled (1 shot, reused across turns).")
    return compiled


def warmup() -> None:
    """Trigger graph + LLM construction cost off the critical path."""
    try:
        get_graph()
    except Exception as e:  # noqa: BLE001
        logger.warning("Agent warmup failed: %s", e)


# ---------------------------------------------------------------------------
# History conversion helpers
# ---------------------------------------------------------------------------

def _history_to_messages(history: list[dict] | None) -> list[BaseMessage]:
    """Rebuild LangChain messages from the persisted dict history."""
    if not history:
        return []
    messages: list[BaseMessage] = []
    for entry in history:
        role = entry.get("role")
        content = entry.get("content") or ""
        if role == "user":
            messages.append(HumanMessage(content=content))
        elif role == "assistant":
            tool_calls = entry.get("tool_calls") or []
            messages.append(AIMessage(content=content, tool_calls=tool_calls))
        elif role == "tool":
            messages.append(
                ToolMessage(
                    content=content,
                    tool_call_id=entry.get("tool_call_id", ""),
                    name=entry.get("name", ""),
                )
            )
    return messages


def _messages_to_history(messages: list[BaseMessage]) -> list[dict]:
    """Serialise LangChain messages to plain dicts (so Streamlit can cache them)."""
    out: list[dict] = []
    for m in messages:
        if isinstance(m, SystemMessage):
            continue
        if isinstance(m, HumanMessage):
            out.append({"role": "user", "content": m.content})
        elif isinstance(m, AIMessage):
            entry: dict[str, Any] = {"role": "assistant", "content": m.content or ""}
            if m.tool_calls:
                entry["tool_calls"] = [
                    {"id": tc["id"], "name": tc["name"], "args": tc["args"]}
                    for tc in m.tool_calls
                ]
            out.append(entry)
        elif isinstance(m, ToolMessage):
            out.append(
                {
                    "role": "tool",
                    "content": m.content,
                    "tool_call_id": m.tool_call_id,
                    "name": m.name,
                }
            )
    return out


def _trim(messages: list[BaseMessage], max_messages: int) -> list[BaseMessage]:
    """Keep the SystemMessage + the last ``max_messages`` non-system messages.

    A bounded history keeps every Groq call's time-to-first-token stable, even
    after dozens of turns.
    """
    if len(messages) <= max_messages + 1:
        return messages
    system = [m for m in messages if isinstance(m, SystemMessage)][:1]
    tail = [m for m in messages if not isinstance(m, SystemMessage)][-max_messages:]
    # A ToolMessage must immediately follow its parent AIMessage (Groq validates
    # this). If trimming cut the head, drop any leading tool messages.
    while tail and isinstance(tail[0], ToolMessage):
        tail.pop(0)
    return system + tail


def _preview(text: str, limit: int = 500) -> str:
    text = text or ""
    return text if len(text) < limit else text[:limit] + "..."


def _extract_tool_args(messages: list[BaseMessage], tool_call_id: str) -> dict:
    for m in reversed(messages):
        if isinstance(m, AIMessage) and m.tool_calls:
            for tc in m.tool_calls:
                if tc.get("id") == tool_call_id:
                    args = tc.get("args", {})
                    if isinstance(args, str):
                        try:
                            return json.loads(args)
                        except json.JSONDecodeError:
                            return {"_raw": args}
                    return args or {}
    return {}


# ---------------------------------------------------------------------------
# Agent driver
# ---------------------------------------------------------------------------

@dataclass
class Agent:
    # The graph itself is a singleton; keeping the attribute lets tests inject a
    # different graph if needed.
    graph: Any = field(default_factory=get_graph)

    def run(
        self,
        user_message: str,
        history: list[dict] | None = None,
        customer_email: str | None = None,
        customer_name: str | None = None,
        customer_jwt: str | None = None,
    ) -> Generator[Event, None, list[dict]]:
        """Execute one agent turn. Yields UI events. Returns the updated history.

        When the caller is signed in, ``customer_email``/``customer_name``/
        ``customer_jwt`` are injected into a per-turn contextvar so tools like
        ``list_my_orders`` can act on behalf of the user without the LLM having
        to pass around a token, and a CONTEXT block is appended to the system
        prompt so the model knows who it's talking to.
        """
        context_block = build_context_message(customer_email, customer_name)
        system_prompt = (
            SYSTEM_PROMPT if not context_block else f"{SYSTEM_PROMPT}\n\n{context_block}"
        )

        initial_messages: list[BaseMessage] = [SystemMessage(content=system_prompt)]
        initial_messages.extend(_history_to_messages(history))
        initial_messages.append(HumanMessage(content=user_message))
        initial_messages = _trim(initial_messages, settings.history_max_messages)

        config = {"recursion_limit": max(3, settings.agent_max_iterations * 2 + 2)}

        ctx_token = set_customer_context(
            CustomerContext(
                email=customer_email,
                name=customer_name,
                jwt=customer_jwt,
            )
        )
        # Using try/finally below would also work, but the explicit reset after
        # the try/except block is clearer and sufficient because every branch
        # is caught and resumes into the reset line.

        final_messages: list[BaseMessage] = list(initial_messages)
        final_content = ""
        stop_reason = "stop"
        # Suppress token streaming while the LLM is producing a tool-call message
        # (which streams JSON argument fragments that aren't user-facing).
        last_ai_had_tool_calls = False

        try:
            for mode, payload in self.graph.stream(
                {"messages": initial_messages},
                config=config,
                stream_mode=["updates", "messages"],
            ):
                if mode == "messages":
                    chunk, _meta = payload
                    if (
                        isinstance(chunk, AIMessageChunk)
                        and chunk.content
                        and not getattr(chunk, "tool_call_chunks", None)
                    ):
                        yield AssistantTokenEvent(delta=str(chunk.content))
                    continue

                # mode == "updates" - node-level state deltas
                for node_name, node_update in payload.items():
                    msgs = node_update.get("messages", [])
                    if not msgs:
                        continue
                    final_messages.extend(msgs)

                    if node_name == "agent":
                        for m in msgs:
                            if isinstance(m, AIMessage):
                                last_ai_had_tool_calls = bool(m.tool_calls)
                                if not m.tool_calls and m.content:
                                    final_content = m.content
                                    yield AssistantMessageEvent(content=m.content)
                    elif node_name == "tools":
                        for tm in msgs:
                            if isinstance(tm, ToolMessage):
                                args = _extract_tool_args(final_messages, tm.tool_call_id)
                                yield ToolCallEvent(
                                    name=tm.name or "tool",
                                    arguments=args,
                                    result_preview=_preview(str(tm.content)),
                                )
        except AuthenticationError as e:
            logger.error("Groq authentication failed: %s", e)
            final_content = (
                "Cle API Groq invalide. Verifiez la variable GROQ_API_KEY dans .env "
                "puis relancez: docker compose restart chatbot. "
                "Nouvelle cle: https://console.groq.com/keys"
            )
            yield AgentErrorEvent(kind="auth", message=final_content)
            stop_reason = "auth_error"
        except RateLimitError as e:
            logger.warning("Groq rate limit: %s", e)
            final_content = "Quota Groq atteint. Patientez puis reessayez."
            yield AgentErrorEvent(kind="rate_limit", message=final_content)
            stop_reason = "rate_limit"
        except APIConnectionError as e:
            logger.error("Groq connection error: %s", e)
            final_content = "Impossible de joindre l'API Groq (reseau)."
            yield AgentErrorEvent(kind="connection", message=final_content)
            stop_reason = "connection_error"
        except APIError as e:
            logger.exception("Groq API error")
            final_content = f"Erreur API Groq: {e}"
            yield AgentErrorEvent(kind="api", message=final_content)
            stop_reason = "api_error"
        except Exception as e:  # noqa: BLE001
            logger.exception("Agent error")
            final_content = f"Erreur inattendue: {e}"
            yield AgentErrorEvent(kind="internal", message=final_content)
            stop_reason = "internal_error"

        _ = last_ai_had_tool_calls  # linter: kept for readability
        reset_customer_context(ctx_token)
        yield AgentFinishedEvent(stop_reason=stop_reason)
        return _messages_to_history(final_messages)


def run_agent(
    user_message: str,
    history: list[dict] | None = None,
    customer_email: str | None = None,
    customer_name: str | None = None,
    customer_jwt: str | None = None,
) -> Iterable[Event]:
    """Convenience wrapper for callers that don't care about the returned history."""
    gen = Agent().run(
        user_message,
        history,
        customer_email=customer_email,
        customer_name=customer_name,
        customer_jwt=customer_jwt,
    )
    try:
        while True:
            yield next(gen)
    except StopIteration:
        return
