"""Generate Dialog - Generate storyboard images from prompts.

The Generate step is responsible for image generation:
- Takes enhanced prompts from Director (or raw prompts from Writer)
- Generates images using AI image generation APIs
- Manages parallel generation for efficiency

Provides a dialog to configure and run image generation
with progress tracking and cancellation support.
"""

from __future__ import annotations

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


class GenerateDialog(ctk.CTkToplevel):
    """Dialog for generating storyboard images.

    Generate handles image creation:
    - Reads enhanced prompts from Director output
    - Falls back to raw prompts from Writer if no enhanced prompts
    - Generates images using AI image generation APIs

    This dialog now runs generation in the background with progress shown in the status bar.
    """

    def __init__(self, parent, project: ProjectConfig, on_complete: Callable = None, main_window=None):
        super().__init__(parent)

        self.project = project
        self.on_complete = on_complete
        self.main_window = main_window  # Reference to main window for status bar updates
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.cancelled = threading.Event()
        self.running = False
        self._current_frame_text = ""  # For spinner animation in status bar

        # Window setup
        self.title(f"🖼️ Generate - {project.project_name}")
        self.geometry("600x520")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        # Center on parent
        self.update_idletasks()
        x = parent.winfo_x() + (parent.winfo_width() - 600) // 2
        y = parent.winfo_y() + (parent.winfo_height() - 520) // 2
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
            header, text="🖼️ Generate Storyboard",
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
            text="Generate images from storyboard prompts",
            text_color="gray",
            font=ctk.CTkFont(size=11)
        )
        desc.pack(anchor="w", pady=(5, 0))

        # Options frame
        options = ctk.CTkFrame(self)
        options.grid(row=1, column=0, sticky="nsew", padx=20, pady=10)
        options.grid_columnconfigure(1, weight=1)

        # Prompt source info
        enhanced_path = self.project.script_dir / "Enhanced_Prompts.txt"
        prompts_path = self.project.storyboard_prompts_path

        if enhanced_path.exists():
            source_text = "📝 Using Enhanced_Prompts.txt (Director output)"
            source_color = "green"
            self.prompts_source = enhanced_path
        elif prompts_path.exists():
            source_text = "📝 Using Storyboard_Prompts.txt (Writer output)"
            source_color = "orange"
            self.prompts_source = prompts_path
        else:
            source_text = "⚠️ No prompts found - run Writer first"
            source_color = "red"
            self.prompts_source = None

        info_label = ctk.CTkLabel(options, text=source_text, text_color=source_color)
        info_label.grid(row=0, column=0, columnspan=2, sticky="w", padx=10, pady=(10, 5))

        # Shot count
        shot_count = self._get_shot_count()
        count_text = f"🎬 {shot_count} shots to generate" if shot_count > 0 else ""
        count_label = ctk.CTkLabel(options, text=count_text, text_color="gray")
        count_label.grid(row=1, column=0, columnspan=2, sticky="w", padx=10, pady=(0, 10))

        # Image Generator selector - simple choice between the two generators
        ctk.CTkLabel(options, text="Image Generator:").grid(row=2, column=0, sticky="w", padx=10, pady=10)

        # Map display names to generator IDs
        self.generator_map = {
            "🎨 Seedream 4.5 (Replicate)": "seedream",
            "🍌 Nano Banana Pro (Gemini)": "nano_banana"
        }
        generator_names = list(self.generator_map.keys())
        self.generator_dropdown = ctk.CTkOptionMenu(options, values=generator_names, width=220)
        self.generator_dropdown.grid(row=2, column=1, sticky="w", padx=10, pady=10)

        # Progress section
        progress_frame = ctk.CTkFrame(options, fg_color="transparent")
        progress_frame.grid(row=3, column=0, columnspan=2, sticky="ew", padx=10, pady=(20, 10))
        progress_frame.grid_columnconfigure(0, weight=1)

        self.progress_bar = ctk.CTkProgressBar(progress_frame, width=400)
        self.progress_bar.grid(row=0, column=0, sticky="ew", pady=5)
        self.progress_bar.set(0)

        self.status_label = ctk.CTkLabel(progress_frame, text="Ready to generate", text_color="gray")
        self.status_label.grid(row=1, column=0, sticky="w")

        # Log output
        self.log_text = ctk.CTkTextbox(options, height=100, state="disabled")
        self.log_text.grid(row=4, column=0, columnspan=2, sticky="nsew", padx=10, pady=10)
        options.grid_rowconfigure(4, weight=1)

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
            btn_frame, text="🖼️ Generate Images", width=140,
            command=self._on_run
        )
        self.btn_run.grid(row=0, column=1, sticky="e")

    def _get_shot_count(self) -> int:
        """Get the number of shots to generate."""
        if not self.prompts_source or not self.prompts_source.exists():
            return 0
        try:
            content = self.prompts_source.read_text(encoding="utf-8")
            return content.count("SHOT_")
        except:
            return 0

    def _on_run(self) -> None:
        """Start image generation in background and close modal."""
        if self.running:
            return

        if not self.prompts_source or not self.prompts_source.exists():
            from tkinter import messagebox
            messagebox.showwarning(
                "No Prompts",
                "No prompts file found.\n\nRun Writer first to generate prompts."
            )
            return

        self.running = True
        self.cancelled.clear()

        # Update UI
        self.btn_run.configure(state="disabled")
        self.btn_cancel.configure(text="⏹️ Stop")
        self.generator_dropdown.configure(state="disabled")

        # Clear log
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

        # Run in background
        self.executor.submit(self._run_generate)

        # Close modal and show progress in status bar
        self.after(100, self._close_and_show_progress)

    def _run_generate(self) -> None:
        """Background worker for image generation."""
        try:
            from storyboard import parse_storyboard, generate_shot, archive_existing_storyboard
            from character_manager import CharacterManager

            # Get selected generator
            generator_display = self.generator_dropdown.get()
            generator_type = self.generator_map.get(generator_display, "seedream")

            self._log(f"🎬 Starting Image Generation...")
            self._log(f"  Project: {self.project.project_name}")
            self._log(f"  Source: {self.prompts_source.name}")
            self._log(f"  Generator: {generator_display}")
            self._log(f"  Generator Type: {generator_type}")
            self._log("")

            # Archive existing storyboard before generating new one
            self._log("[ARCHIVE] Checking for existing storyboard...")
            if archive_existing_storyboard(self.project):
                self._log("[ARCHIVE] ✓ Existing storyboard archived")
            else:
                self._log("[ARCHIVE] No existing storyboard to archive")
            self._log("")

            # Load prompts - parse_storyboard expects a Path, not content string
            shots = parse_storyboard(self.prompts_source)

            if not shots:
                self._log("❌ No shots found in prompts file")
                self._complete(False)
                return

            total = len(shots)
            self._log(f"Loaded {total} shots")
            self._update_progress(0, f"Generating 0/{total}")

            # Load character manager
            char_system = CharacterManager(self.project)

            # Get API keys for generation
            try:
                api_key = self.project.get_api_key()
                replicate_api_key = self.project.get_replicate_api_key()
            except Exception as e:
                self._log(f"❌ Error getting API key: {e}")
                self._complete(False)
                return

            # Group shots by sequence for visual consistency
            sequences = {}
            for shot in shots:
                try:
                    seq_num = int(shot.id.split('.')[0])
                except (ValueError, IndexError):
                    seq_num = 0
                if seq_num not in sequences:
                    sequences[seq_num] = []
                sequences[seq_num].append(shot)

            # Generate shots
            completed = 0
            failed = 0
            overall_idx = 0

            for seq_num in sorted(sequences.keys()):
                sequence_shots = sequences[seq_num]
                sequence_lead_image = None  # Track first shot of sequence

                self._log(f"\n📁 Sequence {seq_num}: {len(sequence_shots)} shots")

                for shot in sequence_shots:
                    if self.cancelled.is_set():
                        self._log("⏹️ Cancelled by user")
                        break

                    overall_idx += 1
                    lead_info = f" (using seq lead)" if sequence_lead_image else ""
                    self._log(f"  [{overall_idx}/{total}] {shot.id}{lead_info}...")

                    try:
                        # Pass cancel_event and sequence_lead_image for consistency
                        result = generate_shot(
                            shot,
                            self.project,
                            char_system,
                            api_key=api_key,
                            replicate_api_key=replicate_api_key,
                            generator=generator_type,
                            cancel_event=self.cancelled,
                            sequence_lead_image=sequence_lead_image
                        )

                        # Check if cancelled during generation
                        if self.cancelled.is_set():
                            self._log("⏹️ Cancelled during generation")
                            break

                        if result:
                            completed += 1
                            self._log(f"    ✓ Generated")
                            # Set first successful shot as sequence lead
                            if sequence_lead_image is None and result:
                                sequence_lead_image = result[0]
                                self._log(f"    📌 Set as sequence {seq_num} lead")
                        else:
                            failed += 1
                            self._log(f"    ⚠ Failed")
                    except Exception as e:
                        failed += 1
                        self._log(f"    ❌ Error: {e}")
                        import traceback
                        self._log(f"    Traceback: {traceback.format_exc()}")

                    self._update_progress(overall_idx / total, f"Generated {overall_idx}/{total}")

                if self.cancelled.is_set():
                    break

            self._update_progress(1.0, "Complete!")
            self._log("")
            self._log(f"✓ Generated {completed}/{total} images ({failed} failed)")
            self._complete(completed > 0)

        except Exception as e:
            self._log(f"❌ Error: {e}")
            self._complete(False)

    def _update_progress(self, value: float, status: str) -> None:
        """Update progress (thread-safe)."""
        self.after(0, lambda: self._do_update_progress(value, status))

    def _do_update_progress(self, value: float, status: str) -> None:
        """Update UI from main thread."""
        # Check if dialog still exists (may have been destroyed)
        if not self.winfo_exists():
            return

        try:
            self.progress_bar.set(value)
            self.status_label.configure(text=status)
        except:
            # Dialog was destroyed, ignore
            pass

        # Also update main window status bar if available
        if self.main_window and hasattr(self.main_window, 'status_bar'):
            try:
                self.main_window.status_operation.configure(text=f"🎬 Generating: {status}")
                self.main_window.progress_bar.set(value)
                # Store frame text for spinner animation
                self._current_frame_text = status
                if value > 0:
                    self.main_window.progress_bar.grid()  # Show progress bar
                    self.main_window.frame_counter_label.grid()  # Show frame counter
                if value >= 1.0:
                    self.main_window.progress_bar.grid_remove()  # Hide when complete
                    self.main_window.frame_counter_label.grid_remove()  # Hide frame counter
            except:
                # Main window widgets may not exist, ignore
                pass

    def _log(self, message: str) -> None:
        """Add message to log (thread-safe)."""
        self.after(0, lambda: self._do_log(message))

    def _do_log(self, message: str) -> None:
        """Add message to log from main thread."""
        # Check if dialog still exists (may have been destroyed)
        if not self.winfo_exists():
            return

        try:
            self.log_text.configure(state="normal")
            self.log_text.insert("end", message + "\n")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
        except:
            # Dialog was destroyed, ignore
            pass

    def _complete(self, success: bool) -> None:
        """Handle completion (thread-safe)."""
        self.after(0, lambda: self._do_complete(success))

    def _do_complete(self, success: bool) -> None:
        """Handle completion from main thread."""
        # Check if dialog still exists (may have been destroyed)
        if not self.winfo_exists():
            # Dialog was destroyed, just call on_complete
            if success and self.on_complete:
                self.on_complete()
            return

        try:
            self.running = False
            self.btn_run.configure(state="normal")
            self.btn_cancel.configure(text="Close")
            self.generator_dropdown.configure(state="normal")

            if success and self.on_complete:
                self.on_complete()
        except:
            # Dialog was destroyed, ignore
            pass

    def _close_and_show_progress(self) -> None:
        """Close the modal and show progress in main window status bar."""
        if self.main_window and hasattr(self.main_window, 'show_generation_progress'):
            # Tell main window to show progress bar and stop button
            self.main_window.show_generation_progress(self)

        # Close this modal
        self.destroy()

    def _on_cancel(self) -> None:
        """Handle cancel/stop button."""
        if self.running:
            self.cancelled.set()
            self._log("⏹️ Cancelling...")
            self.status_label.configure(text="Cancelling...")
        else:
            self.destroy()

    def _on_close(self) -> None:
        """Handle window close."""
        if self.running:
            self.cancelled.set()
        self.destroy()
