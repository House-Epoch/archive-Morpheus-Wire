"""Assistant Panel - Chat interface for Prometheus Assistant.

Features:
- Scrollable chat display with message bubbles
- Message input with Ctrl+Enter to send
- Conversation history selector
- New conversation button
- Animated spinner while thinking
- Verbose output panel showing processes
- Task creation view
- Dynamic text boxes with comfortable padding
"""

from __future__ import annotations

import queue
import threading
from pathlib import Path
from typing import Callable, Dict, List, Optional

import customtkinter as ctk

from project_config import ProjectConfig
from gui.controllers.assistant_controller import AssistantController
from gui.models.chat_history import Conversation, Message

# Import new transparency panels
try:
    from gui.views.reasoning_panel import ReasoningBoxPanel, ReasoningPhase
    from gui.views.tool_call_display import ToolCallPanel, ToolCallStatus
    HAS_TRANSPARENCY_PANELS = True
except ImportError:
    HAS_TRANSPARENCY_PANELS = False

# Import hierarchical task panel
try:
    from gui.views.hierarchical_task_panel import HierarchicalTaskPanel, TaskStatus as HierTaskStatus
    HAS_HIERARCHICAL_TASKS = True
except ImportError:
    HAS_HIERARCHICAL_TASKS = False


class SpinnerWidget(ctk.CTkFrame):
    """Animated spinner widget for thinking state."""

    SPINNER_FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]

    def __init__(self, parent, **kwargs):
        super().__init__(parent, fg_color="transparent", **kwargs)

        self.frame_index = 0
        self.is_running = False

        # Spinner label
        self.spinner_label = ctk.CTkLabel(
            self,
            text=self.SPINNER_FRAMES[0],
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=("gray30", "gray70")
        )
        self.spinner_label.pack(side="left", padx=(0, 8))

        # Status text
        self.status_text = ctk.CTkLabel(
            self,
            text="Thinking...",
            font=ctk.CTkFont(size=11),
            text_color=("gray40", "gray60")
        )
        self.status_text.pack(side="left")

    def start(self, status_text: str = "Thinking..."):
        """Start the spinner animation."""
        self.status_text.configure(text=status_text)
        self.is_running = True
        self.frame_index = 0
        self._animate()

    def stop(self):
        """Stop the spinner animation."""
        self.is_running = False

    def _animate(self):
        """Animate the spinner."""
        if self.is_running:
            self.spinner_label.configure(text=self.SPINNER_FRAMES[self.frame_index])
            self.frame_index = (self.frame_index + 1) % len(self.SPINNER_FRAMES)
            self.after(100, self._animate)


class VerboseOutputPanel(ctk.CTkFrame):
    """Panel showing verbose output, processes, and task creation."""

    def __init__(self, parent, **kwargs):
        super().__init__(parent, fg_color=("gray90", "gray15"), corner_radius=8, **kwargs)

        # Header
        header = ctk.CTkLabel(
            self,
            text="🔍 Verbose Output",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=("gray20", "gray80")
        )
        header.pack(fill="x", padx=10, pady=(8, 5))

        # Output text box
        self.output_text = ctk.CTkTextbox(
            self,
            height=120,
            wrap="word",
            font=ctk.CTkFont(size=10, family="monospace"),
            fg_color=("gray95", "gray10"),
            text_color=("gray10", "gray90")
        )
        self.output_text.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.output_text.configure(state="disabled")

    def add_log(self, message: str):
        """Add a log message to the output."""
        self.output_text.configure(state="normal")
        self.output_text.insert("end", f"{message}\n")
        self.output_text.see("end")
        self.output_text.configure(state="disabled")

    def clear(self):
        """Clear all output."""
        self.output_text.configure(state="normal")
        self.output_text.delete("1.0", "end")
        self.output_text.configure(state="disabled")


class TaskCreationPanel(ctk.CTkFrame):
    """Panel showing task creation and execution."""

    def __init__(self, parent, **kwargs):
        super().__init__(parent, fg_color=("gray90", "gray15"), corner_radius=8, **kwargs)

        # Header
        header = ctk.CTkLabel(
            self,
            text="📋 Task Planning",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=("gray20", "gray80")
        )
        header.pack(fill="x", padx=10, pady=(8, 5))

        # Tasks list
        self.tasks_frame = ctk.CTkScrollableFrame(
            self,
            fg_color="transparent"
        )
        self.tasks_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        self.tasks = {}  # task_id -> task_widget

    def add_task(self, task_id: str, task_name: str, status: str = "PENDING"):
        """Add a task to the list."""
        task_widget = ctk.CTkFrame(
            self.tasks_frame,
            fg_color=("gray80", "gray25"),
            corner_radius=6
        )
        task_widget.pack(fill="x", padx=0, pady=3)

        # Status indicator
        status_color = {
            "PENDING": "gray",
            "IN_PROGRESS": "#FFA500",
            "COMPLETE": "#4CAF50",
            "FAILED": "#F44336"
        }.get(status, "gray")

        status_dot = ctk.CTkLabel(
            task_widget,
            text="●",
            font=ctk.CTkFont(size=12),
            text_color=status_color
        )
        status_dot.pack(side="left", padx=(8, 5), pady=6)

        # Task name
        name_label = ctk.CTkLabel(
            task_widget,
            text=task_name,
            font=ctk.CTkFont(size=10),
            text_color=("gray20", "gray80"),
            anchor="w"
        )
        name_label.pack(side="left", fill="x", expand=True, pady=6)

        # Status text
        status_label = ctk.CTkLabel(
            task_widget,
            text=status,
            font=ctk.CTkFont(size=9),
            text_color="gray"
        )
        status_label.pack(side="right", padx=(5, 8), pady=6)

        self.tasks[task_id] = {
            "widget": task_widget,
            "status_dot": status_dot,
            "status_label": status_label
        }

    def update_task(self, task_id: str, status: str):
        """Update task status."""
        if task_id in self.tasks:
            task = self.tasks[task_id]
            status_color = {
                "PENDING": "gray",
                "IN_PROGRESS": "#FFA500",
                "COMPLETE": "#4CAF50",
                "FAILED": "#F44336"
            }.get(status, "gray")

            task["status_dot"].configure(text_color=status_color)
            task["status_label"].configure(text=status)

    def clear(self):
        """Clear all tasks."""
        for task in self.tasks.values():
            task["widget"].destroy()
        self.tasks.clear()


class MessageBubble(ctk.CTkFrame):
    """A single message bubble in the chat display with dynamic sizing."""

    def __init__(self, parent, role: str, content: str, **kwargs):
        # Different colors for user vs assistant
        if role == "user":
            fg_color = ("#d4e5f7", "#1a3a5c")  # Light/dark blue tint for user
        else:
            fg_color = ("gray75", "gray30")  # Neutral for assistant

        super().__init__(parent, fg_color=fg_color, corner_radius=10, **kwargs)

        self.role = role

        # Configure minimal padding (8px inside bubble)
        self.padding_x = 8
        self.padding_y = 8

        # Message content - use CTkTextbox for proper text wrapping
        # Start with a reasonable minimum height, will auto-resize
        content_box = ctk.CTkTextbox(
            self,
            height=50,  # Minimum height, will expand
            wrap="word",
            fg_color="transparent",
            font=ctk.CTkFont(size=12),
            activate_scrollbars=False
        )
        content_box.insert("1.0", content)
        content_box.configure(state="disabled")  # Make read-only
        content_box.pack(fill="both", expand=True, padx=self.padding_x, pady=self.padding_y)

        # Auto-resize after rendering to fit all content
        self.after(10, lambda: self._auto_resize(content_box, content))

        # Pack with alignment based on role
        # User messages align right with 24px right padding
        # Assistant messages align left with 24px left padding
        if role == "user":
            self.pack(
                fill="x",
                padx=(0, 24),  # 24px right padding only
                pady=6,
                anchor="e"  # Align to right
            )
        else:
            self.pack(
                fill="x",
                padx=(24, 0),  # 24px left padding only
                pady=6,
                anchor="w"  # Align to left
            )

    def _auto_resize(self, textbox: ctk.CTkTextbox, content: str):
        """Resize textbox to fit all content without clipping."""
        try:
            # Get the underlying tk text widget
            tk_textbox = textbox._textbox
            # Force update to calculate proper dimensions
            tk_textbox.update_idletasks()

            # Get the actual line count from the text widget
            line_count = int(tk_textbox.index('end-1c').split('.')[0])

            # Calculate height with proper spacing
            # Use 24px per line to ensure no clipping with padding
            line_height = 24
            calculated_height = line_count * line_height

            # Set minimum height of 50px, no maximum (let it grow as needed)
            new_height = max(50, calculated_height)

            # Apply the new height
            textbox.configure(height=new_height)

            # Force another update to ensure proper rendering
            self.update_idletasks()
        except Exception:
            pass  # Ignore resize errors


class AssistantPanel(ctk.CTkFrame):
    """Assistant chat panel with conversation management, spinner, and verbose output."""

    def __init__(
        self,
        parent,
        result_queue: queue.Queue,
        on_action_performed: Optional[Callable] = None,
        **kwargs
    ):
        super().__init__(parent, **kwargs)

        self.result_queue = result_queue
        self.controller = AssistantController(result_queue)
        self.is_waiting = False
        self.on_action_performed = on_action_performed  # Callback to refresh UI after actions
        self.show_verbose = False  # Toggle for verbose output

        # Configure grid
        self.grid_rowconfigure(1, weight=1)  # Chat display
        self.grid_rowconfigure(2, weight=0)  # Verbose/tasks panels
        self.grid_columnconfigure(0, weight=1)

        self._create_header()
        self._create_chat_display()
        self._create_verbose_panels()
        self._create_input_area()
    
    def _create_header(self) -> None:
        """Create the panel header with conversation controls and toggle buttons."""
        header_frame = ctk.CTkFrame(self, fg_color="transparent")
        header_frame.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 5))
        header_frame.grid_columnconfigure(0, weight=1)

        # Title - clean text only
        self.title_label = ctk.CTkLabel(
            header_frame, text="Assistant",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=("gray20", "gray80")
        )
        self.title_label.grid(row=0, column=0, sticky="w")

        # Conversation selector dropdown
        self.conv_selector = ctk.CTkOptionMenu(
            header_frame,
            values=["New Conversation"],
            width=140,
            corner_radius=6,
            command=self._on_conversation_select
        )
        self.conv_selector.grid(row=0, column=1, padx=(10, 0))

        # New conversation button
        self.btn_new_conv = ctk.CTkButton(
            header_frame, text="New", width=50,
            command=self._on_new_conversation,
            corner_radius=6, border_width=1,
            border_color=("gray70", "gray40"),
            fg_color=("gray85", "gray25"),
            hover_color=("gray75", "gray35"),
            text_color=("gray10", "gray90")
        )
        self.btn_new_conv.grid(row=0, column=2, padx=(5, 0))

        # Dropdown toggle button for verbose/versions
        self.btn_toggle_panels = ctk.CTkButton(
            header_frame, text="▼", width=40,
            command=self._toggle_panels,
            corner_radius=6, border_width=1,
            border_color=("gray70", "gray40"),
            fg_color=("gray85", "gray25"),
            hover_color=("gray75", "gray35"),
            text_color=("gray10", "gray90"),
            font=ctk.CTkFont(size=12)
        )
        self.btn_toggle_panels.grid(row=0, column=3, padx=(5, 0))
    
    def _create_chat_display(self) -> None:
        """Create the scrollable chat display area."""
        self.chat_frame = ctk.CTkScrollableFrame(self)
        self.chat_frame.grid(row=1, column=0, sticky="nsew", padx=0, pady=5)

        # Placeholder
        self.placeholder = ctk.CTkLabel(
            self.chat_frame,
            text="Prometheus AI Assistant\n\nLLM Control Over Your Project",
            text_color="gray50",
            justify="center",
            font=ctk.CTkFont(size=14)
        )
        self.placeholder.pack(expand=True, pady=50)

    def _create_verbose_panels(self) -> None:
        """Create verbose output, task planning, and version panels."""
        # Container for panels with tabs
        self.panels_container = ctk.CTkFrame(self, fg_color="transparent")
        self.panels_container.grid(row=2, column=0, sticky="ew", padx=10, pady=(5, 0))
        self.panels_container.grid_columnconfigure(0, weight=1)

        # Tab buttons frame
        tab_frame = ctk.CTkFrame(self.panels_container, fg_color="transparent")
        tab_frame.grid(row=0, column=0, sticky="ew", padx=0, pady=(0, 5))
        tab_frame.grid_columnconfigure(3, weight=1)

        # Tab buttons
        self.btn_verbose_tab = ctk.CTkButton(
            tab_frame, text="Output", width=60, height=24,
            command=lambda: self._show_panel("verbose"),
            corner_radius=4, border_width=1,
            border_color=("gray70", "gray40"),
            fg_color=("gray85", "gray25"),
            hover_color=("gray75", "gray35"),
            text_color=("gray10", "gray90"),
            font=ctk.CTkFont(size=10)
        )
        self.btn_verbose_tab.grid(row=0, column=0, padx=(0, 2))

        self.btn_task_tab = ctk.CTkButton(
            tab_frame, text="Tasks", width=60, height=24,
            command=lambda: self._show_panel("tasks"),
            corner_radius=4, border_width=1,
            border_color=("gray70", "gray40"),
            fg_color=("gray85", "gray25"),
            hover_color=("gray75", "gray35"),
            text_color=("gray10", "gray90"),
            font=ctk.CTkFont(size=10)
        )
        self.btn_task_tab.grid(row=0, column=1, padx=2)

        self.btn_versions_tab = ctk.CTkButton(
            tab_frame, text="Versions", width=60, height=24,
            command=lambda: self._show_panel("versions"),
            corner_radius=4, border_width=1,
            border_color=("gray70", "gray40"),
            fg_color=("gray85", "gray25"),
            hover_color=("gray75", "gray35"),
            text_color=("gray10", "gray90"),
            font=ctk.CTkFont(size=10)
        )
        self.btn_versions_tab.grid(row=0, column=2, padx=2)

        # Reasoning tab (new transparency feature)
        self.btn_reasoning_tab = ctk.CTkButton(
            tab_frame, text="🧠 Reasoning", width=80, height=24,
            command=lambda: self._show_panel("reasoning"),
            corner_radius=4, border_width=1,
            border_color=("gray70", "gray40"),
            fg_color=("gray85", "gray25"),
            hover_color=("gray75", "gray35"),
            text_color=("gray10", "gray90"),
            font=ctk.CTkFont(size=10)
        )
        self.btn_reasoning_tab.grid(row=0, column=3, padx=2)

        # Tools tab (new transparency feature)
        self.btn_tools_tab = ctk.CTkButton(
            tab_frame, text="🔧 Tools", width=60, height=24,
            command=lambda: self._show_panel("tools"),
            corner_radius=4, border_width=1,
            border_color=("gray70", "gray40"),
            fg_color=("gray85", "gray25"),
            hover_color=("gray75", "gray35"),
            text_color=("gray10", "gray90"),
            font=ctk.CTkFont(size=10)
        )
        self.btn_tools_tab.grid(row=0, column=4, padx=2)

        # Content frame
        self.panels_content = ctk.CTkFrame(self.panels_container, fg_color="transparent")
        self.panels_content.grid(row=1, column=0, sticky="nsew", padx=0, pady=0)
        self.panels_content.grid_columnconfigure(0, weight=1)

        # Verbose output panel
        self.verbose_panel = VerboseOutputPanel(self.panels_content, height=120)
        self.verbose_panel.grid(row=0, column=0, sticky="nsew")

        # Task planning panel - use hierarchical if available
        if HAS_HIERARCHICAL_TASKS:
            self.task_panel = HierarchicalTaskPanel(self.panels_content, height=150)
        else:
            self.task_panel = TaskCreationPanel(self.panels_content, height=120)
        self.task_panel.grid(row=0, column=0, sticky="nsew")
        self.task_panel.grid_remove()

        # Versions panel
        self.versions_panel = self._create_versions_panel(self.panels_content)
        self.versions_panel.grid(row=0, column=0, sticky="nsew")
        self.versions_panel.grid_remove()

        # Reasoning panel (new transparency feature)
        if HAS_TRANSPARENCY_PANELS:
            self.reasoning_panel = ReasoningBoxPanel(self.panels_content, height=150)
            self.reasoning_panel.grid(row=0, column=0, sticky="nsew")
            self.reasoning_panel.grid_remove()

            # Tool calls panel (new transparency feature)
            self.tools_panel = ToolCallPanel(self.panels_content, height=150)
            self.tools_panel.grid(row=0, column=0, sticky="nsew")
            self.tools_panel.grid_remove()
        else:
            self.reasoning_panel = None
            self.tools_panel = None

        # Hide by default
        self.panels_container.grid_remove()
        self.current_panel = "verbose"
    
    def _create_input_area(self) -> None:
        """Create the message input area with spinner and dynamic height."""
        input_frame = ctk.CTkFrame(self, fg_color="transparent")
        input_frame.grid(row=3, column=0, sticky="ew", padx=24, pady=(5, 10))
        input_frame.grid_columnconfigure(0, weight=1)

        # Message input with dynamic height - starts at 70px, expands as user types
        self.message_input = ctk.CTkTextbox(
            input_frame, height=70, wrap="word",
            font=ctk.CTkFont(size=12)
        )
        self.message_input.grid(row=0, column=0, sticky="ew", padx=(0, 5))
        self.message_input.bind("<Control-Return>", self._on_send)
        self.message_input.bind("<Command-Return>", self._on_send)  # Mac
        self.message_input.bind("<KeyRelease>", self._on_input_change)  # Auto-resize on typing

        # Send button
        self.btn_send = ctk.CTkButton(
            input_frame, text="Send", width=60,
            command=self._on_send
        )
        self.btn_send.grid(row=0, column=1, sticky="s", pady=(0, 5))

        # Spinner widget
        self.spinner = SpinnerWidget(input_frame, height=30)
        self.spinner.grid(row=1, column=0, sticky="w", pady=(5, 0))
        self.spinner.grid_remove()  # Hide by default

        # Status label
        self.status_label = ctk.CTkLabel(
            input_frame, text="",
            font=ctk.CTkFont(size=10),
            text_color="gray"
        )
        self.status_label.grid(row=2, column=0, columnspan=2, sticky="w")

    def load_project(self, project: ProjectConfig) -> None:
        """Load a project and initialize the assistant."""
        self.controller.load_project(project)
        self._refresh_conversation_list()
        self._load_active_conversation()
        self.status_label.configure(text=f"Project: {project.project_name}")

    def _refresh_conversation_list(self) -> None:
        """Refresh the conversation selector dropdown."""
        conversations = self.controller.get_conversations()

        if conversations:
            values = [c["title"][:30] for c in conversations]
            self.conv_selector.configure(values=values)
            self.conv_selector.set(values[0])
            self._conv_id_map = {c["title"][:30]: c["id"] for c in conversations}
        else:
            self.conv_selector.configure(values=["New Conversation"])
            self.conv_selector.set("New Conversation")
            self._conv_id_map = {}

    def _load_active_conversation(self) -> None:
        """Load and display the active conversation."""
        # Clear chat display
        for widget in self.chat_frame.winfo_children():
            widget.destroy()

        conv = self.controller.get_active_conversation()
        if conv and conv.messages:
            for msg in conv.messages:
                # Add role label outside bubble (small font, above bubble)
                role_text = "You" if msg.role == "user" else "Assistant"
                role_label = ctk.CTkLabel(
                    self.chat_frame,
                    text=role_text,
                    font=ctk.CTkFont(size=9),
                    text_color=("gray40", "gray60")
                )
                # Align label based on role
                if msg.role == "user":
                    role_label.pack(fill="x", padx=(0, 24), pady=(8, 2), anchor="e")
                else:
                    role_label.pack(fill="x", padx=(24, 0), pady=(8, 2), anchor="w")

                # Add message bubble
                MessageBubble(self.chat_frame, msg.role, msg.content)
            self._scroll_to_bottom()
        else:
            # Show placeholder
            placeholder = ctk.CTkLabel(
                self.chat_frame,
                text="Prometheus AI Assistant\n\nLLM Control Over Your Project",
                text_color="gray50",
                justify="center",
                font=ctk.CTkFont(size=14)
            )
            placeholder.pack(expand=True, pady=50)

    def _on_input_change(self, event=None) -> None:
        """Handle input text changes to auto-resize the input box."""
        try:
            # Get the underlying tk text widget
            tk_textbox = self.message_input._textbox
            tk_textbox.update_idletasks()

            # Count lines in the input
            line_count = int(tk_textbox.index('end-1c').split('.')[0])

            # Calculate height (24px per line, min 70px, max 300px)
            line_height = 24
            calculated_height = line_count * line_height
            new_height = min(max(70, calculated_height), 300)

            # Update height if needed
            self.message_input.configure(height=new_height)
        except Exception:
            pass  # Ignore resize errors

    def _on_send(self, event=None) -> None:
        """Handle send button click or Ctrl+Enter."""
        if self.is_waiting:
            return

        message = self.message_input.get("1.0", "end-1c").strip()
        if not message:
            return

        # Clear input and reset height
        self.message_input.delete("1.0", "end")
        self.message_input.configure(height=70)  # Reset to default height

        self._send_message(message)

    def send_context_message(self, message: str) -> None:
        """Send a message programmatically (e.g., from context menu).

        Args:
            message: The message to send to the assistant
        """
        if self.is_waiting:
            return
        self._send_message(message)

    def _send_message(self, message: str) -> None:
        """Internal method to send a message to the assistant."""
        # Add user message to display
        self._clear_placeholder()

        # Add role label
        role_label = ctk.CTkLabel(
            self.chat_frame,
            text="You",
            font=ctk.CTkFont(size=9),
            text_color=("gray40", "gray60")
        )
        role_label.pack(fill="x", padx=(0, 24), pady=(8, 2), anchor="e")

        # Add message bubble
        MessageBubble(self.chat_frame, "user", message)
        self._scroll_to_bottom()

        # Show waiting state with spinner
        self.is_waiting = True
        self.btn_send.configure(state="disabled")
        self.message_input.configure(state="disabled")

        # Show spinner using grid (not pack, since input_frame uses grid)
        self.spinner.grid(row=1, column=0, sticky="w", pady=(5, 0))
        self.spinner.start("Thinking...")

        # Clear verbose panels
        self.verbose_panel.clear()
        self.task_panel.clear()

        # Send to assistant
        self.controller.send_message(message)

    def _clear_placeholder(self) -> None:
        """Clear placeholder if present."""
        for widget in self.chat_frame.winfo_children():
            if isinstance(widget, ctk.CTkLabel):
                widget.destroy()

    def _scroll_to_bottom(self) -> None:
        """Scroll chat display to bottom."""
        self.chat_frame.update_idletasks()
        self.chat_frame._parent_canvas.yview_moveto(1.0)

    def _scroll_to_widget(self, widget) -> None:
        """Scroll chat display to show a specific widget at the top."""
        self.chat_frame.update_idletasks()
        canvas = self.chat_frame._parent_canvas

        try:
            # Get the widget's position relative to the canvas
            widget_y = widget.winfo_y()
            canvas_height = canvas.winfo_height()
            scroll_region = canvas.cget("scrollregion")

            if scroll_region:
                # Parse scroll region (x1, y1, x2, y2)
                _, _, _, total_height = map(float, scroll_region.split())
                if total_height > canvas_height:
                    # Calculate scroll position to put widget at top with small padding
                    scroll_pos = max(0, (widget_y - 10) / total_height)
                    canvas.yview_moveto(scroll_pos)
        except Exception:
            # Fallback to bottom if calculation fails
            canvas.yview_moveto(1.0)

    def _on_new_conversation(self) -> None:
        """Handle new conversation button."""
        self.controller.new_conversation()
        self._refresh_conversation_list()
        self._load_active_conversation()
        self.status_label.configure(text="New conversation started")

    def _on_conversation_select(self, selection: str) -> None:
        """Handle conversation selection from dropdown."""
        if selection == "New Conversation":
            self._on_new_conversation()
            return

        conv_id = self._conv_id_map.get(selection)
        if conv_id:
            self.controller.switch_conversation(conv_id)
            self._load_active_conversation()

    def _create_versions_panel(self, parent) -> ctk.CTkFrame:
        """Create the versions panel for displaying archived versions."""
        panel = ctk.CTkFrame(parent, fg_color=("gray90", "gray15"), corner_radius=8)

        # Header
        header = ctk.CTkLabel(
            panel,
            text="📦 Version History",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=("gray20", "gray80")
        )
        header.pack(fill="x", padx=10, pady=(8, 5))

        # Scrollable versions list
        self.versions_list = ctk.CTkScrollableFrame(panel, fg_color="transparent")
        self.versions_list.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        # Placeholder
        self.versions_placeholder = ctk.CTkLabel(
            self.versions_list,
            text="No archived versions yet",
            text_color="gray50",
            font=ctk.CTkFont(size=10)
        )
        self.versions_placeholder.pack(pady=20)

        return panel

    def _show_panel(self, panel_name: str) -> None:
        """Show a specific panel (verbose, tasks, versions, reasoning, or tools)."""
        # Hide all panels
        self.verbose_panel.grid_remove()
        self.task_panel.grid_remove()
        self.versions_panel.grid_remove()
        if self.reasoning_panel:
            self.reasoning_panel.grid_remove()
        if self.tools_panel:
            self.tools_panel.grid_remove()

        # Reset button colors
        all_buttons = [self.btn_verbose_tab, self.btn_task_tab, self.btn_versions_tab,
                       self.btn_reasoning_tab, self.btn_tools_tab]
        for btn in all_buttons:
            btn.configure(fg_color=("gray85", "gray25"))

        # Show selected panel and highlight button
        if panel_name == "verbose":
            self.verbose_panel.grid()
            self.btn_verbose_tab.configure(fg_color=("gray75", "gray35"))
        elif panel_name == "tasks":
            self.task_panel.grid()
            self.btn_task_tab.configure(fg_color=("gray75", "gray35"))
        elif panel_name == "versions":
            self.versions_panel.grid()
            self.btn_versions_tab.configure(fg_color=("gray75", "gray35"))
            self._refresh_versions_list()
        elif panel_name == "reasoning" and self.reasoning_panel:
            self.reasoning_panel.grid()
            self.btn_reasoning_tab.configure(fg_color=("gray75", "gray35"))
        elif panel_name == "tools" and self.tools_panel:
            self.tools_panel.grid()
            self.btn_tools_tab.configure(fg_color=("gray75", "gray35"))

        self.current_panel = panel_name

    def _refresh_versions_list(self) -> None:
        """Refresh the versions list display."""
        # Clear existing items
        for widget in self.versions_list.winfo_children():
            widget.destroy()

        # This will be populated by the main window when archive manager is available
        self.versions_placeholder.pack(pady=20)

    def _toggle_panels(self) -> None:
        """Toggle the panels container visibility."""
        if self.panels_container.winfo_viewable():
            self.panels_container.grid_remove()
            self.btn_toggle_panels.configure(text="▼")
        else:
            self.panels_container.grid()
            self.btn_toggle_panels.configure(text="▲")

    def handle_result(self, callback_type: str, data: Dict) -> None:
        """Handle results from the assistant controller."""
        if callback_type == "chat":
            self._handle_chat_result(data)
        elif callback_type == "assistant_ready":
            self._handle_ready_result(data)
        elif callback_type == "assistant_log":
            message = data.get("message", "")
            if message:
                self.add_verbose_log(message)
        elif callback_type == "assistant_task":
            task_id = data.get("id")
            name = data.get("name", "")
            status = data.get("status", "PENDING")

            parent_id = data.get("parent_id")
            description = data.get("description", "")

            if task_id and name and task_id not in self.task_panel.tasks:
                # Use hierarchical add if available
                if HAS_HIERARCHICAL_TASKS and hasattr(self.task_panel, 'add_task'):
                    self.task_panel.add_task(task_id, name, status, parent_id, description)
                else:
                    self.add_task(task_id, name, status)
            elif task_id:
                self.update_task(task_id, status)
        elif callback_type == "assistant_status":
            status_text = data.get("text", "")
            if status_text:
                self.status_label.configure(text=status_text)
        elif callback_type == "assistant_reasoning":
            # Handle reasoning step for transparency panel
            self._handle_reasoning_step(data)
        elif callback_type == "assistant_tool_call":
            # Handle tool call notification
            self._handle_tool_call(data)
        elif callback_type == "assistant_tool_result":
            # Handle tool call result
            self._handle_tool_result(data)

    def _handle_reasoning_step(self, data: Dict) -> None:
        """Handle a reasoning step from the controller."""
        if not self.reasoning_panel:
            return

        phase = data.get("phase", "intent")
        content = data.get("content", "")
        confidence = data.get("confidence", 1.0)
        details = data.get("details", {})

        # Map phase string to enum
        phase_map = {
            "intent": ReasoningPhase.INTENT,
            "context": ReasoningPhase.CONTEXT,
            "planning": ReasoningPhase.PLANNING,
            "execution": ReasoningPhase.EXECUTION,
            "reflection": ReasoningPhase.REFLECTION
        }
        phase_enum = phase_map.get(phase, ReasoningPhase.INTENT)

        self.reasoning_panel.add_step(phase_enum, content, confidence, details)

    def _handle_tool_call(self, data: Dict) -> None:
        """Handle a tool call notification from the controller."""
        if not self.tools_panel:
            return

        call_id = data.get("call_id", "")
        tool_name = data.get("tool_name", "")
        args = data.get("args", {})

        self.tools_panel.add_call(tool_name, args, call_id)

    def _handle_tool_result(self, data: Dict) -> None:
        """Handle a tool call result from the controller."""
        if not self.tools_panel:
            return

        call_id = data.get("call_id", "")
        status_str = data.get("status", "success")
        result = data.get("result")
        error = data.get("error")
        duration_ms = data.get("duration_ms")

        # Map status string to enum
        status_map = {
            "success": ToolCallStatus.SUCCESS,
            "error": ToolCallStatus.ERROR,
            "validation_failed": ToolCallStatus.VALIDATION_FAILED
        }
        status = status_map.get(status_str, ToolCallStatus.SUCCESS)

        self.tools_panel.update_call(call_id, status, result, error, duration_ms)

    def _handle_chat_result(self, data: Dict) -> None:
        """Handle chat response from assistant."""
        self.is_waiting = False
        self.btn_send.configure(state="normal")
        self.message_input.configure(state="normal")

        # Stop spinner
        self.spinner.stop()
        self.spinner.grid_remove()  # Use grid_remove instead of pack_forget

        if data.get("success"):
            response = data.get("result", "")

            # Add role label
            role_label = ctk.CTkLabel(
                self.chat_frame,
                text="Assistant",
                font=ctk.CTkFont(size=9),
                text_color=("gray40", "gray60")
            )
            role_label.pack(fill="x", padx=(24, 0), pady=(8, 2), anchor="w")

            # Add message bubble
            bubble = MessageBubble(self.chat_frame, "assistant", response)
            # Scroll to show the top of the assistant's response
            self.after(50, lambda: self._scroll_to_widget(bubble))
            self.status_label.configure(text="✓ Complete")

            # Refresh conversation list (title may have changed)
            self._refresh_conversation_list()

            # Trigger UI refresh after assistant performs actions
            if self.on_action_performed:
                self.after(100, self.on_action_performed)
        else:
            error = data.get("error", "Unknown error")
            self.status_label.configure(text=f"❌ {error}")

    def _handle_ready_result(self, data: Dict) -> None:
        """Handle assistant ready notification."""
        if data.get("success"):
            self.status_label.configure(text=f"✓ Ready - {data.get('project', '')}")
        else:
            error = data.get("error", "Unknown error")
            self.status_label.configure(text=f"❌ {error}")

    def _toggle_verbose(self) -> None:
        """Toggle verbose output and task panels."""
        self.show_verbose = not self.show_verbose

        if self.show_verbose:
            self.verbose_container.grid()
            self.btn_verbose.configure(fg_color=("gray70", "gray40"))
        else:
            self.verbose_container.grid_remove()
            self.btn_verbose.configure(fg_color=("gray85", "gray25"))

    def add_verbose_log(self, message: str) -> None:
        """Add a message to the verbose output panel."""
        self.verbose_panel.add_log(message)

    def add_task(self, task_id: str, task_name: str, status: str = "PENDING") -> None:
        """Add a task to the task planning panel."""
        self.task_panel.add_task(task_id, task_name, status)

    def update_task(self, task_id: str, status: str) -> None:
        """Update task status in the task planning panel."""
        self.task_panel.update_task(task_id, status)

    def shutdown(self) -> None:
        """Shutdown the assistant controller."""
        self.controller.shutdown()

