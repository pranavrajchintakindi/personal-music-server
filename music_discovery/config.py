"""Load selected project settings from the private project .env file."""

import os
from pathlib import Path


PROJECT_ENV_KEYS = {
    "OLLAMA_BASE_URL",
    "OLLAMA_MODEL",
    "SEARXNG_URL",
    "ACOUSTID_APP_KEY",
    "ACOUSTID_USER_KEY",
}


def load_project_env(env_path=None):
    """Load allowlisted settings without replacing process environment values."""
    path = Path(env_path) if env_path is not None else (
        Path(__file__).resolve().parent.parent / ".env"
    )
    if not path.is_file():
        return False

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        if name not in PROJECT_ENV_KEYS:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        os.environ.setdefault(name, value)
    return True
