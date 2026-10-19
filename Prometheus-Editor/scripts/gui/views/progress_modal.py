"""Progress Modal - Full-screen progress dialog for long-running operations.

Shows a modal dialog with:
- Title and description
- Progress bar
- Scrollable log output (with debouncing to prevent scroll spam)
- Cancel button
"""

from __future__ import annotations

import threading
from typing import Callable, List

import customtkinter as ctk


class ProgressModal(ctk.CTkToplevel):
    """Full-screen modal for showing operation progress."""

    # Messages to filter out (repetitive/noisy)
    FILTER_PATTERNS = [
        "LOG: LOG:",  # Double-wrapped log messages
        "LOG: PROGRESS:",  # Progress wrapped in log
    ]

    # Important patterns to always show (reasoning, phases, results)
    IMPORTANT_PATTERNS = [
        "🔍", "📋", "⚖️", "⚡", "🪞", "💭",  # Reasoning icons
        "▶", "✓", "❌", "⚠️",  # Status icons
        "PHASE", "ANALYSIS", "PLANNING", "DECISION",  # Reasoning types
        "Confidence:", "→",  # Reasoning output
        "═", "─", "┌", "└", "│",  # Box drawing for formatted output
    ]

    # Minimum time between UI updates (ms) - 5 seconds for readable output
    UPDATE_INTERVAL_MS = 5000

    def __init__(self, parent, title: str, description: str = "",
                 on_cancel: Callable = None, on_close: Callable = None):
        super().__init__(parent)

        self.on_cancel_callback = on_cancel
        self.on_close_callback = on_close
        self.cancelled = threading.Event()

        # Log buffering for debouncing
        self._log_buffer: List[str] = []
        self._log_lock = threading.Lock()
        self._last_update_time = 0
        self._update_scheduled = False
        self._last_message = ""  # Track last message to avoid duplicates

        # Window setup - larger modal
        self.title(title)
        self.geometry("700x500")
        self.resizable(True, True)
        self.transient(parent)
        self.grab_set()

        # Center on parent
        self.update_idletasks()
        x = parent.winfo_x() + (parent.winfo_width() - 700) // 2
        y = parent.winfo_y() + (parent.winfo_height() - 500) // 2
        self.geometry(f"+{x}+{y}")

        self._create_ui(title, description)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _create_ui(self, title: str, description: str) -> None:
        """Create the modal UI."""
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=20, pady=(20, 10))

        title_label = ctk.CTkLabel(
            header, text=title,
            font=ctk.CTkFont(size=20, weight="bold")
        )
        title_label.pack(anchor="w")

        if description:
            desc_label = ctk.CTkLabel(
                header, text=description,
                text_color="gray", font=ctk.CTkFont(size=12)
            )
            desc_label.pack(anchor="w", pady=(5, 0))

        # Progress section
        progress_frame = ctk.CTkFrame(self, fg_color="transparent")
        progress_frame.grid(row=0, column=0, sticky="ew", padx=20, pady=(80, 10))
        progress_frame.grid_columnconfigure(0, weight=1)

        self.progress_bar = ctk.CTkProgressBar(progress_frame, height=20)
        self.progress_bar.grid(row=0, column=0, sticky="ew", pady=5)
        self.progress_bar.set(0)

        self.status_label = ctk.CTkLabel(
            progress_frame, text="Starting...",
            text_color="gray", font=ctk.CTkFont(size=12)
        )
        self.status_label.grid(row=1, column=0, sticky="w")

        # Log output - main content area
        log_frame = ctk.CTkFrame(self)
        log_frame.grid(row=1, column=0, sticky="nsew", padx=20, pady=10)
        log_frame.grid_rowconfigure(0, weight=1)
        log_frame.grid_columnconfigure(0, weight=1)

        log_label = ctk.CTkLabel(log_frame, text="Output Log:", anchor="w")
        log_label.grid(row=0, column=0, sticky="nw", padx=10, pady=(10, 5))

        self.log_text = ctk.CTkTextbox(log_frame, font=ctk.CTkFont(family="Consolas", size=11))
        self.log_text.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))
        log_frame.grid_rowconfigure(1, weight=1)

        # Buttons
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.grid(row=2, column=0, sticky="ew", padx=20, pady=(10, 20))
        btn_frame.grid_columnconfigure(0, weight=1)

        self.btn_cancel = ctk.CTkButton(
            btn_frame, text="⏹️ Cancel", width=120,
            fg_color="transparent", border_width=1,
            command=self._on_cancel
        )
        self.btn_cancel.grid(row=0, column=0, sticky="e", padx=5)

        # Green continue button (disabled during processing, enabled when complete)
        self.btn_continue = ctk.CTkButton(
            btn_frame, text="✅ Continue", width=120,
            fg_color="#2d7a3e", hover_color="#1f5a2e",  # Green colors
            text_color="white",
            state="disabled",  # Start disabled
            command=self._on_continue
        )
        self.btn_continue.grid(row=0, column=1, sticky="e", padx=5)

        # Track completion state
        self.is_complete = False

    def update_progress(self, progress: float, status: str = None) -> None:
        """Update progress bar and status (thread-safe)."""
        def do_update():
            self.progress_bar.set(progress)
            if status:
                self.status_label.configure(text=status)
        self.after(0, do_update)

    def _is_important(self, message: str) -> bool:
        """Check if message contains important content that should always be shown."""
        for pattern in self.IMPORTANT_PATTERNS:
            if pattern in message:
                return True
        return False

    def _should_filter(self, message: str) -> bool:
        """Check if message should be filtered out."""
        # Never filter important messages (reasoning, phases, results)
        if self._is_important(message):
            return False

        # Filter known noisy patterns
        for pattern in self.FILTER_PATTERNS:
            if message.startswith(pattern):
                return True

        # Filter exact duplicates of last message
        if message == self._last_message:
            return True

        # Filter empty or whitespace-only messages
        if not message.strip():
            return True

        return False

    def _clean_message(self, message: str) -> str:
        """Clean up message formatting."""
        # Remove "LOG: " prefix if present (avoid double-wrapping)
        if message.startswith("LOG: "):
            message = message[5:]
        return message

    def log(self, message: str) -> None:
        """Add log message with debouncing (thread-safe)."""
        # Clean and filter
        message = self._clean_message(message)
        if self._should_filter(message):
            return

        # Add to buffer
        with self._log_lock:
            self._log_buffer.append(message)
            self._last_message = message

            # Schedule update if not already scheduled
            if not self._update_scheduled:
                self._update_scheduled = True
                self.after(self.UPDATE_INTERVAL_MS, self._flush_log_buffer)

    def _flush_log_buffer(self) -> None:
        """Flush buffered log messages to the text widget."""
        with self._log_lock:
            if not self._log_buffer:
                self._update_scheduled = False
                return

            # Get all buffered messages
            messages = self._log_buffer.copy()
            self._log_buffer.clear()
            self._update_scheduled = False

        # Insert all messages at once (check widget still exists)
        text = "\n".join(messages) + "\n"
        try:
            if self.winfo_exists() and self.log_text.winfo_exists():
                self.log_text.insert("end", text)
                self.log_text.see("end")
        except Exception:
            pass  # Widget was destroyed

    def log_immediate(self, message: str) -> None:
        """Add log message immediately without debouncing (for important messages)."""
        def do_log():
            try:
                if self.winfo_exists() and self.log_text.winfo_exists():
                    self.log_text.insert("end", message + "\n")
                    self.log_text.see("end")
            except Exception:
                pass  # Widget was destroyed
        self.after(0, do_log)

    def complete(self, success: bool, message: str = "") -> None:
        """Mark operation as complete."""
        def do_complete():
            # Flush any remaining log messages
            self._flush_log_buffer()

            self.progress_bar.set(1.0 if success else self.progress_bar.get())
            status = "✅ Complete!" if success else f"❌ Failed: {message}"
            self.status_label.configure(text=status)

            # Update button states based on success
            if success:
                # Enable green continue button on success
                self.btn_continue.configure(state="normal")
                self.btn_cancel.configure(text="Close")
            else:
                # On failure, keep cancel button as close
                self.btn_cancel.configure(text="Close")
                # Disable continue button on failure
                self.btn_continue.configure(state="disabled")

            self.is_complete = True
        self.after(0, do_complete)

    def _on_continue(self) -> None:
        """Handle continue button - close the modal and parent dialog."""
        self.destroy()
        # Notify parent dialog to close as well
        if self.on_close_callback:
            self.on_close_callback()

    def _on_cancel(self) -> None:
        """Handle cancel button."""
        if self.cancelled.is_set() or self.btn_cancel.cget("text") == "Close":
            self.destroy()
        else:
            self.cancelled.set()
            self.log_immediate("⏹️ Cancelling...")
            self.status_label.configure(text="Cancelling...")
            if self.on_cancel_callback:
                self.on_cancel_callback()

    def _on_close(self) -> None:
        """Handle window close."""
        self._on_cancel()
        # Notify parent dialog to close as well
        if self.on_close_callback:
            self.on_close_callback()

