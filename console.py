"""Shared terminal styling for user-facing messages."""

CYAN = "\033[1;36m"
RESET = "\033[0m"


def cyan(message: str) -> str:
    """Return a message styled with the project's cyan terminal color."""
    return f"{CYAN}{message}{RESET}"
