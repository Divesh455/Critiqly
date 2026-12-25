"""LLM adapters with structured output and bounded native `bind_tools()` execution."""

import json
import re
from collections.abc import Callable
from functools import lru_cache
from typing import Any, Protocol, TypeVar

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_ollama import ChatOllama
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings
from app.core.errors import ModelError

T = TypeVar("T", bound=BaseModel)
MAX_TOOL_OUTPUT_CHARS = 8_000


class LLM(Protocol):
    def complete(self, system: str, user: str, schema: type[T]) -> T: ...


def _strip_json_fences(text: str) -> str:
    cleaned = text.strip()
    match = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, flags=re.DOTALL | re.IGNORECASE)
    return match.group(1).strip() if match else cleaned


def _message_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            block.get("text", "") if isinstance(block, dict) else str(block) for block in content
        )
    return str(content)


def _escape_evidence(text: str) -> str:
    return re.sub(r"</\s*evidence\s*>", "< /evidence>", text, flags=re.IGNORECASE)


def _map_gemini_error(exc: Exception, model_name: str) -> ModelError:
    detail = str(exc).lower()
    if any(k in detail for k in ("api_key", "permission", "403", "401")):
        return ModelError("Gemini API key was rejected. Check GEMINI_API_KEY in .env.")
    if "429" in detail or "quota" in detail or "rate" in detail:
        return ModelError("Gemini API rate limit reached. Wait a moment and retry.")
    return ModelError(f"Gemini model call failed. Check GEMINI_CHAT_MODEL ({model_name}).")


def _stream_or_invoke(
    runnable: Any,
    messages: list[Any],
    on_token: Callable[[str], None] | None,
    on_reset: Callable[[], None] | None,
) -> Any:
    """Stream text deltas when supported, keeping tool-call chunks cleanly separated."""
    if on_token is None or not callable(getattr(runnable, "stream", None)):
        return runnable.invoke(messages)

    stream_iter = runnable.stream(messages)
    # Guard against fakes/mocks whose `.stream()` is not iterable (e.g. MagicMock default).
    if isinstance(stream_iter, AIMessage) or not hasattr(stream_iter, "__iter__"):
        return runnable.invoke(messages)

    full: Any = None
    emitted_any = False
    saw_tool_calls = False
    for chunk in stream_iter:
        full = chunk if full is None else full + chunk
        chunk_tools = getattr(chunk, "tool_call_chunks", None) or getattr(
            chunk, "tool_calls", None
        )
        if chunk_tools:
            if emitted_any and on_reset is not None:
                on_reset()
                emitted_any = False
            saw_tool_calls = True
            continue
        if not saw_tool_calls:
            delta = _message_text(getattr(chunk, "content", ""))
            if delta:
                on_token(delta)
                emitted_any = True

    return full if full is not None else runnable.invoke(messages)


def _execute_tool_loop(
    chat_model: Any,
    system: str,
    user: str,
    tools: list[BaseTool],
    max_steps: int,
    error_mapper,
    *,
    on_token: Callable[[str], None] | None = None,
    on_reset: Callable[[], None] | None = None,
) -> dict:
    """Run a bounded native `bind_tools()` loop with strict allowlist enforcement."""
    tool_map = {t.name: t for t in tools}
    bound = chat_model.bind_tools(tools)
    messages: list[Any] = [SystemMessage(system), HumanMessage(user)]
    executed: list[dict] = []
    calls_used = 0

    for _ in range(max_steps + 1):
        try:
            reply = _stream_or_invoke(bound, messages, on_token, on_reset)
        except Exception as exc:
            raise error_mapper(exc) from exc

        tool_calls = getattr(reply, "tool_calls", None) or []
        if not tool_calls:
            return {"answer": _message_text(reply.content).strip(), "tool_calls": executed}

        messages.append(reply)
        if calls_used >= max_steps:
            break

        for call in tool_calls:
            name = str(call.get("name", ""))
            args = call.get("args") if isinstance(call.get("args"), dict) else {}
            call_id = str(call.get("id") or f"call_{calls_used}")

            if calls_used >= max_steps:
                messages.append(
                    ToolMessage(
                        content="Tool call limit reached. Answer using results already gathered.",
                        tool_call_id=call_id,
                    )
                )
                continue

            calls_used += 1
            if name not in tool_map:
                executed.append({"name": name, "args": args, "ok": False})
                messages.append(
                    ToolMessage(
                        content=f"Tool '{name}' is not allowed.",
                        tool_call_id=call_id,
                    )
                )
                continue

            try:
                raw_output = tool_map[name].invoke(args)
                text = (
                    raw_output
                    if isinstance(raw_output, str)
                    else json.dumps(raw_output, default=str)
                )
                bounded = _escape_evidence(text[:MAX_TOOL_OUTPUT_CHARS])
                messages.append(
                    ToolMessage(
                        content=f"<evidence>\n{bounded}\n</evidence>",
                        tool_call_id=call_id,
                    )
                )
                executed.append({"name": name, "args": args, "ok": True})
            except Exception as exc:
                executed.append({"name": name, "args": args, "ok": False})
                messages.append(
                    ToolMessage(
                        content=f"Tool '{name}' failed: {str(exc)[:200]}",
                        tool_call_id=call_id,
                    )
                )

    # Hard cap reached: synthesize final answer without binding tools again.
    messages.append(
        HumanMessage(
            "You have reached the tool call limit. Give a clear, grounded final answer "
            "using only the tool results gathered so far."
        )
    )
    try:
        final = _stream_or_invoke(chat_model, messages, on_token, on_reset)
    except Exception as exc:
        raise error_mapper(exc) from exc
    return {"answer": _message_text(final.content).strip(), "tool_calls": executed}


class GeminiLLM:
    """Google Gemini adapter powered by `ChatGoogleGenerativeAI`."""

    supports_native_tools = True

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        settings = get_settings()
        self._api_key = api_key or settings.gemini_api_key or ""
        self._model = model or settings.gemini_chat_model
        self._timeout = settings.model_timeout_seconds

    def _chat_model(self, *, json_mode: bool = False) -> ChatGoogleGenerativeAI:
        if not self._api_key:
            raise ModelError("GEMINI_API_KEY is not set in .env")
        kwargs: dict[str, Any] = {
            "model": self._model,
            "google_api_key": self._api_key,
            "temperature": 0.1,
            "timeout": self._timeout,
        }
        if json_mode:
            kwargs["response_mime_type"] = "application/json"
        return ChatGoogleGenerativeAI(**kwargs)

    def complete(self, system: str, user: str, schema: type[T]) -> T:
        model = self._chat_model(json_mode=True)
        schema_json = json.dumps(schema.model_json_schema())
        system_prompt = (
            f"{system}\n\n"
            "Return ONLY a single valid JSON object matching this JSON Schema "
            f"(no markdown, no explanation outside JSON):\n{schema_json}"
        )
        messages = [SystemMessage(system_prompt), HumanMessage(user)]
        last_error: Exception | None = None

        for _ in range(2):  # one retry for malformed output
            try:
                reply = model.invoke(messages)
                raw = _strip_json_fences(_message_text(reply.content))
                return schema.model_validate_json(raw)
            except ValidationError as exc:
                last_error = exc
                messages.append(HumanMessage("Return only valid JSON that matches the schema."))
            except Exception as exc:
                raise _map_gemini_error(exc, self._model) from exc
        raise ModelError("Gemini did not return valid structured output") from last_error

    def run_tool_loop(
        self,
        system: str,
        user: str,
        tools: list[BaseTool],
        max_steps: int = 5,
        *,
        on_token: Callable[[str], None] | None = None,
        on_reset: Callable[[], None] | None = None,
    ) -> dict:
        model = self._chat_model(json_mode=False)
        return _execute_tool_loop(
            model,
            system,
            user,
            tools,
            max_steps,
            lambda exc: _map_gemini_error(exc, self._model),
            on_token=on_token,
            on_reset=on_reset,
        )

    def stream_text(
        self, system: str, user: str, on_token: Callable[[str], None]
    ) -> str:
        model = self._chat_model(json_mode=False)
        messages = [SystemMessage(system), HumanMessage(user)]
        try:
            reply = _stream_or_invoke(model, messages, on_token, None)
            return _message_text(reply.content).strip()
        except Exception as exc:
            raise _map_gemini_error(exc, self._model) from exc


class OllamaLLM:
    def __init__(self) -> None:
        self._settings = get_settings()

    @property
    def supports_native_tools(self) -> bool:
        return bool(self._settings.enable_ollama_tool_calling)

    def _chat_model(self, *, fmt: dict | None = None) -> ChatOllama:
        kwargs: dict[str, Any] = {
            "model": self._settings.ollama_chat_model,
            "base_url": self._settings.ollama_base_url,
            "temperature": 0.1,
            "num_ctx": 8192,
            "client_kwargs": {"timeout": self._settings.model_timeout_seconds},
        }
        if fmt is not None:
            kwargs["format"] = fmt
        return ChatOllama(**kwargs)

    def complete(self, system: str, user: str, schema: type[T]) -> T:
        model = self._chat_model(fmt=schema.model_json_schema())
        messages = [SystemMessage(system), HumanMessage(user)]
        last_error: Exception | None = None
        for _ in range(2):  # one retry for malformed output
            try:
                reply = model.invoke(messages)
                return schema.model_validate_json(_strip_json_fences(_message_text(reply.content)))
            except ValidationError as exc:
                last_error = exc
                messages.append(HumanMessage("Return only JSON that matches the schema."))
            except Exception as exc:
                raise ModelError("Model call failed. Is Ollama running?") from exc
        raise ModelError("The model did not return valid structured output") from last_error

    def run_tool_loop(
        self,
        system: str,
        user: str,
        tools: list[BaseTool],
        max_steps: int = 5,
        *,
        on_token: Callable[[str], None] | None = None,
        on_reset: Callable[[], None] | None = None,
    ) -> dict:
        model = self._chat_model(fmt=None)
        return _execute_tool_loop(
            model,
            system,
            user,
            tools,
            max_steps,
            lambda _: ModelError("Model call failed. Is Ollama running?"),
            on_token=on_token,
            on_reset=on_reset,
        )

    def stream_text(
        self, system: str, user: str, on_token: Callable[[str], None]
    ) -> str:
        model = self._chat_model(fmt=None)
        messages = [SystemMessage(system), HumanMessage(user)]
        try:
            reply = _stream_or_invoke(model, messages, on_token, None)
            return _message_text(reply.content).strip()
        except Exception as exc:
            raise ModelError("Model call failed. Is Ollama running?") from exc


@lru_cache
def get_llm() -> LLM:
    if get_settings().using_gemini:
        return GeminiLLM()
    return OllamaLLM()
