from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class PillarOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    date: date
    name: str
    today_line: str
    source_quote: str | None
    reason: str | None
    committed: bool


class ManifestoOut(BaseModel):
    text: str
    version: int  # 0 = not written yet
    updated_at: datetime | None
    word_count: int
    max_words: int


class ManifestoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(max_length=20000)


class SavedManifesto(BaseModel):
    manifesto: ManifestoOut
    pillars: list[PillarOut]
