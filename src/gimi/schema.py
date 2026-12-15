"""The shapes of data that cross the API boundary.

Everything a caller sends or receives is defined here, in one file, so the
API contract can be read without reading the rest of the code.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class Verdict(StrEnum):
    """What the caller should do with the page.

    PASS   use it.
    FLAG   use the cleaned text, and keep the warning.
    HOLD   do not trade on it until a person or a second source confirms it.
    BLOCK  drop it.
    """

    PASS = "PASS"  # noqa: S105 - a verdict name, not a password
    FLAG = "FLAG"
    HOLD = "HOLD"
    BLOCK = "BLOCK"


class Finding(BaseModel):
    """One thing a detector noticed."""

    detector: str = Field(description="Which detector produced this.")
    code: str = Field(description="Stable reason code, e.g. INJ_OVERRIDE.")
    score: float = Field(ge=0, le=1, description="How strongly this alone suggests an attack.")
    location: str = Field(description="Where it was found: visible, hidden, comment, ...")
    message: str = Field(description="One plain sentence for a person.")
    evidence: str = Field(default="", description="A short excerpt, at most 200 characters.")


class Source(BaseModel):
    url: str | None = None
    domain: str | None = None
    registrable_domain: str | None = None
    trust_tier: Literal["trusted", "known", "unknown", "denied", "none"] = "none"
    https: bool | None = None
    c2pa: Literal["not_checked"] = "not_checked"


class Timings(BaseModel):
    total: float
    fetch: float = 0.0
    extract: float = 0.0
    detect: float = 0.0


class ScanRequest(BaseModel):
    url: str | None = Field(
        default=None,
        max_length=2048,
        description="Where the content came from. Used for the domain checks.",
    )
    html: str | None = Field(default=None, description="Raw HTML of the page.")
    text: str | None = Field(default=None, description="Plain text, when there is no HTML.")
    return_clean_text: bool = Field(
        default=True, description="Return the visible text with hidden and injected parts removed."
    )

    @model_validator(mode="after")
    def _need_something(self) -> ScanRequest:
        if not (self.url or self.html or self.text):
            raise ValueError("send at least one of: url, html, text")
        if self.html and self.text:
            raise ValueError("send html or text, not both")
        return self


class ScanResponse(BaseModel):
    id: str
    verdict: Verdict
    risk: float = Field(ge=0, le=1)
    reasons: list[str]
    findings: list[Finding]
    claims: list[str] = Field(description="Market-moving claim types found in the text.")
    source: Source
    clean_text: str | None = None
    latency_ms: Timings
    engine_version: str
    policy_version: str


class KeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    role: Literal["user", "admin"] = "user"
    rate_per_min: int | None = Field(default=None, ge=1, le=100_000)


class AccessRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    firm: str = Field(default="", max_length=120)
    note: str = Field(default="", max_length=1000)
