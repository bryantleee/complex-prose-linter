"""Explicit network-enabled setup; analysis never downloads model assets."""

import argparse
import sys
from pathlib import Path

from .records import AnalysisError
from .stanza_adapter import PROCESSORS, default_model_dir, manifest, verify_assets, verify_runtime


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=default_model_dir())
    args = parser.parse_args()
    try:
        profile = manifest()
        verify_runtime(profile)
        try:
            verify_assets(args.model_dir, profile)
        except AnalysisError:
            import stanza

            stanza.download(
                "en",
                model_dir=str(args.model_dir),
                package=None,
                processors=PROCESSORS,
                resources_version="1.11.0",
                verbose=False,
            )
            verify_assets(args.model_dir, profile)
    except (AnalysisError, OSError) as exc:
        print(f"provision: {exc}", file=sys.stderr)
        return 2
    print("Pinned English assets verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
