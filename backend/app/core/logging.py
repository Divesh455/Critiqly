import json
import logging
import re
from datetime import UTC, datetime

_SECRET = re.compile(
    r"(?i)(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|bearer\s+[\w.\-]+|"
    r"(password|secret|token|api[_-]?key)\s*[=:]\s*\S+)"
)


def redact(text: str) -> str:
    return _SECRET.sub("[REDACTED]", text)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact(record.getMessage()),
        }
        if record.exc_info:
            entry["exception"] = redact(self.formatException(record.exc_info))
        return json.dumps(entry)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=level, handlers=[handler], force=True)
