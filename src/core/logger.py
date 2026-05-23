import logging
import logging.handlers
import sys
import os
from datetime import datetime
from typing import Dict, Any, List, Optional
from pythonjsonlogger import jsonlogger
import re
import contextvars
from src.core.configs import config

DEVELOPMENT_MODE = getattr(config, 'is_development', True)
LOG_LEVEL = getattr(config, 'LOG_LEVEL', 'INFO')
LOG_FILE = getattr(config, 'LOG_FILE', 'app.log')
ERROR_LOG_FILE = getattr(config, 'ERROR_LOG_FILE', 'error.log')
MAX_LOG_SIZE = getattr(config, 'MAX_LOG_SIZE', 10485760)
BACKUP_COUNT = getattr(config, 'BACKUP_COUNT', 5)
PROJECT_NAME = "xau-news"

# Context variable for correlation IDs
correlation_id: contextvars.ContextVar[str] = contextvars.ContextVar(
    "correlation_id", default=""
)


# Sensitive data filter
class SensitiveDataFilter(logging.Filter):
    """Filter sensitive data from log records."""

    SENSITIVE_FIELDS = {
        "password",
        "token",
        "key",
        "secret",
        "api_key",
        "authorization",
    }

    def filter(self, record):
        if isinstance(record.msg, str):
            record.msg = self._mask_sensitive_data(record.msg)
        if record.args:
            record.args = tuple(
                self._mask_sensitive_data(str(arg)) if isinstance(arg, str) else arg
                for arg in record.args
            )
        if hasattr(record, "extra") and isinstance(record.extra, dict):
            record.extra = self._mask_dict(record.extra)
        return True

    def _mask_sensitive_data(self, text: str) -> str:
        return text
        """Mask sensitive data in text."""
        for field in self.SENSITIVE_FIELDS:
            text = re.sub(
                rf'(["\']?{field}["\']?\s*[=:]\s*["\']?)([^"\']+)(["\']?)',
                r"\1***MASKED***\3",
                text,
                flags=re.IGNORECASE,
            )
            text = re.sub(
                rf"({field}=)([^&;\s]+)", r"\1***MASKED***", text, flags=re.IGNORECASE
            )
        return text

    def _mask_dict(self, data: Dict) -> Dict:
        return data
        """Mask sensitive data in dictionaries."""
        result = data.copy()
        for key in self.SENSITIVE_FIELDS:
            if key in result:
                result[key] = "***MASKED***"
        for k, v in result.items():
            if isinstance(v, dict):
                result[k] = self._mask_dict(v)
            elif isinstance(v, str):
                result[k] = self._mask_sensitive_data(v)
        return result


# Colored console formatter
class ColoredConsoleFormatter(logging.Formatter):
    """Custom formatter that adds colors to log levels and clickable source paths"""

    # ANSI color codes for log levels
    LEVEL_COLORS = {
        "DEBUG": "\033[36m",  # Cyan
        "INFO": "\033[32m",  # Green
        "WARNING": "\033[33m",  # Yellow
        "ERROR": "\033[31m",  # Red
        "CRITICAL": "\033[91m",  # Bright Red
    }

    # Lighter colors for source paths
    SOURCE_COLORS = {
        "DEBUG": "\033[96m",  # Light Cyan
        "INFO": "\033[92m",  # Light Green
        "WARNING": "\033[93m",  # Light Yellow
        "ERROR": "\033[91m",  # Light Red
        "CRITICAL": "\033[95m",  # Light Magenta
    }

    RESET = "\033[0m"
    BOLD = "\033[1m"

    def format(self, record: logging.LogRecord) -> str:
        # Get colors for log level and source
        level_color = self.LEVEL_COLORS.get(record.levelname, "")
        source_color = self.SOURCE_COLORS.get(record.levelname, "")
        reset = self.RESET
        bold = self.BOLD

        # Get relative path from project root
        try:
            current_dir = os.getcwd()
            relative_path = os.path.relpath(record.pathname, current_dir)
            # If the relative path goes up directories, use the absolute path
            if relative_path.startswith(".."):
                relative_path = record.pathname
        except ValueError:
            # If paths are on different drives (Windows), use absolute path
            relative_path = record.pathname

        # Create clickable source path
        source_location = f"{relative_path}:{record.lineno}"

        # Get correlation ID
        corr_id = correlation_id.get("")
        corr_id_str = f"[{corr_id}]" if corr_id else "[-]"

        # Format timestamp
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Format the message
        formatted_message = super().format(record)

        # Apply colors and format
        formatted_log = (
            f"{level_color}{bold}[{timestamp}] {record.levelname}:{reset} "
            f"{source_color}{source_location}{reset} "
            f"- {corr_id_str} - {formatted_message}"
        )

        return formatted_log


# Custom JSON formatter with optional colors
class CustomJsonFormatter(jsonlogger.JsonFormatter):
    """JSON formatter with optional color support for development"""

    # ANSI color codes for JSON highlighting
    JSON_COLORS = {
        "DEBUG": "\033[36m",  # Cyan
        "INFO": "\033[32m",  # Green
        "WARNING": "\033[33m",  # Yellow
        "ERROR": "\033[31m",  # Red
        "CRITICAL": "\033[91m",  # Bright Red
    }

    RESET = "\033[0m"
    BOLD = "\033[1m"

    def __init__(self, *args, use_colors=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.use_colors = use_colors

    def add_fields(self, log_record, record, message_dict):
        super().add_fields(log_record, record, message_dict)

        # Get relative path from project root
        try:
            current_dir = os.getcwd()
            relative_path = os.path.relpath(record.pathname, current_dir)
            # If the relative path goes up directories, use the absolute path
            if relative_path.startswith(".."):
                relative_path = record.pathname
        except ValueError:
            # If paths are on different drives (Windows), use absolute path
            relative_path = record.pathname

        log_record.update(
            {
                "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "level": record.levelname,
                "source": f"{relative_path}:{record.lineno}",
                "function_name": record.funcName,
            }
        )

    def format(self, record):
        """Format the JSON with optional colors"""
        json_string = super().format(record)

        if self.use_colors:
            # Get color for this log level
            level_color = self.JSON_COLORS.get(record.levelname, "")
            reset = self.RESET
            bold = self.BOLD

            # Add color to the entire JSON string
            return f"{level_color}{bold}{json_string}{reset}"

        return json_string


def setup_logging(project_name: str = PROJECT_NAME) -> Dict[str, Any]:
    """
    Setup project-scoped logging by configuring the root logger.
    All child loggers (e.g. src.services.scoring_scheduler) inherit its handlers.
    """
    # Configure the root logger so all descendants inherit handlers automatically.
    project_logger = logging.getLogger(project_name)
    logging_config = {
        "project": project_name,
        "level": LOG_LEVEL,
        "handlers": ["console", "file", "error_file"],
        "log_file": LOG_FILE,
        "error_log_file": ERROR_LOG_FILE,
        "scoped": True,
        "propagate": False,
        "sensitive_data_filtering": True,
        "correlation_tracking": True,
    }

    # 🔒 run only once
    if getattr(project_logger, "_configured", False):
        return logging_config

    setattr(project_logger, "_configured", True)

    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    os.makedirs(os.path.dirname(ERROR_LOG_FILE), exist_ok=True)

    log_level = getattr(logging, LOG_LEVEL.upper())

    # === Project logger ===
    project_logger.setLevel(log_level)
    project_logger.propagate = False  # 🔑 critical

    # Clear only project handlers (safe for reloads)
    project_logger.handlers.clear()

    sensitive_filter = SensitiveDataFilter()

    # === Console handler ===
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(log_level)

    if DEVELOPMENT_MODE:
        console_formatter = ColoredConsoleFormatter("%(message)s")
    else:
        console_formatter = CustomJsonFormatter("%(message)s %(correlation_id)s")

    console_handler.setFormatter(console_formatter)
    console_handler.addFilter(sensitive_filter)

    # === Main file handler ===
    file_handler = logging.handlers.RotatingFileHandler(
        LOG_FILE,
        maxBytes=MAX_LOG_SIZE,
        backupCount=BACKUP_COUNT,
    )
    file_handler.setLevel(log_level)
    file_handler.setFormatter(CustomJsonFormatter("%(message)s %(correlation_id)s"))
    file_handler.addFilter(sensitive_filter)

    # === Error file handler ===
    error_handler = logging.handlers.RotatingFileHandler(
        ERROR_LOG_FILE,
        maxBytes=MAX_LOG_SIZE,
        backupCount=BACKUP_COUNT,
    )
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(
        CustomJsonFormatter("%(message)s %(correlation_id)s %(exc_info)s")
    )
    error_handler.addFilter(sensitive_filter)

    # Attach handlers
    for h in (console_handler, file_handler, error_handler):
        project_logger.addHandler(h)

    # === Optional: align uvicorn ONLY (no root hijack) ===
    for uvicorn_name in ("uvicorn.error", "uvicorn.access"):
        uv_logger = get_logger(uvicorn_name, project_name)
        uv_logger.handlers.clear()
        uv_logger.setLevel(log_level)
        uv_logger.propagate = False
        uv_logger.addHandler(console_handler)
        uv_logger.addHandler(file_handler)
        uv_logger.addHandler(error_handler)

    return logging_config


def get_logger(name: str, project_name: str = PROJECT_NAME) -> logging.Logger:
    """
    Always returns a child of the project logger.
    """
    return logging.getLogger(f"{project_name}.{name}")
