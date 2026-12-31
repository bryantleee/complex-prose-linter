"""Strict rule configuration, independent of parser installation."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass, make_dataclass

from .records import AnalysisError
from .rules import RULES

# One integer field per rule, so a rule's default lives only in its table entry.
Thresholds = make_dataclass(
    "Thresholds", [(rule.id, int, rule.default) for rule in RULES], frozen=True
)


@dataclass(frozen=True)
class Config(Thresholds):
    def __post_init__(self) -> None:
        for rule in RULES:
            value = getattr(self, rule.id)
            if type(value) is not int or value < rule.minimum:
                raise AnalysisError(
                    f"invalid configuration: {rule.id} must be an integer >= {rule.minimum}"
                )

    @classmethod
    def from_mapping(cls, values: Mapping) -> "Config":
        if not isinstance(values, Mapping) or set(values) - {rule.id for rule in RULES}:
            raise AnalysisError("invalid configuration: expected an object of known thresholds")
        return cls(**values)

    def thresholds(self) -> dict[str, int]:
        return asdict(self)
