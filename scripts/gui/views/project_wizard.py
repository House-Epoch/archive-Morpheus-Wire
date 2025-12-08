"""Project Wizard - Multi-step dialog for creating new projects.

Steps:
1. Project name + type (single/series)
2. Pitch input (text area)
3. Options (project size, LLM selector)
4. Progress screen with real-time logs
"""

from __future__ import annotations

import queue
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import customtkinter as ctk

# Import project utilities
import sys
scripts_dir = Path(__file__).parent.parent.parent
if str(scripts_dir) not in sys.path:
    sys.path.insert(0, str(scripts_dir))

from init_project import ProjectScaffolder
from llm_selector import LLM_REGISTRY, LLMConfig, list_available_llms, get_llm_by_id
from config_manager import ConfigManager


class ProjectWizard(ctk.CTkToplevel):
    """Multi-step wizard for creating new projects."""
    
    def __init__(self, parent, result_queue: queue.Queue, on_complete: Callable = None):
        super().__init__(parent)
        
        self.result_queue = result_queue
        self.on_complete = on_complete
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.cancelled = threading.Event()
        self.running = False

        # Wizard state
        self.current_step = 0
        self.project_data = {
            "name": "",
            "type": "single",  # single or series
            "pitch": "",
            "project_size": "2-4min",
            "llm_id": "gemini",
            "run_writer": True,
        }
        
        # Window setup
        self.title("New Project Wizard")
        self.geometry("700x550")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()
        
        # Center on parent
        self.update_idletasks()
        x = parent.winfo_x() + (parent.winfo_width() - 700) // 2
        y = parent.winfo_y() + (parent.winfo_height() - 550) // 2
        self.geometry(f"+{x}+{y}")
        
        # Configure grid
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)
        
        self._create_header()
        self._create_content_area()
        self._create_navigation()
        
        # Show first step
        self._show_step(0)
    
    def _create_header(self) -> None:
        """Create the wizard header with step indicators."""
        header = ctk.CTkFrame(self, height=60, corner_radius=0)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_columnconfigure((0, 1, 2, 3), weight=1)
        
        self.step_labels = []
        steps = ["1. Name", "2. Pitch", "3. Options", "4. Create"]
        
        for i, step in enumerate(steps):
            label = ctk.CTkLabel(
                header, text=step,
                font=ctk.CTkFont(size=13, weight="bold" if i == 0 else "normal")
            )
            label.grid(row=0, column=i, padx=10, pady=15)
            self.step_labels.append(label)
    
    def _create_content_area(self) -> None:
        """Create the main content area for step content."""
        self.content_frame = ctk.CTkFrame(self)
        self.content_frame.grid(row=1, column=0, sticky="nsew", padx=20, pady=10)
        self.content_frame.grid_rowconfigure(0, weight=1)
        self.content_frame.grid_columnconfigure(0, weight=1)
        
        # Create frames for each step (hidden initially)
        self.step_frames = []
        for i in range(4):
            frame = ctk.CTkFrame(self.content_frame, fg_color="transparent")
            self.step_frames.append(frame)
        
        self._create_step1()
        self._create_step2()
        self._create_step3()
        self._create_step4()
    
    def _create_navigation(self) -> None:
        """Create the navigation buttons."""
        nav_frame = ctk.CTkFrame(self, fg_color="transparent")
        nav_frame.grid(row=2, column=0, sticky="ew", padx=20, pady=15)
        nav_frame.grid_columnconfigure(1, weight=1)
        
        self.btn_back = ctk.CTkButton(
            nav_frame, text="← Back", width=100,
            fg_color="transparent", border_width=1,
            command=self._on_back
        )
        self.btn_back.grid(row=0, column=0)
        
        self.btn_cancel = ctk.CTkButton(
            nav_frame, text="Cancel", width=100,
            fg_color="transparent", border_width=1,
            command=self._on_cancel
        )
        self.btn_cancel.grid(row=0, column=1, padx=10)
        
        self.btn_next = ctk.CTkButton(
            nav_frame, text="Next →", width=100,
            command=self._on_next
        )
        self.btn_next.grid(row=0, column=2)
    
    def _create_step1(self) -> None:
        """Step 1: Project name and type."""
        frame = self.step_frames[0]
        
        # Title
        title = ctk.CTkLabel(
            frame, text="Create New Project",
            font=ctk.CTkFont(size=20, weight="bold")
        )
        title.pack(pady=(20, 30))
        
        # Project name
        name_label = ctk.CTkLabel(frame, text="Project Name:", anchor="w")
        name_label.pack(fill="x", padx=20)
        
        self.name_entry = ctk.CTkEntry(frame, placeholder_text="My Awesome Project")
        self.name_entry.pack(fill="x", padx=20, pady=(5, 20))
        
        # Project type
        type_label = ctk.CTkLabel(frame, text="Project Type:", anchor="w")
        type_label.pack(fill="x", padx=20)
        
        self.type_var = ctk.StringVar(value="single")
        
        type_frame = ctk.CTkFrame(frame, fg_color="transparent")
        type_frame.pack(fill="x", padx=20, pady=(5, 10))

        single_radio = ctk.CTkRadioButton(
            type_frame, text="Single Project",
            variable=self.type_var, value="single"
        )
        single_radio.pack(side="left", padx=(0, 20))

        series_radio = ctk.CTkRadioButton(
            type_frame, text="Series (multiple episodes)",
            variable=self.type_var, value="series"
        )
        series_radio.pack(side="left")

        # Info text
        info = ctk.CTkLabel(
            frame,
            text="💡 A single project is best for standalone stories.\n"
                 "   A series shares characters/environments across episodes.",
            text_color="gray",
            justify="left"
        )
        info.pack(fill="x", padx=20, pady=(20, 0))

    def _create_step2(self) -> None:
        """Step 2: Pitch input."""
        frame = self.step_frames[1]

        # Title
        title = ctk.CTkLabel(
            frame, text="Enter Your Pitch",
            font=ctk.CTkFont(size=20, weight="bold")
        )
        title.pack(pady=(20, 10))

        # Instructions
        instructions = ctk.CTkLabel(
            frame,
            text="Describe your story concept. Include characters, setting, and plot.\n"
                 "The more detail you provide, the better the generated content.",
            text_color="gray",
            justify="center"
        )
        instructions.pack(pady=(0, 15))

        # Pitch text area
        self.pitch_text = ctk.CTkTextbox(frame, height=250, wrap="word")
        self.pitch_text.pack(fill="both", expand=True, padx=20, pady=(0, 10))

        # Example button
        example_btn = ctk.CTkButton(
            frame, text="📝 Load Example Pitch",
            fg_color="transparent", border_width=1,
            command=self._load_example_pitch
        )
        example_btn.pack(pady=(0, 10))

    def _load_example_pitch(self) -> None:
        """Load an example pitch into the text area."""
        example = """A young lighthouse keeper named Elena discovers that the light she tends
doesn't just guide ships—it keeps ancient sea creatures at bay. When the light
begins to flicker and fail, she must venture into the depths to find a new power
source before the creatures reclaim the coast.

Characters:
- Elena: 28, determined, carries her father's legacy
- The Keeper: A mysterious figure who appears in her dreams
- Captain Marsh: An old sailor who knows the truth

Setting: A remote lighthouse on a rocky coast, 1920s aesthetic with
supernatural undertones. Stormy seas, fog-shrouded cliffs, and an
underwater realm of bioluminescent creatures."""

        self.pitch_text.delete("1.0", "end")
        self.pitch_text.insert("1.0", example)

    def _create_step3(self) -> None:
        """Step 3: Options (project size, LLM)."""
        frame = self.step_frames[2]

        # Title
        title = ctk.CTkLabel(
            frame, text="Project Options",
            font=ctk.CTkFont(size=20, weight="bold")
        )
        title.pack(pady=(20, 30))

        # Project size
        size_label = ctk.CTkLabel(frame, text="Project Size:", anchor="w")
        size_label.pack(fill="x", padx=20)

        # Build size options
        size_options = []
        self.size_map = {}
        for key, preset in ConfigManager.PROJECT_PRESETS.items():
            display = f"{preset['name']} (~{preset['total_words']} words)"
            size_options.append(display)
            self.size_map[display] = key

        self.size_dropdown = ctk.CTkOptionMenu(
            frame, values=size_options, width=400
        )
        self.size_dropdown.set(size_options[1])  # Default to 2-4min
        self.size_dropdown.pack(fill="x", padx=20, pady=(5, 20))

        # LLM selector
        llm_label = ctk.CTkLabel(frame, text="AI Model:", anchor="w")
        llm_label.pack(fill="x", padx=20)

        # Build LLM options (only available ones)
        llm_options = []
        self.llm_map = {}
        for llm in list_available_llms():
            display = f"{llm.name} - {llm.description[:50]}..."
            llm_options.append(display)
            self.llm_map[display] = llm.id

        if not llm_options:
            llm_options = ["No LLMs configured - check API keys"]

        self.llm_dropdown = ctk.CTkOptionMenu(
            frame, values=llm_options, width=400
        )
        self.llm_dropdown.set(llm_options[0])
        self.llm_dropdown.pack(fill="x", padx=20, pady=(5, 20))

        # Run writer checkbox
        self.run_writer_var = ctk.BooleanVar(value=True)
        writer_check = ctk.CTkCheckBox(
            frame,
            text="Run Prometheus Writer after creation\n"
                 "(generates story, beats, shot list, and prompts)",
            variable=self.run_writer_var
        )
        writer_check.pack(fill="x", padx=20, pady=(10, 0))

    def _create_step4(self) -> None:
        """Step 4: Progress screen."""
        frame = self.step_frames[3]

        # Title
        self.progress_title = ctk.CTkLabel(
            frame, text="Creating Project...",
            font=ctk.CTkFont(size=20, weight="bold")
        )
        self.progress_title.pack(pady=(20, 10))

        # Progress bar
        self.progress_bar = ctk.CTkProgressBar(frame, width=400)
        self.progress_bar.pack(pady=10)
        self.progress_bar.set(0)

        # Status label
        self.progress_status = ctk.CTkLabel(
            frame, text="Initializing...",
            text_color="gray"
        )
        self.progress_status.pack(pady=(5, 15))

        # Log output
        self.log_text = ctk.CTkTextbox(frame, height=200, state="disabled")
        self.log_text.pack(fill="both", expand=True, padx=20, pady=(0, 10))

    def _show_step(self, step: int) -> None:
        """Show the specified step."""
        # Hide all steps
        for frame in self.step_frames:
            frame.grid_forget()

        # Show current step
        self.step_frames[step].grid(row=0, column=0, sticky="nsew")
        self.current_step = step

        # Update header
        for i, label in enumerate(self.step_labels):
            if i == step:
                label.configure(font=ctk.CTkFont(size=13, weight="bold"))
            else:
                label.configure(font=ctk.CTkFont(size=13))

        # Update navigation buttons
        self.btn_back.configure(state="normal" if step > 0 else "disabled")

        if step == 3:
            self.btn_next.configure(text="Close", state="disabled")
            self.btn_back.configure(state="disabled")
            self.btn_cancel.configure(state="disabled")
        elif step == 2:
            self.btn_next.configure(text="Create Project →", state="normal")
        else:
            self.btn_next.configure(text="Next →", state="normal")

    def _on_back(self) -> None:
        """Go to previous step."""
        if self.current_step > 0:
            self._show_step(self.current_step - 1)

    def _on_next(self) -> None:
        """Go to next step or create project."""
        if self.current_step == 0:
            # Validate name
            name = self.name_entry.get().strip()
            if not name:
                self._show_error("Please enter a project name.")
                return
            self.project_data["name"] = name
            self.project_data["type"] = self.type_var.get()
            self._show_step(1)

        elif self.current_step == 1:
            # Validate pitch
            pitch = self.pitch_text.get("1.0", "end-1c").strip()
            if not pitch:
                self._show_error("Please enter a pitch for your project.")
                return
            self.project_data["pitch"] = pitch
            self._show_step(2)

        elif self.current_step == 2:
            # Collect options
            size_display = self.size_dropdown.get()
            self.project_data["project_size"] = self.size_map.get(size_display, "2-4min")

            llm_display = self.llm_dropdown.get()
            self.project_data["llm_id"] = self.llm_map.get(llm_display, "gemini")

            self.project_data["run_writer"] = self.run_writer_var.get()

            # Start creation
            self._show_step(3)
            self._start_creation()

        elif self.current_step == 3:
            # Close wizard
            self.destroy()

    def _show_error(self, message: str) -> None:
        """Show an error message."""
        error_dialog = ctk.CTkInputDialog(
            text=message,
            title="Error"
        )
        # Just show a simple message - CTk doesn't have a message box
        self.focus_force()

    def _log(self, message: str) -> None:
        """Add a message to the log."""
        self.log_text.configure(state="normal")
        self.log_text.insert("end", message + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _start_creation(self) -> None:
        """Start the project creation process."""
        self.running = True
        self.cancelled.clear()

        # Update cancel button
        self.btn_cancel.configure(text="⏹️ Stop", state="normal")

        self._log(f"Creating project: {self.project_data['name']}")
        self._log(f"Type: {self.project_data['type']}")
        self._log(f"Size: {self.project_data['project_size']}")
        self._log("")

        # Submit to background thread
        self.executor.submit(self._create_project_worker)

    def _create_project_worker(self) -> None:
        """Background worker for project creation."""
        try:
            # Check for cancellation
            if self.cancelled.is_set():
                self._log("⏹️ Cancelled")
                self._creation_complete(False)
                return

            # Step 1: Create folder structure
            self._update_progress(0.1, "Creating folder structure...")

            scaffolder = ProjectScaffolder(self.project_data["name"])

            # Check if exists
            if scaffolder.project_root.exists():
                self._update_progress(0, f"Error: Project already exists!")
                self._log(f"❌ Project '{scaffolder.project_name}' already exists")
                self._creation_complete(False)
                return

            result = scaffolder.create_structure(include_demo=True)
            self._log(f"✓ Created folder structure at {result['root']}")

            # Check for cancellation
            if self.cancelled.is_set():
                self._log("⏹️ Cancelled")
                self._creation_complete(False)
                return

            # Step 2: Save pitch
            self._update_progress(0.2, "Saving pitch...")
            pitch_path = scaffolder.project_root / "inputs" / "script" / "pitch.md"
            pitch_path.write_text(self.project_data["pitch"], encoding="utf-8")
            self._log(f"✓ Saved pitch to {pitch_path.name}")

            # Check for cancellation
            if self.cancelled.is_set():
                self._log("⏹️ Cancelled")
                self._creation_complete(False)
                return

            # Step 3: Run writer if requested
            if self.project_data["run_writer"]:
                self._update_progress(0.3, "Running Prometheus Writer...")
                self._log("")
                self._log("Starting Prometheus Writer pipeline...")
                self._run_writer(scaffolder)
            else:
                self._update_progress(1.0, "Complete!")
                self._log("")
                self._log("✓ Project created successfully!")
                self._creation_complete(True, scaffolder.project_root)

        except Exception as e:
            self._log(f"❌ Error: {e}")
            self._update_progress(0, f"Error: {e}")
            self._creation_complete(False)

    def _run_writer(self, scaffolder: ProjectScaffolder) -> None:
        """Run the Prometheus Writer pipeline."""
        try:
            from project_config import ProjectConfig
            from prometheus_writer_headless import WriterConfig, run_writer_pipeline

            project = ProjectConfig(scaffolder.project_name)
            llm_config = get_llm_by_id(self.project_data["llm_id"])

            config = WriterConfig(
                project_config=project,
                steps=[1, 2, 3, 4],
                project_size=self.project_data["project_size"],
                llm_config=llm_config,
                verbose=True
            )

            # Create a progress callback
            class WizardProgress:
                def __init__(self, wizard):
                    self.wizard = wizard
                    self.step_count = 0

                def on_start(self, operation: str, total_steps: int) -> None:
                    self.step_count = total_steps
                    self.wizard._log(f"Starting: {operation}")

                def on_progress(self, step: int, message: str) -> None:
                    progress = 0.3 + (step / max(self.step_count, 1)) * 0.6
                    self.wizard._update_progress(progress, message)
                    self.wizard._log(f"  [{step}/{self.step_count}] {message}")

                def on_complete(self, operation: str, success: bool, message: str = "") -> None:
                    if success:
                        self.wizard._log(f"✓ {operation} complete")
                    else:
                        self.wizard._log(f"❌ {operation} failed: {message}")

                def on_log(self, message: str, level: str = "info") -> None:
                    self.wizard._log(f"  {message}")

            result = run_writer_pipeline(config, WizardProgress(self))

            if result.success:
                self._update_progress(1.0, "Complete!")
                self._log("")
                self._log("✓ Project created and writer pipeline complete!")
                self._creation_complete(True, scaffolder.project_root)
            else:
                self._log(f"❌ Writer failed at step {result.failed_step}: {result.error_message}")
                self._creation_complete(False)

        except Exception as e:
            self._log(f"❌ Writer error: {e}")
            self._creation_complete(False)

    def _update_progress(self, value: float, status: str) -> None:
        """Update progress bar and status (thread-safe)."""
        self.after(0, lambda: self._do_update_progress(value, status))

    def _do_update_progress(self, value: float, status: str) -> None:
        """Actually update the UI (must be called from main thread)."""
        self.progress_bar.set(value)
        self.progress_status.configure(text=status)

    def _creation_complete(self, success: bool, project_path: Path = None) -> None:
        """Called when creation is complete."""
        def finish():
            self.running = False
            self.btn_cancel.configure(text="Close", state="normal")

            if success:
                self.progress_title.configure(text="✓ Project Created!")
                self.btn_next.configure(text="Open Project", state="normal")
                if self.on_complete and project_path:
                    self.btn_next.configure(
                        command=lambda: self._open_and_close(project_path)
                    )
            elif self.cancelled.is_set():
                self.progress_title.configure(text="⏹️ Cancelled")
                self.btn_next.configure(text="Close", state="normal")
                self.btn_next.configure(command=self.destroy)
            else:
                self.progress_title.configure(text="❌ Creation Failed")
                self.btn_next.configure(text="Close", state="normal")
                self.btn_next.configure(command=self.destroy)

        self.after(0, finish)

    def _open_and_close(self, project_path: Path) -> None:
        """Open the project and close the wizard."""
        if self.on_complete:
            self.on_complete(project_path)
        self.destroy()

    def _on_cancel(self) -> None:
        """Handle cancel/stop button."""
        if self.running:
            self.cancelled.set()
            self._log("⏹️ Cancelling...")
            self._update_progress(0, "Cancelling...")
            self.btn_cancel.configure(text="Stopping...", state="disabled")
        else:
            self.destroy()

