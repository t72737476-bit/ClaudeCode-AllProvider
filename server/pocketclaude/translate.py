"""Translation between the Anthropic Messages API and OpenAI Chat Completions.

Pure functions, no I/O — fully covered by tests. Streaming converts an
OpenAI chunk stream into Anthropic SSE events, including tool calls and
reasoning (thinking) deltas.
"""

from __future__ import annotations

import json
import uuid
from typing import Any, AsyncIterator

STOP_REASON_MAP = {
    "stop": "end_turn",
    "length": "max_tokens",
    "tool_calls": "tool_use",
    "function_call": "tool_use",
    "content_filter": "end_turn",
}


def _new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:24]}"


def _system_text(system: Any) -> str:
    if system is None:
        return ""
    if isinstance(system, str):
        return system
    parts = []
    for block in system:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(block.get("text", ""))
        elif isinstance(block, str):
            parts.append(block)
    return "\n\n".join(p for p in parts if p)


def _content_blocks(content: Any) -> list[dict[str, Any]]:
    if content is None:
        return []
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [b for b in content if isinstance(b, dict)]


def anthropic_to_openai(body: dict[str, Any], target_model: str, stream: bool) -> dict[str, Any]:
    oai: dict[str, Any] = {
        "model": target_model,
        "stream": stream,
        "messages": [],
    }
    if "max_tokens" in body:
        oai["max_tokens"] = body["max_tokens"]
    if "temperature" in body and body["temperature"] is not None:
        oai["temperature"] = body["temperature"]
    if "top_p" in body and body["top_p"] is not None:
        oai["top_p"] = body["top_p"]
    if body.get("stop_sequences"):
        oai["stop"] = body["stop_sequences"]

    system_text = _system_text(body.get("system"))
    if system_text:
        oai["messages"].append({"role": "system", "content": system_text})

    for message in body.get("messages", []):
        role = message.get("role", "user")
        blocks = _content_blocks(message.get("content"))
        if not blocks and isinstance(message.get("content"), str):
            oai["messages"].append({"role": role, "content": message["content"]})
            continue

        tool_calls: list[dict[str, Any]] = []
        tool_results: list[dict[str, Any]] = []
        text_parts: list[dict[str, Any]] = []
        for block in blocks:
            btype = block.get("type")
            if btype == "text":
                text_parts.append({"type": "text", "text": block.get("text", "")})
            elif btype == "thinking":
                continue
            elif btype == "tool_use":
                tool_calls.append(
                    {
                        "id": block.get("id") or _new_id("toolu"),
                        "type": "function",
                        "function": {
                            "name": block.get("name", ""),
                            "arguments": json.dumps(block.get("input") or {}, ensure_ascii=False),
                        },
                    }
                )
            elif btype == "tool_result":
                inner = block.get("content")
                if isinstance(inner, list):
                    text = "".join(
                        b.get("text", "")
                        for b in inner
                        if isinstance(b, dict) and b.get("type") == "text"
                    )
                    if not text:
                        text = json.dumps(inner, ensure_ascii=False)
                else:
                    text = inner if isinstance(inner, str) else json.dumps(inner, ensure_ascii=False)
                if block.get("is_error"):
                    text = f"[tool error] {text}"
                tool_results.append(
                    {
                        "role": "tool",
                        "tool_call_id": block.get("tool_use_id") or "",
                        "content": text,
                    }
                )
            elif btype == "image":
                source = block.get("source") or {}
                if source.get("type") == "base64":
                    media = source.get("media_type", "image/png")
                    text_parts.append(
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:{media};base64,{source.get('data', '')}"},
                        }
                    )

        if role == "assistant":
            entry: dict[str, Any] = {
                "role": "assistant",
                "content": "".join(p["text"] for p in text_parts if p["type"] == "text") or None,
            }
            if tool_calls:
                entry["tool_calls"] = tool_calls
            oai["messages"].append(entry)
        else:
            oai["messages"].extend(tool_results)
            if text_parts:
                oai["messages"].append({"role": "user", "content": text_parts})

    tools = body.get("tools") or []
    if tools:
        oai_tools = []
        for tool in tools:
            if not tool.get("name"):
                continue
            oai_tools.append(
                {
                    "type": "function",
                    "function": {
                        "name": tool["name"],
                        "description": tool.get("description", ""),
                        "parameters": tool.get("input_schema")
                        or {"type": "object", "properties": {}},
                    },
                }
            )
        if oai_tools:
            oai["tools"] = oai_tools

    choice = body.get("tool_choice")
    if isinstance(choice, dict):
        ctype = choice.get("type")
        if ctype == "auto":
            oai["tool_choice"] = "auto"
        elif ctype == "any":
            oai["tool_choice"] = "required"
        elif ctype == "tool" and choice.get("name"):
            oai["tool_choice"] = {
                "type": "function",
                "function": {"name": choice["name"]},
            }
    return oai


def openai_to_anthropic(resp: dict[str, Any], model: str) -> dict[str, Any]:
    choice = (resp.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    content: list[dict[str, Any]] = []

    reasoning = message.get("reasoning_content") or message.get("reasoning")
    if reasoning:
        content.append({"type": "thinking", "thinking": reasoning, "signature": ""})
    if message.get("content"):
        content.append({"type": "text", "text": message["content"]})
    for tool_call in message.get("tool_calls") or []:
        function = tool_call.get("function") or {}
        try:
            args = json.loads(function.get("arguments") or "{}")
        except (TypeError, ValueError):
            args = {}
        content.append(
            {
                "type": "tool_use",
                "id": tool_call.get("id") or _new_id("toolu"),
                "name": function.get("name", ""),
                "input": args,
            }
        )

    usage = resp.get("usage") or {}
    return {
        "id": resp.get("id") or _new_id("msg"),
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": content or [{"type": "text", "text": ""}],
        "stop_reason": STOP_REASON_MAP.get(choice.get("finish_reason"), "end_turn"),
        "stop_sequence": None,
        "usage": {
            "input_tokens": usage.get("prompt_tokens", 0),
            "output_tokens": usage.get("completion_tokens", 0),
        },
    }


def estimate_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4)


class SseEncoder:
    """Accumulates OpenAI chat chunks and emits Anthropic SSE event strings."""

    def __init__(self, model: str) -> None:
        self.model = model
        self.started = False
        self.text_open = False
        self.thinking_open = False
        self.tool_blocks: dict[int, dict[str, Any]] = {}
        self.next_index = 0
        self.output_chars = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.stop_reason = "end_turn"
        self.finished = False

    def _event(self, event: str, data: dict[str, Any]) -> str:
        return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

    def start(self) -> str:
        self.started = True
        return self._event(
            "message_start",
            {
                "type": "message_start",
                "message": {
                    "id": _new_id("msg"),
                    "type": "message",
                    "role": "assistant",
                    "model": self.model,
                    "content": [],
                    "stop_reason": None,
                    "stop_sequence": None,
                    "usage": {"input_tokens": self.input_tokens, "output_tokens": 0},
                },
            },
        ) + self._event("ping", {"type": "ping"})

    def _open_text(self) -> str:
        self.text_open = True
        return self._event(
            "content_block_start",
            {
                "type": "content_block_start",
                "index": self.next_index,
                "content_block": {"type": "text", "text": ""},
            },
        )

    def _open_thinking(self) -> str:
        self.thinking_open = True
        return self._event(
            "content_block_start",
            {
                "type": "content_block_start",
                "index": self.next_index,
                "content_block": {"type": "thinking", "thinking": "", "signature": ""},
            },
        )

    def _close_block(self, index: int) -> str:
        return self._event("content_block_stop", {"type": "content_block_stop", "index": index})

    def feed(self, chunk: dict[str, Any]) -> str:
        if not self.started:
            return ""
        out = []
        choice = (chunk.get("choices") or [{}])[0]
        delta = choice.get("delta") or {}

        reasoning = delta.get("reasoning_content") or delta.get("reasoning")
        if reasoning:
            if not self.thinking_open:
                out.append(self._open_thinking())
                self.next_index += 1
            out.append(
                self._event(
                    "content_block_delta",
                    {
                        "type": "content_block_delta",
                        "index": self.next_index - 1,
                        "delta": {"type": "thinking_delta", "thinking": reasoning},
                    },
                )
            )
            self.output_chars += len(reasoning)

        text = delta.get("content")
        if text:
            if self.thinking_open:
                out.append(self._close_block(self.next_index - 1))
                self.thinking_open = False
            if not self.text_open:
                out.append(self._open_text())
                self.next_index += 1
            out.append(
                self._event(
                    "content_block_delta",
                    {
                        "type": "content_block_delta",
                        "index": self.next_index - 1,
                        "delta": {"type": "text_delta", "text": text},
                    },
                )
            )
            self.output_chars += len(text)

        for tool_call in delta.get("tool_calls") or []:
            idx = tool_call.get("index", 0)
            state = self.tool_blocks.get(idx)
            if state is None:
                function = tool_call.get("function") or {}
                if self.thinking_open:
                    out.append(self._close_block(self.next_index - 1))
                    self.thinking_open = False
                if self.text_open:
                    out.append(self._close_block(self.next_index - 1))
                    self.text_open = False
                block_index = self.next_index
                self.next_index += 1
                state = {
                    "block_index": block_index,
                    "id": tool_call.get("id") or _new_id("toolu"),
                    "name": function.get("name", ""),
                    "opened": True,
                }
                self.tool_blocks[idx] = state
                out.append(
                    self._event(
                        "content_block_start",
                        {
                            "type": "content_block_start",
                            "index": block_index,
                            "content_block": {
                                "type": "tool_use",
                                "id": state["id"],
                                "name": state["name"],
                                "input": {},
                            },
                        },
                    )
                )
            arguments = (tool_call.get("function") or {}).get("arguments")
            if arguments:
                self.output_chars += len(arguments)
                out.append(
                    self._event(
                        "content_block_delta",
                        {
                            "type": "content_block_delta",
                            "index": state["block_index"],
                            "delta": {"type": "input_json_delta", "partial_json": arguments},
                        },
                    )
                )

        finish = choice.get("finish_reason")
        if finish:
            self.stop_reason = STOP_REASON_MAP.get(finish, "end_turn")
        usage = chunk.get("usage")
        if usage:
            self.input_tokens = usage.get("prompt_tokens", self.input_tokens) or self.input_tokens
            self.output_tokens = usage.get("completion_tokens", 0) or 0
        return "".join(out)

    def finish(self) -> str:
        if self.finished:
            return ""
        self.finished = True
        out = []
        if not self.started:
            out.append(self.start())
        if self.thinking_open:
            out.append(self._close_block(self.next_index - 1))
            self.thinking_open = False
        if self.text_open:
            out.append(self._close_block(self.next_index - 1))
            self.text_open = False
        for state in self.tool_blocks.values():
            out.append(self._close_block(state["block_index"]))
        output_tokens = self.output_tokens or estimate_tokens("x" * self.output_chars)
        out.append(
            self._event(
                "message_delta",
                {
                    "type": "message_delta",
                    "delta": {"stop_reason": self.stop_reason, "stop_sequence": None},
                    "usage": {"output_tokens": output_tokens},
                },
            )
        )
        out.append(self._event("message_stop", {"type": "message_stop"}))
        return "".join(out)


async def decode_sse_lines(stream: AsyncIterator[bytes]) -> AsyncIterator[str]:
    buffer = b""
    async for chunk in stream:
        buffer += chunk
        while b"\n" in buffer:
            line, buffer = buffer.split(b"\n", 1)
            text = line.decode("utf-8", errors="replace").rstrip("\r")
            yield text
    if buffer:
        yield buffer.decode("utf-8", errors="replace").rstrip("\r")
