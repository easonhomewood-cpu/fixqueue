"""
config.py — Configuration & secrets (loaded ONLY from environment variables).

How it works:
  1. python-dotenv reads the local .env file (which is git-ignored) and copies
     each line into os.environ.
  2. This Config class pulls values out of os.environ.
  3. app.py calls app.config.from_object(Config) so every route can use them.

Why: secrets never live in source code, so pushing to GitHub can't leak them,
and the same code runs on a laptop or a server just by changing env vars.
"""
import os

from dotenv import load_dotenv

load_dotenv()  # reads .env in the project root, if present


class Config:
    # --- Required secrets -------------------------------------------------
    SECRET_KEY = os.environ.get("SECRET_KEY")          # signs session cookies / flash messages
    OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")  # class AI key

    # --- AI settings ------------------------------------------------------
    OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-5.4-nano")
    OPENAI_BASE_URL = os.environ.get("OPENAI_BASE_URL") or None  # optional (class proxy, etc.)
    AI_TIMEOUT_SECONDS = float(os.environ.get("AI_TIMEOUT_SECONDS", "20"))

    # --- Weather integration (Open-Meteo, third-party, non-AI) ------------
    WEATHER_API_URL = os.environ.get("WEATHER_API_URL", "https://api.open-meteo.com/v1/forecast")
    FREEZE_THRESHOLD_F = float(os.environ.get("FREEZE_THRESHOLD_F", "32"))

    # --- Data tier --------------------------------------------------------
    DATABASE_PATH = os.environ.get("DATABASE_PATH", "fixqueue.db")


def validate_config(config: Config) -> None:
    """Fail fast with a clear message if a required secret is missing."""
    if not config.SECRET_KEY:
        raise RuntimeError(
            "SECRET_KEY is not set. Copy .env.example to .env and fill in the values."
        )
