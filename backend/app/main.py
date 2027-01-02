from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from app import language
from app.db import db_session, init_db
from app.language import say
from app.routes import ai, ask, codes, currents, dissertation, hypotheses, ingest, library, maps, maxqda, obsidian, ocr, program, reader, same_people, tablet, thesis, universe, vocabulary, zotero
from app.security import LocalOnlyMiddleware
from app.services import ai_queue, drawing, embedded, llm_provider, maxqda as to_maxqda, ollama, tablet as to_tablet, updates, zotero_write
from app.services.documents import resume_reading, stop_parsing
from app.services.ocr import exchange, pagewise, quality, queue as to_read_again

FRONTEND_DIST = (Path(__file__).resolve().parents[2] / "frontend" / "dist").resolve()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    with db_session() as conn:
        language.load(conn)
        llm_provider.wake_apart(llm_provider.get_settings(conn))
    exchange.recover()  # before the queue, which would read the files that it left halfway
    resume_reading()
    ai_queue.start()
    quality.start()
    to_read_again.start()
    embedded.start()
    zotero_write.start_sending()
    updates.clean()
    yield
    updates.stop()
    zotero_write.stop_sending()
    ai_queue.stop()
    quality.stop()
    pagewise.stop()
    to_read_again.stop()
    embedded.stop()
    ollama.stop()
    to_maxqda.stop()
    to_tablet.stop()
    stop_parsing()
    drawing.stop()


# Swagger's page loads its scripts from a CDN, which the CSP blocks.
app = FastAPI(title="Cotejo", lifespan=lifespan, docs_url=None, redoc_url=None, default_response_class=language.Answer)
app.add_middleware(LocalOnlyMiddleware)

for module in (library, reader, codes, ingest, zotero, maps, thesis, dissertation, maxqda, obsidian, ocr, tablet, universe, currents, same_people, vocabulary, hypotheses, ask, ai, program):
    app.include_router(module.router)


@app.exception_handler(HTTPException)
async def say_why(_: Request, e: HTTPException) -> JSONResponse:
    return JSONResponse({"detail": say(e.detail) if isinstance(e.detail, str) else e.detail}, status_code=e.status_code, headers=e.headers)


@app.get("/{full_path:path}")
def serve_spa(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="Rota inexistente.")
    file = (FRONTEND_DIST / full_path).resolve()
    if file.is_relative_to(FRONTEND_DIST) and file.is_file():
        return FileResponse(file)
    index = FRONTEND_DIST / "index.html"
    if not index.is_file():
        raise HTTPException(status_code=503, detail="Interface não montada: rode `bun run build` em frontend/.")
    return FileResponse(index)
