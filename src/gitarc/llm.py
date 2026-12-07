"""Chat model factory (lazy, swappable for tests)."""

# Lets us write modern type hints without Python running them.
from __future__ import annotations

# Any: the model's type, so a real Gemini model or a fake test model both fit.
from typing import Any

# config: our settings (which model name to use, from GITARC_MODEL).
from gitarc import config

# The one shared model. Stays None until someone first asks for it.
_model: Any = None


# 1. What it does: returns the chat model, creating it the first time it's needed.
# Why we need it: every node shares one model, and importing gitarc doesn't need
#                 an API key or the Gemini library until a model is actually used.
# How it works: if no model yet -> import Gemini (only now) -> build it with our
#               settings -> keep it in _model -> return the same one every time after.
def get_model() -> Any:
    global _model
    if _model is None:
        # Imported here, not at the top, so tests that use a fake model never load it.
        from langchain_google_genai import ChatGoogleGenerativeAI

        _model = ChatGoogleGenerativeAI(
            model=config.MODEL_NAME,
            temperature=0,     # same input -> (nearly) same output
            max_retries=4,     # backs off on free-tier 429s
            timeout=60,        # give up on one call after 60 seconds
        )
    return _model


# 2. What it does: replaces the shared model with one you pass in.
# Why we need it: tests swap in a fake model (no network, no cost, fixed answers),
#                 and later we could plug in another provider without changing nodes.
# How it works: overwrite _model, so the next get_model() returns this one.
def set_model(model: Any) -> None:
    """Override the model (tests, or another provider)."""
    global _model
    _model = model
