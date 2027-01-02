from pathlib import Path
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app import language
from app.db import db_session
from app.security import MAX_PDF_BYTES
from app.services import ai_queue, obsidian, ollama, paid_models
from app.services.ingestor import OpenAlexError, find_in_openalex, ingest_bibtex_entries, ingest_uploaded_pdf, store_from_openalex
from app.services.llm_provider import DEFAULTS, KEYS, check_ollama_url, get_settings, services_used, wake_apart
from app.services.ocr import quality, tesseract

router = APIRouter(prefix="/api", tags=["ingest"])


class BibtexRequest(BaseModel):
    bibtex: str


class OpenAlexRequest(BaseModel):
    query: str = Field(min_length=2)
    entity_type: Literal["author", "topic"] = "author"
    max_works: int = Field(default=20, ge=1, le=30)
    harvest_citations: bool = True


class Settings(BaseModel):
    language: Optional[Literal["pt", "en"]] = None
    llm_provider: Optional[Literal["none", "ollama", "claude", "gemini", "openai"]] = None
    llm_model: Optional[str] = None
    vision_provider: Optional[Literal["same", "none", "ollama", "claude", "gemini", "openai"]] = None
    vision_model: Optional[str] = None
    claude_key: Optional[str] = None
    gemini_key: Optional[str] = None
    openai_key: Optional[str] = None
    ollama_base_url: Optional[str] = None
    ollama_start: Optional[Literal["", "1"]] = None
    ai_review: Optional[Literal["", "1"]] = None
    translator: Optional[Literal["none", "ollama", "deepl"]] = None
    translator_model: Optional[str] = None
    translator_target: Optional[Literal["", "PT", "EN", "ES", "FR", "DE", "IT"]] = None
    deepl_key: Optional[str] = None
    openalex_key: Optional[str] = None
    zotero_dir: Optional[str] = None
    zotero_attachments: Optional[str] = None
    obsidian_dir: Optional[str] = None
    text_quality: Optional[Literal["0", "1"]] = None
    tessdata_dir: Optional[str] = None
    updates: Optional[Literal["0", "1"]] = None


@router.post("/ingest/pdf")
async def ingest_pdf(
    file: UploadFile = File(...),
    title: str = Form(""),
    authors: str = Form(""),
    year: int = Form(0),
    venue: str = Form(""),
    reading_only: bool = Form(False),
) -> Dict[str, Any]:
    """With `reading_only`, the work is kept with its text and its citations are not looked for."""
    raw = await file.read(MAX_PDF_BYTES + 1)
    if len(raw) > MAX_PDF_BYTES:
        raise HTTPException(status_code=413, detail=f"O PDF passa de {MAX_PDF_BYTES // (1024 * 1024)} MB.")
    if raw[:5] != b"%PDF-":
        raise HTTPException(status_code=400, detail="Este arquivo não é um PDF válido.")
    with db_session() as conn:
        try:
            stats = ingest_uploaded_pdf(conn, file.filename or "arquivo.pdf", raw, title, authors, year, venue, not reading_only)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
    ai_queue.start()
    quality.start()
    return stats


@router.post("/ingest/bibtex")
def ingest_bibtex(req: BibtexRequest) -> Dict[str, Any]:
    with db_session() as conn:
        return ingest_bibtex_entries(conn, req.bibtex)


@router.post("/ingest/openalex")
async def ingest_openalex(req: OpenAlexRequest) -> Dict[str, Any]:
    """`problem` says why those that cite the works are missing, when the works came and they did not."""
    with db_session() as conn:
        key = get_settings(conn)["openalex_key"]
    try:
        found = await find_in_openalex(key, req.query, req.entity_type, req.max_works, req.harvest_citations)
        with db_session() as conn:
            return store_from_openalex(conn, found)
    except OpenAlexError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:  # its name alone, as nobody knows what it would say
        raise HTTPException(status_code=400, detail=f"A busca no OpenAlex falhou: {type(e).__name__}")


def _shown(cfg: Dict[str, str]) -> Dict[str, str]:
    """The settings as the page gets them: of each key, only whether there is one."""
    return {**cfg, **{k: "1" if cfg[k] else "" for k in KEYS}}


def _check_ai(changes: Dict[str, str], before: Dict[str, str]) -> None:
    """A service needs its key, and only reads all the notes, or their pictures, which is paid, when the user says so to that service."""
    after = {**before, **changes}
    for part in ("llm_provider", "vision_provider"):
        service = paid_models.SERVICES.get(after[part])
        if service and part in changes and not after[service.key].strip():
            raise ValueError(f"Falta a chave do {service.name}, nas configurações.")
    if services_used(after) - services_used(before):
        changes.setdefault("ai_review", "")


@router.get("/settings")
def read_settings() -> Dict[str, str]:
    with db_session() as conn:
        return _shown(get_settings(conn))


@router.post("/settings")
def save_settings(req: Settings) -> Dict[str, str]:
    changes = req.model_dump(exclude_none=True)
    with db_session() as conn:
        before = get_settings(conn)
    try:
        _check_ai(changes, before)
        if changes.get("ollama_base_url"):
            changes["ollama_base_url"] = check_ollama_url(changes["ollama_base_url"])
        if changes.get("ollama_start") and not ollama.command():
            raise ValueError("Não encontrei o Ollama neste computador. Instale-o, ou desmarque a opção de abri-lo com o Cotejo.")
        if (folder := changes.get("zotero_dir", "").strip()) and not (Path(folder) / "zotero.sqlite").is_file():
            raise ValueError("Não há um zotero.sqlite na pasta de dados do Zotero que você informou.")
        if (folder := changes.get("zotero_attachments", "").strip()) and not Path(folder).is_dir():
            raise ValueError("A pasta dos anexos vinculados do Zotero não existe.")
        if changes.get("obsidian_dir"):
            changes["obsidian_dir"] = obsidian.check(changes["obsidian_dir"])
        if folder := changes.get("tessdata_dir", "").strip().strip('"'):  # as Windows copies a path
            if not tesseract.languages_in(Path(folder)):
                raise ValueError("Não há idiomas do Tesseract (arquivos .traineddata) na pasta que você informou.")
            changes["tessdata_dir"] = folder
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    with db_session() as conn:
        for key in DEFAULTS.keys() & changes.keys():
            conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", (key, changes[key].strip()))
        saved = get_settings(conn)
        language.load(conn)
    wake_apart(saved)
    ai_queue.start()
    if changes.keys() & {"text_quality", "tessdata_dir"}:
        quality.start(again=True)
    return _shown(saved)
