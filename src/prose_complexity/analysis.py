"""Public analysis API and stable JSON serialization."""

import json
from collections.abc import Mapping
from typing import Protocol

from .config import Config
from .records import AnalysisError, Sentence, validate_document
from .rules import RULES, counted, measure


class Parser(Protocol):
    runtime_profile: str

    def parse(self, text: str) -> tuple[Sentence, ...]: ...


def serialize(result: dict) -> str:
    return (
        json.dumps(
            result, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
        + "\n"
    )


def analyze(
    text: str, config: Config | Mapping | None = None, *, parser: Parser | None = None
) -> dict:
    if not isinstance(text, str):
        raise AnalysisError("input must be Unicode text")
    try:
        text.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise AnalysisError("input must contain valid Unicode scalar values") from exc
    if config is None:
        config = Config()
    elif not isinstance(config, Config):
        config = Config.from_mapping(config)
    if parser is None:
        from .stanza_adapter import StanzaParser

        parser = StanzaParser()
    sentences = parser.parse(text) if text.strip() else ()
    validate_document(text, sentences)
    thresholds = config.thresholds()
    results = []
    for sentence in sentences:
        measurements = measure(sentence)
        metrics = {
            key: evidence.value if evidence else (None if key == "subject_predicate_gap" else 0)
            for key, evidence in measurements.items()
        }
        warnings = [
            {
                "rule": rule.id,
                "span": list(evidence.span),
                "value": evidence.value,
                "message": rule.message(evidence.value),
            }
            for rule in RULES
            if (evidence := measurements[rule.id]) is not None
            and evidence.value >= thresholds[rule.id]
        ]
        warnings.sort(key=lambda warning: (*warning["span"], warning["rule"]))
        start, end = sentence.span
        results.append(
            {
                "span": [start, end],
                "text": text[start:end],
                "word_count": sum(counted(w) for w in sentence.words),
                "metrics": metrics,
                "warnings": warnings,
            }
        )
    return {
        "schema_version": 1,
        "runtime_profile": parser.runtime_profile,
        "thresholds": thresholds,
        "sentences": results,
    }
