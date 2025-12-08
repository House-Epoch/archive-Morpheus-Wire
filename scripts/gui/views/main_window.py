"""Main Window - Primary application window with 3-pane layout.

Layout:
┌─────────────────────────────────────────────────────────────────┐
│  [Toolbar: New | Open | Save | Refresh]              [Settings] │
├──────────┬─────────────────────────┬────────────────────────────┤
│          │                         │                            │
│ Navigator│     Content Tabs        │    Assistant Panel         │
│ (Files)  │  [Scripts][Refs][SB]    │    [Chat History]          │
│          │                         │    [Input Box]             │
│          │                         │                            │
├──────────┴─────────────────────────┴────────────────────────────┤
│  [Status Bar: Project Name | Status | Progress]                 │
└─────────────────────────────────────────────────────────────────┘
"""

from __future__ import annotations

import os
import queue
from pathlib import Path
from typing import Any, Dict, Optional

import customtkinter as ctk

from project_config import ProjectConfig
from omni_mind import get_omni_mind, OmniMind
from archive_manager import ArchiveManager
from gui.views.archive_browser import ArchiveBrowser
from gui.views.assistant_panel import AssistantPanel
from gui.views.scripts_tab import ScriptsTab
from gui.views.references_tab import ReferencesTab
from gui.views.storyboard_tab import StoryboardTab
from gui.utils import show_error, show_warning, show_info, confirm, format_error_message


class MainWindow(ctk.CTk):
    """Main application window with 3-pane layout."""
    
    # Window dimensions
    DEFAULT_WIDTH = 1400
    DEFAULT_HEIGHT = 900
    MIN_WIDTH = 1000
    MIN_HEIGHT = 600
    
    # Pane proportions (as fractions)
    NAVIGATOR_WIDTH = 0.18
    ASSISTANT_WIDTH = 0.28
    
    def __init__(self, result_queue: queue.Queue):
        """Initialize the main window.
        
        Args:
            result_queue: Queue for receiving background task results
        """
        super().__init__()

        self.result_queue = result_queue
        self.current_project: Optional[ProjectConfig] = None
        self.omni_mind: Optional[OmniMind] = None
        self.archive_manager: Optional[ArchiveManager] = None  # Archive manager for version tracking
        self.image_viewer_window: Optional[ctk.CTkToplevel] = None  # Single image viewer window

        # Configure window
        self.title("Prometheus Director")
        self.geometry(f"{self.DEFAULT_WIDTH}x{self.DEFAULT_HEIGHT}")
        self.minsize(self.MIN_WIDTH, self.MIN_HEIGHT)
        
        # Configure grid weights for resizing
        self.grid_rowconfigure(1, weight=1)  # Main content area
        self.grid_columnconfigure(0, weight=1)
        
        # Build UI components
        self._create_toolbar()
        self._create_main_panes()
        self._create_status_bar()

        # Set up keyboard shortcuts
        self._setup_keyboard_shortcuts()

        # Set initial status
        self._update_status("No project loaded", "Ready")
    
    def _create_toolbar(self) -> None:
        """Create the top toolbar with action buttons."""
        self.toolbar = ctk.CTkFrame(self, height=44, corner_radius=0, fg_color=("gray90", "gray15"))
        self.toolbar.grid(row=0, column=0, sticky="ew", padx=0, pady=0)
        self.toolbar.grid_columnconfigure(8, weight=1)  # Spacer (moved left to make room for right buttons)

        # Consistent button style with subtle border
        btn_style = {
            "corner_radius": 6,
            "border_width": 1,
            "border_color": ("gray70", "gray40"),
            "fg_color": ("gray85", "gray25"),
            "hover_color": ("gray75", "gray35"),
            "text_color": ("gray10", "gray90"),
        }

        # Left side buttons - text only, no icons
        self.btn_new = ctk.CTkButton(
            self.toolbar, text="New", width=70,
            command=self._on_new_project, **btn_style
        )
        self.btn_new.grid(row=0, column=0, padx=(12, 4), pady=8)

        self.btn_open = ctk.CTkButton(
            self.toolbar, text="Open", width=70,
            command=self._on_open_project, **btn_style
        )
        self.btn_open.grid(row=0, column=1, padx=4, pady=8)

        self.btn_save = ctk.CTkButton(
            self.toolbar, text="Save", width=70,
            command=self._on_save, state="disabled", **btn_style
        )
        self.btn_save.grid(row=0, column=2, padx=4, pady=8)

        self.btn_refresh = ctk.CTkButton(
            self.toolbar, text="Refresh", width=70,
            command=self._on_refresh, state="disabled", **btn_style
        )
        self.btn_refresh.grid(row=0, column=3, padx=4, pady=8)

        # Separator
        separator = ctk.CTkFrame(self.toolbar, width=1, height=24, fg_color=("gray70", "gray40"))
        separator.grid(row=0, column=4, padx=12, pady=8)

        # Pipeline buttons with accent colors and borders
        self.btn_writer = ctk.CTkButton(
            self.toolbar, text="Writer", width=80,
            command=self._on_run_writer, state="disabled",
            corner_radius=6, border_width=1,
            fg_color="#2d5a27", hover_color="#3d7a37",
            border_color="#4a8a42"
        )
        self.btn_writer.grid(row=0, column=5, padx=4, pady=8)

        self.btn_director = ctk.CTkButton(
            self.toolbar, text="Director", width=80,
            command=self._on_run_director, state="disabled",
            corner_radius=6, border_width=1,
            fg_color="#5a2d27", hover_color="#7a3d37",
            border_color="#8a4a42"
        )
        self.btn_director.grid(row=0, column=6, padx=4, pady=8)

        self.btn_generate = ctk.CTkButton(
            self.toolbar, text="Generate", width=80,
            command=self._on_generate_images, state="disabled",
            corner_radius=6, border_width=1,
            fg_color="#27455a", hover_color="#375a7a",
            border_color="#426a8a"
        )
        self.btn_generate.grid(row=0, column=7, padx=4, pady=8)

        # Right side - folder buttons and project label
        # Small folder buttons for quick access
        folder_btn_style = {
            "corner_radius": 4,
            "border_width": 1,
            "border_color": ("gray70", "gray40"),
            "fg_color": ("gray85", "gray25"),
            "hover_color": ("gray75", "gray35"),
            "text_color": ("gray10", "gray90"),
            "width": 55,
            "height": 26,
            "font": ctk.CTkFont(size=11),
        }

        # Spacer column (column 8 with weight=1)

        # Right-aligned buttons (columns 9, 10, 11)
        self.btn_config = ctk.CTkButton(
            self.toolbar, text="Config",
            command=self._on_open_config_folder,
            state="disabled",
            **folder_btn_style
        )
        self.btn_config.grid(row=0, column=9, padx=2, pady=8)

        self.btn_input = ctk.CTkButton(
            self.toolbar, text="Input",
            command=self._on_open_input_folder,
            state="disabled",
            **folder_btn_style
        )
        self.btn_input.grid(row=0, column=10, padx=2, pady=8)

        self.btn_output = ctk.CTkButton(
            self.toolbar, text="Output",
            command=self._on_open_output_folder,
            state="disabled",
            **folder_btn_style
        )
        self.btn_output.grid(row=0, column=11, padx=2, pady=8)

        # Project label (rightmost)
        self.project_label = ctk.CTkLabel(
            self.toolbar, text="",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=("gray30", "gray70")
        )
        self.project_label.grid(row=0, column=12, padx=12, pady=8)

    def _create_main_panes(self) -> None:
        """Create the 3-pane layout with resizable sections."""
        # Main container frame
        self.main_container = ctk.CTkFrame(self, corner_radius=0)
        self.main_container.grid(row=1, column=0, sticky="nsew", padx=0, pady=0)
        self.main_container.grid_rowconfigure(0, weight=1)
        self.main_container.grid_columnconfigure(0, weight=0)  # Navigator (fixed)
        self.main_container.grid_columnconfigure(1, weight=1)  # Content (expandable)
        self.main_container.grid_columnconfigure(2, weight=0)  # Assistant (fixed)

        # Calculate pane widths
        nav_width = int(self.DEFAULT_WIDTH * self.NAVIGATOR_WIDTH)
        assist_width = int(self.DEFAULT_WIDTH * self.ASSISTANT_WIDTH)

        # Left pane - Navigator
        self.navigator_frame = ctk.CTkFrame(
            self.main_container, width=nav_width, corner_radius=0
        )
        self.navigator_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 2), pady=0)
        self.navigator_frame.grid_propagate(False)
        self._create_navigator_content()

        # Center pane - Content Tabs
        self.content_frame = ctk.CTkFrame(self.main_container, corner_radius=0)
        self.content_frame.grid(row=0, column=1, sticky="nsew", padx=2, pady=0)
        self._create_content_tabs()

        # Right pane - Assistant
        self.assistant_frame = ctk.CTkFrame(
            self.main_container, width=assist_width, corner_radius=0
        )
        self.assistant_frame.grid(row=0, column=2, sticky="nsew", padx=(2, 0), pady=0)
        self.assistant_frame.grid_propagate(False)
        self._create_assistant_panel()

    def _create_navigator_content(self) -> None:
        """Create the navigator panel content with project list and file tree."""
        self.navigator_frame.grid_rowconfigure(1, weight=1)  # Project list
        self.navigator_frame.grid_rowconfigure(3, weight=2)  # File tree (more space)
        self.navigator_frame.grid_columnconfigure(0, weight=1)

        # Projects Header - clean text only
        nav_header = ctk.CTkLabel(
            self.navigator_frame, text="Projects",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=("gray30", "gray70")
        )
        nav_header.grid(row=0, column=0, padx=12, pady=(12, 6), sticky="w")

        # Scrollable project list with subtle border
        self.project_list_frame = ctk.CTkScrollableFrame(
            self.navigator_frame, height=140,
            corner_radius=6,
            fg_color=("gray95", "gray20"),
            border_width=1,
            border_color=("gray80", "gray35")
        )
        self.project_list_frame.grid(row=1, column=0, sticky="nsew", padx=8, pady=4)

        # Populate project list
        self._refresh_project_list()

        # Separator - subtle line
        separator = ctk.CTkFrame(self.navigator_frame, height=1, fg_color=("gray80", "gray35"))
        separator.grid(row=2, column=0, sticky="ew", padx=12, pady=8)

        # Archive Browser - replaces file tree, shows archived files from current tab
        self.archive_browser = ArchiveBrowser(self.navigator_frame)
        self.archive_browser.grid(row=3, column=0, sticky="nsew", padx=8, pady=(0, 8))
        self.navigator_frame.grid_rowconfigure(3, weight=3)

    def _refresh_project_list(self) -> None:
        """Refresh the list of projects in the navigator."""
        # Clear existing items
        for widget in self.project_list_frame.winfo_children():
            widget.destroy()

        # Find projects directory
        projects_dir = Path.cwd() / "projects"
        if not projects_dir.exists():
            # Try relative to script location
            projects_dir = Path(__file__).parent.parent.parent.parent / "projects"

        if not projects_dir.exists():
            no_projects = ctk.CTkLabel(
                self.project_list_frame,
                text="No projects folder found",
                text_color="gray"
            )
            no_projects.pack(pady=20)
            return

        # Get all project folders (directories that contain config/ or script/)
        project_folders = []
        for item in sorted(projects_dir.iterdir()):
            if item.is_dir():
                # Check if it looks like a project
                if (item / "config").exists() or (item / "script").exists():
                    project_folders.append(item)

        if not project_folders:
            no_projects = ctk.CTkLabel(
                self.project_list_frame,
                text="No projects found\n\nClick 'New Project' to create one",
                text_color="gray",
                justify="center"
            )
            no_projects.pack(pady=20)
            return

        # Create a button for each project
        for project_path in project_folders:
            self._create_project_button(project_path)

    def _create_project_button(self, project_path: Path) -> None:
        """Create a clickable project entry in the navigator - clean text only."""
        is_selected = self.current_project and project_path == self.current_project.project_dir

        # Project button - clean text only with subtle border
        btn = ctk.CTkButton(
            self.project_list_frame,
            text=project_path.name,
            anchor="w",
            height=32,
            corner_radius=6,
            border_width=1,
            border_color=("#3b82f6", "#3b82f6") if is_selected else ("gray75", "gray40"),
            fg_color=("gray90", "gray28") if is_selected else "transparent",
            hover_color=("gray85", "gray32"),
            text_color=("gray10", "gray90"),
            font=ctk.CTkFont(size=12),
            command=lambda p=project_path: self._load_project(p)
        )
        btn.pack(fill="x", pady=2, padx=2)

    def _create_content_tabs(self) -> None:
        """Create the content area with tabs."""
        self.content_frame.grid_rowconfigure(0, weight=1)
        self.content_frame.grid_columnconfigure(0, weight=1)

        # Tab view with callback for archive browser updates
        self.content_tabs = ctk.CTkTabview(self.content_frame)
        self.content_tabs.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)

        # Add tabs - clean text only
        self.tab_scripts = self.content_tabs.add("Scripts")
        self.tab_references = self.content_tabs.add("References")
        self.tab_storyboard = self.content_tabs.add("Storyboard")

        # Configure tab content
        for tab in [self.tab_scripts, self.tab_references, self.tab_storyboard]:
            tab.grid_rowconfigure(0, weight=1)
            tab.grid_columnconfigure(0, weight=1)

        # Create tab components with cross-tab callbacks
        self.scripts_tab = ScriptsTab(
            self.tab_scripts,
            on_shot_selected=self._on_shot_selected,
            on_edit_prompt=self._on_edit_prompt,
            fg_color="transparent"
        )
        self.scripts_tab.grid(row=0, column=0, sticky="nsew")

        self.references_tab = ReferencesTab(self.tab_references, fg_color="transparent")
        self.references_tab.grid(row=0, column=0, sticky="nsew")

        self.storyboard_tab = StoryboardTab(
            self.tab_storyboard,
            on_edit_image=self._on_edit_image,
            fg_color="transparent"
        )
        self.storyboard_tab.grid(row=0, column=0, sticky="nsew")

    def _create_assistant_panel(self) -> None:
        """Create the assistant chat panel using AssistantPanel component."""
        self.assistant_frame.grid_rowconfigure(0, weight=1)
        self.assistant_frame.grid_columnconfigure(0, weight=1)

        # Create the assistant panel component
        self.assistant_panel = AssistantPanel(
            self.assistant_frame,
            self.result_queue,
            on_action_performed=self._on_assistant_action,
            fg_color="transparent"
        )
        self.assistant_panel.grid(row=0, column=0, sticky="nsew")

    def _setup_keyboard_shortcuts(self) -> None:
        """Set up global keyboard shortcuts."""
        # Ctrl+N: New Project
        self.bind("<Control-n>", lambda e: self._on_new_project())
        self.bind("<Control-N>", lambda e: self._on_new_project())

        # Ctrl+O: Open Project
        self.bind("<Control-o>", lambda e: self._on_open_project())
        self.bind("<Control-O>", lambda e: self._on_open_project())

        # Ctrl+S: Save
        self.bind("<Control-s>", lambda e: self._on_save())
        self.bind("<Control-S>", lambda e: self._on_save())

        # F5: Refresh
        self.bind("<F5>", lambda e: self._on_refresh())

        # Ctrl+R: Refresh
        self.bind("<Control-r>", lambda e: self._on_refresh())
        self.bind("<Control-R>", lambda e: self._on_refresh())

        # Ctrl+1/2/3: Switch tabs
        self.bind("<Control-Key-1>", lambda e: self._switch_tab(0))
        self.bind("<Control-Key-2>", lambda e: self._switch_tab(1))
        self.bind("<Control-Key-3>", lambda e: self._switch_tab(2))

        # Escape: Clear selection / close dialogs
        self.bind("<Escape>", lambda e: self._on_escape())

        # Ctrl+W: Run Writer
        self.bind("<Control-w>", lambda e: self._on_writer())
        self.bind("<Control-W>", lambda e: self._on_writer())

        # Ctrl+D: Run Director
        self.bind("<Control-d>", lambda e: self._on_director())
        self.bind("<Control-D>", lambda e: self._on_director())

    def _on_content_tab_changed(self, event=None) -> None:
        """Handle content tab change - update archive browser."""
        current_tab = self.content_tabs.get()
        if hasattr(self, 'archive_browser'):
            self.archive_browser.set_current_tab(current_tab)

    def _switch_tab(self, index: int) -> None:
        """Switch to a specific content tab."""
        tabs = ["Scripts", "References", "Storyboard"]
        if 0 <= index < len(tabs):
            self.content_tabs.set(tabs[index])
            self._on_content_tab_changed()

    def _on_escape(self) -> None:
        """Handle Escape key - clear selections."""
        # Clear storyboard selection
        if hasattr(self, 'storyboard_tab'):
            self.storyboard_tab.selected_images.clear()
            self.storyboard_tab._update_selection_ui()
            self.storyboard_tab.clear_highlight()

    def _create_status_bar(self) -> None:
        """Create the bottom status bar."""
        self.status_bar = ctk.CTkFrame(self, height=30, corner_radius=0, fg_color=("gray88", "gray18"))
        self.status_bar.grid(row=2, column=0, sticky="ew", padx=0, pady=0)
        self.status_bar.grid_columnconfigure(1, weight=1)

        # Project status
        self.status_project = ctk.CTkLabel(
            self.status_bar, text="No project",
            font=ctk.CTkFont(size=11)
        )
        self.status_project.grid(row=0, column=0, padx=10, pady=5, sticky="w")

        # Separator
        sep1 = ctk.CTkLabel(self.status_bar, text="|", text_color="gray")
        sep1.grid(row=0, column=1, padx=5, pady=5, sticky="w")

        # Operation status
        self.status_operation = ctk.CTkLabel(
            self.status_bar, text="Ready",
            font=ctk.CTkFont(size=11)
        )
        self.status_operation.grid(row=0, column=2, padx=5, pady=5, sticky="w")

        # Progress bar (hidden by default)
        self.progress_bar = ctk.CTkProgressBar(self.status_bar, width=150)
        self.progress_bar.grid(row=0, column=3, padx=10, pady=5, sticky="e")
        self.progress_bar.set(0)
        self.progress_bar.grid_remove()  # Hide initially

        # Frame counter with spinner (hidden by default)
        self.frame_counter_label = ctk.CTkLabel(
            self.status_bar, text="",
            font=ctk.CTkFont(size=10)
        )
        self.frame_counter_label.grid(row=0, column=4, padx=5, pady=5, sticky="e")
        self.frame_counter_label.grid_remove()  # Hide initially

        # Spinner animation state
        self.spinner_frames = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
        self.spinner_index = 0

        # Stop button for generation (hidden by default)
        self.btn_stop_generation = ctk.CTkButton(
            self.status_bar, text="⏹️ Stop", width=70, height=20,
            fg_color="red", hover_color="darkred",
            command=self._on_stop_generation
        )
        self.btn_stop_generation.grid(row=0, column=5, padx=5, pady=5, sticky="e")
        self.btn_stop_generation.grid_remove()  # Hide initially

        # Reference to current generation dialog
        self.current_generation_dialog = None

    def _update_status(self, project: str, operation: str) -> None:
        """Update the status bar."""
        self.status_project.configure(text=project)
        self.status_operation.configure(text=operation)

    def _enable_project_buttons(self, enabled: bool = True) -> None:
        """Enable or disable project-dependent buttons."""
        state = "normal" if enabled else "disabled"
        self.btn_save.configure(state=state)
        self.btn_refresh.configure(state=state)
        self.btn_writer.configure(state=state)
        self.btn_director.configure(state=state)
        self.btn_generate.configure(state=state)
        self.btn_config.configure(state=state)
        self.btn_input.configure(state=state)
        self.btn_output.configure(state=state)

    # ─────────────────────────────────────────────────────────────
    # Event Handlers
    # ─────────────────────────────────────────────────────────────

    def _on_new_project(self) -> None:
        """Handle New Project button click - opens the Project Wizard."""
        from gui.views.project_wizard import ProjectWizard

        def on_wizard_complete(project_path):
            """Called when wizard creates a project successfully."""
            self._load_project(project_path)

        wizard = ProjectWizard(self, self.result_queue, on_complete=on_wizard_complete)

    def _on_open_project(self) -> None:
        """Handle Open Project button click."""
        from tkinter import filedialog

        # Open folder selection dialog
        folder = filedialog.askdirectory(
            title="Select Project Folder",
            initialdir=Path.cwd() / "projects"
        )

        if folder:
            self._load_project(Path(folder))

    def _load_project(self, project_path: Path) -> None:
        """Load a project from the given path."""
        try:
            # Check if it's a valid project (has config or script dir)
            if not (project_path / "config").exists() and not (project_path / "script").exists():
                self._show_error("Invalid Project",
                    f"'{project_path.name}' doesn't appear to be a Prometheus project.")
                return

            self.current_project = ProjectConfig(project_path.name)

            # Initialize archive manager for version tracking
            self.archive_manager = ArchiveManager(project_path)

            # Load OmniMind for relationship tracking
            try:
                self.omni_mind = get_omni_mind(self.current_project.project_name)
            except Exception as e:
                print(f"Warning: Could not load OmniMind: {e}")
                self.omni_mind = None

            # Update UI
            self.project_label.configure(text=self.current_project.project_name)
            self.title(f"Prometheus Director - {self.current_project.project_name}")
            self._update_status(self.current_project.project_name, "Project loaded")
            self._enable_project_buttons(True)

            # Refresh project list to highlight selected project
            self._refresh_project_list()

            # Load archive browser for this project
            self.archive_browser.set_archive_manager(self.archive_manager)

            # Load content tabs with OmniMind for relationship display
            self.scripts_tab.load_project(self.current_project, self.omni_mind)
            self.references_tab.load_project(self.current_project, self.omni_mind)
            self.storyboard_tab.load_project(self.current_project, self.omni_mind)

            # Load assistant for this project
            self.assistant_panel.load_project(self.current_project)

        except Exception as e:
            error_msg = format_error_message(e)
            self._show_error("Load Error", "Failed to load project.", error_msg)

    def _on_save(self) -> None:
        """Handle Save button click."""
        if self.current_project:
            self._update_status(self.current_project.project_name, "Saved")

    def _on_refresh(self) -> None:
        """Handle Refresh button click."""
        # Always refresh project list
        self._refresh_project_list()

        if self.current_project:
            self._load_project(self.current_project.project_dir)
            self._update_status(self.current_project.project_name, "Refreshed")
        else:
            self._update_status("No project", "Project list refreshed")

    def _open_folder_in_explorer(self, folder_path: Path) -> None:
        """Open a folder in the system file explorer."""
        import subprocess
        import sys

        if not folder_path.exists():
            folder_path.mkdir(parents=True, exist_ok=True)

        if sys.platform == "win32":
            subprocess.run(["explorer", str(folder_path)])
        elif sys.platform == "darwin":
            subprocess.run(["open", str(folder_path)])
        else:
            subprocess.run(["xdg-open", str(folder_path)])

    def _on_open_config_folder(self) -> None:
        """Open the project config folder."""
        if self.current_project:
            self._open_folder_in_explorer(self.current_project.config_dir)
            self._update_status(self.current_project.project_name, "Opened config folder")

    def _on_open_input_folder(self) -> None:
        """Open the project inputs folder."""
        if self.current_project:
            self._open_folder_in_explorer(self.current_project.inputs_dir)
            self._update_status(self.current_project.project_name, "Opened inputs folder")

    def _on_open_output_folder(self) -> None:
        """Open the project output folder."""
        if self.current_project:
            self._open_folder_in_explorer(self.current_project.output_dir)
            self._update_status(self.current_project.project_name, "Opened output folder")

    def _on_assistant_action(self) -> None:
        """Handle assistant action completion - refresh all views."""
        if self.current_project:
            # Refresh archive browser
            if hasattr(self, 'archive_browser'):
                self.archive_browser.refresh()

            # Refresh all content tabs
            self.scripts_tab.load_project(self.current_project, self.omni_mind)
            self.references_tab.load_project(self.current_project, self.omni_mind)
            self.storyboard_tab.load_project(self.current_project, self.omni_mind)

            self._update_status(self.current_project.project_name, "Updated")

    def _on_shot_selected(self, shot_id: str) -> None:
        """Handle shot selection in Scripts tab - highlight related storyboard images."""
        self.storyboard_tab.highlight_shot(shot_id)

    def _on_edit_prompt(self, shot_id: str, prompt: str) -> None:
        """Handle 'Edit with Assistant' from Scripts tab context menu."""
        # Truncate prompt for display
        prompt_preview = prompt[:100] + "..." if len(prompt) > 100 else prompt
        message = (
            f"I'd like to edit the prompt for SHOT {shot_id}. "
            f"Here's the current prompt:\n\n{prompt}\n\n"
            f"Please suggest improvements to make this prompt more visually descriptive."
        )
        self.assistant_panel.send_context_message(message)

    def _on_edit_image(self, img_path: Path, shot_id: str) -> None:
        """Handle 'Edit with Assistant' from Storyboard tab context menu."""
        # Check for batch edit marker
        if shot_id.startswith("BATCH:"):
            shot_list = shot_id[6:]  # Remove "BATCH:" prefix
            message = (
                f"I'd like to batch edit the following storyboard shots: {shot_list}\n\n"
                f"Please suggest consistent improvements or changes that could be applied "
                f"to all of these shots to improve visual coherence."
            )
        else:
            message = (
                f"I'd like to regenerate the storyboard image for SHOT {shot_id}. "
                f"The current image is: {img_path.name}\n\n"
                f"What changes would you suggest to improve this shot?"
            )
        self.assistant_panel.send_context_message(message)

    def _on_run_writer(self) -> None:
        """Handle Writer button click - opens the Writer Dialog."""
        if not self.current_project:
            return

        from gui.views.writer_dialog import WriterDialog

        def on_writer_complete():
            """Called when writer finishes successfully."""
            # Refresh scripts tab
            self.scripts_tab.load_project(self.current_project)
            self._update_status(self.current_project.project_name, "Writer complete")

        dialog = WriterDialog(self, self.current_project, on_complete=on_writer_complete)

    def _on_run_director(self) -> None:
        """Handle Director button click - opens the Director Dialog."""
        if not self.current_project:
            return

        from gui.views.director_dialog import DirectorDialog

        def on_director_complete():
            """Called when director finishes successfully."""
            # Refresh storyboard tab
            self.storyboard_tab.load_project(self.current_project)
            self._update_status(self.current_project.project_name, "Storyboard generated")

        dialog = DirectorDialog(self, self.current_project, on_complete=on_director_complete)

    def _on_generate_images(self) -> None:
        """Handle Generate button click."""
        if not self.current_project:
            return

        from gui.views.generate_dialog import GenerateDialog

        def on_complete():
            # Refresh storyboard tab after generation
            if hasattr(self, 'storyboard_tab'):
                self.storyboard_tab.refresh()
            # Hide progress bar when complete
            self.progress_bar.grid_remove()
            self.btn_stop_generation.grid_remove()
            self.current_generation_dialog = None

        dialog = GenerateDialog(self, self.current_project, on_complete=on_complete, main_window=self)
        dialog.focus()

    def show_generation_progress(self, dialog) -> None:
        """Show generation progress in status bar (called when modal closes)."""
        self.current_generation_dialog = dialog
        self.progress_bar.set(0)
        self.progress_bar.grid()  # Show progress bar
        self.frame_counter_label.grid()  # Show frame counter
        self.btn_stop_generation.grid()  # Show stop button
        self.spinner_index = 0  # Reset spinner
        self._update_status(self.current_project.project_name, "🎬 Generating storyboard...")
        self._animate_spinner()  # Start spinner animation

    def _animate_spinner(self) -> None:
        """Animate the spinner in the frame counter."""
        if not self.current_generation_dialog or not self.current_generation_dialog.running:
            return

        # Update spinner
        spinner = self.spinner_frames[self.spinner_index % len(self.spinner_frames)]
        self.spinner_index += 1

        # Get current frame count from dialog if available
        frame_text = getattr(self.current_generation_dialog, '_current_frame_text', "")
        if frame_text:
            self.frame_counter_label.configure(text=f"{spinner} {frame_text}")
        else:
            self.frame_counter_label.configure(text=spinner)

        # Schedule next animation frame (100ms)
        self.after(100, self._animate_spinner)

    def _on_stop_generation(self) -> None:
        """Stop the current generation."""
        if self.current_generation_dialog and self.current_generation_dialog.running:
            self.current_generation_dialog.cancelled.set()
            self.btn_stop_generation.configure(state="disabled")
            self._update_status(self.current_project.project_name, "⏹️ Stopping generation...")



    def _show_error(self, title: str, message: str, details: str = None) -> None:
        """Show an error dialog."""
        show_error(title, message, details)

    # ─────────────────────────────────────────────────────────────
    # Result Handling (from background threads)
    # ─────────────────────────────────────────────────────────────

    def handle_result(self, callback_type: str, data: Dict[str, Any]) -> None:
        """Handle results from background operations.

        Args:
            callback_type: Type of callback (e.g., "chat", "writer", "director")
            data: Result data dictionary
        """
        # Route chat-related results to assistant panel
        if callback_type in ("chat", "assistant_ready", "assistant_log", "assistant_task", "assistant_status"):
            self.assistant_panel.handle_result(callback_type, data)
        elif callback_type == "writer":
            self._handle_writer_result(data)
        elif callback_type == "director":
            self._handle_director_result(data)
        elif callback_type == "progress":
            self._handle_progress(data)

    def _handle_writer_result(self, data: Dict[str, Any]) -> None:
        """Handle writer pipeline result."""
        self.progress_bar.grid_remove()
        if data.get("success"):
            self._update_status(self.current_project.project_name, "Writer complete!")
        else:
            self._show_error("Writer Error", data.get("error", "Unknown error"))

    def _handle_director_result(self, data: Dict[str, Any]) -> None:
        """Handle director result."""
        self.progress_bar.grid_remove()
        if data.get("success"):
            self._update_status(self.current_project.project_name, "Director complete!")
        else:
            self._show_error("Director Error", data.get("error", "Unknown error"))

    def _handle_progress(self, data: Any) -> None:
        """Handle progress updates."""
        from gui.controllers.base_controller import ProgressEvent

        if isinstance(data, ProgressEvent):
            if data.event_type == "start":
                self.progress_bar.grid()
                self.progress_bar.set(0)
                self._update_status(
                    self.current_project.project_name if self.current_project else "No project",
                    data.operation
                )
            elif data.event_type == "progress":
                if data.total_steps > 0:
                    self.progress_bar.set(data.step / data.total_steps)
                self._update_status(
                    self.current_project.project_name if self.current_project else "No project",
                    data.message
                )
            elif data.event_type == "complete":
                self.progress_bar.grid_remove()
                status = "✓ " + data.message if data.success else "✗ " + data.message
                self._update_status(
                    self.current_project.project_name if self.current_project else "No project",
                    status
                )

    def open_image_viewer(self, img_path: Path) -> None:
        """Open an image in a single viewer window (only one can be open at a time)."""
        from pathlib import Path
        from PIL import Image
        from tkinter import messagebox

        if not isinstance(img_path, Path):
            img_path = Path(img_path)

        if not img_path.exists():
            messagebox.showerror("Error", f"Image not found:\n{img_path.name}")
            return

        # Close existing viewer if open
        if self.image_viewer_window and self.image_viewer_window.winfo_exists():
            self.image_viewer_window.destroy()

        # Create new viewer window
        viewer = ctk.CTkToplevel(self)
        viewer.title(img_path.name)
        self.image_viewer_window = viewer

        # Get screen dimensions
        screen_width = viewer.winfo_screenwidth()
        screen_height = viewer.winfo_screenheight()

        # Load the image
        try:
            pil_image = Image.open(img_path)
            orig_width, orig_height = pil_image.size

            # Calculate max size (80% of screen, max 1600x900)
            max_width = min(int(screen_width * 0.8), 1600)
            max_height = min(int(screen_height * 0.8), 900)

            # Scale to fit while preserving aspect ratio
            scale = min(max_width / orig_width, max_height / orig_height, 1.0)
            new_width = int(orig_width * scale)
            new_height = int(orig_height * scale)

            if scale < 1.0:
                pil_image = pil_image.resize((new_width, new_height), Image.Resampling.LANCZOS)

            ctk_image = ctk.CTkImage(light_image=pil_image, dark_image=pil_image, size=(new_width, new_height))

            # Set window size
            window_width = new_width + 40
            window_height = new_height + 100

            # Center on screen
            x = (screen_width - window_width) // 2
            y = (screen_height - window_height) // 2
            viewer.geometry(f"{window_width}x{window_height}+{x}+{y}")

            # Image label
            img_label = ctk.CTkLabel(viewer, image=ctk_image, text="")
            img_label.pack(padx=20, pady=(20, 10), expand=True)

            # Keep reference to prevent garbage collection
            viewer._ctk_image = ctk_image

            # Info label
            info_text = f"{img_path.name}  •  {orig_width}×{orig_height}"
            info_label = ctk.CTkLabel(viewer, text=info_text, text_color="gray")
            info_label.pack(pady=(0, 5))

            # Button frame
            btn_frame = ctk.CTkFrame(viewer, fg_color="transparent")
            btn_frame.pack(pady=(0, 15))

            # Open in explorer button
            btn_open = ctk.CTkButton(
                btn_frame, text="📂 Open in Explorer", width=140,
                command=lambda: self._open_folder(img_path.parent)
            )
            btn_open.pack(side="left", padx=5)

            # Close button
            btn_close = ctk.CTkButton(
                btn_frame, text="Close", width=100,
                fg_color="gray40", hover_color="gray50",
                command=viewer.destroy
            )
            btn_close.pack(side="left", padx=5)

            # Bind Escape to close
            viewer.bind("<Escape>", lambda e: viewer.destroy())

            # Track window closure
            def on_close():
                if self.image_viewer_window == viewer:
                    self.image_viewer_window = None
                viewer.destroy()

            viewer.protocol("WM_DELETE_WINDOW", on_close)

            # Focus the window
            viewer.focus_force()

        except Exception as e:
            viewer.destroy()
            self.image_viewer_window = None
            messagebox.showerror("Error", f"Failed to open image:\n{e}")

