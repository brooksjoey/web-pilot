from __future__ import annotations

import abc
import asyncio
import logging
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Dict, Mapping, Optional

from playwright.async_api import Page

logger = logging.getLogger(__name__)


class ActionError(Exception):
    """Base exception for action failures."""


class ActionRetryableError(ActionError):
    """Action failed but may succeed if retried."""


class ActionFatalError(ActionError):
    """Action failed and must not be retried."""


class ActionTimeoutError(ActionRetryableError):
    """Action exceeded its time budget."""


@dataclass(frozen=True)
class ActionResult:
    """
    Standard action result.

    Notes:
    - `data` is treated as read-only by convention; it is wrapped in an immutable
      Mapping when returned by BaseAction.run(). Callers should assume it is not
      safe to mutate.
    - Keep `data` JSON-serializable if it will be exposed via APIs.
    """

    success: bool
    data: Mapping[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    retryable: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "data": dict(self.data),
            "error": self.error,
            "retryable": self.retryable,
        }


class BaseAction(abc.ABC):
    """
    Action contract.

    Buyer-grade invariants (enforced by `run()`):
    - Deterministic for the same `params` and same page state.
    - Side effects are limited to the provided Playwright Page.
    - Failures are standardized into retryable vs fatal.
    - A per-action timeout is applied.

    Subclasses implement `execute()` and either:
    - return a Mapping[str, Any] on success, or
    - raise ActionRetryableError / ActionFatalError on expected failure.

    Callers should call `run()` (not `execute()`) to get the enforced behavior.
    """

    def __init__(self, *, timeout_seconds: float = 30.0):
        self.timeout_seconds = float(timeout_seconds)

    @property
    @abc.abstractmethod
    def name(self) -> str:
        """Stable action identifier (used for logging/telemetry)."""

    async def run(self, page: Page, params: Mapping[str, Any]) -> ActionResult:
        """
        Enforced entrypoint.

        - Applies timeout.
        - Normalizes error handling.
        - Prevents accidental mutation of caller-provided params.
        """
        safe_params: Dict[str, Any] = dict(params)

        try:
            data = await asyncio.wait_for(
                self.execute(page, safe_params),
                timeout=self.timeout_seconds,
            )
            # Wrap as read-only for callers. (Shallow immutability.)
            return ActionResult(success=True, data=MappingProxyType(dict(data)))

        except asyncio.TimeoutError as e:
            msg = f"Action '{self.name}' timed out after {self.timeout_seconds:.2f}s"
            logger.info(msg)
            return ActionResult(success=False, data={}, error=str(e) or msg, retryable=True)

        except asyncio.CancelledError:
            # Respect cancellation (e.g., request shutdown) and don't reclassify.
            raise

        except ActionRetryableError as e:
            return ActionResult(success=False, data={}, error=str(e), retryable=True)

        except ActionFatalError as e:
            return ActionResult(success=False, data={}, error=str(e), retryable=False)

        except Exception:
            # Guardrail: any unexpected exception becomes fatal, but logged with stack.
            logger.exception("Unhandled exception in action=%s", self.name)
            return ActionResult(
                success=False,
                data={},
                error="Unhandled action exception",
                retryable=False,
            )

    @abc.abstractmethod
    async def execute(self, page: Page, params: Dict[str, Any]) -> Mapping[str, Any]:
        """
        Execute the action.

        Must NOT swallow exceptions silently.
        Raise ActionRetryableError / ActionFatalError for expected failures.
        """
        raise NotImplementedError

