"""The models that are not in this computer, Claude, Gemini and those of ChatGPT, each asked with the key of the user, who pays for it.

Only `llm_provider` uses this. The messages come as Ollama takes them (`role`, `content` and `images`, in base64), and each service gets them in its own form.

- Nothing is left kept there to be read later: OpenAI is told so (`store`), and Gemini is asked by `generateContent`, which keeps no conversation, and not by
  the newer Interactions, which does. What each does with what it receives is in its own terms.
- The key goes in a header, and never in an address. What a service says of a wrong key may have a piece of it, and is not shown.
- Reading a note or a page needs little thinking, which is paid too: the effort asked for is low (`light`). A model that does not know of effort is asked again
  without it, once (`_plain`). What the model thinks counts in its limit of tokens, and so there is room for it (`THINKING`).
- `COTEJO_AI_URL` is one address for the three, for trying things out: each has its own paths.
"""

import json
import os
import re
import time
from typing import Any, AsyncIterator, Callable, Dict, List, NamedTuple, Optional, Sequence, Set, Tuple
from urllib.parse import quote

import httpx

Row = Dict[str, Any]
TIMEOUT = httpx.Timeout(300, connect=10)
WAITS = (4, 15, 40)  # seconds before asking again a service that is busy, when it does not say how long
LONGEST_WAIT = 60
THINKING = 12000  # tokens
LONG = 32000  # tokens of an answer with no limit of its own, for Claude, which must be told of one
BUSY = {408, 429, 500, 502, 503, 504, 529}
# Not `billing` alone: Gemini speaks of it to whoever only asked too much in a minute.
NO_MONEY_RE = re.compile(r"credit.balance|billing_error|spend.{0,3}limit|insufficient_quota|usage.limits?.(?:exceeded|reached)|reached your .{0,20}usage limits", re.I)
EFFORT_RE = re.compile(r"effort|reasoning|thinking", re.I)


class AIError(RuntimeError):
    """The model did not answer; the message is for the user."""


class AIUnavailable(AIError):
    """No question would be answered now: the program is closed, does not have the model, or the service does not accept the key."""


class AIDeclined(AIError):
    """The model would not answer this, and might answer the next."""


class Asked(NamedTuple):
    model: str
    messages: Sequence[Row]
    schema: Optional[Row] = None
    longest: int = 0  # tokens of the answer, without what the model thinks; 0 when there is no limit
    light: bool = False


class Service(NamedTuple):
    name: str  # for the user
    key: str  # its setting
    url: str
    headers: Callable[[str], Dict[str, str]]
    path: Callable[[str, bool], str]  # of the model, and whether the answer comes in pieces
    body: Callable[[Asked], Row]
    said: Callable[[Row], Tuple[str, bool]]  # the text of an answer, and whether it was cut for being too long
    heard: Callable[[Row], str]  # the text of a piece
    list: str
    models: Callable[[Row], List[Row]]


def _closed(schema: Any) -> Any:
    """A schema in which no object may have other fields, as two of them demand."""
    if isinstance(schema, list):
        return [_closed(s) for s in schema]
    if not isinstance(schema, dict):
        return schema
    return {**{k: _closed(v) for k, v in schema.items()}, **({"additionalProperties": False} if schema.get("type") == "object" else {})}


def _parted(messages: Sequence[Row]) -> Tuple[str, List[Row]]:
    """What the system says, and the rest."""
    return "\n\n".join(m["content"] for m in messages if m["role"] == "system"), [m for m in messages if m["role"] != "system"]


def _kind(picture: str) -> str:
    return "image/jpeg" if picture.startswith("/9j/") else "image/png"


def _message(answer: Any) -> str:
    error = answer.get("error") if isinstance(answer, dict) else None
    return str((error.get("message") if isinstance(error, dict) else error) or "")


# --------------------------------------------------------------------------- Claude


def _claude_body(a: Asked) -> Row:
    system, rest = _parted(a.messages)
    messages = [{"role": m["role"], "content": [
        *({"type": "image", "source": {"type": "base64", "media_type": _kind(p), "data": p}} for p in m.get("images", ())), {"type": "text", "text": m["content"]},
    ]} for m in rest]
    if len(messages) > 1:  # all but the last is the same in every note, and costs less when it is kept for some minutes
        messages[-2]["content"][-1]["cache_control"] = {"type": "ephemeral"}
    output = {**({"format": {"type": "json_schema", "schema": _closed(a.schema)}} if a.schema else {}), **({"effort": "low"} if a.light else {})}
    return {
        "model": a.model, "max_tokens": a.longest + THINKING if a.longest else LONG, "messages": messages,
        **({"system": system} if system else {}), **({"output_config": output} if output else {}),
    }


def _claude_stopped(reason: Optional[str]) -> None:
    if reason == "refusal":
        raise AIDeclined("O Claude não quis responder a este pedido.")
    if reason == "schema_enforcement_failed":
        raise AIError("Não entendi a resposta do Claude.")


def _claude_said(answer: Row) -> Tuple[str, bool]:
    _claude_stopped(answer.get("stop_reason"))
    return "".join(b["text"] for b in answer["content"] if b["type"] == "text"), answer.get("stop_reason") == "max_tokens"


def _claude_heard(event: Row) -> str:
    if event["type"] == "error":
        raise AIError(f"A IA falhou: {_message(event)}")
    delta = event.get("delta") or {}
    if event["type"] == "message_delta":
        _claude_stopped(delta.get("stop_reason"))
    return delta["text"] if delta.get("type") == "text_delta" else ""


def _claude_models(answer: Row) -> List[Row]:
    return [
        {"name": m["id"], "label": m.get("display_name") or m["id"], "sees": bool(((m.get("capabilities") or {}).get("image_input") or {"supported": True})["supported"])}
        for m in answer["data"]
    ]


# --------------------------------------------------------------------------- ChatGPT


def _openai_body(a: Asked) -> Row:
    system, rest = _parted(a.messages)
    return {
        "model": a.model, "store": False,
        "input": [{"role": m["role"], "content": [
            *({"type": "input_image", "image_url": f"data:{_kind(p)};base64,{p}", "detail": "high"} for p in m["images"]), {"type": "input_text", "text": m["content"]},
        ] if m.get("images") else m["content"]} for m in rest],
        **({"instructions": system} if system else {}),
        **({"max_output_tokens": a.longest + THINKING} if a.longest else {}),
        **({"text": {"format": {"type": "json_schema", "name": "answer", "strict": True, "schema": _closed(a.schema)}}} if a.schema else {}),
        **({"reasoning": {"effort": "low"}} if a.light else {}),
    }


def _openai_ended(answer: Row) -> bool:
    """Whether it was cut; raises when there is no answer."""
    if answer.get("status") == "failed":
        raise AIError(f"A IA falhou: {_message(answer)}")
    reason = (answer.get("incomplete_details") or {}).get("reason")
    if reason == "content_filter":
        raise AIDeclined("O ChatGPT não quis responder a este pedido.")
    return answer.get("status") == "incomplete"


def _openai_said(answer: Row) -> Tuple[str, bool]:
    cut = _openai_ended(answer)
    parts = [p for item in answer["output"] if item["type"] == "message" for p in item["content"]]
    if any(p["type"] == "refusal" for p in parts):
        raise AIDeclined("O ChatGPT não quis responder a este pedido.")
    return "".join(p["text"] for p in parts if p["type"] == "output_text"), cut


def _openai_heard(event: Row) -> str:
    kind = event["type"]
    if kind == "error":
        raise AIError(f"A IA falhou: {event.get('message') or _message(event)}")
    if kind in ("response.failed", "response.incomplete"):
        _openai_ended(event["response"])
    if kind == "response.refusal.done":
        raise AIDeclined("O ChatGPT não quis responder a este pedido.")
    return event["delta"] if kind == "response.output_text.delta" else ""


# The list has only names, also of those that draw, speak or listen, of one day's version of others, and of those too old to answer in a given form.
OPENAI_RE = re.compile(r"(?!gpt-3|gpt-4(?:-|$)|.*(?:image|audio|realtime|live|transcribe|translate|tts|search|instruct|codex|cyber|oss)|.*-\d{4}(?:-\d\d-\d\d)?$)(?:gpt-|o\d)")


def _openai_models(answer: Row) -> List[Row]:
    return [{"name": m["id"], "label": m["id"], "sees": True} for m in answer["data"] if OPENAI_RE.match(m["id"])]


# --------------------------------------------------------------------------- Gemini


def _gemini_body(a: Asked) -> Row:
    system, rest = _parted(a.messages)
    config = {
        **({"maxOutputTokens": a.longest + THINKING} if a.longest else {}),
        **({"responseFormat": {"text": {"mimeType": "APPLICATION_JSON", "schema": _closed(a.schema)}}} if a.schema else {}),
        **({"thinkingConfig": {"thinkingLevel": "LOW"}} if a.light else {}),
    }
    return {
        "contents": [{"role": "model" if m["role"] == "assistant" else "user", "parts": [
            *({"inlineData": {"mimeType": _kind(p), "data": p}} for p in m.get("images", ())), {"text": m["content"]},
        ]} for m in rest],
        **({"systemInstruction": {"parts": [{"text": system}]}} if system else {}), **({"generationConfig": config} if config else {}),
    }


def _gemini_said(answer: Row) -> Tuple[str, bool]:
    """Of an answer or of a piece of one, which are alike. It refuses for many reasons, one of them that the text is that of a published book."""
    first = (answer.get("candidates") or [{}])[0]
    reason = first.get("finishReason") or "STOP"
    if (answer.get("promptFeedback") or {}).get("blockReason") or reason not in ("STOP", "MAX_TOKENS", "FINISH_REASON_UNSPECIFIED"):
        raise AIDeclined("O Gemini não quis responder a este pedido.")
    return "".join(p.get("text", "") for p in (first.get("content") or {}).get("parts", ()) if not p.get("thought")), reason == "MAX_TOKENS"


def _gemini_heard(event: Row) -> str:
    if event.get("error"):
        raise AIError(f"A IA falhou: {_message(event)}")
    return _gemini_said(event)[0]


GEMINI_RE = re.compile(r"(?!.*(?:image|banana|omni|audio|tts|live|transcribe|robotics|computer|embedding))gemini-")


def _gemini_models(answer: Row) -> List[Row]:
    return [
        {"name": name, "label": m.get("displayName") or name, "sees": True} for m in answer.get("models", ())
        if "generateContent" in m.get("supportedGenerationMethods", ()) and GEMINI_RE.match(name := m["name"].removeprefix("models/"))
    ]


SERVICES: Dict[str, Service] = {
    "claude": Service(
        "Claude", "claude_key", "https://api.anthropic.com", lambda key: {"x-api-key": key, "anthropic-version": "2026-10-21"},
        lambda model, pieces: "/v1/messages", _claude_body, _claude_said, _claude_heard, "/v1/models?limit=1000", _claude_models,
    ),
    "gemini": Service(
        "Gemini", "gemini_key", "https://generativelanguage.googleapis.com", lambda key: {"x-goog-api-key": key},
        lambda model, pieces: f"/v1beta/models/{quote(model, safe='')}:{'streamGenerateContent?alt=sse' if pieces else 'generateContent'}",
        _gemini_body, _gemini_said, _gemini_heard, "/v1beta/models?pageSize=1000", _gemini_models,
    ),
    "openai": Service(
        "ChatGPT", "openai_key", "https://api.openai.com", lambda key: {"Authorization": f"Bearer {key}"},
        lambda model, pieces: "/v1/responses", _openai_body, _openai_said, _openai_heard, "/v1/models", _openai_models,
    ),
}
_plain: Set[Tuple[str, str]] = set()  # the models that do not know of effort


# --------------------------------------------------------------------------- asking


def _address(service: Service, path: str) -> str:
    return (os.environ.get("COTEJO_AI_URL") or service.url).rstrip("/") + path


def _headers(service: Service, key: str) -> Dict[str, str]:
    if not (key.isascii() and key.isprintable()):  # it cannot go in a header, and httpx would say so with the key itself
        raise AIUnavailable(f"O {service.name} não aceitou a chave. Confira-a nas configurações.")
    return service.headers(key)


def _no_money(resp: httpx.Response) -> bool:
    return resp.status_code == 402 or resp.status_code in (400, 429) and bool(NO_MONEY_RE.search(resp.text))


def _refused(service: Service, model: str, resp: httpx.Response) -> AIError:
    """What an answer that is not 200 means to the user."""
    try:
        said = _message(resp.json())
    except ValueError:
        said = ""
    status = resp.status_code
    if status in (401, 403) or "API_KEY_INVALID" in resp.text:
        return AIUnavailable(f"O {service.name} não aceitou a chave. Confira-a nas configurações.")
    if _no_money(resp):
        return AIUnavailable(f"A conta do {service.name} está sem crédito ou chegou ao limite de gastos.")
    if status == 404:
        return AIUnavailable(f"O {service.name} não tem o modelo {model}.")
    if status in BUSY:
        return AIUnavailable(f"O {service.name} está ocupado ou recebeu pedidos demais. Tente de novo daqui a pouco.")
    return AIError(f"O {service.name} recusou o pedido: {said[:300] or status}")


def _away(service: Service, e: httpx.HTTPError) -> AIError:
    if isinstance(e, (httpx.ConnectError, httpx.ConnectTimeout)):
        return AIUnavailable(f"Não consegui falar com o {service.name}. Confira a internet.")
    return AIError(f"A IA falhou: {str(e) or type(e).__name__}")


def _wait(resp: httpx.Response, usual: float) -> float:
    try:
        return min(max(float(resp.headers.get("retry-after", usual)), 0), LONGEST_WAIT)
    except ValueError:  # a date
        return usual


def _call(service: Service, key: str, path: str, body: Optional[Row] = None, waits: Sequence[float] = ()) -> httpx.Response:
    """The answer, whatever it is, after asking again a service that was busy."""
    headers, left = _headers(service, key), list(waits)
    try:
        with httpx.Client(timeout=TIMEOUT) as client:
            while True:
                resp = client.request("POST" if body else "GET", _address(service, path), json=body, headers=headers)
                if resp.status_code not in BUSY or not left or resp.headers.get("x-should-retry") == "false" or _no_money(resp):
                    return resp
                time.sleep(_wait(resp, left.pop(0)))
    except httpx.HTTPError as e:
        raise _away(service, e) from e


def ask(provider: str, key: str, asked: Asked) -> Tuple[str, bool]:
    """One whole answer, and whether it was cut for being too long."""
    service = SERVICES[provider]
    path = service.path(asked.model, False)
    asked = asked._replace(light=asked.light and (provider, asked.model) not in _plain)
    resp = _call(service, key, path, service.body(asked), WAITS)
    if resp.status_code == 400 and asked.light and EFFORT_RE.search(resp.text):
        resp = _call(service, key, path, service.body(asked._replace(light=False)), WAITS)
        if resp.status_code == 200:
            _plain.add((provider, asked.model))
    if resp.status_code != 200:
        raise _refused(service, asked.model, resp)
    try:
        return service.said(resp.json())
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise AIError(f"Não entendi a resposta do {service.name}.") from e


async def stream(provider: str, key: str, asked: Asked) -> AsyncIterator[str]:
    """The answer in pieces, as it is written."""
    service = SERVICES[provider]
    headers = _headers(service, key)
    body = {**service.body(asked), **({} if provider == "gemini" else {"stream": True})}  # Gemini has an address for it
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            async with client.stream("POST", _address(service, service.path(asked.model, True)), json=body, headers=headers) as resp:
                if resp.status_code != 200:
                    await resp.aread()
                    raise _refused(service, asked.model, resp)
                async for line in resp.aiter_lines():
                    if line.startswith("data:") and (raw := line[5:].strip()) != "[DONE]" and (text := service.heard(json.loads(raw))):
                        yield text
    except httpx.HTTPError as e:
        raise _away(service, e) from e
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise AIError(f"Não entendi a resposta do {service.name}.") from e


def models(provider: str, key: str) -> List[Row]:
    """Those that the key may use: how each is called, by the service and for the user, and whether it reads pictures."""
    service = SERVICES[provider]
    resp = _call(service, key, service.list)
    if resp.status_code != 200:
        raise _refused(service, "", resp)
    try:
        return service.models(resp.json())
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise AIError(f"Não entendi a resposta do {service.name}.") from e
