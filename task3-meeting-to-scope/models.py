"""Typed handoffs between the meeting agents, the review UI, and the export layer."""
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


Text = Annotated[str, StringConstraints(min_length=1, max_length=3000)]
Transcript = Annotated[str, StringConstraints(strip_whitespace=False, pattern=r"\S", min_length=1, max_length=240000)]
ReqId = Annotated[str, StringConstraints(pattern=r"^R-[1-9]\d*$")]
TaskId = Annotated[str, StringConstraints(pattern=r"^T-[1-9]\d*$")]


ProcessingMode = Literal["offline", "live"]


class ProcessingOptions(Strict):
    # Older API clients submitted an empty object to start a provider run.
    mode: ProcessingMode = "live"


class Intake(Strict):
    project: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    title: Annotated[str, StringConstraints(min_length=1, max_length=160)]
    transcript: Transcript
    expected_version: int | None = Field(default=None, ge=1, strict=True)


class Finding(Strict):
    observation: Text
    quote: Text


class Findings(Strict):
    facts: list[Finding]
    questions: list[Text]


class Requirement(Strict):
    id: ReqId
    description: Text
    kind: Literal["functional", "nonfunctional"]
    acceptance: Text
    quote: Text


class Removal(Strict):
    requirement_id: ReqId
    quote: Text


class ProjectScope(Strict):
    objectives: list[Text]
    requirements: list[Requirement] = Field(max_length=120)
    deliverables: list[Text]
    exclusions: list[Text]
    constraints: list[Text]
    assumptions: list[Text]
    questions: list[Text]
    removals: list[Removal]


class Scope(ProjectScope):
    """Bound a single live response separately from an accumulated project."""
    requirements: list[Requirement] = Field(max_length=40)


# Keep local evidence out of the live provider's JSON schema. Required extension
# fields distinguish new offline documents from unmodified legacy snapshots.
class OfflineRequirement(Requirement):
    phase: Text
    confirmation: Text
    source_version: int = Field(ge=1)
    evidence: list[Text]


class OfflineScope(ProjectScope):
    requirements: list[OfflineRequirement | Requirement] = Field(max_length=120)
    future: list[Text]
    decisions: list[Text]


class Source(BaseModel):
    title: str
    url: str


class Capability(Strict):
    requirement_id: ReqId
    status: Literal["answered", "escalated"]
    answer: str
    sources: list[Source]


class WorkItem(Strict):
    id: TaskId
    description: Text
    requirements: list[ReqId] = Field(min_length=1)
    approach: Literal["configuration", "custom", "discovery"]
    low_hours: float = Field(gt=0, le=10000, allow_inf_nan=False, strict=True)
    high_hours: float = Field(gt=0, le=10000, allow_inf_nan=False, strict=True)
    dependencies: list[TaskId]
    complexity: Literal["low", "medium", "high"]
    assumptions: list[Text]

    @model_validator(mode="after")
    def ordered_range(self) -> Self:
        if self.low_hours > self.high_hours:
            raise ValueError("Low hours exceed high hours")
        return self


class ProjectEstimate(Strict):
    tasks: list[WorkItem] = Field(max_length=360)

    @model_validator(mode="after")
    def valid_dependencies(self) -> Self:
        seen = set()
        for task in self.tasks:
            if task.id in seen or not set(task.dependencies) <= seen:
                raise ValueError("Task IDs must be unique with prerequisites listed first")
            seen.add(task.id)
        return self


class Estimate(ProjectEstimate):
    tasks: list[WorkItem] = Field(max_length=120)


class Validation(Strict):
    contradictions: list[Text]
    missing_information: list[Text]
    unverified_claims: list[Text]
    quote_extra: list[ReqId]


class Proposal(Strict):
    business_summary: Text
    solution: Text
    deliverables: list[Text]
    timeline_assumptions: Text
    commercial_assumptions: list[Text]
    next_steps: list[Text]


class Changes(Strict):
    unchanged: list[ReqId]
    modified: list[ReqId]
    new: list[ReqId]
    removed: list[ReqId]


class OfflineChanges(Changes):
    details: list[str]
    deferred: list[ReqId]


class OfflineProposal(Proposal):
    sections: dict[str, list[str]]


class Document(Strict):
    scope: OfflineScope | ProjectScope
    capabilities: list[Capability]
    estimate: ProjectEstimate
    proposal: OfflineProposal | Proposal
    changes: OfflineChanges | Changes
    validation: Validation


class Review(Strict):
    revision: int = Field(ge=0)
    action: Literal["submit", "edit", "approve", "reject"]
    note: str = Field(default="", max_length=3000)
    document: Document | None = None


class MeetingAction(Strict):
    revision: int = Field(strict=True, ge=0)


class MeetingSummary(Strict):
    deleted_at: str | None = None
    mode: ProcessingMode | None = None
    id: str
    project: str
    title: str
    version: int
    revision: int
    status: Literal["received", "processing", "draft", "review", "approved", "rejected", "blocked", "failed"]
    stage: str | None
    error: str | None
    created_at: str
    updated_at: str


class HistoryItem(Strict):
    mode: ProcessingMode | None = None
    revision: int
    action: str
    at: str
    note: str


class MeetingDetail(MeetingSummary):
    transcript: Transcript
    document: Document | None
    history: list[HistoryItem]
    previous_requirements: list[OfflineRequirement | Requirement]
