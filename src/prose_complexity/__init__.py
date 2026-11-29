"""Local English prose complexity analysis."""

from .analysis import analyze
from .config import Config
from .records import AnalysisError

__all__ = ["AnalysisError", "Config", "analyze"]
