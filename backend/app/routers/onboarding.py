from fastapi import APIRouter, HTTPException, status

from app.db import DbSession
from app.deps import CurrentUser
from app.models import OnboardingState
from app.schemas.onboarding import (
    AnswerIn,
    ApproveIn,
    DraftIn,
    ManifestoIn,
    OnboardingOut,
    SkipIn,
)
from app.services import onboarding
from app.services import questionnaire as q

router = APIRouter(prefix="/api/onboarding", tags=["onboarding"])


def _out(state: OnboardingState) -> OnboardingOut:
    return OnboardingOut.model_validate(
        {
            "step": state.step,
            "section": onboarding.section_of(state),
            "sections": q.SECTIONS,
            "transcript": state.transcript,
            "question": onboarding.current_question(state),
            "draft": state.draft,
            "setup": state.setup,
        }
    )


def _run(action):  # type: ignore[no-untyped-def]
    try:
        return _out(action())
    except onboarding.Conflict as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except q.Invalid as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc


@router.get("", response_model=OnboardingOut)
def read(user: CurrentUser, db: DbSession) -> OnboardingOut:
    return _out(onboarding.get(db, user))


@router.post("/answer", response_model=OnboardingOut)
def answer(payload: AnswerIn, user: CurrentUser, db: DbSession) -> OnboardingOut:
    return _run(lambda: onboarding.answer(db, user, payload.key, payload.value))


@router.post("/skip", response_model=OnboardingOut)
def skip(payload: SkipIn, user: CurrentUser, db: DbSession) -> OnboardingOut:
    return _run(lambda: onboarding.skip(db, user, payload.key))


@router.post("/back", response_model=OnboardingOut)
def back(user: CurrentUser, db: DbSession) -> OnboardingOut:
    return _run(lambda: onboarding.back(db, user))


@router.post("/draft", response_model=OnboardingOut)
def draft(payload: DraftIn, user: CurrentUser, db: DbSession) -> OnboardingOut:
    return _run(lambda: onboarding.make_draft(db, user, payload.note))


@router.post("/manifesto", response_model=OnboardingOut)
def accept_manifesto(payload: ManifestoIn, user: CurrentUser, db: DbSession) -> OnboardingOut:
    return _run(lambda: onboarding.accept_manifesto(db, user, payload.text))


@router.post("/setup/{section}", response_model=OnboardingOut)
def approve(section: str, payload: ApproveIn, user: CurrentUser, db: DbSession) -> OnboardingOut:
    return _run(lambda: onboarding.apply(db, user, section, payload.value))


@router.post("/complete", response_model=OnboardingOut)
def complete(user: CurrentUser, db: DbSession) -> OnboardingOut:
    return _run(lambda: onboarding.complete(db, user))
