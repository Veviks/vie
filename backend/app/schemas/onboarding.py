from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Message(BaseModel):
    role: str  # vie or me
    text: str
    skipped: bool = False


class QuestionOut(BaseModel):
    key: str
    section: int
    kind: str  # text, chips, choice, time, money, harshness
    prompt: str
    options: list[str]
    optional: bool
    placeholder: str
    samples: dict[str, str]


class DraftPillar(BaseModel):
    name: str
    line: str


class DraftOut(BaseModel):
    text: str
    pillars: list[DraftPillar]
    number: int


class BudgetProposal(BaseModel):
    name: str
    amount: int  # agorot


class ExerciseProposal(BaseModel):
    name: str
    sets: int
    reps: str


class WorkoutProposal(BaseModel):
    weekday: int  # 0 = Monday
    workout_type: str
    time: str | None  # "18:00"
    duration_min: int
    exercises: list[ExerciseProposal]


class RemindersProposal(BaseModel):
    times: list[str]
    tone: str
    harshness: str
    quiet_start: str
    quiet_end: str


class SetupOut(BaseModel):
    budgets: list[BudgetProposal]
    routine: list[WorkoutProposal]
    reminders: RemindersProposal
    pillars: list[str]
    approved: dict[str, bool]
    replaces_routine: bool


class OnboardingOut(BaseModel):
    step: str  # chat, manifesto, setup, done
    section: int  # 0-6, for "Step n of 7"
    sections: list[str]
    transcript: list[Message]
    question: QuestionOut | None
    draft: DraftOut | None
    setup: SetupOut | None


class AnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(max_length=60)
    value: str | list[str]


class SkipIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(max_length=60)


class DraftIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=300)


class ManifestoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(max_length=5000)


class ApproveIn(BaseModel):
    """Leave value empty to approve Vie's proposal as is, or send the edited version."""

    model_config = ConfigDict(extra="forbid")

    value: Any = None
