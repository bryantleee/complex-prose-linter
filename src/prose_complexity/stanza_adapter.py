"""Pinned, offline, single-threaded CPU Stanza adapter."""

import hashlib
import importlib.metadata
import json
import os
import platform
import random
from importlib.resources import files
from pathlib import Path

from .records import AnalysisError, Sentence, Token, Word

PROCESSORS = {
    "tokenize": "ewt",
    "mwt": "ewt",
    "pos": "ewt_nocharlm",
    "lemma": "ewt_nocharlm",
    "depparse": "ewt_nocharlm",
}


def manifest() -> dict:
    return json.loads(files("prose_complexity").joinpath("profile.json").read_text("utf-8"))


def default_model_dir() -> Path:
    return Path(os.environ.get("PROSE_MODEL_DIR", ".models"))


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def verify_assets(directory: Path, profile: dict) -> None:
    for name, expected in profile["assets"].items():
        path = directory / name
        if not path.is_file():
            raise AnalysisError(f"unavailable model assets: missing {name}; run model provisioning")
        if digest(path) != expected:
            raise AnalysisError(f"unavailable model assets: SHA-256 mismatch for {name}")
    actual = {p.relative_to(directory).as_posix() for p in directory.rglob("*.pt")}
    if actual != {name for name in profile["assets"] if name.endswith(".pt")}:
        raise AnalysisError("unavailable model assets: unexpected model files in asset directory")


def verify_runtime(profile: dict) -> None:
    runtime = profile["runtime"]
    if (platform.python_version(), platform.system(), platform.machine()) != (
        runtime["python"],
        runtime["system"],
        runtime["machine"],
    ):
        raise AnalysisError("unsupported runtime: requires Python 3.12.14 on Linux x86_64")
    for package, version in runtime["packages"].items():
        try:
            actual = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError as exc:
            raise AnalysisError(f"unsupported runtime: missing {package}") from exc
        if actual != version:
            raise AnalysisError(f"unsupported runtime: requires {package}=={version}")


class StanzaParser:
    def __init__(self, model_dir: str | Path | None = None):
        self.directory = Path(model_dir) if model_dir is not None else default_model_dir()
        profile = manifest()
        verify_runtime(profile)
        verify_assets(self.directory, profile)
        fingerprint = hashlib.sha256(
            json.dumps(profile, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        self.runtime_profile = f"en-ewt-cpu-v1-sha256:{fingerprint}"
        self.pipeline = None

    def _load(self) -> None:
        # Set these before importing the numerical runtimes.
        for key in (
            "OMP_NUM_THREADS",
            "MKL_NUM_THREADS",
            "OPENBLAS_NUM_THREADS",
            "NUMEXPR_NUM_THREADS",
        ):
            os.environ[key] = "1"
        import numpy as np
        import stanza
        import torch

        torch.set_num_threads(1)
        if torch.get_num_interop_threads() != 1:
            try:
                torch.set_num_interop_threads(1)
            except RuntimeError as exc:
                raise AnalysisError(
                    "unsupported runtime: initialize before parallel Torch work"
                ) from exc
        torch.use_deterministic_algorithms(True)
        torch.backends.mkldnn.enabled = False
        torch.manual_seed(0)
        random.seed(0)
        np.random.seed(0)
        try:
            self.pipeline = stanza.Pipeline(
                lang="en",
                dir=str(self.directory),
                package=None,
                processors=PROCESSORS,
                use_gpu=False,
                device="cpu",
                download_method=None,
                verbose=False,
                resources_version="1.11.0",
            )
        except (OSError, ValueError, RuntimeError) as exc:
            raise AnalysisError("unavailable model assets: could not load pinned pipeline") from exc

    def parse(self, text: str) -> tuple[Sentence, ...]:
        if not text.strip():
            return ()
        if self.pipeline is None:
            self._load()
        import torch

        try:
            with torch.inference_mode():
                document = self.pipeline(text)
            sentences = []
            for parsed in document.sentences:
                tokens = []
                words = []
                for token_index, token in enumerate(parsed.tokens):
                    tokens.append(Token(token.start_char, token.end_char))
                    for word in token.words:
                        words.append(
                            Word(
                                word.id,
                                word.text,
                                word.upos,
                                word.head,
                                word.deprel,
                                token_index,
                                tuple((word.feats or "").split("|")) if word.feats else (),
                            )
                        )
                sentences.append(Sentence(tuple(tokens), tuple(words)))
            return tuple(sentences)
        except (ValueError, TypeError, AttributeError, IndexError, RuntimeError) as exc:
            raise AnalysisError(
                "invalid parse tree: parser failed to produce valid UD records"
            ) from exc
