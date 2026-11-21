"""Hierarchical Task Panel - Shows tasks with parent-child relationships.

Displays tasks in a tree structure with:
- Collapsible parent tasks
- Indented child tasks
- Progress indicators
- Status colors
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Any

import customtkinter as ctk


class TaskStatus(Enum):
    """Status of a task."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETE = "complete"
    FAILED = "failed"
    BLOCKED = "blocked"


STATUS_COLORS = {
    TaskStatus.PENDING: "gray",
    TaskStatus.IN_PROGRESS: "#f39c12",  # Orange
    TaskStatus.COMPLETE: "#27ae60",     # Green
    TaskStatus.FAILED: "#e74c3c",       # Red
    TaskStatus.BLOCKED: "#9b59b6"       # Purple
}

STATUS_ICONS = {
    TaskStatus.PENDING: "○",
    TaskStatus.IN_PROGRESS: "◐",
    TaskStatus.COMPLETE: "●",
    TaskStatus.FAILED: "✗",
    TaskStatus.BLOCKED: "◌"
}


@dataclass
class HierarchicalTask:
    """A task that can have children."""
    id: str
    name: str
    status: TaskStatus = TaskStatus.PENDING
    parent_id: Optional[str] = None
    children: List[str] = field(default_factory=list)
    description: str = ""
    created_at: datetime = field(default_factory=datetime.now)
    completed_at: Optional[datetime] = None


class TaskWidget(ctk.CTkFrame):
    """Widget displaying a single task with indentation."""
    
    def __init__(self, parent, task: HierarchicalTask, depth: int = 0, 
                 on_toggle: callable = None, **kwargs):
        super().__init__(parent, fg_color=("gray85", "gray22"), corner_radius=4, **kwargs)
        
        self.task = task
        self.depth = depth
        self.is_expanded = True
        self.on_toggle = on_toggle
        
        # Indentation based on depth
        indent = depth * 20
        
        # Main row
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=(indent + 6, 6), pady=4)
        
        # Expand/collapse button for parent tasks
        if task.children:
            self.expand_btn = ctk.CTkButton(
                row, text="▼", width=16, height=16,
                command=self._toggle_expand,
                fg_color="transparent",
                hover_color=("gray75", "gray35"),
                text_color=("gray40", "gray60"),
                font=ctk.CTkFont(size=8)
            )
            self.expand_btn.pack(side="left", padx=(0, 4))
        
        # Status icon
        color = STATUS_COLORS.get(task.status, "gray")
        icon = STATUS_ICONS.get(task.status, "○")
        
        self.status_icon = ctk.CTkLabel(
            row, text=icon,
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=color
        )
        self.status_icon.pack(side="left", padx=(0, 6))
        
        # Task name
        self.name_label = ctk.CTkLabel(
            row, text=task.name,
            font=ctk.CTkFont(size=10),
            text_color=("gray20", "gray80"),
            anchor="w"
        )
        self.name_label.pack(side="left", fill="x", expand=True)
        
        # Status text
        self.status_label = ctk.CTkLabel(
            row, text=task.status.value.upper(),
            font=ctk.CTkFont(size=8),
            text_color=color
        )
        self.status_label.pack(side="right")
    
    def _toggle_expand(self):
        """Toggle expansion state."""
        self.is_expanded = not self.is_expanded
        if hasattr(self, 'expand_btn'):
            self.expand_btn.configure(text="▼" if self.is_expanded else "▶")
        if self.on_toggle:
            self.on_toggle(self.task.id, self.is_expanded)
    
    def update_status(self, status: TaskStatus):
        """Update the task status."""
        self.task.status = status
        color = STATUS_COLORS.get(status, "gray")
        icon = STATUS_ICONS.get(status, "○")
        
        self.status_icon.configure(text=icon, text_color=color)
        self.status_label.configure(text=status.value.upper(), text_color=color)
        
        if status == TaskStatus.COMPLETE:
            self.task.completed_at = datetime.now()


class HierarchicalTaskPanel(ctk.CTkFrame):
    """Panel showing hierarchical tasks with collapsible sections."""
    
    def __init__(self, parent, **kwargs):
        super().__init__(parent, fg_color=("gray92", "gray15"), corner_radius=8, **kwargs)
        
        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=10, pady=(8, 5))
        
        title = ctk.CTkLabel(
            header, text="📋 Task Planning",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=("gray20", "gray80")
        )
        title.pack(side="left")

        # Progress indicator
        self.progress_label = ctk.CTkLabel(
            header, text="0/0",
            font=ctk.CTkFont(size=9),
            text_color="gray"
        )
        self.progress_label.pack(side="right")

        # Scrollable container
        self.tasks_frame = ctk.CTkScrollableFrame(self, fg_color="transparent", height=150)
        self.tasks_frame.pack(fill="both", expand=True, padx=6, pady=(0, 6))

        # Task storage
        self.tasks: Dict[str, HierarchicalTask] = {}
        self.task_widgets: Dict[str, TaskWidget] = {}
        self.expanded_state: Dict[str, bool] = {}

    def add_task(self, task_id: str, name: str, status: str = "pending",
                 parent_id: str = None, description: str = "") -> None:
        """Add a task to the panel."""
        # Convert status string to enum
        status_enum = TaskStatus.PENDING
        status_lower = status.lower().replace("_", " ")
        for s in TaskStatus:
            if s.value == status_lower or s.name.lower() == status_lower:
                status_enum = s
                break

        task = HierarchicalTask(
            id=task_id,
            name=name,
            status=status_enum,
            parent_id=parent_id,
            description=description
        )

        self.tasks[task_id] = task

        # Update parent's children list
        if parent_id and parent_id in self.tasks:
            if task_id not in self.tasks[parent_id].children:
                self.tasks[parent_id].children.append(task_id)

        # Rebuild the display
        self._rebuild_display()

    def update_task(self, task_id: str, status: str) -> None:
        """Update a task's status."""
        if task_id not in self.tasks:
            return

        # Convert status string to enum
        status_enum = TaskStatus.PENDING
        status_lower = status.lower().replace("_", " ")
        for s in TaskStatus:
            if s.value == status_lower or s.name.lower() == status_lower:
                status_enum = s
                break

        self.tasks[task_id].status = status_enum

        if task_id in self.task_widgets:
            self.task_widgets[task_id].update_status(status_enum)

        self._update_progress()

    def _rebuild_display(self) -> None:
        """Rebuild the task display from scratch."""
        # Clear existing widgets
        for widget in self.task_widgets.values():
            widget.destroy()
        self.task_widgets.clear()

        # Find root tasks (no parent)
        root_tasks = [t for t in self.tasks.values() if t.parent_id is None]

        # Build tree recursively
        for task in root_tasks:
            self._add_task_widget(task, depth=0)

        self._update_progress()

    def _add_task_widget(self, task: HierarchicalTask, depth: int) -> None:
        """Add a task widget and its children."""
        widget = TaskWidget(
            self.tasks_frame, task, depth,
            on_toggle=self._on_task_toggle
        )
        widget.pack(fill="x", pady=1)
        self.task_widgets[task.id] = widget

        # Add children if expanded
        is_expanded = self.expanded_state.get(task.id, True)
        if is_expanded:
            for child_id in task.children:
                if child_id in self.tasks:
                    self._add_task_widget(self.tasks[child_id], depth + 1)

    def _on_task_toggle(self, task_id: str, is_expanded: bool) -> None:
        """Handle task expand/collapse toggle."""
        self.expanded_state[task_id] = is_expanded
        self._rebuild_display()

    def _update_progress(self) -> None:
        """Update the progress indicator."""
        total = len(self.tasks)
        completed = sum(1 for t in self.tasks.values() if t.status == TaskStatus.COMPLETE)
        self.progress_label.configure(text=f"{completed}/{total}")

    def clear(self) -> None:
        """Clear all tasks."""
        for widget in self.task_widgets.values():
            widget.destroy()
        self.task_widgets.clear()
        self.tasks.clear()
        self.expanded_state.clear()
        self._update_progress()

    def get_task_count(self) -> int:
        """Get the total number of tasks."""
        return len(self.tasks)

    def get_completed_count(self) -> int:
        """Get the number of completed tasks."""
        return sum(1 for t in self.tasks.values() if t.status == TaskStatus.COMPLETE)

