"""Scripts Tab - Display pitch, story document, and storyboard prompts.

Layout:
┌─────────────────────────────────────────────────────────────────┐
│  📝 Scripts & Documents                            [Refresh]    │
├─────────────────────────────────────────────────────────────────┤
│  [Pitch] [Story] [Prompts]                                      │
├─────────────────────────────────────────────────────────────────┤
│  ┌─────────────────────────────────────────────────────────────┐│
│  │ Editable text area for selected document                    ││
│  │                                                             ││
│  │                                                             ││
│  └─────────────────────────────────────────────────────────────┘│
│                                                    [Save]       │
└─────────────────────────────────────────────────────────────────┘
"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from typing import Callable, List, Optional

import customtkinter as ctk

from project_config import ProjectConfig


class ScriptsTab(ctk.CTkFrame):
    """Scripts tab showing pitch, story document, and storyboard prompts."""

    def __init__(
        self,
        parent,
        on_shot_selected: Callable[[str], None] = None,
        on_edit_prompt: Callable[[str, str], None] = None,
        **kwargs
    ):
        super().__init__(parent, **kwargs)

        self.current_project: Optional[ProjectConfig] = None
        self.omni_mind = None  # OmniMind instance for relationship tracking
        self.shots: List = []  # List of Shot objects for prompts view
        self.selected_index: int = -1
        self.current_doc: str = "pitch"  # pitch, story, prompts
        self.on_shot_selected = on_shot_selected
        self.on_edit_prompt = on_edit_prompt
        self.unsaved_changes: bool = False

        self._create_ui()
    
    def _create_ui(self) -> None:
        """Create the scripts tab UI."""
        self.grid_rowconfigure(2, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # Header
        self._create_header()

        # Document tabs
        self._create_doc_tabs()

        # Main content area
        self._create_content()

        # Footer with save button
        self._create_footer()

    def _create_header(self) -> None:
        """Create the header with title and refresh button - clean text only."""
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 5))
        header.grid_columnconfigure(0, weight=1)

        title = ctk.CTkLabel(
            header, text="Scripts",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=("gray20", "gray80")
        )
        title.grid(row=0, column=0, sticky="w")

        # Status label
        self.status_label = ctk.CTkLabel(
            header, text="",
            font=ctk.CTkFont(size=11),
            text_color=("gray50", "gray60")
        )
        self.status_label.grid(row=0, column=1, padx=10)

        self.btn_refresh = ctk.CTkButton(
            header, text="Refresh", width=70,
            command=self._on_refresh,
            corner_radius=6, border_width=1,
            border_color=("gray70", "gray40"),
            fg_color=("gray85", "gray25"),
            hover_color=("gray75", "gray35"),
            text_color=("gray10", "gray90")
        )
        self.btn_refresh.grid(row=0, column=2, sticky="e")

    def _create_doc_tabs(self) -> None:
        """Create document type selector tabs - clean text only."""
        tabs_frame = ctk.CTkFrame(self, fg_color="transparent")
        tabs_frame.grid(row=1, column=0, sticky="ew", padx=12, pady=5)

        self.doc_tabs = ctk.CTkSegmentedButton(
            tabs_frame,
            values=["Pitch", "Story", "Prompts", "World"],
            command=self._on_doc_tab_changed,
            corner_radius=6
        )
        self.doc_tabs.set("Pitch")
        self.doc_tabs.pack(side="left")

    def _create_content(self) -> None:
        """Create the main content area."""
        self.content_frame = ctk.CTkFrame(self)
        self.content_frame.grid(row=2, column=0, sticky="nsew", padx=10, pady=5)
        self.content_frame.grid_rowconfigure(0, weight=1)
        self.content_frame.grid_columnconfigure(0, weight=1)

        # Main text editor (for pitch and story)
        self.doc_text = ctk.CTkTextbox(
            self.content_frame,
            wrap="word",
            font=ctk.CTkFont(size=13)
        )
        self.doc_text.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
        self.doc_text.bind("<<Modified>>", self._on_text_modified)
        self.doc_text.bind("<KeyRelease>", self._on_key_release)

        # Prompts view (split: shot list + detail)
        self.prompts_frame = ctk.CTkFrame(self.content_frame)
        self.prompts_frame.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
        self.prompts_frame.grid_rowconfigure(0, weight=1)
        self.prompts_frame.grid_columnconfigure(0, weight=1)
        self.prompts_frame.grid_columnconfigure(1, weight=3)
        self.prompts_frame.grid_remove()  # Hidden by default

        self._create_shot_list(self.prompts_frame)
        self._create_detail_view(self.prompts_frame)

        # World Bible view (table with characters, locations, props)
        self.world_frame = ctk.CTkFrame(self.content_frame)
        self.world_frame.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
        self.world_frame.grid_rowconfigure(1, weight=1)
        self.world_frame.grid_columnconfigure(0, weight=1)
        self.world_frame.grid_remove()  # Hidden by default

        self._create_world_view(self.world_frame)

    def _create_shot_list(self, parent) -> None:
        """Create the scrollable shot list for prompts view."""
        list_frame = ctk.CTkFrame(parent)
        list_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        list_frame.grid_rowconfigure(1, weight=1)
        list_frame.grid_columnconfigure(0, weight=1)

        list_header = ctk.CTkLabel(
            list_frame, text="Shots",
            font=ctk.CTkFont(size=12, weight="bold")
        )
        list_header.grid(row=0, column=0, padx=10, pady=5, sticky="w")

        self.shot_list = ctk.CTkScrollableFrame(list_frame)
        self.shot_list.grid(row=1, column=0, sticky="nsew", padx=5, pady=5)
        self.shot_list.grid_columnconfigure(0, weight=1)

    def _create_detail_view(self, parent) -> None:
        """Create the prompt detail view for prompts view."""
        detail_frame = ctk.CTkFrame(parent)
        detail_frame.grid(row=0, column=1, sticky="nsew", padx=(5, 0))
        detail_frame.grid_rowconfigure(1, weight=1)
        detail_frame.grid_columnconfigure(0, weight=1)

        self.detail_header = ctk.CTkLabel(
            detail_frame, text="Select a shot",
            font=ctk.CTkFont(size=14, weight="bold")
        )
        self.detail_header.grid(row=0, column=0, padx=10, pady=10, sticky="w")

        self.prompt_text = ctk.CTkTextbox(
            detail_frame,
            wrap="word",
            font=ctk.CTkFont(size=13)
        )
        self.prompt_text.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))
        self.prompt_text.configure(state="disabled")
        self.prompt_text.bind("<Button-3>", self._show_context_menu)

        # Context menu
        self.context_menu = tk.Menu(self, tearoff=0)
        self.context_menu.add_command(label="✏️ Edit with Assistant...", command=self._on_edit_with_assistant)
        self.context_menu.add_command(label="📋 Copy Prompt", command=self._on_copy_prompt)
        self.context_menu.add_separator()
        self.context_menu.add_command(label="🔄 Regenerate Image...", command=self._on_regenerate_image)

    def _create_world_view(self, parent) -> None:
        """Create the world bible view with parsed text sections."""
        import json

        # Header
        header = ctk.CTkFrame(parent, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=10, pady=10)
        header.grid_columnconfigure(0, weight=1)

        title = ctk.CTkLabel(
            header, text="World Bible",
            font=ctk.CTkFont(size=14, weight="bold")
        )
        title.grid(row=0, column=0, sticky="w")

        # Section selector
        self.world_section_tabs = ctk.CTkSegmentedButton(
            header,
            values=["Overview", "Characters", "Locations", "Props", "Elements"],
            command=self._on_world_section_changed,
            corner_radius=6
        )
        self.world_section_tabs.set("Overview")
        self.world_section_tabs.grid(row=0, column=1, sticky="e", padx=(10, 0))

        # Scrollable content frame
        self.world_content_frame = ctk.CTkScrollableFrame(parent)
        self.world_content_frame.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))
        self.world_content_frame.grid_columnconfigure(0, weight=1)

        self.world_data = {}  # Store loaded world bible data
        self.world_current_section = "overview"

    def _create_footer(self) -> None:
        """Create footer with save button."""
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=3, column=0, sticky="ew", padx=10, pady=(0, 10))
        footer.grid_columnconfigure(0, weight=1)

        self.btn_save = ctk.CTkButton(
            footer, text="💾 Save",
            width=100,
            command=self._on_save,
            state="disabled"
        )
        self.btn_save.pack(side="right")

        # Open in editor button
        self.btn_open_editor = ctk.CTkButton(
            footer, text="📝 Open in Editor",
            width=120,
            fg_color="transparent",
            border_width=1,
            command=self._on_open_in_editor
        )
        self.btn_open_editor.pack(side="right", padx=(0, 10))

    def _on_doc_tab_changed(self, value: str) -> None:
        """Handle document tab change."""
        # Check for unsaved changes
        if self.unsaved_changes:
            from tkinter import messagebox
            if not messagebox.askyesno("Unsaved Changes", "You have unsaved changes. Discard them?"):
                # Restore previous tab
                if self.current_doc == "pitch":
                    self.doc_tabs.set("Pitch")
                elif self.current_doc == "story":
                    self.doc_tabs.set("Story")
                elif self.current_doc == "prompts":
                    self.doc_tabs.set("Prompts")
                else:
                    self.doc_tabs.set("World")
                return

        # Switch document
        if value == "Pitch":
            self.current_doc = "pitch"
            self._show_doc_editor()
            self._load_pitch()
        elif value == "Story":
            self.current_doc = "story"
            self._show_doc_editor()
            self._load_story()
        elif value == "Prompts":
            self.current_doc = "prompts"
            self._show_prompts_view()
            self._load_shots()
        else:  # World
            self.current_doc = "world"
            self._show_world_view()
            self._load_world_bible()

    def _show_doc_editor(self) -> None:
        """Show the document text editor."""
        self.prompts_frame.grid_remove()
        self.doc_text.grid()
        self.btn_save.configure(state="disabled")
        self.unsaved_changes = False

    def _show_prompts_view(self) -> None:
        """Show the prompts split view."""
        self.doc_text.grid_remove()
        self.world_frame.grid_remove()
        self.prompts_frame.grid()
        self.btn_save.configure(state="disabled")

    def _show_world_view(self) -> None:
        """Show the world bible table view."""
        self.doc_text.grid_remove()
        self.prompts_frame.grid_remove()
        self.world_frame.grid()
        self.btn_save.configure(state="disabled")

    def _on_text_modified(self, event=None) -> None:
        """Handle text modification."""
        pass  # Using key release instead

    def _on_key_release(self, event=None) -> None:
        """Handle key release to track changes."""
        if self.current_doc in ("pitch", "story"):
            self.unsaved_changes = True
            self.btn_save.configure(state="normal")
            self.status_label.configure(text="● Unsaved changes", text_color="orange")

    def _load_pitch(self) -> None:
        """Load pitch.md content."""
        self.doc_text.delete("1.0", "end")

        if not self.current_project:
            self.doc_text.insert("1.0", "No project loaded")
            self.doc_text.configure(state="disabled")
            return

        pitch_path = self.current_project.script_dir / "pitch.md"
        if pitch_path.exists():
            content = pitch_path.read_text(encoding="utf-8")
            self.doc_text.insert("1.0", content)
            self.status_label.configure(text=f"📋 {pitch_path.name}", text_color="gray")
        else:
            # Create template
            template = f"""# {self.current_project.project_name} - Pitch

## Your Story Idea

Write your story concept here. Include:
- The main premise or logline
- Key characters and their motivations
- The setting and time period
- The central conflict or journey

---

[Start writing your pitch here...]
"""
            self.doc_text.insert("1.0", template)
            self.status_label.configure(text="📋 pitch.md (new)", text_color="gray")

        self.unsaved_changes = False
        self.btn_save.configure(state="disabled")

    def _load_story(self) -> None:
        """Load STORY_DOCUMENT.md content."""
        self.doc_text.delete("1.0", "end")

        if not self.current_project:
            self.doc_text.insert("1.0", "No project loaded")
            self.doc_text.configure(state="disabled")
            return

        story_path = self.current_project.script_dir / "STORY_DOCUMENT.md"
        if story_path.exists():
            content = story_path.read_text(encoding="utf-8")
            self.doc_text.insert("1.0", content)
            self.status_label.configure(text=f"📖 {story_path.name}", text_color="gray")
        else:
            self.doc_text.insert("1.0", "No STORY_DOCUMENT.md found.\n\nRun Prometheus Writer to generate the story from your pitch.")
            self.status_label.configure(text="📖 STORY_DOCUMENT.md (not found)", text_color="gray")

        self.unsaved_changes = False
        self.btn_save.configure(state="disabled")

    def _load_world_bible(self) -> None:
        """Load WORLD_BIBLE.json content."""
        import json

        # Clear previous data
        for widget in self.world_content_frame.winfo_children():
            widget.destroy()

        if not self.current_project:
            label = ctk.CTkLabel(
                self.world_content_frame, text="No project loaded",
                text_color="gray"
            )
            label.pack(padx=10, pady=10)
            return

        world_bible_path = self.current_project.script_dir / "WORLD_BIBLE.json"
        if not world_bible_path.exists():
            label = ctk.CTkLabel(
                self.world_content_frame,
                text="No WORLD_BIBLE.json found.\n\nRun Prometheus Writer to generate the world bible.",
                text_color="gray"
            )
            label.pack(padx=10, pady=10)
            self.status_label.configure(text="🌍 WORLD_BIBLE.json (not found)", text_color="gray")
            return

        try:
            with open(world_bible_path, 'r', encoding='utf-8') as f:
                self.world_data = json.load(f)
            self.status_label.configure(text="🌍 WORLD_BIBLE.json", text_color="gray")
            self._display_world_section()
        except Exception as e:
            label = ctk.CTkLabel(
                self.world_content_frame,
                text=f"Error loading WORLD_BIBLE.json:\n{e}",
                text_color="red"
            )
            label.pack(padx=10, pady=10)

    def _on_world_section_changed(self, value: str) -> None:
        """Handle world section change."""
        section_map = {
            "Overview": "overview",
            "Characters": "characters",
            "Locations": "locations",
            "Props": "props",
            "Elements": "elements"
        }
        self.world_current_section = section_map.get(value, "overview")
        self._display_world_section()

    def _display_world_section(self) -> None:
        """Display the world bible section as formatted text."""
        # Clear previous widgets
        for widget in self.world_content_frame.winfo_children():
            widget.destroy()

        if not self.world_data:
            return

        if self.world_current_section == "overview":
            self._display_overview()
        elif self.world_current_section == "characters":
            self._display_characters()
        elif self.world_current_section == "locations":
            self._display_locations()
        elif self.world_current_section == "props":
            self._display_props()
        elif self.world_current_section == "elements":
            self._display_elements()

    def _display_overview(self) -> None:
        """Display overview section."""
        # Title
        if self.world_data.get("title"):
            title_label = ctk.CTkLabel(
                self.world_content_frame,
                text=self.world_data["title"],
                font=ctk.CTkFont(size=16, weight="bold")
            )
            title_label.pack(anchor="w", padx=10, pady=(10, 5))

        # Logline
        if self.world_data.get("logline"):
            logline_label = ctk.CTkLabel(
                self.world_content_frame,
                text="Logline:",
                font=ctk.CTkFont(size=12, weight="bold")
            )
            logline_label.pack(anchor="w", padx=10, pady=(10, 2))

            logline_text = ctk.CTkLabel(
                self.world_content_frame,
                text=self.world_data["logline"],
                wraplength=600,
                justify="left"
            )
            logline_text.pack(anchor="w", padx=20, pady=(0, 10))

        # Genre
        if self.world_data.get("genre"):
            genre_label = ctk.CTkLabel(
                self.world_content_frame,
                text="Genre:",
                font=ctk.CTkFont(size=12, weight="bold")
            )
            genre_label.pack(anchor="w", padx=10, pady=(10, 2))

            genre_text = ctk.CTkLabel(
                self.world_content_frame,
                text=", ".join(self.world_data["genre"]) if isinstance(self.world_data["genre"], list) else str(self.world_data["genre"]),
                wraplength=600,
                justify="left"
            )
            genre_text.pack(anchor="w", padx=20, pady=(0, 10))

        # Tone
        if self.world_data.get("tone"):
            tone_label = ctk.CTkLabel(
                self.world_content_frame,
                text="Tone:",
                font=ctk.CTkFont(size=12, weight="bold")
            )
            tone_label.pack(anchor="w", padx=10, pady=(10, 2))

            tone_text = ctk.CTkLabel(
                self.world_content_frame,
                text=", ".join(self.world_data["tone"]) if isinstance(self.world_data["tone"], list) else str(self.world_data["tone"]),
                wraplength=600,
                justify="left"
            )
            tone_text.pack(anchor="w", padx=20, pady=(0, 10))

        # Temporal Setting
        if self.world_data.get("temporal_setting"):
            temporal = self.world_data["temporal_setting"]
            temporal_label = ctk.CTkLabel(
                self.world_content_frame,
                text="Temporal Setting:",
                font=ctk.CTkFont(size=12, weight="bold")
            )
            temporal_label.pack(anchor="w", padx=10, pady=(10, 2))

            if isinstance(temporal, dict):
                if temporal.get("era"):
                    era_text = ctk.CTkLabel(
                        self.world_content_frame,
                        text=f"Era: {temporal['era']}",
                        wraplength=600,
                        justify="left"
                    )
                    era_text.pack(anchor="w", padx=20, pady=2)
                if temporal.get("duration"):
                    duration_text = ctk.CTkLabel(
                        self.world_content_frame,
                        text=f"Duration: {temporal['duration']}",
                        wraplength=600,
                        justify="left"
                    )
                    duration_text.pack(anchor="w", padx=20, pady=2)

    def _display_characters(self) -> None:
        """Display characters section."""
        characters = self.world_data.get("characters", [])
        if not characters:
            label = ctk.CTkLabel(
                self.world_content_frame,
                text="No characters defined",
                text_color="gray"
            )
            label.pack(padx=10, pady=10)
            return

        for char in characters:
            self._create_entity_box(char, "character")

    def _display_locations(self) -> None:
        """Display locations section."""
        locations = self.world_data.get("locations", [])
        if not locations:
            label = ctk.CTkLabel(
                self.world_content_frame,
                text="No locations defined",
                text_color="gray"
            )
            label.pack(padx=10, pady=10)
            return

        for loc in locations:
            self._create_entity_box(loc, "location")

    def _display_props(self) -> None:
        """Display props section."""
        props = self.world_data.get("props", [])
        if not props:
            label = ctk.CTkLabel(
                self.world_content_frame,
                text="No props defined",
                text_color="gray"
            )
            label.pack(padx=10, pady=10)
            return

        for prop in props:
            self._create_entity_box(prop, "prop")

    def _display_elements(self) -> None:
        """Display key elements section."""
        elements = self.world_data.get("key_elements", {})
        if not elements:
            label = ctk.CTkLabel(
                self.world_content_frame,
                text="No key elements defined",
                text_color="gray"
            )
            label.pack(padx=10, pady=10)
            return

        for key, value in elements.items():
            section_label = ctk.CTkLabel(
                self.world_content_frame,
                text=key.replace("_", " ").title(),
                font=ctk.CTkFont(size=12, weight="bold")
            )
            section_label.pack(anchor="w", padx=10, pady=(10, 2))

            value_text = ctk.CTkLabel(
                self.world_content_frame,
                text=str(value),
                wraplength=600,
                justify="left"
            )
            value_text.pack(anchor="w", padx=20, pady=(0, 10))

    def _create_entity_box(self, entity: dict, entity_type: str) -> None:
        """Create a text box for an entity (character, location, or prop)."""
        # Entity header with name and ID
        header_text = f"{entity.get('name', 'Unknown')} [{entity.get('id', 'N/A')}]"
        header_label = ctk.CTkLabel(
            self.world_content_frame,
            text=header_text,
            font=ctk.CTkFont(size=12, weight="bold")
        )
        header_label.pack(anchor="w", padx=10, pady=(10, 5))

        # Description
        if entity.get("description"):
            desc_label = ctk.CTkLabel(
                self.world_content_frame,
                text=entity["description"],
                wraplength=600,
                justify="left"
            )
            desc_label.pack(anchor="w", padx=20, pady=(0, 5))

        # Visual keywords
        if entity.get("visual_keywords"):
            keywords_text = "Visual Keywords: " + ", ".join(entity["visual_keywords"])
            keywords_label = ctk.CTkLabel(
                self.world_content_frame,
                text=keywords_text,
                wraplength=600,
                justify="left",
                text_color=("gray40", "gray60")
            )
            keywords_label.pack(anchor="w", padx=20, pady=(0, 5))

        # Role (for characters)
        if entity_type == "character" and entity.get("role"):
            role_label = ctk.CTkLabel(
                self.world_content_frame,
                text=f"Role: {entity['role']}",
                text_color=("gray40", "gray60")
            )
            role_label.pack(anchor="w", padx=20, pady=(0, 10))

    def _on_save(self) -> None:
        """Save the current document."""
        if not self.current_project:
            return

        content = self.doc_text.get("1.0", "end-1c")

        if self.current_doc == "pitch":
            path = self.current_project.script_dir / "pitch.md"
        elif self.current_doc == "story":
            path = self.current_project.script_dir / "STORY_DOCUMENT.md"
        else:
            return

        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            self.unsaved_changes = False
            self.btn_save.configure(state="disabled")
            self.status_label.configure(text=f"✓ Saved {path.name}", text_color="green")
            self.after(2000, lambda: self.status_label.configure(
                text=f"{'📋' if self.current_doc == 'pitch' else '📖'} {path.name}",
                text_color="gray"
            ))
        except Exception as e:
            from tkinter import messagebox
            messagebox.showerror("Save Error", f"Failed to save: {e}")

    def _on_open_in_editor(self) -> None:
        """Open current document in system editor."""
        if not self.current_project:
            return

        import subprocess
        import sys

        if self.current_doc == "pitch":
            path = self.current_project.script_dir / "pitch.md"
        elif self.current_doc == "story":
            path = self.current_project.script_dir / "STORY_DOCUMENT.md"
        else:
            path = self.current_project.storyboard_prompts_path

        if path.exists():
            if sys.platform == "win32":
                subprocess.run(["start", "", str(path)], shell=True)
            elif sys.platform == "darwin":
                subprocess.run(["open", str(path)])
            else:
                subprocess.run(["xdg-open", str(path)])

    def _show_context_menu(self, event) -> None:
        """Show context menu on right-click."""
        if self.selected_index >= 0:
            try:
                self.context_menu.tk_popup(event.x_root, event.y_root)
            finally:
                self.context_menu.grab_release()

    def _on_edit_with_assistant(self) -> None:
        """Send prompt to assistant for editing."""
        if self.selected_index < 0 or self.selected_index >= len(self.shots):
            return
        shot = self.shots[self.selected_index]
        if self.on_edit_prompt:
            self.on_edit_prompt(shot.id, shot.prompt)

    def _on_copy_prompt(self) -> None:
        """Copy prompt to clipboard."""
        if self.selected_index < 0 or self.selected_index >= len(self.shots):
            return
        shot = self.shots[self.selected_index]
        self.clipboard_clear()
        self.clipboard_append(shot.prompt)

    def _on_regenerate_image(self) -> None:
        """Regenerate storyboard image for this shot."""
        pass

    def load_project(self, project: ProjectConfig, omni_mind=None) -> None:
        """Load content from a project.

        Args:
            project: Project configuration
            omni_mind: Optional OmniMind instance for relationship tracking
        """
        self.current_project = project
        self.omni_mind = omni_mind
        self.unsaved_changes = False

        # Load based on current tab
        if self.current_doc == "pitch":
            self._load_pitch()
        elif self.current_doc == "story":
            self._load_story()
        else:
            self._load_shots()

    def _load_shots(self) -> None:
        """Parse and load shots from Storyboard_Prompts.txt."""
        # Clear existing
        for widget in self.shot_list.winfo_children():
            widget.destroy()
        self.shots = []
        self.selected_index = -1

        if not self.current_project:
            self._show_placeholder("No project loaded")
            return

        prompts_path = self.current_project.storyboard_prompts_path
        if not prompts_path.exists():
            self._show_placeholder("No Storyboard_Prompts.txt found.\n\nRun Prometheus Writer to generate prompts.")
            return

        # Import and parse
        try:
            from storyboard import parse_storyboard
            self.shots = parse_storyboard(prompts_path)
        except Exception as e:
            self._show_placeholder(f"Error parsing: {e}")
            return

        if not self.shots:
            self._show_placeholder("No shots found in file")
            return

        self.status_label.configure(text=f"🎬 {len(self.shots)} shots", text_color="gray")

        # Create shot buttons
        for idx, shot in enumerate(self.shots):
            self._create_shot_button(idx, shot)

        # Select first shot
        if self.shots:
            self._select_shot(0)

    def _show_placeholder(self, message: str) -> None:
        """Show a placeholder message in the shot list."""
        for widget in self.shot_list.winfo_children():
            widget.destroy()

        placeholder = ctk.CTkLabel(
            self.shot_list,
            text=message,
            text_color="gray"
        )
        placeholder.grid(row=0, column=0, pady=20)

    def _create_shot_button(self, idx: int, shot) -> None:
        """Create a button for a shot in the list."""
        # Truncate title if too long
        title = shot.title[:25] + "..." if len(shot.title) > 25 else shot.title
        text = f"{shot.id} | {title}"

        btn = ctk.CTkButton(
            self.shot_list,
            text=text,
            anchor="w",
            fg_color="transparent",
            hover_color=("gray75", "gray25"),
            text_color=("gray10", "gray90"),
            height=28,
            command=lambda i=idx: self._select_shot(i)
        )
        btn.grid(row=idx, column=0, sticky="ew", pady=1)
        btn._shot_idx = idx  # Store index for highlighting

    def _select_shot(self, idx: int) -> None:
        """Select a shot and display its details."""
        if idx < 0 or idx >= len(self.shots):
            return

        self.selected_index = idx
        shot = self.shots[idx]

        # Update button highlighting
        for widget in self.shot_list.winfo_children():
            if hasattr(widget, '_shot_idx'):
                if widget._shot_idx == idx:
                    widget.configure(fg_color=("gray70", "gray30"))
                else:
                    widget.configure(fg_color="transparent")

        # Update detail view
        self.detail_header.configure(text=f"SHOT {shot.id} | {shot.title}")

        self.prompt_text.configure(state="normal")
        self.prompt_text.delete("1.0", "end")
        self.prompt_text.insert("1.0", shot.prompt)
        self.prompt_text.configure(state="disabled")

        # Notify callback for resource highlighting
        if self.on_shot_selected:
            self.on_shot_selected(shot.id)

    def _on_refresh(self) -> None:
        """Refresh current document."""
        if self.current_doc == "pitch":
            self._load_pitch()
        elif self.current_doc == "story":
            self._load_story()
        else:
            self._load_shots()

    def clear(self) -> None:
        """Clear the tab content."""
        self.current_project = None
        self.shots = []
        self.selected_index = -1
        self.unsaved_changes = False
        self.doc_text.delete("1.0", "end")
        self.doc_text.insert("1.0", "No project loaded")
        self._show_placeholder("No project loaded")
        self.detail_header.configure(text="Select a shot")
        self.prompt_text.configure(state="normal")
        self.prompt_text.delete("1.0", "end")
        self.prompt_text.configure(state="disabled")
        self.status_label.configure(text="", text_color="gray")
        self.btn_save.configure(state="disabled")

