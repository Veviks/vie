from fastapi import APIRouter, HTTPException, Response, status

from app.db import DbSession
from app.deps import CurrentUser
from app.models import Task
from app.schemas.tasks import TaskCreate, TaskListIn, TaskListOut, TaskOut, TaskUpdate
from app.services import tasks

router = APIRouter(prefix="/api/tasks", tags=["tasks"])
lists_router = APIRouter(prefix="/api/task-lists", tags=["tasks"])


def _out(t: Task) -> TaskOut:
    return TaskOut(
        id=t.id,
        list_id=t.list_id,
        text=t.text,
        done_at=t.done_at,
        due_at=t.due_at,
        in_calendar=bool(t.calendar_event_id),
    )


def _not_found(exc: tasks.NotFound) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))


def _invalid(exc: tasks.Invalid) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))


@router.get("", response_model=list[TaskOut])
def list_tasks(user: CurrentUser, db: DbSession, list_id: int | None = None) -> list[TaskOut]:
    try:
        return [_out(t) for t in tasks.visible(db, user, list_id)]
    except tasks.NotFound as exc:
        raise _not_found(exc) from exc


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def add_task(body: TaskCreate, user: CurrentUser, db: DbSession) -> TaskOut:
    try:
        return _out(tasks.add(db, user, body.text, body.due_at, body.list_id))
    except tasks.NotFound as exc:
        raise _not_found(exc) from exc


@router.patch("/{task_id}", response_model=TaskOut)
def update_task(task_id: int, body: TaskUpdate, user: CurrentUser, db: DbSession) -> TaskOut:
    changes: dict = {"text": body.text, "done": body.done, "list_id": body.list_id}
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


def _list_out(db: DbSession, user: CurrentUser) -> list[TaskListOut]:
    counts = tasks.open_counts(db, user)
    return [
        TaskListOut(id=row.id, name=row.name, open_count=counts.get(row.id, 0))
        for row in tasks.lists(db, user)
    ]


@lists_router.get("", response_model=list[TaskListOut])
def get_lists(user: CurrentUser, db: DbSession) -> list[TaskListOut]:
    return _list_out(db, user)


@lists_router.post("", response_model=list[TaskListOut], status_code=status.HTTP_201_CREATED)
def add_list(body: TaskListIn, user: CurrentUser, db: DbSession) -> list[TaskListOut]:
    try:
        tasks.create_list(db, user, body.name)
    except tasks.Invalid as exc:
        raise _invalid(exc) from exc
    return _list_out(db, user)


@lists_router.patch("/{list_id}", response_model=list[TaskListOut])
def rename_list(
    list_id: int, body: TaskListIn, user: CurrentUser, db: DbSession
) -> list[TaskListOut]:
    try:
        tasks.rename_list(db, user, list_id, body.name)
    except tasks.NotFound as exc:
        raise _not_found(exc) from exc
    except tasks.Invalid as exc:
        raise _invalid(exc) from exc
    return _list_out(db, user)


@lists_router.delete("/{list_id}", response_model=list[TaskListOut])
def delete_list(list_id: int, user: CurrentUser, db: DbSession) -> list[TaskListOut]:
    try:
        tasks.delete_list(db, user, list_id)
    except tasks.NotFound as exc:
        raise _not_found(exc) from exc
    except tasks.Invalid as exc:
        raise _invalid(exc) from exc
    return _list_out(db, user)
