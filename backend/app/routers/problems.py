from fastapi import APIRouter, Response, status

from app.db import DbSession
from app.deps import CurrentUser
from app.schemas.problems import ScreenProblemIn
from app.services import problems

router = APIRouter(prefix="/api/problems", tags=["problems"])


@router.post("/screen", status_code=status.HTTP_204_NO_CONTENT)
def screen(body: ScreenProblemIn, user: CurrentUser, db: DbSession) -> Response:
    """The app calls this when one of its screens crashes. It carries no content from the screen."""
    problems.screen_broke(db, user, body.path, body.error, body.where)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
