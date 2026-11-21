"""Director Dialog - Create beats and storyboard prompts from story.

The Director is responsible for:
- Taking the story document from Writer
- Creating beat sheets (inject cuts, pacing, shot types)
- Generating storyboard prompts with cinematic detail

Provides a dialog to configure and run the Director pipeline
with progress tracking and cancellation support.
"""

from __future__ import annotations

import queue
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Optional

import customtkinter as ctk

import sys
scripts_dir = Path(__file__).parent.parent.parent
if str(scripts_dir) not in sys.path:
    sys.path.insert(0, str(scripts_dir))

from project_config import ProjectConfig
from llm_selector import list_available_llms, get_llm_by_id
from archive_manager import ArchiveManager


class DirectorDialog(ctk.CTkToplevel):
    """Dialog for running the Prometheus Director pipeline.

    Director handles beat writing and storyboard prompts:
    - Takes story document from Writer
    - Creates beat sheets with shot breakdowns
    - Generates storyboard prompts with cinematic detail
    """

    def __init__(self, parent, project: ProjectConfig, on_complete: Callable = None):
        super().__init__(parent)

        self.project = project
        self.on_complete = on_complete
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.cancelled = threading.Event()
        self.running = False

        # Window setup
        self.title(f"🎬 Director - {project.project_name}")
        self.geometry("550x400")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        # Center on parent
        self.update_idletasks()
        x = parent.winfo_x() + (parent.winfo_width() - 550) // 2
        y = parent.winfo_y() + (parent.winfo_height() - 400) // 2
        self.geometry(f"+{x}+{y}")

        self._create_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _create_ui(self) -> None:
        """Create the dialog UI."""
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=20, pady=(20, 10))

        title = ctk.CTkLabel(
            header, text="🎬 Prometheus Director",
            font=ctk.CTkFont(size=20, weight="bold")
        )
        title.pack(anchor="w")

        subtitle = ctk.CTkLabel(
            header, text=f"Project: {self.project.project_name}",
            text_color="gray"
        )
        subtitle.pack(anchor="w")

        desc = ctk.CTkLabel(
            header,
            text="Create beats and storyboard prompts from story document",
            text_color="gray",
            font=ctk.CTkFont(size=11)
        )
        desc.pack(anchor="w", pady=(5, 0))

        # Options frame
        options = ctk.CTkFrame(self)
        options.grid(row=1, column=0, sticky="nsew", padx=20, pady=10)
        options.grid_columnconfigure(1, weight=1)

        # Check for story document
        story_path = self.project.script_dir / "STORY_DOCUMENT.md"
        if story_path.exists():
            info_text = "📖 Story document found - ready to create beats"
            info_color = "green"
            self.has_story = True
        else:
            info_text = "⚠️ No story document - run Writer first"
            info_color = "orange"
            self.has_story = False

        info_label = ctk.CTkLabel(options, text=info_text, text_color=info_color)
        info_label.grid(row=0, column=0, columnspan=2, sticky="w", padx=10, pady=(10, 5))

        # LLM selector
        ctk.CTkLabel(options, text="LLM:").grid(row=1, column=0, sticky="w", padx=10, pady=10)
        llms = list_available_llms()
        self.llm_map = {llm.name: llm.id for llm in llms}
        llm_names = list(self.llm_map.keys()) if self.llm_map else ["No LLMs available"]
        self.llm_dropdown = ctk.CTkOptionMenu(options, values=llm_names, width=200)
        self.llm_dropdown.grid(row=1, column=1, sticky="w", padx=10, pady=10)

        # Pipeline outputs info
        ctk.CTkLabel(options, text="Outputs:").grid(row=2, column=0, sticky="nw", padx=10, pady=10)
        outputs_frame = ctk.CTkFrame(options, fg_color="transparent")
        outputs_frame.grid(row=2, column=1, sticky="w", padx=10, pady=10)

        output_items = [
            ("🎬 Beat Sheet", "Beat_Up.md - Shot breakdowns with pacing"),
            ("📋 Shot List", "SHOT_LIST.md - Structured shot data"),
            ("📝 Storyboard Prompts", "Storyboard_Prompts.txt - Image prompts"),
        ]
        for i, (label, desc) in enumerate(output_items):
            item_label = ctk.CTkLabel(outputs_frame, text=f"{label}: {desc}",
                                      text_color="gray", font=ctk.CTkFont(size=11))
            item_label.grid(row=i, column=0, sticky="w", pady=2)

        # Buttons
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.grid(row=2, column=0, sticky="ew", padx=20, pady=20)
        btn_frame.grid_columnconfigure(0, weight=1)

        self.btn_cancel = ctk.CTkButton(
            btn_frame, text="Cancel", width=100,
            fg_color="transparent", border_width=1,
            command=self._on_cancel
        )
        self.btn_cancel.grid(row=0, column=0, sticky="e", padx=5)

        self.btn_run = ctk.CTkButton(
            btn_frame, text="🎬 Run Director", width=140,
            command=self._on_run
        )
        self.btn_run.grid(row=0, column=1, sticky="e")

    def _on_run(self) -> None:
        """Start the Director pipeline."""
        if self.running:
            return

        # Check if story document exists
        if not self.has_story:
            from tkinter import messagebox
            messagebox.showwarning(
                "No Story Document",
                "No story document found.\n\n"
                "Run Writer first to generate the story document."
            )
            return

        # Get settings before opening modal
        llm_display = self.llm_dropdown.get()
        llm_id = self.llm_map.get(llm_display, "gemini")
        llm_config = get_llm_by_id(llm_id)

        self.running = True
        self.cancelled.clear()

        # Archive existing prompts before regenerating
        try:
            archive_manager = ArchiveManager(self.project.project_dir)
            archived = archive_manager.archive_story_and_prompts()
            archive_msg = "Archived existing files before regeneration"
            if archived.get("prompts"):
                archive_msg += f"\n  Prompts: {archived['prompts'].name}"
        except Exception as e:
            archive_msg = f"Warning: Could not archive files: {e}"

        # Hide this dialog and open progress modal in its place
        self.withdraw()

        from gui.views.progress_modal import ProgressModal
        self.progress_modal = ProgressModal(
            self.master,  # Parent to main window, not this dialog
            title="🎬 Running Prometheus Director",
            description=f"Project: {self.project.project_name} | LLM: {llm_display}",
            on_cancel=lambda: self.cancelled.set(),
            on_close=self._on_modal_close  # Handle modal close
        )
        self.progress_modal.log(archive_msg)
        self.progress_modal.log("")

        # Run in background
        self.executor.submit(self._run_director, llm_config)

    def _run_director(self, llm_config) -> None:
        """Background worker for Director pipeline (beats + prompts)."""
        modal = self.progress_modal
        try:
            from prometheus_writer_headless import WriterConfig, run_writer_pipeline

            modal.log(f"Starting Prometheus Director...")
            modal.log(f"  Steps: Beat Sheet → Shot List → Storyboard Prompts")
            modal.log("")

            # Director runs steps 2, 3, 4 (beats, shot list, prompts)
            config = WriterConfig(
                project_config=self.project,
                steps=[2, 3, 4],  # Beat Writer, Shot List, Prompt Config
                llm_config=llm_config,
                verbose=True
            )

            # Progress callback that uses the modal
            class ModalProgress:
                def __init__(self, modal, cancelled):
                    self.modal = modal
                    self.cancelled = cancelled
                    self.total = 3  # 3 steps

                def on_start(self, operation: str, total_steps: int) -> None:
                    self.total = max(total_steps, 1)
                    self.modal.log(f"Starting: {operation}")

                def on_progress(self, step: int, message: str) -> None:
                    progress = step / self.total
                    self.modal.update_progress(progress, message)
                    self.modal.log(f"  [{step}/{self.total}] {message}")

                def on_complete(self, operation: str, success: bool, message: str = "") -> None:
                    if success:
                        self.modal.log(f"✓ {operation} complete")
                    else:
                        self.modal.log(f"❌ {operation} failed: {message}")

                def on_log(self, message: str, level: str = "info") -> None:
                    self.modal.log(f"  {message}")

            result = run_writer_pipeline(
                config,
                progress_callback=ModalProgress(modal, self.cancelled),
                cancellation_check=lambda: self.cancelled.is_set()
            )

            if result.success:
                modal.log("")
                modal.log(f"✓ Director pipeline complete")
                modal.log(f"  Outputs: Beat_Up.md, SHOT_LIST.md, Storyboard_Prompts.txt")
                modal.complete(True)
                self._on_pipeline_complete(True)
            else:
                modal.log(f"❌ Failed at step {result.failed_step}: {result.error_message}")
                modal.complete(False, result.error_message)
                self._on_pipeline_complete(False)

        except Exception as e:
            modal.log(f"❌ Error: {e}")
            modal.complete(False, str(e))
            self._on_pipeline_complete(False)

    def _on_pipeline_complete(self, success: bool) -> None:
        """Called when pipeline completes."""
        self.running = False
        self.pipeline_success = success
        if success and self.on_complete:
            self.after(0, self.on_complete)

    def _on_cancel(self) -> None:
        """Handle cancel button - just close the dialog."""
        self.destroy()

    def _on_modal_close(self) -> None:
        """Handle progress modal close - also close this dialog."""
        if self.running:
            self.cancelled.set()
        self.destroy()

    def _on_close(self) -> None:
        """Handle window close."""
        if self.running:
            self.cancelled.set()
        self.destroy()

