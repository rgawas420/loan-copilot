"""One questionnaire question, shared by the general questionnaire and the dedicated car-loan intake."""
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

YND = ["Yes", "No", "Do Not Know"]


@dataclass
class Q:
    key: str
    text: str
    options: Optional[List[str]] = None
    when: Optional[Callable[[Dict[str, Any]], bool]] = None
    section: Optional[str] = None        # case-sheet group (car intake)
    label: Optional[str] = None          # case-sheet label; default: the key in words
    kind: Optional[str] = None           # answer type when the key alone does not tell it


def Qs(pairs, when=None):
    """Build questions from (key, text[, options]) tuples sharing one condition."""
    out = []
    for p in pairs:
        key, text = p[0], p[1]
        opts = p[2] if len(p) > 2 else None
        out.append(Q(key, text, opts, when))
    return out
