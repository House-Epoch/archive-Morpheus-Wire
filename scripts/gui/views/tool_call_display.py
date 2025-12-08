"""Tool Call Display - Shows tool calls with arguments and results.

Provides transparency into what tools are being called, with what arguments,
and what results they return - similar to how Augment shows tool calls.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Any
import json

import customtkinter as ctk


class ToolCallStatus(Enum):
    """Status of a tool call."""
    PENDING = "pending"
    EXECUTING = "executing"
    SUCCESS = "success"
    ERROR = "error"
    VALIDATION_FAILED = "validation_failed"


@dataclass
class ToolCall:
    """Represents a single tool call."""
    tool_name: str
    args: Dict[str, Any]
    status: ToolCallStatus = ToolCallStatus.PENDING
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    timestamp: datetime = field(default_factory=datetime.now)
    duration_ms: Optional[int] = None


# Tool icons mapping
TOOL_ICONS = {
    "read_file": "📄",
    "write_file": "✏️",
    "list_directory": "📁",
    "search_files": "🔍",
    "create_directory": "📂",
    "delete_file": "🗑️",
    "analyze_image": "🖼️",
    "edit_image": "🎨",
    "edit_images_batch": "🎨",
    "run_prometheus_director": "🎬",
    "run_prometheus_writer": "✍️",
    "run_beat_writer": "🎵",
    "omni_find_related": "🔗",
    "omni_search_tags": "🏷️",
    "omni_get_summary": "📊",
    "get_project_info": "ℹ️",
}

STATUS_COLORS = {
    ToolCallStatus.PENDING: "gray",
    ToolCallStatus.EXECUTING: "#f39c12",  # Orange
    ToolCallStatus.SUCCESS: "#27ae60",    # Green
    ToolCallStatus.ERROR: "#e74c3c",      # Red
    ToolCallStatus.VALIDATION_FAILED: "#e74c3c"
}


class ToolCallWidget(ctk.CTkFrame):
    """Widget displaying a single tool call."""
    
    def __init__(self, parent, tool_call: ToolCall, **kwargs):
        super().__init__(parent, fg_color=("gray90", "gray20"), corner_radius=6, **kwargs)
        
        self.tool_call = tool_call
        self.is_expanded = False
        
        # Header row
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=6, pady=(6, 3))
        
        # Tool icon and name
        icon = TOOL_ICONS.get(tool_call.tool_name, "🔧")
        status_color = STATUS_COLORS.get(tool_call.status, "gray")
        
        name_label = ctk.CTkLabel(
            header,
            text=f"{icon} {tool_call.tool_name}",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color=("gray20", "gray80")
        )
        name_label.pack(side="left")
        
        # Status indicator
        status_text = tool_call.status.value.upper()
        if tool_call.duration_ms:
            status_text += f" ({tool_call.duration_ms}ms)"
        
        self.status_label = ctk.CTkLabel(
            header,
            text=status_text,
            font=ctk.CTkFont(size=9),
            text_color=status_color
        )
        self.status_label.pack(side="right")
        
        # Arguments preview (collapsed)
        args_preview = self._format_args_preview(tool_call.args)
        self.args_label = ctk.CTkLabel(
            self,
            text=args_preview,
            font=ctk.CTkFont(size=9, family="monospace"),
            text_color=("gray40", "gray60"),
            anchor="w"
        )
        self.args_label.pack(fill="x", padx=8, pady=(0, 4))
        
        # Expandable details frame
        self.details_frame = ctk.CTkFrame(self, fg_color=("gray85", "gray25"))
        
        # Full arguments
        args_text = json.dumps(tool_call.args, indent=2, default=str)[:500]
        self.full_args = ctk.CTkLabel(
            self.details_frame,
            text=f"Arguments:\n{args_text}",
            font=ctk.CTkFont(size=9, family="monospace"),
            text_color=("gray30", "gray70"),
            anchor="w",
            justify="left"
        )
        self.full_args.pack(fill="x", padx=6, pady=4)
        
        # Result (if available)
        if tool_call.result:
            result_preview = self._format_result_preview(tool_call.result)
            self.result_label = ctk.CTkLabel(
                self.details_frame,
                text=f"Result:\n{result_preview}",
                font=ctk.CTkFont(size=9, family="monospace"),
                text_color=("#27ae60", "#2ecc71") if tool_call.status == ToolCallStatus.SUCCESS else ("#e74c3c", "#c0392b"),
                anchor="w",
                justify="left"
            )
            self.result_label.pack(fill="x", padx=6, pady=(0, 4))
        
        # Error (if available)
        if tool_call.error:
            self.error_label = ctk.CTkLabel(
                self.details_frame,
                text=f"Error: {tool_call.error[:200]}",
                font=ctk.CTkFont(size=9),
                text_color=("#e74c3c", "#c0392b"),
                anchor="w",
                wraplength=280
            )
            self.error_label.pack(fill="x", padx=6, pady=(0, 4))
        
        # Make clickable
        self.bind("<Button-1>", self._toggle_details)
        header.bind("<Button-1>", self._toggle_details)
        name_label.bind("<Button-1>", self._toggle_details)

    def _format_args_preview(self, args: Dict) -> str:
        """Format arguments for preview display."""
        if not args:
            return "(no arguments)"
        parts = []
        for key, value in list(args.items())[:3]:
            val_str = str(value)[:30]
            if len(str(value)) > 30:
                val_str += "..."
            parts.append(f"{key}={val_str}")
        preview = ", ".join(parts)
        if len(args) > 3:
            preview += f" (+{len(args) - 3} more)"
        return preview

    def _format_result_preview(self, result: Dict) -> str:
        """Format result for preview display."""
        if not result:
            return "(no result)"
        if "success" in result:
            if result["success"]:
                return "✓ Success" + (f": {str(result.get('message', ''))[:50]}" if result.get('message') else "")
            else:
                return f"✗ Failed: {str(result.get('error', 'Unknown error'))[:50]}"
        return json.dumps(result, default=str)[:100]

    def _toggle_details(self, event=None):
        """Toggle details visibility."""
        if self.is_expanded:
            self.details_frame.pack_forget()
        else:
            self.details_frame.pack(fill="x", padx=6, pady=(0, 6))
        self.is_expanded = not self.is_expanded

    def update_status(self, status: ToolCallStatus, result: Dict = None,
                      error: str = None, duration_ms: int = None):
        """Update the tool call status."""
        self.tool_call.status = status
        self.tool_call.result = result
        self.tool_call.error = error
        self.tool_call.duration_ms = duration_ms

        # Update UI
        status_color = STATUS_COLORS.get(status, "gray")
        status_text = status.value.upper()
        if duration_ms:
            status_text += f" ({duration_ms}ms)"
        self.status_label.configure(text=status_text, text_color=status_color)


class ToolCallPanel(ctk.CTkFrame):
    """Panel showing all tool calls with their status."""

    def __init__(self, parent, **kwargs):
        super().__init__(parent, fg_color=("gray92", "gray15"), corner_radius=8, **kwargs)

        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=10, pady=(8, 5))

        title = ctk.CTkLabel(
            header,
            text="🔧 Tool Calls",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=("gray20", "gray80")
        )
        title.pack(side="left")

        # Call count
        self.count_label = ctk.CTkLabel(
            header,
            text="0 calls",
            font=ctk.CTkFont(size=9),
            text_color="gray"
        )
        self.count_label.pack(side="right")

        # Scrollable container
        self.calls_frame = ctk.CTkScrollableFrame(self, fg_color="transparent", height=150)
        self.calls_frame.pack(fill="both", expand=True, padx=6, pady=(0, 6))

        # Store call widgets
        self.call_widgets: Dict[str, ToolCallWidget] = {}
        self.call_counter = 0

    def add_call(self, tool_name: str, args: Dict, call_id: str = None) -> str:
        """Add a new tool call. Returns the call ID."""
        if call_id is None:
            self.call_counter += 1
            call_id = f"call_{self.call_counter}"

        tool_call = ToolCall(tool_name=tool_name, args=args, status=ToolCallStatus.EXECUTING)
        widget = ToolCallWidget(self.calls_frame, tool_call)
        widget.pack(fill="x", pady=2)

        self.call_widgets[call_id] = widget
        self._update_count()

        # Auto-scroll
        self.calls_frame._parent_canvas.yview_moveto(1.0)
        return call_id

    def update_call(self, call_id: str, status: ToolCallStatus,
                    result: Dict = None, error: str = None, duration_ms: int = None):
        """Update a tool call's status."""
        if call_id in self.call_widgets:
            self.call_widgets[call_id].update_status(status, result, error, duration_ms)

    def clear(self):
        """Clear all tool calls."""
        for widget in self.call_widgets.values():
            widget.destroy()
        self.call_widgets.clear()
        self.call_counter = 0
        self._update_count()

    def _update_count(self):
        """Update the call count label."""
        count = len(self.call_widgets)
        self.count_label.configure(text=f"{count} call{'s' if count != 1 else ''}")

