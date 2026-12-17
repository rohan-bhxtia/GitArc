"""Chat model factory (lazy, swappable for tests)."""

from __future__ import annotations
from typing import Any
from gitarc import config

# The one shared model. Stays None until someone first asks for it.
_model: Any = None


def get_model() -> Any:
    global _model
    if _model is None:
        from langchain_google_genai import ChatGoogleGenerativeAI
        _model = ChatGoogleGenerativeAI(
            model=config.MODEL_NAME,
            temperature=0,     # same input -> (nearly) same output
            max_retries=4,     # backs off on free-tier 429s
            timeout=60,        # give up on one call after 60 seconds
        )
    return _model

#we can call any model from thsi function ( fake/real )
def set_model(model: Any) -> None:
    """Override the model (tests, or another provider)."""
    global _model
    _model = model
