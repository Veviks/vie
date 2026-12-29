from pydantic import BaseModel, Field


class ScreenProblemIn(BaseModel):
    path: str = Field(max_length=200)
    error: str = Field(default="Error", max_length=80)
    where: str = Field(default="", max_length=120)
