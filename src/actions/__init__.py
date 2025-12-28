"""
Action system for Web Pilot.

This package defines the core Action contract used by browser automation and
workflow orchestration code. Actions should be small, deterministic units of
work that operate only on the provided Playwright Page.
"""

from .base_action import (  # noqa: F401
    ActionError,
    ActionFatalError,
    ActionResult,
    ActionRetryableError,
    ActionTimeoutError,
    BaseAction,
)

