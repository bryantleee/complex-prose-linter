"""Strict rule configuration, independent of parser installation."""

from collections.abc import Mapping
from dataclasses import asdict, dataclass

from .records import AnalysisError
from .rules import RULE_MINIMUMS


@dataclass(frozen=True)
class Config:
    nested_clauses: int = 2
    subject_predicate_gap: int = 7
    noun_stack: int = 3
    complex_fragment: int = 12
    modifier_distance: int = 4
    modifier_chain: int = 4
    pronoun_density: int = 5
    unmarked_clause: int = 4
    long_sentence: int = 35

    def __post_init__(self) -> None:
        for key, value in asdict(self).items():
            if type(value) is not int or value < RULE_MINIMUMS[key]:
                raise AnalysisError(
                    f"invalid configuration: {key} must be an integer >= {RULE_MINIMUMS[key]}"
                )

    @classmethod
    def from_mapping(cls, values: Mapping) -> "Config":
        if not isinstance(values, Mapping) or set(values) - RULE_MINIMUMS.keys():
            raise AnalysisError("invalid configuration: expected an object of known thresholds")
        return cls(**values)

    def thresholds(self) -> dict[str, int]:
        return asdict(self)
