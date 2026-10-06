from fastapi import APIRouter, HTTPException, status

from app.db import DbSession
from app.deps import CurrentUser
from app.models import Manifesto, Pillar
from app.schemas.manifesto import ManifestoIn, ManifestoOut, PillarOut, SavedManifesto
from app.services import manifesto, money, pillars

router = APIRouter(prefix="/api", tags=["manifesto"])


def _manifesto_out(m: Manifesto | None) -> ManifestoOut:
    return ManifestoOut(
        text=m.text if m else "",
        version=m.version if m else 0,
        updated_at=m.updated_at if m else None,
        word_count=manifesto.word_count(m.text) if m else 0,
        max_words=manifesto.MAX_WORDS,
    )


def _pillar_out(p: Pillar) -> PillarOut:
    return PillarOut(
        id=p.id,
        date=p.date,
        name=p.name,
        today_line=p.today_line,
        source_quote=p.source_quote,
        reason=p.reason,
        committed=p.committed_at is not None,
    )


@router.get("/manifesto", response_model=ManifestoOut)
def read_manifesto(user: CurrentUser, db: DbSession) -> ManifestoOut:
    return _manifesto_out(manifesto.current(db, user))


@router.put("/manifesto", response_model=SavedManifesto)
def save_manifesto(body: ManifestoIn, user: CurrentUser, db: DbSession) -> SavedManifesto:
    if not body.text.strip():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Write a few words first.")
    try:
        saved, changed = manifesto.save(db, user, body.text)
    except manifesto.TooLong as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    day = money.local_today(user)
    # Saving changes today's pillars right away.
    today = pillars.generate(db, user, day, saved) if changed else pillars.today(db, user, day)
    return SavedManifesto(manifesto=_manifesto_out(saved), pillars=[_pillar_out(p) for p in today])


@router.get("/pillars/today", response_model=list[PillarOut])
def todays_pillars(user: CurrentUser, db: DbSession) -> list[PillarOut]:
    return [_pillar_out(p) for p in pillars.today(db, user)]


@router.post("/pillars/{pillar_id}/commit", response_model=PillarOut)
def commit_pillar(pillar_id: int, user: CurrentUser, db: DbSession) -> PillarOut:
    """'I'm on it', logged as feedback."""
    try:
        return _pillar_out(pillars.commit(db, user, pillar_id))
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
