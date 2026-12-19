"""Limits, allowed root and environment loading."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# --- Budgets ---
MAX_COMMITS = 8          # commits per line history
MAX_DIFF_LINES = 200     # truncate each diff
MAX_RANGE_LINES = 100    # max lines a user can ask about
INVESTIGATOR_STEPS = 4   # agent tool rounds
EXTRA_STEPS = 4          # added if the user says "dig deeper"
MAX_LLM_CALLS = 25       # hard cap per run
MAX_PARALLEL_LLM = 2     # Maximum concurrent Gemini calls
MAX_VERIFY_RETRIES = 2   # citation-check retries
MAX_BODY_CHARS = 4000    # PR / issue body truncation
GIT_LOG_TIMEOUT_S = 15   # git log -L on big files

SUBPROCESS_TIMEOUT_S = 10
HTTP_TIMEOUT_S = 10

# --- Environment ---
MODEL_NAME = os.getenv("GITARC_MODEL", "gemini-3.5-flash-lite")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN") or None


def allowed_root() -> Path:
    """Every repo path must resolve inside this folder.
    Read on every call so tests can change it with an env var."""
    raw = os.getenv("GITARC_ALLOWED_ROOT") or str(Path.home())
    return Path(raw).expanduser().resolve()


# --- GitHub clones (API requests with owner + repo) ---
MAX_CLONE_MB = int(os.getenv("GITARC_MAX_CLONE_MB", "500"))   # refuse bigger repos
CLONE_TIMEOUT_S = 180                                           # per git clone / fetch


# Where GitHub repos are cloned. Allowed even if it is outside allowed_root().
# Read on every call so tests can change it with an env var.
def clone_dir() -> Path:
    raw = os.getenv("GITARC_CLONE_DIR") or "~/.gitarc/repos"
    return Path(raw).expanduser().resolve()


CHECKPOINT_DB = Path(os.getenv("GITARC_CHECKPOINT_DB", ".gitarc_checkpoints.sqlite"))
OUTPUT_DIR = Path("output")

# --- API (FastAPI) ---
# Browser origins allowed to call the API (the React dev server). Comma separated.
CORS_ORIGINS = os.getenv("GITARC_CORS_ORIGINS", "http://localhost:5173").split(",")