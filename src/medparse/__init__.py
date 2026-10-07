# SPDX-License-Identifier: Apache-2.0
"""medparse: local parsing of clinical documents for analytics and ML."""

from medparse._version import __version__
from medparse.about import DISCLAIMER
from medparse.parse import parse, parse_text
from medparse.types import ParsedDocument

__all__ = [
    "DISCLAIMER",
    "ParsedDocument",
    "__version__",
    "parse",
    "parse_text",
]
