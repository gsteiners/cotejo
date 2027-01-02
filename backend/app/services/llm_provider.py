"""The one place that talks to a language model.

AI is off unless the user turns it on in the settings, where they choose two models: one for the texts (the questions, the claims, the hypotheses, the
summaries of the maps and the notes of the works) and one for the pictures (the pages of a scan, and the notes whose text is damaged), which may be the
same. `model_for` says which. Each is either of Ollama, which runs on this computer, so that nothing leaves it, or of a service that is paid
(`paid_models.py`), and then what is asked goes there. To add another service, put it in `paid_models.SERVICES`.
"""

import asyncio
import base64
import json
import sqlite3
import threading
import time
from typing import Any, AsyncIterator, Dict, List, NamedTuple, Optional, Sequence, Set
from urllib.parse import urlparse

import httpx
from app.language import say
from app.services import ollama, paid_models
from app.services.paid_models import AIDeclined, AIError, AIUnavailable, Asked

DEFAULTS = {
    "language": "",  # empty until the interface is first opened: see `language.begin`
    "llm_provider": "none",  # the model of the texts: "none", "ollama" or one of `paid_models.SERVICES`
    "llm_model": "",
    "vision_provider": "same",  # that of the pictures: the same as for the texts, or as above
    "vision_model": "",
    "claude_key": "",  # these three are never sent to the page: see `routes/ingest.py`
    "gemini_key": "",
    "openai_key": "",
    "ollama_base_url": "http://127.0.0.1:11434",
    "ollama_start": "",  # "1": Ollama is opened with the program, when the AI or the translator uses it
    "ai_review": "",  # "1": the model also reads the notes of every work, to check the citations
    "translator": "none",  # what translates a passage in the Reader, "ollama" or "deepl": see `translation.py`
    "translator_model": "translategemma:12b",
    "translator_target": "",  # "PT", "EN"…; empty, the language of the interface
    "deepl_key": "",  # never sent to the page: see `routes/ingest.py`
    "openalex_key": "",  # optional, and never sent to the page: see `ingestor.find_in_openalex`
    "zotero_dir": "",  # empty: the folders written in Zotero's own preferences
    "zotero_attachments": "",
    "text_quality": "1",  # "0": the text of the scanned PDFs is measured only when the user asks for it: see `ocr/quality.py`
    "tessdata_dir": "",  # the languages of Tesseract; empty: where it keeps them
    "obsidian_dir": "",  # where the notes of the works go, in a vault of Obsidian: see `obsidian.py`
    "updates": "1",  # "0": an installed program does not ask GitHub for new versions by itself: see `updates.py`
}
KEYS = {"deepl_key", "openalex_key", *(s.key for s in paid_models.SERVICES.values())}  # the settings that the page never gets
TIMEOUT_SECONDS = 180


class Model(NamedTuple):
    provider: str
    name: str

    def __str__(self) -> str:
        return f"{self.provider}:{self.name}"

    @property
    def is_local(self) -> bool:
        """Whether it runs on this computer. The others take what they are asked out of it, are paid, and leave the graphics card free."""
        return self.provider == "ollama"

    @property
    def service(self) -> str:
        """Who gets what it is asked, for the user; empty when nobody does."""
        return "" if self.is_local else paid_models.SERVICES[self.provider].name


def get_settings(conn: sqlite3.Connection) -> Dict[str, str]:
    saved = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM app_settings")}
    return {k: saved.get(k) or v for k, v in DEFAULTS.items()}


def model_for(cfg: Dict[str, str], pictures: bool = False) -> Optional[Model]:
    """The model the user chose for the texts, or for the pictures. None when it is off, or when the key it needs is missing."""
    part = "vision" if pictures and cfg["vision_provider"] != "same" else "llm"
    model = Model(cfg[f"{part}_provider"], cfg[f"{part}_model"])
    service = paid_models.SERVICES.get(model.provider)
    return model if model.name and (cfg[service.key] if service else model.is_local) else None


def model_named(name: str) -> Model:
    """The one that `str` wrote. A name with no provider is of Ollama: until there were others, only the name was kept."""
    provider, _, rest = name.partition(":")
    return Model(provider, rest) if provider in ("ollama", *paid_models.SERVICES) else Model("ollama", name)


def ai_enabled(cfg: Dict[str, str]) -> bool:
    """Whether there is a model for the texts."""
    return model_for(cfg) is not None


def services_used(cfg: Dict[str, str]) -> Set[str]:
    """The paid services that reading the notes would ask, for their texts or for their pictures."""
    return {m.provider for m in (model_for(cfg), model_for(cfg, pictures=True)) if m and not m.is_local} if ai_enabled(cfg) else set()


def _uses_ollama(cfg: Dict[str, str]) -> bool:
    return any(m and m.is_local for m in (model_for(cfg), model_for(cfg, pictures=True)))


def check_ollama_url(raw: str) -> str:
    url = urlparse(raw.strip())
    if url.scheme != "http" or url.hostname not in {"127.0.0.1", "localhost"}:
        raise ValueError("O endereço do Ollama precisa ser deste computador (http://127.0.0.1:porta).")
    return f"http://{url.hostname}:{url.port or 11434}"


def wake(cfg: Dict[str, str]) -> bool:
    """Opens Ollama and waits for it, if the user wants that and something uses it. Says whether it is open; False when it is not for us to open."""
    if cfg["ollama_start"] != "1" or not (cfg["translator"] == "ollama" or _uses_ollama(cfg)):
        return False
    return ollama.open_at(check_ollama_url(cfg["ollama_base_url"]))


def wake_apart(cfg: Dict[str, str]) -> None:
    """The same, without waiting."""
    threading.Thread(target=wake, args=(cfg,), name="ollama", daemon=True).start()


async def _ollama(cfg: Dict[str, str], name: str, messages: Sequence[Dict[str, Any]]) -> AsyncIterator[str]:
    body = {"model": name, "stream": True, "messages": messages}
    await asyncio.to_thread(wake, cfg)
    async with httpx.AsyncClient(timeout=httpx.Timeout(TIMEOUT_SECONDS, connect=5)) as client:
        async with client.stream("POST", f"{check_ollama_url(cfg['ollama_base_url'])}/api/chat", json=body) as resp:
            if resp.status_code != 200:
                detail = (await resp.aread()).decode("utf-8", "replace")[:200]
                raise RuntimeError(f"o Ollama respondeu {resp.status_code}: {detail}")
            async for line in resp.aiter_lines():
                chunk = json.loads(line) if line.strip() else {}
                if chunk.get("error"):
                    raise RuntimeError(chunk["error"])
                if text := chunk.get("message", {}).get("content"):
                    yield text


def _key(cfg: Dict[str, str], model: Model) -> str:
    return cfg[paid_models.SERVICES[model.provider].key]


async def stream_llm(cfg: Dict[str, str], system: str, user: str, label: str) -> AsyncIterator[Dict[str, Any]]:
    """Yields step, heartbeat and text_delta events, then one `llm_done` with the whole text.

    `text` is empty when AI is off or failed; the reason for a failure goes in the step event.
    """
    model = model_for(cfg)
    if not model:
        yield {"type": "llm_done", "text": "", "model_used": ""}
        return

    step = {"type": "step", "id": "llm", "title": f"{say(label)} ({model})"}
    yield {**step, "status": "running", "detail": say("Aguardando o modelo…")}

    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    source = _ollama(cfg, model.name, messages) if model.is_local else paid_models.stream(model.provider, _key(cfg, model), Asked(model.name, messages))
    started, parts, failure = time.monotonic(), [], ""
    pending = asyncio.ensure_future(anext(source, None))
    try:
        while True:
            done, _ = await asyncio.wait({pending}, timeout=1)
            if not done:
                yield {"type": "heartbeat", "seconds": round(time.monotonic() - started)}
                continue
            chunk = pending.result()
            if chunk is None:
                break
            parts.append(chunk)
            yield {"type": "text_delta", "delta": chunk}
            pending = asyncio.ensure_future(anext(source, None))
    except httpx.ConnectError:
        failure = "O Ollama não está em execução neste endereço."
    except AIError as e:
        failure = str(e)
    except (httpx.HTTPError, RuntimeError, ValueError) as e:
        failure = f"A IA falhou: {e or type(e).__name__}"
    finally:
        pending.cancel()

    if failure:
        yield {**step, "status": "error", "detail": say(failure)}
        yield {"type": "llm_done", "text": "", "model_used": ""}
        return
    yield {**step, "status": "done", "detail": f"{time.monotonic() - started:.0f} s"}
    yield {"type": "llm_done", "text": "".join(parts).strip(), "model_used": str(model)}


# --------------------------------------------------------------------------- answers in a given format


def _ask_ollama(cfg: Dict[str, str], body: Dict[str, Any], whole: bool = False) -> str:
    """With `whole`, an answer that was cut for being too long is none."""
    try:
        with httpx.Client(timeout=httpx.Timeout(TIMEOUT_SECONDS, connect=5)) as client:
            resp = client.post(f"{check_ollama_url(cfg['ollama_base_url'])}/api/chat", json={"stream": False, **body})
        if resp.status_code == 404:
            raise AIUnavailable(f"O Ollama não tem o modelo {body['model']}.")
        answer = resp.json()
    except httpx.ConnectError as e:
        raise AIUnavailable("O Ollama não está aberto.") from e
    except (httpx.HTTPError, ValueError) as e:
        raise AIError(f"A IA falhou: {e or type(e).__name__}") from e
    if resp.status_code != 200 or answer.get("error"):
        raise AIError(f"A IA falhou: {answer.get('error') or resp.status_code}")
    if whole and answer.get("done_reason") == "length":
        return ""
    return str(answer.get("message", {}).get("content", ""))


def ask_text(cfg: Dict[str, str], model: str, prompt: str, longest: int) -> str:
    """One answer as text, of at most `longest` tokens, from a model that may not be the one of the AI, and with the AI off."""
    wake(cfg)
    return _ask_ollama(cfg, {
        "model": model, "messages": [{"role": "user", "content": prompt}], "keep_alive": "15m",
        "options": {"temperature": 0, "num_ctx": 8192, "num_predict": longest},
    }).strip()


def sees_pictures(cfg: Dict[str, str]) -> bool:
    """Whether there is a model for the pictures, and it reads them. Those of the services all do."""
    model = model_for(cfg, pictures=True)
    if not model or not model.is_local:
        return model is not None
    return any(m["sees"] for m in installed_models(cfg["ollama_base_url"]) if m["name"] in (model.name, f"{model.name}:latest"))


def read_picture(cfg: Dict[str, str], model: Model, prompt: str, picture: bytes, longest: int) -> str:
    """What a model reads in a picture, or nothing when it takes more than `longest` tokens, as one that repeats itself for ever, or when it would rather not."""
    messages = [{"role": "user", "content": prompt, "images": [base64.b64encode(picture).decode()]}]
    if model.is_local:
        return _ask_ollama(cfg, {
            "model": model.name, "messages": messages, "keep_alive": "10m", "options": {"temperature": 0, "num_ctx": 8192, "num_predict": longest},
        }, whole=True).strip()
    if not (key := _key(cfg, model)):
        raise AIUnavailable(f"Falta a chave do {model.service}, nas configurações.")
    try:
        said, cut = paid_models.ask(model.provider, key, Asked(model.name, messages, longest=longest, light=True))
    except AIDeclined:
        return ""
    return "" if cut else said.strip()


def ask_json(cfg: Dict[str, str], messages: Sequence[Dict[str, Any]], schema: Dict[str, Any]) -> str:
    """One answer in the format of a JSON schema. When `messages` carry pictures, it is asked of the model of the pictures."""
    model = model_for(cfg, pictures=any(m.get("images") for m in messages))
    if not model:
        raise AIUnavailable("A IA está desligada nas configurações.")
    if model.is_local:
        return _ask_ollama(cfg, {
            "model": model.name, "messages": list(messages), "format": schema, "keep_alive": "10m",
            "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 3000},
        })
    said, cut = paid_models.ask(model.provider, _key(cfg, model), Asked(model.name, messages, schema, longest=3000, light=True))
    if cut or not said.strip():
        raise AIError(f"Não entendi a resposta do {model.service}.")
    return said


def installed_models(url: str = DEFAULTS["ollama_base_url"]) -> List[Dict[str, Any]]:
    """The models Ollama has, and whether each sees pictures. Empty when it is closed."""
    base = check_ollama_url(url)
    try:
        with httpx.Client(timeout=5) as client:
            names = [m["name"] for m in client.get(f"{base}/api/tags").json()["models"]]
            return [{"name": n, "sees": "vision" in client.post(f"{base}/api/show", json={"model": n}).json().get("capabilities", [])} for n in names]
    except (httpx.HTTPError, ValueError, KeyError):
        return []
