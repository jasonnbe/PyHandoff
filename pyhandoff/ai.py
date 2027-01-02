"""Optional interface for PST1-Sol and other local reviewers.

Only an explicit call passes the existing --json report to the supplied
provider. Reports can contain paths and diagnostics. No source files are
read by this adapter. Advice stays separate from static inspection results.
"""

from dataclasses import dataclass
from typing import Protocol

from .json_reporter import json_report


@dataclass(frozen=True)
class Review:
    summary: str
    suggestions: tuple[str, ...] = ()
    advisory: dict | None = None


class LocalReviewer(Protocol):
    """Local reviewers implement this method."""

    def review(self, report_json: str, *, language: str) -> Review:
        """Return advice in the requested language for a versioned JSON report."""
        ...


def review_report(
    provider: LocalReviewer, report: dict, *, elapsed: float, language: str
) -> Review:
    """Review a build_report result on demand, without sharing mutable scan data."""
    return provider.review(json_report(report, elapsed), language=language)
