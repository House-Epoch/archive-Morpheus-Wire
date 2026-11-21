"""Archive Browser - View and interact with archived project files.

Displays archived versions of files associated with the current content tab
(Scripts, References, Storyboard). Allows viewing, restoring, and deleting
archived versions.

Features:
- Dynamic file list based on current tab
- Timestamp-based version history
- File preview
- Restore functionality
- Delete archived versions
- Drag-and-drop support for archived files
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Callable, Dict, List

import customtkinter as ctk

from archive_manager import ArchiveManager

try:
    from tkinterdnd2 import DND_FILES
    HAS_DND = True
except ImportError:
    HAS_DND = False


class ArchiveBrowser(ctk.CTkFrame):
    """Browse and manage archived files for the current project."""
    
    # File patterns for each tab
    TAB_FILE_PATTERNS = {
        "Scripts": ["*.md", "*.txt"],
        "References": ["*.md", "*.txt", "*.json"],
        "Storyboard": ["*.md", "*.txt", "*.json"]
    }
    
    def __init__(self, parent, archive_manager: Optional[ArchiveManager] = None, **kwargs):
        """Initialize archive browser.
        
        Args:
            parent: Parent widget
            archive_manager: ArchiveManager instance for accessing archives
        """
        super().__init__(parent, fg_color="transparent", **kwargs)
        
        self.archive_manager = archive_manager
        self.current_tab = "Scripts"
        self.selected_file = None
        
        # Configure grid
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)
        
        self._create_header()
        self._create_file_list()
        self._create_actions()
    
    def _create_header(self) -> None:
        """Create header with title and tab selector."""
        header = ctk.CTkLabel(
            self,
            text="📦 Archive Browser",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=("gray20", "gray80")
        )
        header.grid(row=0, column=0, sticky="w", padx=10, pady=(8, 5))
    
    def _create_file_list(self) -> None:
        """Create scrollable file list."""
        self.file_list = ctk.CTkScrollableFrame(
            self,
            fg_color=("gray95", "gray10"),
            corner_radius=6
        )
        self.file_list.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        self.file_list.grid_columnconfigure(0, weight=1)

        # Placeholder - will be created/destroyed as needed
        self.placeholder = None
    
    def _create_actions(self) -> None:
        """Create action buttons."""
        actions_frame = ctk.CTkFrame(self, fg_color="transparent")
        actions_frame.grid(row=2, column=0, sticky="ew", padx=8, pady=(0, 8))
        actions_frame.grid_columnconfigure(2, weight=1)
        
        # Refresh button
        self.btn_refresh = ctk.CTkButton(
            actions_frame, text="🔄 Refresh", width=70, height=24,
            command=self.refresh,
            corner_radius=4, border_width=1,
            border_color=("gray70", "gray40"),
            fg_color=("gray85", "gray25"),
            hover_color=("gray75", "gray35"),
            text_color=("gray10", "gray90"),
            font=ctk.CTkFont(size=10)
        )
        self.btn_refresh.grid(row=0, column=0, padx=2)
        
        # Restore button
        self.btn_restore = ctk.CTkButton(
            actions_frame, text="↩️ Restore", width=70, height=24,
            command=self._on_restore,
            corner_radius=4, border_width=1,
            border_color=("gray70", "gray40"),
            fg_color=("gray85", "gray25"),
            hover_color=("gray75", "gray35"),
            text_color=("gray10", "gray90"),
            font=ctk.CTkFont(size=10),
            state="disabled"
        )
        self.btn_restore.grid(row=0, column=1, padx=2)
        
        # Delete button
        self.btn_delete = ctk.CTkButton(
            actions_frame, text="🗑️ Delete", width=70, height=24,
            command=self._on_delete,
            corner_radius=4, border_width=1,
            border_color=("gray70", "gray40"),
            fg_color=("gray85", "gray25"),
            hover_color=("gray75", "gray35"),
            text_color=("gray10", "gray90"),
            font=ctk.CTkFont(size=10),
            state="disabled"
        )
        self.btn_delete.grid(row=0, column=3, padx=2)
    
    def set_archive_manager(self, archive_manager: ArchiveManager) -> None:
        """Set the archive manager instance."""
        self.archive_manager = archive_manager
        self.refresh()
    
    def set_current_tab(self, tab_name: str) -> None:
        """Update current tab and refresh file list.
        
        Args:
            tab_name: Name of current tab (Scripts, References, Storyboard)
        """
        self.current_tab = tab_name
        self.refresh()
    
    def refresh(self) -> None:
        """Refresh the file list from archive."""
        # Clear existing items
        for widget in self.file_list.winfo_children():
            widget.destroy()

        # Helper to show placeholder
        def show_placeholder():
            self.placeholder = ctk.CTkLabel(
                self.file_list,
                text="No archived files",
                text_color="gray50",
                font=ctk.CTkFont(size=10)
            )
            self.placeholder.pack(pady=20)

        if not self.archive_manager:
            show_placeholder()
            return

        # Get archived files
        archive_dir = self.archive_manager.archive_dir
        if not archive_dir.exists():
            show_placeholder()
            return

        # Find files matching current tab patterns
        files = []
        patterns = self.TAB_FILE_PATTERNS.get(self.current_tab, ["*"])
        for pattern in patterns:
            files.extend(archive_dir.glob(f"*{pattern}"))

        if not files:
            show_placeholder()
            return
        
        # Sort by modification time (newest first)
        files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
        
        # Create file items
        for file_path in files[:20]:  # Limit to 20 most recent
            self._create_file_item(file_path)
    
    def _create_file_item(self, file_path: Path) -> None:
        """Create a file item in the list with drag-drop support."""
        item_frame = ctk.CTkFrame(self.file_list, fg_color="transparent")
        item_frame.pack(fill="x", padx=4, pady=2)
        item_frame.grid_columnconfigure(0, weight=1)

        # File name and timestamp
        name_text = f"{file_path.name}"
        name_label = ctk.CTkLabel(
            item_frame,
            text=name_text,
            font=ctk.CTkFont(size=10),
            text_color=("gray20", "gray80"),
            anchor="w"
        )
        name_label.grid(row=0, column=0, sticky="w", padx=4, pady=2)

        # Make clickable
        name_label.bind("<Button-1>", lambda e: self._select_file(file_path))

        # Enable drag-drop if available
        if HAS_DND:
            name_label.drop_target_register(DND_FILES)
            # Store file path for dragging
            name_label.bind("<Button-1>", lambda e: self._start_drag(file_path, e), add="+")
            # Allow dragging this file to other widgets
            try:
                from tkinterdnd2 import DND_FILES
                name_label.dnd_bind('<<DragInitialize>>', lambda e: self._on_drag_init(file_path, e))
            except:
                pass
    
    def _select_file(self, file_path: Path) -> None:
        """Select a file."""
        self.selected_file = file_path
        self.btn_restore.configure(state="normal")
        self.btn_delete.configure(state="normal")

    def _start_drag(self, file_path: Path, event) -> None:
        """Start dragging a file."""
        self.selected_file = file_path

    def _on_drag_init(self, file_path: Path, event) -> None:
        """Initialize drag operation for file."""
        if HAS_DND:
            # Return the file path for dragging
            event.data = str(file_path)

    def _on_restore(self) -> None:
        """Handle restore button - copy file back to project."""
        if self.selected_file and self.archive_manager:
            try:
                import shutil
                # Determine destination based on current tab
                if self.current_tab == "Scripts":
                    dest_dir = self.archive_manager.project_path / "script"
                elif self.current_tab == "References":
                    dest_dir = self.archive_manager.project_path / "input"
                else:  # Storyboard
                    dest_dir = self.archive_manager.project_path / "output"

                dest_dir.mkdir(parents=True, exist_ok=True)
                dest_path = dest_dir / self.selected_file.name

                # Handle duplicate names
                if dest_path.exists():
                    base = self.selected_file.stem
                    ext = self.selected_file.suffix
                    counter = 1
                    while dest_path.exists():
                        dest_path = dest_dir / f"{base}_restored_{counter}{ext}"
                        counter += 1

                shutil.copy2(self.selected_file, dest_path)
                self.refresh()
            except Exception as e:
                print(f"Error restoring file: {e}")

    def _on_delete(self) -> None:
        """Handle delete button - remove archived file."""
        if self.selected_file:
            try:
                self.selected_file.unlink()
                self.selected_file = None
                self.btn_restore.configure(state="disabled")
                self.btn_delete.configure(state="disabled")
                self.refresh()
            except Exception as e:
                print(f"Error deleting file: {e}")

