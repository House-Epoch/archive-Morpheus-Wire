"""Base Controller - Threading infrastructure for GUI operations.

Provides a base class for all controllers with:
- ThreadPoolExecutor for background operations
- Queue-based result passing to main thread
- Progress callback protocol for long operations
- Cancellation support

Usage:
    class MyController(BaseController):
        def do_work(self, param: str):
            self.submit(self._worker, param, callback_type="my_result")
        
        def _worker(self, param: str) -> str:
            # Long-running operation
            return f"Result: {param}"
"""

from __future__ import annotations

import queue
import threading
from concurrent.futures import ThreadPoolExecutor, Future
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Protocol, Tuple
from enum import Enum


class LogLevel(Enum):
    """Log message severity levels."""
    DEBUG = "debug"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    SUCCESS = "success"


class ProgressCallback(Protocol):
    """Protocol for progress reporting from long-running operations.
    
    Implement this protocol to receive progress updates in the GUI.
    All methods are called from background threads - use queue to update UI.
    """
    
    def on_start(self, operation: str, total_steps: int) -> None:
        """Called when an operation starts.
        
        Args:
            operation: Name/description of the operation
            total_steps: Total number of steps (0 if unknown)
        """
        ...
    
    def on_progress(self, step: int, message: str) -> None:
        """Called when progress is made.
        
        Args:
            step: Current step number (1-indexed)
            message: Description of current step
        """
        ...
    
    def on_complete(self, operation: str, success: bool, message: str = "") -> None:
        """Called when an operation completes.
        
        Args:
            operation: Name/description of the operation
            success: Whether the operation succeeded
            message: Optional completion message or error details
        """
        ...
    
    def on_log(self, message: str, level: LogLevel = LogLevel.INFO) -> None:
        """Called for log messages during operation.
        
        Args:
            message: Log message text
            level: Severity level
        """
        ...


@dataclass
class ProgressEvent:
    """Event representing a progress update."""
    event_type: str  # "start", "progress", "complete", "log"
    operation: str
    timestamp: datetime = field(default_factory=datetime.now)
    step: int = 0
    total_steps: int = 0
    message: str = ""
    success: bool = True
    level: LogLevel = LogLevel.INFO


class QueueProgressCallback:
    """Progress callback that posts events to a queue.
    
    Use this to bridge background thread progress to the main GUI thread.
    """
    
    def __init__(self, result_queue: queue.Queue, operation: str):
        self.queue = result_queue
        self.operation = operation
    
    def on_start(self, operation: str, total_steps: int) -> None:
        self.queue.put(("progress", ProgressEvent(
            event_type="start",
            operation=operation,
            total_steps=total_steps
        )))
    
    def on_progress(self, step: int, message: str) -> None:
        self.queue.put(("progress", ProgressEvent(
            event_type="progress",
            operation=self.operation,
            step=step,
            message=message
        )))
    
    def on_complete(self, operation: str, success: bool, message: str = "") -> None:
        self.queue.put(("progress", ProgressEvent(
            event_type="complete",
            operation=operation,
            success=success,
            message=message
        )))
    
    def on_log(self, message: str, level: LogLevel = LogLevel.INFO) -> None:
        self.queue.put(("progress", ProgressEvent(
            event_type="log",
            operation=self.operation,
            message=message,
            level=level
        )))


class CancellationToken:
    """Thread-safe cancellation token for long-running operations."""
    
    def __init__(self):
        self._cancelled = threading.Event()
    
    @property
    def is_cancelled(self) -> bool:
        return self._cancelled.is_set()
    
    def cancel(self) -> None:
        self._cancelled.set()
    
    def reset(self) -> None:
        self._cancelled.clear()
    
    def raise_if_cancelled(self) -> None:
        """Raise CancelledError if cancellation was requested."""
        if self.is_cancelled:
            raise CancelledError("Operation was cancelled")


class CancelledError(Exception):
    """Raised when an operation is cancelled."""
    pass


class BaseController:
    """Base class for GUI controllers with threading support.

    Provides:
    - ThreadPoolExecutor for background operations
    - Queue-based result passing to main thread
    - Cancellation token management

    Subclasses should:
    1. Call super().__init__(result_queue)
    2. Use self.submit() to run background operations
    3. Check self.result_queue in main thread for results
    """

    def __init__(self, result_queue: queue.Queue, max_workers: int = 3):
        """Initialize the controller.

        Args:
            result_queue: Queue for passing results to main thread
            max_workers: Maximum concurrent background operations
        """
        self.result_queue = result_queue
        self.executor = ThreadPoolExecutor(max_workers=max_workers)
        self._active_futures: Dict[str, Future] = {}
        self._cancellation_tokens: Dict[str, CancellationToken] = {}
        self._lock = threading.Lock()

    def submit(
        self,
        fn: Callable[..., Any],
        *args,
        callback_type: str = "generic",
        operation_id: Optional[str] = None,
        **kwargs
    ) -> Future:
        """Submit a function to run in background thread.

        Args:
            fn: Function to execute
            *args: Positional arguments for fn
            callback_type: Type identifier for result handling
            operation_id: Optional ID for cancellation (auto-generated if None)
            **kwargs: Keyword arguments for fn

        Returns:
            Future object for the operation
        """
        if operation_id is None:
            operation_id = f"{callback_type}_{datetime.now().strftime('%H%M%S%f')}"

        # Create cancellation token
        token = CancellationToken()
        with self._lock:
            self._cancellation_tokens[operation_id] = token

        # Create progress callback
        progress = QueueProgressCallback(self.result_queue, callback_type)

        # Wrap function to handle completion
        def wrapper():
            try:
                # Pass token and progress if function accepts them
                result = fn(*args, **kwargs)
                return result
            except CancelledError:
                return None
            except Exception as e:
                progress.on_log(f"Error: {e}", LogLevel.ERROR)
                raise
            finally:
                with self._lock:
                    self._active_futures.pop(operation_id, None)
                    self._cancellation_tokens.pop(operation_id, None)

        future = self.executor.submit(wrapper)

        # Store future for cancellation
        with self._lock:
            self._active_futures[operation_id] = future

        # Add callback to post result to queue
        def on_done(f: Future):
            try:
                result = f.result()
                self.result_queue.put((callback_type, {"success": True, "result": result}))
            except Exception as e:
                self.result_queue.put((callback_type, {"success": False, "error": str(e)}))

        future.add_done_callback(on_done)
        return future

    def cancel(self, operation_id: str) -> bool:
        """Request cancellation of an operation.

        Args:
            operation_id: ID of the operation to cancel

        Returns:
            True if cancellation was requested, False if operation not found
        """
        with self._lock:
            token = self._cancellation_tokens.get(operation_id)
            if token:
                token.cancel()
                return True
            return False

    def cancel_all(self) -> int:
        """Cancel all active operations.

        Returns:
            Number of operations cancelled
        """
        with self._lock:
            count = 0
            for token in self._cancellation_tokens.values():
                token.cancel()
                count += 1
            return count

    def get_cancellation_token(self, operation_id: str) -> Optional[CancellationToken]:
        """Get the cancellation token for an operation.

        Args:
            operation_id: ID of the operation

        Returns:
            CancellationToken if found, None otherwise
        """
        with self._lock:
            return self._cancellation_tokens.get(operation_id)

    def shutdown(self, wait: bool = True) -> None:
        """Shutdown the executor.

        Args:
            wait: Whether to wait for pending operations to complete
        """
        self.cancel_all()
        self.executor.shutdown(wait=wait)

    @property
    def active_operations(self) -> List[str]:
        """Get list of active operation IDs."""
        with self._lock:
            return list(self._active_futures.keys())

