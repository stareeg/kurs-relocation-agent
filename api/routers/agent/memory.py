from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from api.errors import to_http
from api.security import AccountContext, require_account_context
from core.app.agent.memory import (
    MAX_FACT_CHARS,
    MemoryKind,
    MemoryLink,
    forget,
    link_facts,
    list_links,
    list_memory,
    remember,
    unlink_facts,
)
from core.domains.career.models import CareerFact
from core.kernel.errors import InvalidInput

router = APIRouter(prefix="/api/agent/memory", tags=["agent"])
Account = Annotated[AccountContext, Depends(require_account_context)]


class MemoryInput(BaseModel):
    fact: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_FACT_CHARS)
    ]
    kind: MemoryKind = "preference"


class LinkInput(BaseModel):
    from_id: int = Field(gt=0, lt=2**63)
    to_id: int = Field(gt=0, lt=2**63)


@router.get("/links", response_model=list[MemoryLink])
async def memory_links(account: Account) -> list[MemoryLink]:
    return await list_links(account.account_id)


@router.post("/links", response_model=MemoryLink, status_code=201)
async def create_link(account: Account, body: LinkInput) -> MemoryLink:
    try:
        link = await link_facts(account.account_id, body.from_id, body.to_id)
    except InvalidInput as exc:
        raise to_http(exc) from exc
    if link is None:
        raise HTTPException(404, "Факт не найден.")
    return link


@router.delete("/links/{from_id}/{to_id}")
async def delete_link(account: Account, from_id: int, to_id: int) -> dict[str, bool]:
    if not (0 < from_id < 2**63 and 0 < to_id < 2**63):
        raise HTTPException(422, "Некорректный номер факта.")
    if not await unlink_facts(account.account_id, from_id, to_id):
        raise HTTPException(404, "Связь не найдена.")
    return {"deleted": True}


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
