"""Reasoning Panel - Shows transparent reasoning process like Augment.

Displays the assistant's reasoning steps in real-time with:
- Intent analysis (what the user wants)
- Context retrieved (files/tags found)
- Tool selection (which tools will be used)
- Execution plan (step-by-step plan)
- Reflection (quality assessment)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Any

import customtkinter as ctk


class ReasoningPhase(Enum):
    """Phases of the reasoning process."""
    INTENT = "intent"
    CONTEXT = "context"
    PLANNING = "planning"
    EXECUTION = "execution"
    REFLECTION = "reflection"


@dataclass
class ReasoningStep:
    """A single reasoning step."""
    phase: ReasoningPhase
    content: str
    confidence: float = 1.0
    timestamp: datetime = field(default_factory=datetime.now)
    details: Dict[str, Any] = field(default_factory=dict)


class ReasoningStepWidget(ctk.CTkFrame):
    """Widget displaying a single reasoning step."""
    
    PHASE_ICONS = {
        ReasoningPhase.INTENT: "🎯",
        ReasoningPhase.CONTEXT: "📚",
        ReasoningPhase.PLANNING: "📋",
        ReasoningPhase.EXECUTION: "⚡",
        ReasoningPhase.REFLECTION: "🪞"
    }
    
    PHASE_COLORS = {
        ReasoningPhase.INTENT: "#3498db",      # Blue
        ReasoningPhase.CONTEXT: "#9b59b6",     # Purple
        ReasoningPhase.PLANNING: "#f39c12",    # Orange
        ReasoningPhase.EXECUTION: "#27ae60",   # Green
        ReasoningPhase.REFLECTION: "#1abc9c"   # Teal
    }
    
    def __init__(self, parent, step: ReasoningStep, **kwargs):
        super().__init__(parent, fg_color=("gray90", "gray20"), corner_radius=6, **kwargs)
        
        self.step = step
        self.is_expanded = False
        
        # Header with icon and phase name
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=6, pady=(6, 3))
        
        icon = self.PHASE_ICONS.get(step.phase, "•")
        color = self.PHASE_COLORS.get(step.phase, "gray")
        
        phase_label = ctk.CTkLabel(
            header,
            text=f"{icon} {step.phase.value.upper()}",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color=color
        )
        phase_label.pack(side="left")
        
        # Confidence indicator
        conf_pct = int(step.confidence * 100)
        conf_label = ctk.CTkLabel(
            header,
            text=f"{conf_pct}%",
            font=ctk.CTkFont(size=9),
            text_color="gray"
        )
        conf_label.pack(side="right")
        
        # Content
        content_label = ctk.CTkLabel(
            self,
            text=step.content[:150] + ("..." if len(step.content) > 150 else ""),
            font=ctk.CTkFont(size=10),
            text_color=("gray20", "gray80"),
            anchor="w",
            justify="left",
            wraplength=280
        )
        content_label.pack(fill="x", padx=8, pady=(0, 6))
        
        # Expandable details (hidden by default)
        if step.details:
            self.details_frame = ctk.CTkFrame(self, fg_color=("gray85", "gray25"))
            self.details_text = ctk.CTkLabel(
                self.details_frame,
                text=self._format_details(step.details),
                font=ctk.CTkFont(size=9, family="monospace"),
                text_color=("gray30", "gray70"),
                anchor="w",
                justify="left"
            )
            self.details_text.pack(fill="x", padx=6, pady=4)
            # Initially hidden
            self.details_frame.pack_forget()
            
            # Make clickable to expand
            self.bind("<Button-1>", self._toggle_details)
            content_label.bind("<Button-1>", self._toggle_details)
    
    def _format_details(self, details: Dict) -> str:
        """Format details dict for display."""
        lines = []
        for key, value in details.items():
            if isinstance(value, list):
                lines.append(f"{key}: {len(value)} items")
            else:
                lines.append(f"{key}: {str(value)[:50]}")
        return "\n".join(lines[:5])  # Limit to 5 lines
    
    def _toggle_details(self, event=None):
        """Toggle details visibility."""
        if hasattr(self, 'details_frame'):
            if self.is_expanded:
                self.details_frame.pack_forget()
            else:
                self.details_frame.pack(fill="x", padx=6, pady=(0, 6))
            self.is_expanded = not self.is_expanded


class ReasoningBoxPanel(ctk.CTkFrame):
    """Panel showing the reasoning process with collapsible sections."""
    
    def __init__(self, parent, **kwargs):
        super().__init__(parent, fg_color=("gray92", "gray15"), corner_radius=8, **kwargs)
        
        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=10, pady=(8, 5))
        
        title = ctk.CTkLabel(
            header,
            text="🧠 Reasoning",
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=("gray20", "gray80")
        )
        title.pack(side="left")
        
        # Clear button
        self.btn_clear = ctk.CTkButton(
            header, text="Clear", width=40, height=20,
            command=self.clear,
            font=ctk.CTkFont(size=9),
            fg_color=("gray80", "gray30"),
            hover_color=("gray70", "gray40"),
            text_color=("gray30", "gray80")
        )
        self.btn_clear.pack(side="right")

        # Scrollable container for reasoning steps
        self.steps_frame = ctk.CTkScrollableFrame(
            self,
            fg_color="transparent",
            height=200
        )
        self.steps_frame.pack(fill="both", expand=True, padx=6, pady=(0, 6))

        # Store step widgets
        self.step_widgets: List[ReasoningStepWidget] = []

        # Current phase indicator
        self.current_phase: Optional[ReasoningPhase] = None

    def add_step(self, phase: ReasoningPhase, content: str,
                 confidence: float = 1.0, details: Dict = None):
        """Add a reasoning step to the panel."""
        step = ReasoningStep(
            phase=phase,
            content=content,
            confidence=confidence,
            details=details or {}
        )

        widget = ReasoningStepWidget(self.steps_frame, step)
        widget.pack(fill="x", pady=2)
        self.step_widgets.append(widget)
        self.current_phase = phase

        # Auto-scroll to bottom
        self.steps_frame._parent_canvas.yview_moveto(1.0)

    def add_intent(self, content: str, confidence: float = 1.0):
        """Add an intent analysis step."""
        self.add_step(ReasoningPhase.INTENT, content, confidence)

    def add_context(self, content: str, details: Dict = None, confidence: float = 1.0):
        """Add a context retrieval step."""
        self.add_step(ReasoningPhase.CONTEXT, content, confidence, details)

    def add_planning(self, content: str, details: Dict = None, confidence: float = 1.0):
        """Add a planning step."""
        self.add_step(ReasoningPhase.PLANNING, content, confidence, details)

    def add_execution(self, content: str, details: Dict = None, confidence: float = 1.0):
        """Add an execution step."""
        self.add_step(ReasoningPhase.EXECUTION, content, confidence, details)

    def add_reflection(self, content: str, confidence: float = 1.0):
        """Add a reflection step."""
        self.add_step(ReasoningPhase.REFLECTION, content, confidence)

    def clear(self):
        """Clear all reasoning steps."""
        for widget in self.step_widgets:
            widget.destroy()
        self.step_widgets.clear()
        self.current_phase = None

    def get_step_count(self) -> int:
        """Get the number of reasoning steps."""
        return len(self.step_widgets)

