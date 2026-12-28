"""Контракти даних між агентами: кожен агент повертає JSON за схемою."""

from typing import Literal

from pydantic import BaseModel, Field


class EventField(BaseModel):
    name: str = Field(description="Payload field name in camelCase")
    type: Literal[
        "string", "integer", "number", "boolean", "uuid", "date-time", "array", "object"
    ]
    required: bool
    personal_data: bool = Field(
        description="True if the value identifies a person: email, phone, name, IP address"
    )
    description: str = Field(description="What the value means, one short sentence")
    example: str = Field(
        description="Fictional example value as text; valid JSON for array and object"
    )


class EventContract(BaseModel):
    event_name: str = Field(
        description="Fact in the past tense, lowercase, dot-separated: page.viewed"
    )
    producer: str = Field(description="Service that publishes the event")
    consumers: list[str] = Field(
        description="Services that read the event, with purpose"
    )
    fields: list[EventField] = Field(
        description="All payload fields, envelope included"
    )
    queue_type: Literal["stream", "super-stream", "quorum"]
    ordering_key: str = Field(
        description="Payload field that scopes ordering; empty string if order is irrelevant"
    )
    retention: str = Field(
        description="x-max-age such as 8D for stream and super-stream; empty for quorum"
    )
    dead_letter_exchange: str = Field(
        description="Exchange name for quorum; empty for stream and super-stream"
    )
    rationale: str = Field(
        description="Why this queue type, ordering key and retention, 2-4 sentences"
    )
    assumptions: list[str] = Field(
        description="Facts and numbers that are absent from the request"
    )


class ConsumerReview(BaseModel):
    usability: int = Field(
        ge=1,
        le=5,
        description="1 = consumers cannot work with it, 5 = nothing is missing",
    )
    missing_data: list[str] = Field(
        description="Data that a named consumer needs but the payload does not carry"
    )
    evolution: list[str] = Field(
        description="Likely schema changes, each marked compatible or breaking, with the reason"
    )


class Risk(BaseModel):
    category: Literal[
        "loss",
        "duplicates",
        "ordering",
        "late events",
        "poison messages",
        "storage",
        "personal data",
    ]
    severity: Literal["high", "medium", "low"]
    description: str
    mitigation: str = Field(
        description="Concrete change in the contract or a consumer rule"
    )


class ReliabilityReview(BaseModel):
    risks: list[Risk] = Field(description="Delivery and privacy risks of this contract")


class Verdict(BaseModel):
    decision: Literal["APPROVE", "REVISE"]
    comments: list[str] = Field(description="Specific changes the designer must make")
