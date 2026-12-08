"""Settings, read from the environment and from a git-ignored .env file in this folder."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    # The shared pool: Supabase's Session pooler string. Empty = the local SQLite file below (tests, offline runs).
    database_url: str = os.getenv("DATABASE_URL", "").strip()
    db_path: Path = ROOT / os.getenv("DB_PATH", "data/memex.sqlite")
    usage_log: Path = ROOT / "data" / "llm_usage.jsonl"
    redirect_cache: Path = ROOT / "data" / "cache" / "redirects.sqlite"
    model_cache: Path = ROOT / "data" / "models"  # the local embedding model (embeddings.py), downloaded on first use
    # Grading runs `claude -p` on the owner's Claude subscription. Empty = auto-detect.
    claude_bin: str = os.getenv("CLAUDE_BIN", "")
    grade_model: str = os.getenv("GRADE_MODEL", "claude-haiku-5-5")  # chosen by the model eval (evals/README.md)
    # SEC asks automated clients to declare a contact in the User-Agent. Set in .env (gitignored); never hard-code.
    sec_contact: str = os.getenv("SEC_CONTACT", "")


settings = Settings()


def database_url_problem(url: str) -> str | None:
    """What is wrong with a DATABASE_URL, in words that never repeat the value (it holds the password, and the daily
    job's log is public). None when it looks like a connection string."""
    if not url or url.startswith(("postgresql://", "postgres://")):
        return None
    if url.upper().startswith("DATABASE_URL"):
        return "it starts with the variable's name: keep only the part from postgresql:// on"
    return "it should be the connection string alone, starting with postgresql://"
