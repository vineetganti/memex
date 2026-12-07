"""Settings, read from the environment and from a git-ignored .env file in this folder."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    db_path: Path = ROOT / os.getenv("DB_PATH", "data/memex.sqlite")
    usage_log: Path = ROOT / "data" / "llm_usage.jsonl"
    redirect_cache: Path = ROOT / "data" / "cache" / "redirects.sqlite"
    # Grading runs `claude -p` on the owner's Claude subscription. Empty = auto-detect.
    claude_bin: str = os.getenv("CLAUDE_BIN", "")
    triage_model: str = os.getenv("TRIAGE_MODEL", "sonnet")
    # SEC asks automated clients to declare a contact in the User-Agent. Set in .env (gitignored); never hard-code.
    sec_contact: str = os.getenv("SEC_CONTACT", "")


settings = Settings()
