"""Schemas for what the readers produce and what gets written to outputs/."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Item(Strict):
    """One requested line as extracted, before matching."""
    as_written: str = Field(min_length=1)
    description: str
    quantity: int | float | None
    unit: str | None
    flags: list[str] = []
    notes: list[str] = []


class Line(Strict):
    line: int = Field(ge=1)
    as_written: str = Field(min_length=1)
    quantity: int | float | None = Field(gt=0)
    unit: str | None
    ridgeline_part_number: str | None = Field(pattern=r"^RL\d{6}$")
    match_method: Literal["ridgeline_part_number", "cross_reference", "description", "llm"] | None
    confidence: float = Field(ge=0, le=1)
    needs_review: bool
    flags: list[str]
    note: str | None

    @model_validator(mode="after")
    def unmatched_lines_go_to_a_person(self):
        if self.ridgeline_part_number is None and not self.needs_review:
            raise ValueError("a line without a part number must need review")
        return self


class Result(Strict):
    rfq_id: str
    customer_id: str | None
    customer_name: str | None
    lines: list[Line] = Field(min_length=1)
    non_item_rows: list[str]

    @model_validator(mode="after")
    def lines_are_numbered_in_order(self):
        if [x.line for x in self.lines] != list(range(1, len(self.lines) + 1)):
            raise ValueError("line numbers must run 1, 2, 3...")
        return self
