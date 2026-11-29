"""Identify capture geometry and the work still eligible to update an overlay."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


CaptureScope = Literal["region", "whole"]
CaptureKind = Literal["window", "monitor"]
CaptureStatus = Literal["ready", "paused", "expired"]
Mode = Literal["one_shot", "live"]
Rect = tuple[int, int, int, int]


@dataclass(frozen=True)
class CaptureSource:
    source_id: str
    kind: CaptureKind
    label: str
    bounds: Rect
    status: CaptureStatus = "ready"
    geometry_revision: int = 0
    app_id: str = ""


@dataclass(frozen=True)
class NormalizedRegion:
    left: float
    top: float
    right: float
    bottom: float

    def __post_init__(self) -> None:
        if not (0 <= self.left < self.right <= 1 and 0 <= self.top < self.bottom <= 1):
            raise ValueError("The selected region must be inside the capture source")

    def pixels(self, width: int, height: int) -> Rect:
        left, top = min(width - 1, round(self.left * width)), min(height - 1, round(self.top * height))
        right = max(left + 1, round(self.right * width))
        bottom = max(top + 1, round(self.bottom * height))
        return left, top, right - left, bottom - top


@dataclass(frozen=True)
class WorkTicket:
    job_id: int
    session_id: int
    revision: int
    source_id: str
    geometry_revision: int
    provider: str
    provider_version: str


@dataclass
class ScreenSession:
    session_id: int
    source_id: str
    scope: CaptureScope
    mode: Mode
    profile: str
    ocr: str
    provider: str
    provider_version: str
    revision: int = 0
    geometry_revision: int = 0
    status: str = "ready"

    def invalidate(self, *, status: str) -> None:
        self.revision += 1
        self.status = status

    def issue(self, job_id: int) -> WorkTicket:
        return WorkTicket(
            job_id, self.session_id, self.revision, self.source_id,
            self.geometry_revision, self.provider, self.provider_version,
        )

    def accepts(self, ticket: WorkTicket, active_job_id: int) -> bool:
        return ticket == self.issue(active_job_id)
