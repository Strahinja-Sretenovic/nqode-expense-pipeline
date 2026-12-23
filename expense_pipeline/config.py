"""Settings read from the environment or the .env file."""

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv

DEFAULT_MODELS = "gemini-3.5-flash-lite,gemini-flash-lite-latest"


@dataclass(frozen=True)
class Settings:
    models: list[str]
    requests_per_minute: float
    api_key: str = field(repr=False)


def load_settings() -> Settings:
    load_dotenv()
    models = os.getenv("GEMINI_MODELS") or DEFAULT_MODELS
    return Settings(
        api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        models=[name.strip() for name in models.split(",") if name.strip()],
        requests_per_minute=float(os.getenv("REQUESTS_PER_MINUTE") or 12),
    )
