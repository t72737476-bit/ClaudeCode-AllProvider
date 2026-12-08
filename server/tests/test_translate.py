import json

from pocketclaude.translate import (
    SseEncoder,
    anthropic_to_openai,
    estimate_tokens,
    openai_to_anthropic,
)


def test_basic_request_mapping():
    body = {
        "model": "claude-sonnet-4-5",
        "max_tokens": 1024,
        "temperature": 0.7,
        "stop_sequences": ["END"],
        "system": "You are helpful.",
        "messages": [
            {"role": "user", "content": [{"type": "text", "text": "Hello"}]},
            {"role": "assistant", "content": [{"type": "text", "text": "Hi"}]},
        ],
    }
    out = anthropic_to_openai(body, "deepseek/deepseek-chat", stream=False)
    assert out["model"] == "deepseek/deepseek-chat"
    assert out["stream"] is False
    assert out["max_tokens"] == 1024
    assert out["stop"] == ["END"]
    assert out["messages"][0] == {"role": "system", "content": "You are helpful."}
    assert out["messages"][1] == {"role": "user", "content": [{"type": "text", "text": "Hello"}]}
    assert out["messages"][2]["role"] == "assistant"


def test_tool_use_roundtrip():
    body = {
        "model": "claude-3-5-haiku",
        "max_tokens": 512,
        "tools": [
            {
                "name": "get_weather",
                "description": "Get weather",
                "input_schema": {"type": "object", "properties": {"city": {"type": "string"}}},
            }
        ],
        "tool_choice": {"type": "auto"},
        "messages": [
            {"role": "user", "content": "Weather in Paris?"},
            {
                "role": "assistant",
                "content": [
                    {"type": "tool_use", "id": "toolu_1", "name": "get_weather", "input": {"city": "Paris"}}
                ],
            },
            {
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": "toolu_1", "content": "22C sunny"},
                ],
            },
        ],
    }
    out = anthropic_to_openai(body, "m", stream=False)
    assert out["tools"][0]["function"]["name"] == "get_weather"
    assert out["tool_choice"] == "auto"
    assistant = out["messages"][1]
    assert assistant["tool_calls"][0]["function"]["name"] == "get_weather"
    assert json.loads(assistant["tool_calls"][0]["function"]["arguments"]) == {"city": "Paris"}
    tool_msg = out["messages"][2]
    assert tool_msg["role"] == "tool"
    assert tool_msg["tool_call_id"] == "toolu_1"
    assert tool_msg["content"] == "22C sunny"


def test_openai_response_to_anthropic_with_tools():
    resp = {
        "id": "chatcmpl-1",
        "choices": [
            {
                "finish_reason": "tool_calls",
                "message": {
                    "content": "Let me check.",
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "function": {"name": "get_weather", "arguments": '{"city": "Paris"}'},
                        }
                    ],
                },
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 5},
    }
    out = openai_to_anthropic(resp, "deepseek/deepseek-chat")
    assert out["type"] == "message"
    assert out["stop_reason"] == "tool_use"
    assert out["usage"] == {"input_tokens": 10, "output_tokens": 5}
    assert out["content"][0] == {"type": "text", "text": "Let me check."}
    tool_block = out["content"][1]
    assert tool_block["type"] == "tool_use"
    assert tool_block["input"] == {"city": "Paris"}


def test_stream_encoder_full_flow():
    encoder = SseEncoder("m")
    events = [encoder.start()]
    events.append(encoder.feed({"choices": [{"delta": {"content": "Hel"}}]}))
    events.append(encoder.feed({"choices": [{"delta": {"content": "lo"}}]}))
    events.append(
        encoder.feed(
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {"index": 0, "id": "call_1", "function": {"name": "f", "arguments": '{"x"'}}
                            ]
                        }
                    }
                ]
            }
        )
    )
    events.append(encoder.feed({"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": ":1}"}}]}}]}))
    events.append(encoder.feed({"choices": [{"finish_reason": "tool_calls"}]}))
    events.append(encoder.finish())
    raw = "".join(events)
    assert "message_start" in raw
    assert "text_delta" in raw and "Hel" in raw
    assert "input_json_delta" in raw
    data_lines = [json.loads(l[6:]) for l in raw.splitlines() if l.startswith("data: ")]
    partials = [
        d["delta"]["partial_json"]
        for d in data_lines
        if d.get("type") == "content_block_delta" and d["delta"].get("type") == "input_json_delta"
    ]
    assert json.loads("".join(partials)) == {"x": 1}
    assert '"stop_reason": "tool_use"' in raw.replace(" ", " ")
    assert "message_stop" in raw
    assert raw.count("event: content_block_start") == 2


def test_reasoning_stream_maps_to_thinking():
    encoder = SseEncoder("m")
    out = [encoder.start()]
    out.append(encoder.feed({"choices": [{"delta": {"reasoning_content": "thinking..."}}]}))
    out.append(encoder.feed({"choices": [{"delta": {"content": "Answer"}}]}))
    out.append(encoder.finish())
    raw = "".join(out)
    assert "thinking_delta" in raw
    assert raw.index("content_block_start") < raw.index("thinking_delta")
    assert "text_delta" in raw


def test_estimate_tokens():
    assert estimate_tokens("abcd") == 1
    assert estimate_tokens("a" * 400) == 100
