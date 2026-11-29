"""Strict rule configuration, independent of parser installation."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass

from .records import AnalysisError
from .rules import RULE_IDS


@dataclass(frozen=True)
class Config:
    nested_clauses: int = 2
    subject_predicate_gap: int = 7
    noun_stack: int = 3

    def __post_init__(self) -> None:
        minimum = {"nested_clauses": 1, "subject_predicate_gap": 0, "noun_stack": 2}
        for key, value in asdict(self).items():
            if type(value) is not int or value < minimum[key]:
                raise AnalysisError(
                    f"invalid configuration: {key} must be an integer >= {minimum[key]}"
                )

    @classmethod
    def from_mapping(cls, values: Mapping) -> "Config":
        if not isinstance(values, Mapping) or set(values) - set(RULE_IDS):
            raise AnalysisError("invalid configuration: expected an object of known thresholds")
        return cls(**values)

    def thresholds(self) -> dict[str, int]:
        return asdict(self)
