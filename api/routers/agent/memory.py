from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, StringConstraints

from api.errors import to_http
from api.security import AccountContext, require_account_context
from core.app.agent.memory import MAX_FACT_CHARS, MemoryKind, forget, list_memory, remember
from core.domains.career.models import CareerFact
from core.kernel.errors import InvalidInput

router = APIRouter(prefix="/api/agent/memory", tags=["agent"])
Account = Annotated[AccountContext, Depends(require_account_context)]


class MemoryInput(BaseModel):
    fact: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_FACT_CHARS)
    ]
    kind: MemoryKind = "preference"


@router.get("", response_model=list[CareerFact])
async def list_preferences(account: Account) -> list[CareerFact]:
    return await list_memory(account.account_id)


@router.post("", response_model=CareerFact, status_code=201)
async def create_preference(account: Account, body: MemoryInput) -> CareerFact:
    try:
        return await remember(account.account_id, body.fact, body.kind)
    except InvalidInput as exc:
        raise to_http(exc) from exc


@router.delete("/{fact_id}")
async def remove_preference(account: Account, fact_id: int) -> dict[str, bool]:
    if not await forget(account.account_id, fact_id):
        raise HTTPException(404, "Факт не найден.")
    return {"deleted": True}
