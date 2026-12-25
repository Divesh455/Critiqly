from unittest.mock import MagicMock, patch

from langchain_core.messages import AIMessageChunk

from app.agents.llm import GeminiLLM, _stream_or_invoke
from app.services import stream_broker


def test_stream_broker_publish_read_and_reset():
    tid = "test-stream-1"
    stream_broker.reset(tid)
    stream_broker.publish(tid, "Hello ")
    stream_broker.publish(tid, "world")

    delta, offset, gen, was_reset = stream_broker.read(tid, 0, 0)
    assert delta == "Hello world"
    assert offset == 2
    assert was_reset is True

    # No new chunks yet
    delta2, offset2, gen2, was_reset2 = stream_broker.read(tid, offset, gen)
    assert delta2 == ""
    assert offset2 == 2
    assert gen2 == gen
    assert was_reset2 is False

    # Reset bumps generation and signals reader
    stream_broker.reset(tid)
    stream_broker.publish(tid, "Fresh")
    delta3, offset3, gen3, was_reset3 = stream_broker.read(tid, offset2, gen2)
    assert delta3 == "Fresh"
    assert offset3 == 1
    assert gen3 > gen2
    assert was_reset3 is True

    stream_broker.finish(tid)


def test_stream_or_invoke_streams_deltas_and_resets_on_tool_call():
    tokens: list[str] = []
    resets = {"count": 0}

    runnable = MagicMock()
    runnable.stream.return_value = iter(
        [
            AIMessageChunk(content="Thinking..."),
            AIMessageChunk(
                content="",
                tool_call_chunks=[
                    {"name": "github_list_issues", "args": "{}", "id": "c1", "index": 0}
                ],
            ),
        ]
    )

    reply = _stream_or_invoke(
        runnable,
        [],
        on_token=tokens.append,
        on_reset=lambda: resets.__setitem__("count", resets["count"] + 1),
    )
    assert tokens == ["Thinking..."]
    assert resets["count"] == 1
    assert reply.tool_calls[0]["name"] == "github_list_issues"


def test_gemini_stream_text_emits_tokens():
    model = MagicMock()
    model.stream.return_value = iter(
        [AIMessageChunk(content="Part 1 "), AIMessageChunk(content="Part 2")]
    )
    emitted: list[str] = []
    llm = GeminiLLM(api_key="test-key", model="gemini-2.5-flash")
    with patch("app.agents.llm.ChatGoogleGenerativeAI", return_value=model):
        full = llm.stream_text("sys", "user", emitted.append)

    assert emitted == ["Part 1 ", "Part 2"]
    assert full == "Part 1 Part 2"
