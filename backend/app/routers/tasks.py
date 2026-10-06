from fastapi import APIRouter, HTTPException, Response, status

from app.db import DbSession
from app.deps import CurrentUser
from app.schemas.tasks import TaskCreate, TaskOut, TaskUpdate
from app.services import tasks

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


def _not_found(exc: tasks.NotFound) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))


@router.get("", response_model=list[TaskOut])
def list_tasks(user: CurrentUser, db: DbSession) -> list[TaskOut]:
    return [TaskOut.model_validate(t) for t in tasks.visible(db, user)]


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def add_task(body: TaskCreate, user: CurrentUser, db: DbSession) -> TaskOut:
    return TaskOut.model_validate(tasks.add(db, user, body.text))


@router.patch("/{task_id}", response_model=TaskOut)
def update_task(task_id: int, body: TaskUpdate, user: CurrentUser, db: DbSession) -> TaskOut:
    try:
        return TaskOut.model_validate(
            tasks.update(db, user, task_id, text=body.text, done=body.done)
        )
    except tasks.NotFound as exc:
        raise _not_found(exc) from exc


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: int, user: CurrentUser, db: DbSession) -> Response:
    try:
        tasks.remove(db, user, task_id)
    except tasks.NotFound as exc:
        raise _not_found(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
