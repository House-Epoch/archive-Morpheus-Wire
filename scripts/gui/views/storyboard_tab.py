"""Storyboard Tab - Display generated storyboard images.

Layout:
┌─────────────────────────────────────────────────────────────────┐
│  🎬 Storyboard                              [Grid][Timeline] 🔄 │
├─────────────────────────────────────────────────────────────────┤
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐             │
│  │   shot_1_1  │  │   shot_1_2  │  │   shot_1_3  │             │
│  │   [image]   │  │   [image]   │  │   [image]   │             │
│  │   Title     │  │   Title     │  │   Title     │             │
│  └─────────────┘  └─────────────┘  └─────────────┘             │
└─────────────────────────────────────────────────────────────────┘
"""

from __future__ import annotations

import os
import re
import shutil
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Callable, Dict, List, Optional, Set, Tuple

import customtkinter as ctk
from PIL import Image

from project_config import ProjectConfig


class StoryboardTab(ctk.CTkFrame):
    """Storyboard tab showing generated storyboard images."""

    THUMBNAIL_SIZE = (160, 90)  # 16:9 aspect ratio

    def __init__(
        self,
        parent,
        on_edit_image: Callable[[Path, str], None] = None,
        **kwargs
    ):
        super().__init__(parent, **kwargs)

        self.current_project: Optional[ProjectConfig] = None
        self.omni_mind = None  # OmniMind instance for relationship tracking
        self.images: List[Path] = []
        self.image_cache: Dict[str, ctk.CTkImage] = {}
        self.selected_images: Set[Path] = set()
        self.image_checkboxes: Dict[Path, ctk.CTkCheckBox] = {}
        self.image_cards: Dict[Path, ctk.CTkFrame] = {}  # For highlighting
        self.select_mode: bool = False
        self.highlighted_shot_id: Optional[str] = None
        self.on_edit_image = on_edit_image  # Callback to edit image via assistant
        self.context_image: Optional[Path] = None  # Image for context menu

        self._create_ui()
        self._create_context_menu()
    
    def _create_ui(self) -> None:
        """Create the storyboard tab UI."""
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)
        
        # Header
        self._create_header()
        
        # Image grid
        self._create_image_grid()
    
    def _create_header(self) -> None:
        """Create header with title and controls - clean text only."""
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 5))
        header.grid_columnconfigure(1, weight=1)

        # Clean button style with border
        btn_style = {
            "corner_radius": 6,
            "border_width": 1,
            "border_color": ("gray70", "gray40"),
            "fg_color": ("gray85", "gray25"),
            "hover_color": ("gray75", "gray35"),
            "text_color": ("gray10", "gray90"),
        }

        title = ctk.CTkLabel(
            header, text="Storyboard",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=("gray20", "gray80")
        )
        title.grid(row=0, column=0, sticky="w")

        # Image count / selection count
        self.count_label = ctk.CTkLabel(
            header, text="0 images",
            text_color=("gray50", "gray60"),
            font=ctk.CTkFont(size=12)
        )
        self.count_label.grid(row=0, column=1, padx=20, sticky="w")

        # Button frame for controls
        btn_frame = ctk.CTkFrame(header, fg_color="transparent")
        btn_frame.grid(row=0, column=2, sticky="e")

        # View toggle (Grid / Timeline)
        self.view_mode = "grid"  # "grid" or "timeline"
        self.btn_view_toggle = ctk.CTkSegmentedButton(
            btn_frame,
            values=["Grid", "Timeline"],
            command=self._on_view_toggle,
            corner_radius=6
        )
        self.btn_view_toggle.set("Grid")
        self.btn_view_toggle.grid(row=0, column=0, padx=(0, 10))

        # Select mode toggle
        self.btn_select = ctk.CTkButton(
            btn_frame, text="Select", width=70,
            command=self._toggle_select_mode, **btn_style
        )
        self.btn_select.grid(row=0, column=1, padx=3)

        # Batch edit button (enabled when selection)
        self.btn_batch_edit = ctk.CTkButton(
            btn_frame, text="Batch Edit", width=80,
            command=self._on_batch_edit,
            state="disabled", **btn_style
        )
        self.btn_batch_edit.grid(row=0, column=2, padx=3)

        # Export button (hidden until selection)
        self.btn_export = ctk.CTkButton(
            btn_frame, text="Export", width=70,
            command=self._on_export,
            state="disabled", **btn_style
        )
        self.btn_export.grid(row=0, column=3, padx=3)

        # Delete button (hidden until selection)
        self.btn_delete = ctk.CTkButton(
            btn_frame, text="Delete", width=70,
            command=self._on_delete,
            corner_radius=6, border_width=1,
            fg_color="#5a2d27", hover_color="#7a3d37",
            border_color="#8a4a42",
            state="disabled"
        )
        self.btn_delete.grid(row=0, column=4, padx=3)

        # Versions button (view archived storyboards)
        self.btn_versions = ctk.CTkButton(
            btn_frame, text="📦 Versions", width=90,
            command=self._on_show_versions, **btn_style
        )
        self.btn_versions.grid(row=0, column=5, padx=3)

        # Refresh button
        self.btn_refresh = ctk.CTkButton(
            btn_frame, text="Refresh", width=70,
            command=self._on_refresh, **btn_style
        )
        self.btn_refresh.grid(row=0, column=6, padx=(10, 0))
    
    def _create_image_grid(self) -> None:
        """Create the scrollable image grid and timeline container."""
        # Grid view container (scrollable)
        self.grid_frame = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.grid_frame.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))

        # Timeline view container (hidden by default)
        self.timeline_container = ctk.CTkFrame(self, fg_color="transparent")
        # Will be shown when timeline mode is active

        # Timeline current index
        self.timeline_current_index = 0

        # Placeholder
        self.placeholder = ctk.CTkLabel(
            self.grid_frame,
            text="No project loaded",
            text_color=("gray50", "gray60")
        )
        self.placeholder.grid(row=0, column=0, pady=50)

    def _create_context_menu(self) -> None:
        """Create the right-click context menu for images."""
        self.context_menu = tk.Menu(self, tearoff=0)
        self.context_menu.add_command(
            label="✏️ Edit with Assistant...",
            command=self._on_edit_with_assistant
        )
        self.context_menu.add_command(
            label="🔄 Regenerate...",
            command=self._on_regenerate
        )
        self.context_menu.add_command(
            label="📚 View Archived Versions...",
            command=self._on_view_archived_versions
        )
        self.context_menu.add_separator()
        self.context_menu.add_command(
            label="📂 Open in Viewer",
            command=self._on_open_context_image
        )
        self.context_menu.add_command(
            label="📋 Copy Path",
            command=self._on_copy_path
        )
        self.context_menu.add_separator()
        self.context_menu.add_command(
            label="🗑️ Delete",
            command=self._on_delete_context_image
        )

    def _show_context_menu(self, event, img_path: Path) -> None:
        """Show context menu on right-click."""
        self.context_image = img_path
        try:
            self.context_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.context_menu.grab_release()

    def _on_edit_with_assistant(self) -> None:
        """Send image to assistant for editing instructions."""
        if self.context_image and self.on_edit_image:
            shot_id, _ = self._parse_filename(self.context_image.stem)
            self.on_edit_image(self.context_image, shot_id)

    def _on_regenerate(self) -> None:
        """Regenerate this storyboard image."""
        # TODO: Implement regeneration via Director
        pass

    def _on_open_context_image(self) -> None:
        """Open the context image in system viewer."""
        if self.context_image:
            self._open_image(self.context_image)

    def _on_copy_path(self) -> None:
        """Copy image path to clipboard."""
        if self.context_image:
            self.clipboard_clear()
            self.clipboard_append(str(self.context_image))

    def _on_delete_context_image(self) -> None:
        """Delete the context image."""
        if not self.context_image:
            return

        confirm = messagebox.askyesno(
            "Confirm Delete",
            f"Delete {self.context_image.name}?\n\nThis cannot be undone."
        )

        if confirm:
            try:
                self.context_image.unlink()
                self._load_images()
            except Exception as e:
                messagebox.showerror("Error", f"Failed to delete: {e}")

    def _on_view_archived_versions(self) -> None:
        """Show archived versions of the current shot for selection."""
        if not self.context_image or not self.current_project:
            return

        # Get shot ID from filename
        shot_id, title = self._parse_filename(self.context_image.stem)
        if not shot_id:
            messagebox.showinfo("No Archives", "Could not determine shot ID from filename.")
            return

        # Find all archived versions of this shot
        archived_versions = self._find_archived_versions(shot_id)

        if not archived_versions:
            messagebox.showinfo("No Archives", f"No archived versions found for shot {shot_id}.")
            return

        # Show archive selection dialog
        self._show_archive_selection_dialog(shot_id, title, archived_versions)

    def _find_archived_versions(self, shot_id: str) -> List[Tuple[Path, str]]:
        """Find all archived versions of a shot.

        Returns list of (path, archive_timestamp) tuples.
        """
        if not self.current_project:
            return []

        archived_dir = self.current_project.archived_storyboards_dir
        if not archived_dir.exists():
            return []

        versions = []
        extensions = {".jpg", ".jpeg", ".png", ".webp"}

        # Search through all archive folders
        for archive_folder in sorted(archived_dir.iterdir(), reverse=True):
            if not archive_folder.is_dir():
                continue

            # Look for images matching this shot ID
            for img_file in archive_folder.iterdir():
                if img_file.suffix.lower() not in extensions:
                    continue

                # Check if this image matches the shot ID
                file_shot_id, _ = self._parse_filename(img_file.stem)
                if file_shot_id == shot_id:
                    versions.append((img_file, archive_folder.name))

        return versions

    def _show_archive_selection_dialog(
        self, shot_id: str, title: str, versions: List[Tuple[Path, str]]
    ) -> None:
        """Show dialog to select from archived versions."""
        dialog = ArchiveSelectionDialog(
            self,
            shot_id=shot_id,
            title=title,
            current_image=self.context_image,
            archived_versions=versions,
            on_select=self._on_archive_version_selected
        )
        dialog.focus()

    def _on_archive_version_selected(self, selected_path: Path) -> None:
        """Handle selection of an archived version to restore."""
        if not self.context_image or not selected_path.exists():
            return

        try:
            # Archive the current image first
            from archive_utils import archive_file
            archive_file(self.context_image, subfolder="replaced", verbose=False)

            # Copy the selected archived version to the current location
            shutil.copy2(selected_path, self.context_image)

            # Refresh the display
            self._load_images()
            messagebox.showinfo(
                "Restored",
                f"Restored archived version from {selected_path.parent.name}"
            )
        except Exception as e:
            messagebox.showerror("Error", f"Failed to restore: {e}")

    def _on_batch_edit(self) -> None:
        """Send selected images to assistant for batch editing suggestions."""
        if not self.selected_images or not self.on_edit_image:
            return

        # Collect shot IDs from selected images
        shot_ids = []
        for img_path in sorted(self.selected_images, key=lambda x: self._sort_key(x.name)):
            shot_id, _ = self._parse_filename(img_path.stem)
            shot_ids.append(shot_id)

        # Create a batch edit message
        shot_list = ", ".join(shot_ids)
        # Use the first image path as a reference, but pass all shot IDs
        first_img = next(iter(self.selected_images))

        # Call the callback with batch info
        if self.on_edit_image:
            # Pass special batch marker
            self.on_edit_image(first_img, f"BATCH:{shot_list}")

    def load_project(self, project: ProjectConfig, omni_mind=None) -> None:
        """Load storyboard images from a project.

        Args:
            project: Project configuration
            omni_mind: Optional OmniMind instance for relationship tracking
        """
        self.current_project = project
        self.omni_mind = omni_mind
        self.image_cache.clear()
        self.selected_images.clear()
        self._load_images()

    def _load_images(self) -> None:
        """Load storyboard images from the project."""
        # Clear both containers
        for widget in self.grid_frame.winfo_children():
            widget.destroy()
        for widget in self.timeline_container.winfo_children():
            widget.destroy()
        self.images = []
        self.image_cards.clear()
        self.image_checkboxes.clear()

        # Show loading indicator
        self.count_label.configure(text="Loading...")

        if not self.current_project:
            self._show_placeholder("No project loaded")
            return

        storyboard_dir = self.current_project.storyboard_images_dir
        if not storyboard_dir.exists():
            self._show_placeholder("No storyboard folder found")
            return

        # Find images
        extensions = {".jpg", ".jpeg", ".png", ".webp"}
        self.images = sorted([
            f for f in storyboard_dir.iterdir()
            if f.is_file() and f.suffix.lower() in extensions
        ], key=lambda x: self._sort_key(x.name))

        if not self.images:
            self._show_placeholder("No storyboard images generated yet")
            return

        # Update count
        self.count_label.configure(text=f"{len(self.images)} images")

        # Create image cards based on view mode
        if self.view_mode == "timeline":
            self._show_timeline_view()
        else:
            self._show_grid_view()

    def _show_grid_view(self) -> None:
        """Show grid view, hide timeline."""
        self.timeline_container.grid_forget()
        self.grid_frame.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))
        self._create_grid_view()

    def _show_timeline_view(self) -> None:
        """Show timeline view, hide grid."""
        self.grid_frame.grid_forget()
        self.timeline_container.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))
        self._create_timeline_view()

    def _create_grid_view(self) -> None:
        """Create grid layout for images."""
        cols = 4  # Images per row
        for idx, img_path in enumerate(self.images):
            row, col = divmod(idx, cols)
            self._create_image_card(img_path, row, col)

    def _create_timeline_view(self) -> None:
        """Create full-screen timeline with large image, navigator, and slider."""
        # Configure timeline container
        self.timeline_container.grid_rowconfigure(0, weight=1)  # Main image area
        self.timeline_container.grid_rowconfigure(1, weight=0)  # Slider
        self.timeline_container.grid_rowconfigure(2, weight=0)  # Thumbnail navigator
        self.timeline_container.grid_columnconfigure(0, weight=1)

        # Main image display area (large, fitted)
        self.timeline_main_frame = ctk.CTkFrame(
            self.timeline_container,
            corner_radius=8,
            fg_color=("gray92", "gray18"),
            border_width=1,
            border_color=("gray80", "gray35")
        )
        self.timeline_main_frame.grid(row=0, column=0, sticky="nsew", padx=5, pady=5)
        self.timeline_main_frame.grid_rowconfigure(0, weight=1)
        self.timeline_main_frame.grid_columnconfigure(0, weight=1)

        # Main image label (will be updated)
        self.timeline_main_image = ctk.CTkLabel(
            self.timeline_main_frame, text="", fg_color="transparent"
        )
        self.timeline_main_image.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)

        # Shot info overlay
        self.timeline_shot_info = ctk.CTkLabel(
            self.timeline_main_frame,
            text="",
            font=ctk.CTkFont(size=14, weight="bold"),
            fg_color=("gray85", "gray25"),
            corner_radius=6,
            text_color=("gray20", "gray90")
        )
        self.timeline_shot_info.grid(row=0, column=0, sticky="nw", padx=15, pady=15)

        # Slider for navigation
        self.timeline_slider = ctk.CTkSlider(
            self.timeline_container,
            from_=0,
            to=max(0, len(self.images) - 1),
            number_of_steps=max(1, len(self.images) - 1),
            command=self._on_timeline_slider
        )
        self.timeline_slider.set(0)
        self.timeline_slider.grid(row=1, column=0, sticky="ew", padx=20, pady=(5, 10))

        # Thumbnail navigator (horizontal scroll)
        self.timeline_nav_frame = ctk.CTkScrollableFrame(
            self.timeline_container,
            height=90,
            orientation="horizontal",
            fg_color=("gray95", "gray20"),
            corner_radius=6,
            border_width=1,
            border_color=("gray80", "gray35")
        )
        self.timeline_nav_frame.grid(row=2, column=0, sticky="ew", padx=5, pady=(0, 5))

        # Create thumbnail buttons
        self.timeline_thumb_buttons = []
        for idx, img_path in enumerate(self.images):
            self._create_timeline_thumbnail(img_path, idx)

        # Show first image
        self.timeline_current_index = 0
        if self.images:
            self._update_timeline_main_image(0)

    def _create_timeline_thumbnail(self, img_path: Path, idx: int) -> None:
        """Create a small thumbnail button for the timeline navigator."""
        thumb_size = (80, 45)  # 16:9 small thumbnail

        try:
            ctk_image = self._get_thumbnail(img_path, thumb_size)

            # Thumbnail button with border
            btn = ctk.CTkButton(
                self.timeline_nav_frame,
                image=ctk_image,
                text="",
                width=84,
                height=52,
                corner_radius=4,
                border_width=2,
                border_color=("gray70", "gray40"),
                fg_color=("gray90", "gray28"),
                hover_color=("gray80", "gray35"),
                command=lambda i=idx: self._on_timeline_thumb_click(i)
            )
            btn.grid(row=0, column=idx, padx=3, pady=5)
            self.timeline_thumb_buttons.append(btn)

        except Exception:
            # Fallback for failed thumbnails
            btn = ctk.CTkButton(
                self.timeline_nav_frame,
                text=str(idx + 1),
                width=84,
                height=52,
                corner_radius=4,
                command=lambda i=idx: self._on_timeline_thumb_click(i)
            )
            btn.grid(row=0, column=idx, padx=3, pady=5)
            self.timeline_thumb_buttons.append(btn)

    def _on_timeline_thumb_click(self, idx: int) -> None:
        """Handle thumbnail click in timeline navigator."""
        self.timeline_current_index = idx
        self.timeline_slider.set(idx)
        self._update_timeline_main_image(idx)

    def _on_timeline_slider(self, value: float) -> None:
        """Handle slider movement."""
        idx = int(round(value))
        if idx != self.timeline_current_index:
            self.timeline_current_index = idx
            self._update_timeline_main_image(idx)

    def _update_timeline_main_image(self, idx: int) -> None:
        """Update the main timeline image display."""
        if not self.images or idx >= len(self.images):
            return

        img_path = self.images[idx]
        shot_id, title = self._parse_filename(img_path.stem)

        # Update shot info
        self.timeline_shot_info.configure(text=f"  {shot_id}: {title}  ")

        # Calculate available size for the image
        # Get the frame size after it's been rendered
        self.timeline_main_frame.update_idletasks()
        frame_width = self.timeline_main_frame.winfo_width() - 40
        frame_height = self.timeline_main_frame.winfo_height() - 40

        # Minimum size fallback
        if frame_width < 100:
            frame_width = 800
        if frame_height < 100:
            frame_height = 400

        try:
            # Load and scale image to fit
            pil_image = Image.open(img_path)
            img_width, img_height = pil_image.size

            # Calculate scale to fit while maintaining aspect ratio
            scale_w = frame_width / img_width
            scale_h = frame_height / img_height
            scale = min(scale_w, scale_h, 1.0)  # Don't upscale beyond original

            new_width = int(img_width * scale)
            new_height = int(img_height * scale)

            # Create CTkImage
            ctk_image = ctk.CTkImage(
                light_image=pil_image,
                dark_image=pil_image,
                size=(new_width, new_height)
            )

            self.timeline_main_image.configure(image=ctk_image)
            self.timeline_main_image._current_image = ctk_image  # Keep reference

            # Bind click events
            self.timeline_main_image.bind(
                "<Double-Button-1>", lambda e, p=img_path: self._open_image(p)
            )
            self.timeline_main_image.bind(
                "<Button-3>", lambda e, p=img_path: self._show_context_menu(e, p)
            )

        except Exception as e:
            self.timeline_main_image.configure(image=None, text=f"Error: {e}")

        # Update thumbnail highlighting
        self._update_timeline_thumb_highlight(idx)

    def _update_timeline_thumb_highlight(self, active_idx: int) -> None:
        """Highlight the active thumbnail in the navigator."""
        for idx, btn in enumerate(self.timeline_thumb_buttons):
            if idx == active_idx:
                btn.configure(
                    border_color=("#3b82f6", "#3b82f6"),
                    border_width=3
                )
            else:
                btn.configure(
                    border_color=("gray70", "gray40"),
                    border_width=2
                )

    def _on_view_toggle(self, value: str) -> None:
        """Handle view mode toggle."""
        self.view_mode = value.lower()
        self._load_images()

        # Re-apply highlighting if active
        if self.highlighted_shot_id:
            self.highlight_shot(self.highlighted_shot_id)
    
    def _sort_key(self, filename: str) -> Tuple:
        """Extract sort key from filename like shot_1_2a_title_1.jpg."""
        match = re.match(r'shot_(\d+)_(\d+)([a-z]?)_.*?_(\d+)', filename.lower())
        if match:
            scene = int(match.group(1))
            shot = int(match.group(2))
            variant = match.group(3) or ''
            version = int(match.group(4))
            return (scene, shot, variant, version)
        return (999, 999, '', 0)
    
    def _show_placeholder(self, message: str) -> None:
        """Show a placeholder message."""
        self.count_label.configure(text="0 images")
        placeholder = ctk.CTkLabel(
            self.grid_frame,
            text=message,
            text_color="gray"
        )
        placeholder.grid(row=0, column=0, pady=50, columnspan=4)

    def _create_image_card(self, img_path: Path, row: int, col: int) -> None:
        """Create an image card with thumbnail, shot info, and optional checkbox."""
        card = ctk.CTkFrame(self.grid_frame, width=180, height=160)
        card.grid(row=row, column=col, padx=5, pady=5, sticky="nw")
        card.grid_propagate(False)
        card.grid_columnconfigure(0, weight=1)

        # Store card reference for highlighting
        self.image_cards[img_path] = card

        # Checkbox for selection (row 0)
        checkbox_var = ctk.BooleanVar(value=img_path in self.selected_images)
        checkbox = ctk.CTkCheckBox(
            card, text="", width=20,
            variable=checkbox_var,
            command=lambda p=img_path, v=checkbox_var: self._on_checkbox_toggle(p, v)
        )
        checkbox.grid(row=0, column=0, padx=5, pady=(5, 0), sticky="nw")
        self.image_checkboxes[img_path] = checkbox

        # Hide checkbox if not in select mode
        if not self.select_mode:
            checkbox.grid_remove()

        # Parse shot info from filename
        shot_id, title = self._parse_filename(img_path.stem)

        # Store shot_id on card for highlighting
        card._shot_id = shot_id

        # Load thumbnail
        try:
            ctk_image = self._get_thumbnail(img_path)

            img_label = ctk.CTkLabel(card, image=ctk_image, text="")
            img_label.grid(row=1, column=0, padx=10, pady=(0, 5))

            # Double-click to open, single click to toggle selection in select mode
            img_label.bind("<Double-Button-1>", lambda e, p=img_path: self._open_image(p))
            img_label.bind("<Button-1>", lambda e, p=img_path: self._on_image_click(p))
            # Right-click for context menu
            img_label.bind("<Button-3>", lambda e, p=img_path: self._show_context_menu(e, p))

        except Exception as e:
            error_label = ctk.CTkLabel(card, text="⚠️", font=ctk.CTkFont(size=40))
            error_label.grid(row=1, column=0, padx=10, pady=(0, 5))

        # Shot ID label
        id_label = ctk.CTkLabel(
            card, text=f"SHOT {shot_id}",
            font=ctk.CTkFont(size=11, weight="bold")
        )
        id_label.grid(row=2, column=0, padx=5, pady=(0, 2))

        # Title label (truncated)
        title_short = title[:20] + "..." if len(title) > 20 else title
        title_label = ctk.CTkLabel(
            card, text=title_short,
            font=ctk.CTkFont(size=9),
            text_color="gray"
        )
        title_label.grid(row=2, column=0, padx=5, pady=(0, 5))

    def _parse_filename(self, stem: str) -> Tuple[str, str]:
        """Parse shot ID and title from filename like shot_1_2a_title-here_1."""
        match = re.match(r'shot_(\d+)_(\d+[a-z]?)_(.+?)_\d+$', stem.lower())
        if match:
            shot_id = f"{match.group(1)}.{match.group(2)}"
            title = match.group(3).replace("-", " ").replace("_", " ").title()
            return shot_id, title
        return stem, ""

    def _get_thumbnail(self, img_path: Path, size: Tuple[int, int] = None) -> ctk.CTkImage:
        """Get or create a cached thumbnail."""
        thumb_size = size or self.THUMBNAIL_SIZE
        cache_key = f"{img_path}_{thumb_size[0]}x{thumb_size[1]}"

        if cache_key not in self.image_cache:
            pil_image = Image.open(img_path)
            pil_image.thumbnail(thumb_size, Image.Resampling.LANCZOS)

            self.image_cache[cache_key] = ctk.CTkImage(
                light_image=pil_image,
                dark_image=pil_image,
                size=thumb_size
            )

        return self.image_cache[cache_key]

    def _open_image(self, img_path: Path) -> None:
        """Open image in the main window's single image viewer."""
        # Get the main window and use its image viewer
        main_window = self.winfo_toplevel()
        if hasattr(main_window, 'open_image_viewer'):
            main_window.open_image_viewer(img_path)
        else:
            # Fallback to system viewer if main window doesn't have the method
            import subprocess
            import sys

            if sys.platform == "win32":
                os.startfile(img_path)
            elif sys.platform == "darwin":
                subprocess.run(["open", str(img_path)])
            else:
                subprocess.run(["xdg-open", str(img_path)])

    def _on_refresh(self) -> None:
        """Refresh the storyboard images."""
        self._load_images()

    def refresh(self) -> None:
        """Public method to refresh the storyboard images."""
        self._load_images()

    def _on_show_versions(self) -> None:
        """Show archived storyboard versions."""
        if not self.current_project:
            messagebox.showwarning("No Project", "Please load a project first")
            return

        archived_dir = self.current_project.archived_storyboards_dir

        if not archived_dir.exists():
            messagebox.showinfo("No Versions", "No archived storyboard versions found")
            return

        # Get all archived versions (folders with timestamps)
        versions = sorted([d for d in archived_dir.iterdir() if d.is_dir()], reverse=True)

        if not versions:
            messagebox.showinfo("No Versions", "No archived storyboard versions found")
            return

        # Create a selection dialog
        self._show_versions_dialog(versions)

    def _show_versions_dialog(self, versions: List[Path]) -> None:
        """Show a dialog to select and view archived versions."""
        dialog = ctk.CTkToplevel(self)
        dialog.title("📦 Storyboard Versions")
        dialog.geometry("600x400")
        dialog.transient(self.winfo_toplevel())

        # Header
        header = ctk.CTkLabel(
            dialog, text="Archived Storyboard Versions",
            font=ctk.CTkFont(size=14, weight="bold")
        )
        header.pack(padx=20, pady=(20, 10))

        # Versions list frame
        list_frame = ctk.CTkScrollableFrame(dialog, fg_color=("gray95", "gray20"))
        list_frame.pack(fill="both", expand=True, padx=20, pady=10)

        for version_dir in versions:
            # Count images in this version
            image_count = len(list(version_dir.glob("*.jpg"))) + len(list(version_dir.glob("*.png")))

            # Parse timestamp from folder name (YYYYMMDD_HHMMSS)
            timestamp_str = version_dir.name
            try:
                from datetime import datetime
                dt = datetime.strptime(timestamp_str, "%Y%m%d_%H%M%S")
                display_time = dt.strftime("%Y-%m-%d %H:%M:%S")
            except:
                display_time = timestamp_str

            # Create version button
            btn_frame = ctk.CTkFrame(list_frame, fg_color=("gray90", "gray25"), corner_radius=8)
            btn_frame.pack(fill="x", pady=5)

            info_text = f"📅 {display_time}  •  {image_count} images"
            info_label = ctk.CTkLabel(
                btn_frame, text=info_text,
                font=ctk.CTkFont(size=11),
                text_color=("gray20", "gray80")
            )
            info_label.pack(anchor="w", padx=15, pady=(10, 5))

            # Buttons frame
            buttons_frame = ctk.CTkFrame(btn_frame, fg_color="transparent")
            buttons_frame.pack(anchor="e", padx=15, pady=(0, 10))

            # View button
            btn_view = ctk.CTkButton(
                buttons_frame, text="👁️ View", width=80,
                command=lambda v=version_dir: self._view_version(v, dialog)
            )
            btn_view.pack(side="left", padx=3)

            # Restore button
            btn_restore = ctk.CTkButton(
                buttons_frame, text="↩️ Restore", width=80,
                fg_color="#2d5a3d", hover_color="#3d7a4d",
                command=lambda v=version_dir: self._restore_version(v, dialog)
            )
            btn_restore.pack(side="left", padx=3)

    def _view_version(self, version_dir: Path, dialog: ctk.CTkToplevel) -> None:
        """View images from an archived version."""
        images = sorted(list(version_dir.glob("*.jpg")) + list(version_dir.glob("*.png")))

        if not images:
            messagebox.showwarning("No Images", "This version has no images")
            return

        # Create a new window to show the version
        view_window = ctk.CTkToplevel(dialog)
        view_window.title(f"Version: {version_dir.name}")
        view_window.geometry("900x600")

        # Header with info
        header = ctk.CTkLabel(
            view_window, text=f"Archived Version: {version_dir.name}  ({len(images)} images)",
            font=ctk.CTkFont(size=12, weight="bold")
        )
        header.pack(padx=20, pady=(15, 10))

        # Scrollable frame for thumbnails
        thumb_frame = ctk.CTkScrollableFrame(view_window, fg_color="transparent")
        thumb_frame.pack(fill="both", expand=True, padx=20, pady=10)

        # Create thumbnail grid
        cols = 4
        for idx, img_path in enumerate(images):
            row, col = divmod(idx, cols)

            try:
                # Load thumbnail
                pil_image = Image.open(img_path)
                pil_image.thumbnail((150, 85), Image.Resampling.LANCZOS)
                ctk_image = ctk.CTkImage(light_image=pil_image, dark_image=pil_image, size=(150, 85))

                # Create card
                card = ctk.CTkFrame(thumb_frame, corner_radius=6, fg_color=("gray90", "gray25"))
                card.grid(row=row, column=col, padx=5, pady=5, sticky="nsew")

                # Image label (clickable)
                img_label = ctk.CTkLabel(card, image=ctk_image, text="", cursor="hand2")
                img_label.pack(padx=5, pady=(5, 2))
                img_label.bind("<Button-1>", lambda e, p=img_path: self._open_archived_image(p))

                # Filename
                name_label = ctk.CTkLabel(
                    card, text=img_path.name[:20] + "..." if len(img_path.name) > 20 else img_path.name,
                    font=ctk.CTkFont(size=9),
                    text_color=("gray50", "gray70")
                )
                name_label.pack(padx=5, pady=(0, 5))

            except Exception as e:
                error_label = ctk.CTkLabel(card, text="⚠️ Error", text_color="red")
                error_label.pack(padx=5, pady=5)

    def _open_archived_image(self, img_path: Path) -> None:
        """Open an archived image in the main window's viewer."""
        main_window = self.winfo_toplevel()
        if hasattr(main_window, 'open_image_viewer'):
            main_window.open_image_viewer(img_path)

    def _restore_version(self, version_dir: Path, dialog: ctk.CTkToplevel) -> None:
        """Restore an archived version as the current storyboard."""
        if not self.current_project:
            return

        # Confirm restoration
        result = messagebox.askyesno(
            "Restore Version",
            f"Restore storyboard from {version_dir.name}?\n\n"
            "This will archive the current storyboard and restore this version."
        )

        if not result:
            return

        try:
            current_dir = self.current_project.storyboard_images_dir

            # Archive current storyboard if it has images
            current_images = list(current_dir.glob("*.jpg")) + list(current_dir.glob("*.png"))
            if current_images:
                from datetime import datetime
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                backup_dir = self.current_project.archived_storyboards_dir / f"{timestamp}_backup"
                backup_dir.mkdir(parents=True, exist_ok=True)

                for img in current_images:
                    shutil.move(str(img), str(backup_dir / img.name))

            # Copy archived version to current
            for img in version_dir.glob("*"):
                if img.is_file():
                    shutil.copy2(str(img), str(current_dir / img.name))

            messagebox.showinfo("Restored", f"Restored version from {version_dir.name}")
            dialog.destroy()
            self._load_images()

        except Exception as e:
            messagebox.showerror("Error", f"Failed to restore version:\n{e}")

    def clear(self) -> None:
        """Clear the tab content."""
        self.current_project = None
        self.images = []
        self.image_cache.clear()
        self.selected_images.clear()
        self.image_checkboxes.clear()
        self.image_cards.clear()
        self.select_mode = False
        self.highlighted_shot_id = None
        for widget in self.grid_frame.winfo_children():
            widget.destroy()
        self._show_placeholder("No project loaded")

    def highlight_shot(self, shot_id: str) -> None:
        """Highlight storyboard images matching the given shot ID.

        Args:
            shot_id: Shot ID like "1.2" or "1.2a"
        """
        self.highlighted_shot_id = shot_id

        # Normalize shot_id for comparison (e.g., "1.2" -> "1.2")
        normalized_id = shot_id.strip().lower()

        for img_path, card in self.image_cards.items():
            if hasattr(card, '_shot_id'):
                card_id = card._shot_id.strip().lower()
                if card_id == normalized_id:
                    # Highlight matching card with blue border
                    card.configure(border_width=3, border_color="#1f6aa5")
                else:
                    # Reset non-matching cards
                    card.configure(border_width=0)

    def clear_highlight(self) -> None:
        """Clear all shot highlighting."""
        self.highlighted_shot_id = None
        for card in self.image_cards.values():
            card.configure(border_width=0)

    def _toggle_select_mode(self) -> None:
        """Toggle selection mode on/off."""
        self.select_mode = not self.select_mode

        if self.select_mode:
            self.btn_select.configure(text="✖️ Cancel", fg_color="gray40")
            # Show all checkboxes
            for checkbox in self.image_checkboxes.values():
                checkbox.grid()
        else:
            self.btn_select.configure(
                text="☑️ Select",
                fg_color=ctk.ThemeManager.theme["CTkButton"]["fg_color"]
            )
            # Hide all checkboxes and clear selection
            for checkbox in self.image_checkboxes.values():
                checkbox.grid_remove()
            self.selected_images.clear()
            self._update_selection_ui()

    def _on_checkbox_toggle(self, img_path: Path, var: ctk.BooleanVar) -> None:
        """Handle checkbox toggle."""
        if var.get():
            self.selected_images.add(img_path)
        else:
            self.selected_images.discard(img_path)
        self._update_selection_ui()

    def _on_image_click(self, img_path: Path) -> None:
        """Handle single click on image - toggle selection if in select mode."""
        if self.select_mode and img_path in self.image_checkboxes:
            checkbox = self.image_checkboxes[img_path]
            # Toggle the checkbox
            current = img_path in self.selected_images
            if current:
                self.selected_images.discard(img_path)
                checkbox.deselect()
            else:
                self.selected_images.add(img_path)
                checkbox.select()
            self._update_selection_ui()

    def _update_selection_ui(self) -> None:
        """Update UI based on selection state."""
        count = len(self.selected_images)

        if count > 0:
            self.count_label.configure(text=f"{count} selected")
            self.btn_batch_edit.configure(state="normal")
            self.btn_export.configure(state="normal")
            self.btn_delete.configure(state="normal")
        else:
            self.count_label.configure(text=f"{len(self.images)} images")
            self.btn_batch_edit.configure(state="disabled")
            self.btn_export.configure(state="disabled")
            self.btn_delete.configure(state="disabled")

    def _on_export(self) -> None:
        """Export selected images to a folder."""
        if not self.selected_images:
            return

        folder = filedialog.askdirectory(title="Select export folder")
        if not folder:
            return

        dest_dir = Path(folder)
        exported = 0

        for img_path in self.selected_images:
            if img_path.exists():
                dest = dest_dir / img_path.name
                # Handle duplicates
                if dest.exists():
                    base = img_path.stem
                    ext = img_path.suffix
                    counter = 1
                    while dest.exists():
                        dest = dest_dir / f"{base}_{counter}{ext}"
                        counter += 1
                shutil.copy2(img_path, dest)
                exported += 1

        messagebox.showinfo("Export Complete", f"Exported {exported} images to:\n{folder}")

        # Exit select mode
        self._toggle_select_mode()

    def _on_delete(self) -> None:
        """Delete selected images."""
        if not self.selected_images:
            return

        count = len(self.selected_images)
        confirm = messagebox.askyesno(
            "Confirm Delete",
            f"Are you sure you want to delete {count} image(s)?\n\nThis cannot be undone."
        )

        if not confirm:
            return

        deleted = 0
        for img_path in list(self.selected_images):
            try:
                if img_path.exists():
                    img_path.unlink()
                    deleted += 1
            except Exception as e:
                print(f"Failed to delete {img_path}: {e}")

        # Clear selection and refresh
        self.selected_images.clear()
        self._toggle_select_mode()
        self._load_images()

        messagebox.showinfo("Delete Complete", f"Deleted {deleted} image(s).")


class ArchiveSelectionDialog(ctk.CTkToplevel):
    """Dialog to select from archived versions of a storyboard shot."""

    def __init__(
        self,
        parent,
        shot_id: str,
        title: str,
        current_image: Path,
        archived_versions: List[Tuple[Path, str]],
        on_select: Callable[[Path], None],
        **kwargs
    ):
        super().__init__(parent, **kwargs)

        self.shot_id = shot_id
        self.current_image = current_image
        self.archived_versions = archived_versions
        self.on_select = on_select
        self.selected_path: Optional[Path] = None

        # Window setup
        self.title(f"📚 Archived Versions - Shot {shot_id}")
        self.geometry("900x600")
        self.resizable(True, True)
        self.transient(parent)
        self.grab_set()

        # Center on parent
        self.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - 900) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - 600) // 2
        self.geometry(f"+{x}+{y}")

        self._create_ui()

    def _create_ui(self) -> None:
        """Create the dialog UI."""
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # Header
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=20, pady=(15, 10))

        ctk.CTkLabel(
            header,
            text=f"Shot {self.shot_id}: Select Version",
            font=ctk.CTkFont(size=18, weight="bold")
        ).pack(anchor="w")

        ctk.CTkLabel(
            header,
            text=f"Current image + {len(self.archived_versions)} archived version(s)",
            text_color="gray"
        ).pack(anchor="w")

        ctk.CTkLabel(
            header,
            text="Click on any version to select it, then click 'Use Selected' to restore.",
            text_color="gray",
            font=ctk.CTkFont(size=11)
        ).pack(anchor="w", pady=(5, 0))

        # Scrollable frame for images
        scroll_frame = ctk.CTkScrollableFrame(self)
        scroll_frame.grid(row=1, column=0, sticky="nsew", padx=20, pady=10)
        scroll_frame.grid_columnconfigure(0, weight=1)

        # Current image (first)
        self._create_version_card(
            scroll_frame, self.current_image, "CURRENT", 0, is_current=True
        )

        # Archived versions
        for idx, (path, timestamp) in enumerate(self.archived_versions):
            self._create_version_card(
                scroll_frame, path, timestamp, idx + 1, is_current=False
            )

        # Footer with buttons
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=2, column=0, sticky="ew", padx=20, pady=(10, 15))

        self.select_btn = ctk.CTkButton(
            footer,
            text="Use Selected",
            command=self._on_use_selected,
            state="disabled",
            fg_color="#2d7d46",
            hover_color="#3d9d56"
        )
        self.select_btn.pack(side="right", padx=5)

        ctk.CTkButton(
            footer,
            text="Cancel",
            command=self.destroy,
            fg_color="gray40",
            hover_color="gray50"
        ).pack(side="right", padx=5)

        self.selection_label = ctk.CTkLabel(
            footer, text="No version selected", text_color="gray"
        )
        self.selection_label.pack(side="left")

    def _create_version_card(
        self, parent, img_path: Path, label: str, idx: int, is_current: bool
    ) -> None:
        """Create a card for a version with thumbnail and info."""
        # Card frame
        card = ctk.CTkFrame(
            parent,
            fg_color=("gray90", "gray20") if not is_current else ("lightblue", "#1a3a5c"),
            corner_radius=8,
            border_width=2,
            border_color=("gray70", "gray40")
        )
        card.grid(row=idx, column=0, sticky="ew", pady=5, padx=5)
        card.grid_columnconfigure(1, weight=1)

        # Store path on card
        card._img_path = img_path
        card._is_current = is_current

        # Thumbnail
        try:
            pil_image = Image.open(img_path)
            # Scale to thumbnail
            thumb_width = 200
            aspect = pil_image.height / pil_image.width
            thumb_height = int(thumb_width * aspect)

            ctk_image = ctk.CTkImage(
                light_image=pil_image,
                dark_image=pil_image,
                size=(thumb_width, thumb_height)
            )

            img_label = ctk.CTkLabel(card, image=ctk_image, text="")
            img_label.grid(row=0, column=0, rowspan=2, padx=10, pady=10)
            img_label._ctk_image = ctk_image  # Keep reference

        except Exception:
            ctk.CTkLabel(card, text="[Error loading]").grid(row=0, column=0, padx=10, pady=10)

        # Info section
        info_frame = ctk.CTkFrame(card, fg_color="transparent")
        info_frame.grid(row=0, column=1, sticky="nsew", padx=10, pady=10)

        # Label (CURRENT or timestamp)
        label_text = "📌 CURRENT VERSION" if is_current else f"📁 Archive: {label}"
        ctk.CTkLabel(
            info_frame,
            text=label_text,
            font=ctk.CTkFont(size=14, weight="bold")
        ).pack(anchor="w")

        # File info
        try:
            file_size = img_path.stat().st_size / 1024  # KB
            file_info = f"{img_path.name} ({file_size:.1f} KB)"
        except Exception:
            file_info = img_path.name

        ctk.CTkLabel(
            info_frame,
            text=file_info,
            text_color="gray",
            font=ctk.CTkFont(size=11)
        ).pack(anchor="w")

        # Select button (not for current)
        if not is_current:
            select_btn = ctk.CTkButton(
                info_frame,
                text="Select This Version",
                width=140,
                command=lambda p=img_path, l=label: self._on_version_selected(p, l),
                fg_color=("gray70", "gray35"),
                hover_color=("gray60", "gray45")
            )
            select_btn.pack(anchor="w", pady=(10, 0))

        # Make entire card clickable (except current)
        if not is_current:
            for widget in [card, info_frame]:
                widget.bind("<Button-1>", lambda e, p=img_path, l=label: self._on_version_selected(p, l))

    def _on_version_selected(self, path: Path, label: str) -> None:
        """Handle version selection."""
        self.selected_path = path
        self.selection_label.configure(text=f"Selected: {label}")
        self.select_btn.configure(state="normal")

    def _on_use_selected(self) -> None:
        """Use the selected version."""
        if self.selected_path and self.on_select:
            self.on_select(self.selected_path)
            self.destroy()
