from fastapi import APIRouter, HTTPException, Response, status

from app.db import DbSession
from app.deps import CurrentUser
from app.models import Task
from app.schemas.tasks import TaskCreate, TaskOut, TaskUpdate
from app.services import tasks

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


def _out(t: Task) -> TaskOut:
    return TaskOut(
        id=t.id,
        text=t.text,
        done_at=t.done_at,
        due_at=t.due_at,
        in_calendar=bool(t.calendar_event_id),
    )


def _not_found(exc: tasks.NotFound) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))


@router.get("", response_model=list[TaskOut])
def list_tasks(user: CurrentUser, db: DbSession) -> list[TaskOut]:
    return [_out(t) for t in tasks.visible(db, user)]


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def add_task(body: TaskCreate, user: CurrentUser, db: DbSession) -> TaskOut:
    return _out(tasks.add(db, user, body.text, body.due_at))


@router.patch("/{task_id}", response_model=TaskOut)
def update_task(task_id: int, body: TaskUpdate, user: CurrentUser, db: DbSession) -> TaskOut:
    changes: dict = {"text": body.text, "done": body.done}
    if body.clear_time:
        changes["due_at"] = None
    elif body.due_at is not None:
        changes["due_at"] = body.due_at
    try:
        return _out(tasks.update(db, user, task_id, **changes))
    except tasks.NotFound as exc:
        raise _not_found(exc) from exc


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: int, user: CurrentUser, db: DbSession) -> Response:
    try:
        tasks.remove(db, user, task_id)
    except tasks.NotFound as exc:
        raise _not_found(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
