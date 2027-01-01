"""Adapter protocol and normalized result container."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import ValidationError


@dataclass(frozen=True, slots=True)
class NormalizationResult:
    records: list[Mapping[str, Any]]
    rejection_reasons: Mapping[str, int] = field(default_factory=dict)

    @property
    def rejected(self) -> int:
        return sum(self.rejection_reasons.values())


def rejection_reason(error: Exception) -> str:
    """Name why one record was rejected, without repeating untrusted source values.

    A record with several bad fields counts once, under the first field in contract order,
    so the counts by reason always add up to the number of rejected records.
    """
    if not isinstance(error, ValidationError):
        return "malformed_record"
    first = error.errors(include_url=False, include_context=False)[0]
    column = str(first["loc"][0]) if first["loc"] else "record"
    return f"{column}_null" if first["input"] is None else f"{column}_invalid"


class SourceAdapter(Protocol):
    source_slug: str
    dataset_slug: str
    source_name: str
    dataset_name: str
    description: str
    base_url: str

    async def fetch(self) -> dict[str, Any]: ...

    def normalize(self, payload: Mapping[str, Any]) -> NormalizationResult: ...
