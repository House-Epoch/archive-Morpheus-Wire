"""GUI Utilities - Common helper functions for the Prometheus Director GUI.

Provides:
- Error handling utilities
- User-friendly message dialogs
- Loading state management
"""

from __future__ import annotations

import traceback
from tkinter import messagebox
from typing import Callable, Optional, TypeVar

import customtkinter as ctk


# Type variable for generic error handling
T = TypeVar('T')


def show_error(title: str, message: str, details: Optional[str] = None) -> None:
    """Show a user-friendly error dialog.
    
    Args:
        title: Dialog title
        message: Main error message (user-friendly)
        details: Optional technical details
    """
    full_message = message
    if details:
        full_message += f"\n\nDetails: {details}"
    messagebox.showerror(title, full_message)


def show_warning(title: str, message: str) -> None:
    """Show a warning dialog.
    
    Args:
        title: Dialog title
        message: Warning message
    """
    messagebox.showwarning(title, message)


def show_info(title: str, message: str) -> None:
    """Show an info dialog.
    
    Args:
        title: Dialog title
        message: Info message
    """
    messagebox.showinfo(title, message)


def confirm(title: str, message: str) -> bool:
    """Show a confirmation dialog.
    
    Args:
        title: Dialog title
        message: Confirmation message
        
    Returns:
        True if user confirmed, False otherwise
    """
    return messagebox.askyesno(title, message)


def safe_call(
    func: Callable[[], T],
    error_title: str = "Error",
    error_message: str = "An error occurred",
    on_error: Optional[Callable[[Exception], None]] = None
) -> Optional[T]:
    """Safely call a function with error handling.
    
    Args:
        func: Function to call
        error_title: Title for error dialog
        error_message: User-friendly error message
        on_error: Optional callback for error handling
        
    Returns:
        Function result or None if error occurred
    """
    try:
        return func()
    except Exception as e:
        details = str(e)
        show_error(error_title, error_message, details)
        if on_error:
            on_error(e)
        return None


def format_error_message(error: Exception) -> str:
    """Format an exception into a user-friendly message.
    
    Args:
        error: The exception to format
        
    Returns:
        User-friendly error message
    """
    error_type = type(error).__name__
    error_msg = str(error)
    
    # Map common errors to friendly messages
    friendly_messages = {
        "FileNotFoundError": "The file or folder could not be found.",
        "PermissionError": "Permission denied. Try running as administrator.",
        "ConnectionError": "Could not connect to the server. Check your internet connection.",
        "TimeoutError": "The operation timed out. Please try again.",
        "ValueError": "Invalid value provided.",
        "KeyError": "A required setting is missing.",
        "JSONDecodeError": "The file contains invalid data.",
    }
    
    base_message = friendly_messages.get(error_type, "An unexpected error occurred.")
    
    if error_msg:
        return f"{base_message}\n\n{error_msg}"
    return base_message


class LoadingOverlay(ctk.CTkFrame):
    """A loading overlay that can be shown over any widget."""
    
    def __init__(self, parent, message: str = "Loading...", **kwargs):
        super().__init__(parent, **kwargs)
        
        self.configure(fg_color=("gray90", "gray20"))
        
        # Center content
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)
        
        content = ctk.CTkFrame(self, fg_color="transparent")
        content.grid(row=0, column=0)
        
        # Spinner (using text animation)
        self.spinner_label = ctk.CTkLabel(
            content, text="⏳",
            font=ctk.CTkFont(size=32)
        )
        self.spinner_label.pack(pady=(0, 10))
        
        # Message
        self.message_label = ctk.CTkLabel(
            content, text=message,
            font=ctk.CTkFont(size=14)
        )
        self.message_label.pack()
    
    def set_message(self, message: str) -> None:
        """Update the loading message."""
        self.message_label.configure(text=message)

