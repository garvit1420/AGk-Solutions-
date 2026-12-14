"""The shape every model reply must have. Anything else is rejected and retried."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    # Extra keys are dropped, so text planted in a document cannot add fields.
    model_config = ConfigDict(extra="ignore", coerce_numbers_to_str=True)


class Question(Strict):
    no: str = Field(min_length=1, max_length=20)
    text: str = Field(max_length=4000)
    max_marks: float | None = Field(default=None, ge=0, le=1000)
    topic: str = Field(min_length=1, max_length=120)


class QuestionsOut(Strict):
    questions: list[Question] = Field(min_length=1, max_length=100)


class Answer(Strict):
    no: str = Field(min_length=1, max_length=20)
    answer_text: str = Field(default="", max_length=8000)
    answered: bool


class AnswersOut(Strict):
    answers: list[Answer] = Field(max_length=100)


Verdict = Literal["correct", "partial", "incorrect", "unanswered"]


class Evaluation(Strict):
    no: str = Field(min_length=1, max_length=20)
    verdict: Verdict
    est_marks: float | None = Field(default=None, ge=0, le=1000)
    issue: str = Field(default="", max_length=800)
    fix: str = Field(default="", max_length=800)
    unsure: bool = False


class EvaluationOut(Strict):
    questions: list[Evaluation] = Field(min_length=1, max_length=100)


class Topic(Strict):
    name: str = Field(min_length=1, max_length=120)
    strength: Literal["strong", "ok", "weak"]
    evidence: list[str] = Field(default_factory=list, max_length=100)


class ImprovementArea(Strict):
    topic: str = Field(min_length=1, max_length=120)
    why: str = Field(max_length=800)
    what_to_practice: str = Field(max_length=800)
    priority: int = Field(ge=1, le=100)
    repeated: bool = False


class Praise(Strict):
    topic: str = Field(min_length=1, max_length=120)
    detail: str = Field(max_length=800)


class Gap(Strict):
    topic: str = Field(min_length=1, max_length=120)
    missing: str = Field(max_length=800)


class AssistantReply(Strict):
    reply: str = Field(min_length=1, max_length=20000)


class AggregateOut(Strict):
    summary: str = Field(min_length=1, max_length=2000)
    went_well: list[Praise] = Field(default_factory=list, max_length=10)
    gaps: list[Gap] = Field(default_factory=list, max_length=20)
    topics: list[Topic] = Field(max_length=60)
    improvement_areas: list[ImprovementArea] = Field(max_length=30)
    confidence: Literal["low", "medium", "high"]
    limitations: list[str] = Field(default_factory=list, max_length=10)
