from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.db import db_session
from app.routes._sse import sse
from app.services.ask import choices, list_questions, stream_ask, where

router = APIRouter(prefix="/api/ask", tags=["ask"])


class AskRequest(BaseModel):
    kind: Literal["question", "claim", "hypothesis"] = "question"
    text: str = Field(min_length=3, max_length=4000)
    collection: str = Field(default="", max_length=40)  # its key; empty for all the library
    # Whose the claim is. They win over the collection.
    author: str = Field(default="", max_length=200)
    work_id: Optional[int] = None
    page: str = Field(default="", max_length=20)


@router.post("/stream")
async def ask(req: AskRequest) -> StreamingResponse:
    with db_session() as conn:
        try:
            at = where(conn, req.collection, req.author, req.work_id, req.page)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
    return sse(stream_ask(req.kind, req.text.strip(), at))


@router.get("/choices")
def get_choices(author: str = Query(default="", max_length=200)) -> Dict[str, Any]:
    """The authors and the works that a claim may be of."""
    with db_session() as conn:
        return choices(conn, author)


@router.get("/history")
def history() -> List[Dict[str, Any]]:
    with db_session() as conn:
        return list_questions(conn)


@router.delete("/history")
def clear_history() -> Dict[str, Any]:
    with db_session() as conn:
        return {"deleted": conn.execute("DELETE FROM chat_messages").rowcount}
