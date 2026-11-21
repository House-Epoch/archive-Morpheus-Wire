"""File Tree View - Expandable tree for project files.

Displays project structure with icons and context menus.
Supports drag-and-drop of files into project folders.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from tkinter import messagebox
from typing import Callable, Dict, List, Optional, Set

import customtkinter as ctk

from project_config import ProjectConfig


# File type icons
FILE_ICONS = {
    # Folders
    "folder": "📁",
    "folder_open": "📂",
    # Scripts
    ".md": "📝",
    ".txt": "📄",
    ".json": "⚙️",
    # Images
    ".png": "🖼️",
    ".jpg": "🖼️",
    ".jpeg": "🖼️",
    ".webp": "🖼️",
    ".gif": "🖼️",
    # Special folders
    "script": "📜",
    "storyboard": "🎬",
    "references": "🖼️",
    "config": "⚙️",
}


class FileTreeItem(ctk.CTkFrame):
    """A single item in the file tree (file or folder)."""
    
    def __init__(
        self,
        parent,
        path: Path,
        depth: int = 0,
        is_expanded: bool = False,
        on_click: Optional[Callable[[Path], None]] = None,
        on_double_click: Optional[Callable[[Path], None]] = None,
        on_right_click: Optional[Callable[[Path, int, int], None]] = None,
    ):
        super().__init__(parent, fg_color="transparent")
        
        self.path = path
        self.depth = depth
        self.is_folder = path.is_dir()
        self.is_expanded = is_expanded
        self.on_click = on_click
        self.on_double_click = on_double_click
        self.on_right_click = on_right_click
        self.children_frame: Optional[ctk.CTkFrame] = None
        self.children_loaded = False
        
        self._create_item()
    
    def _get_icon(self) -> str:
        """Get the appropriate icon for this item."""
        if self.is_folder:
            # Check for special folder names
            folder_name = self.path.name.lower()
            if folder_name in FILE_ICONS:
                return FILE_ICONS[folder_name]
            return FILE_ICONS["folder_open"] if self.is_expanded else FILE_ICONS["folder"]
        else:
            # Get icon by extension
            ext = self.path.suffix.lower()
            return FILE_ICONS.get(ext, "📄")
    
    def _create_item(self) -> None:
        """Create the tree item UI."""
        self.pack(fill="x", pady=1)
        
        # Item row
        self.row_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.row_frame.pack(fill="x")
        
        # Indentation
        indent = self.depth * 20
        
        # Expand/collapse button for folders
        if self.is_folder:
            self.expand_btn = ctk.CTkButton(
                self.row_frame,
                text="▶" if not self.is_expanded else "▼",
                width=20,
                height=20,
                fg_color="transparent",
                hover_color=("gray75", "gray25"),
                text_color=("gray40", "gray60"),
                command=self._toggle_expand
            )
            self.expand_btn.pack(side="left", padx=(indent, 0))
        else:
            # Spacer for files
            spacer = ctk.CTkLabel(self.row_frame, text="", width=20)
            spacer.pack(side="left", padx=(indent, 0))
        
        # Icon and name button
        icon = self._get_icon()
        self.name_btn = ctk.CTkButton(
            self.row_frame,
            text=f"{icon} {self.path.name}",
            anchor="w",
            fg_color="transparent",
            hover_color=("gray75", "gray25"),
            text_color=("gray10", "gray90"),
            command=self._on_click
        )
        self.name_btn.pack(side="left", fill="x", expand=True)
        
        # Bind events
        self.name_btn.bind("<Double-Button-1>", self._on_double_click)
        self.name_btn.bind("<Button-3>", self._on_right_click)
    
    def _toggle_expand(self) -> None:
        """Toggle folder expansion."""
        if not self.is_folder:
            return
        
        self.is_expanded = not self.is_expanded
        self.expand_btn.configure(text="▼" if self.is_expanded else "▶")
        
        # Update folder icon
        icon = self._get_icon()
        self.name_btn.configure(text=f"{icon} {self.path.name}")
        
        if self.is_expanded:
            self._load_children()
            if self.children_frame:
                self.children_frame.pack(fill="x")
        else:
            if self.children_frame:
                self.children_frame.pack_forget()
    
    def _load_children(self) -> None:
        """Load child items for a folder."""
        if self.children_loaded or not self.is_folder:
            return
        
        self.children_frame = ctk.CTkFrame(self, fg_color="transparent")
        
        try:
            # Sort: folders first, then files, alphabetically
            items = sorted(self.path.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
            
            for item in items:
                # Skip hidden files
                if item.name.startswith("."):
                    continue
                
                FileTreeItem(
                    self.children_frame,
                    item,
                    depth=self.depth + 1,
                    on_click=self.on_click,
                    on_double_click=self.on_double_click,
                    on_right_click=self.on_right_click
                )
        except PermissionError:
            pass
        
        self.children_loaded = True

    def _on_click(self) -> None:
        """Handle single click."""
        if self.on_click:
            self.on_click(self.path)

    def _on_double_click(self, event=None) -> None:
        """Handle double click."""
        if self.is_folder:
            self._toggle_expand()
        elif self.on_double_click:
            self.on_double_click(self.path)

    def _on_right_click(self, event) -> None:
        """Handle right click for context menu."""
        if self.on_right_click:
            self.on_right_click(self.path, event.x_root, event.y_root)


class FileTree(ctk.CTkFrame):
    """File tree widget for displaying project structure.

    Supports drag-and-drop of files into project folders.
    """

    def __init__(
        self,
        parent,
        project_config: Optional[ProjectConfig] = None,
        on_file_select: Optional[Callable[[Path], None]] = None,
        on_file_open: Optional[Callable[[Path], None]] = None,
        on_files_dropped: Optional[Callable[[Path, List[Path]], None]] = None,
    ):
        super().__init__(parent, fg_color="transparent")

        self.project_config = project_config
        self.on_file_select = on_file_select
        self.on_file_open = on_file_open
        self.on_files_dropped = on_files_dropped
        self.selected_path: Optional[Path] = None
        self.has_dnd = False

        # Configure grid
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # Scrollable container
        self.scroll_frame = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.scroll_frame.grid(row=0, column=0, sticky="nsew")

        # Context menu
        self.context_menu: Optional[ctk.CTkFrame] = None

        # Setup drag-drop
        self._setup_drag_drop()

        if project_config:
            self.load_project(project_config)

    def _setup_drag_drop(self) -> None:
        """Setup drag-drop functionality using tkinterdnd2 if available."""
        try:
            from tkinterdnd2 import DND_FILES
            self.scroll_frame.drop_target_register(DND_FILES)
            self.scroll_frame.dnd_bind('<<Drop>>', self._on_drop)
            self.scroll_frame.dnd_bind('<<DragEnter>>', self._on_drag_enter)
            self.scroll_frame.dnd_bind('<<DragLeave>>', self._on_drag_leave)
            self.has_dnd = True
        except ImportError:
            self.has_dnd = False

    def _on_drag_enter(self, event) -> None:
        """Visual feedback when dragging over."""
        self.scroll_frame.configure(border_color="green", border_width=2)

    def _on_drag_leave(self, event) -> None:
        """Remove visual feedback when leaving."""
        self.scroll_frame.configure(border_width=0)

    def _on_drop(self, event) -> None:
        """Handle dropped files."""
        self.scroll_frame.configure(border_width=0)

        if not self.project_config:
            return

        # Parse dropped file paths
        files = self._parse_drop_data(event.data)
        if not files:
            return

        # Determine target folder
        target_folder = self._get_drop_target_folder()

        if target_folder:
            self._import_files_to_folder(files, target_folder)

    def _parse_drop_data(self, data: str) -> List[Path]:
        """Parse dropped file paths from tkinterdnd2 format."""
        import re
        files = []
        if '{' in data:
            # Parse brace-enclosed paths (Windows paths with spaces)
            matches = re.findall(r'\{([^}]+)\}', data)
            files.extend([Path(m) for m in matches])
            remaining = re.sub(r'\{[^}]+\}', '', data).strip()
            if remaining:
                files.extend([Path(p) for p in remaining.split()])
        else:
            files = [Path(p) for p in data.split()]
        return [f for f in files if f.exists()]

    def _get_drop_target_folder(self) -> Optional[Path]:
        """Get the target folder for dropped files.

        Uses selected path if it's a folder, otherwise uses project root.
        """
        if self.selected_path and self.selected_path.is_dir():
            return self.selected_path
        elif self.selected_path and self.selected_path.is_file():
            return self.selected_path.parent
        elif self.project_config:
            return self.project_config.project_dir
        return None

    def _import_files_to_folder(self, files: List[Path], target_folder: Path) -> None:
        """Import files to the target folder."""
        imported = 0

        for src in files:
            if not src.exists():
                continue

            dest = target_folder / src.name

            # Handle duplicate names
            if dest.exists():
                base = src.stem
                ext = src.suffix
                counter = 1
                while dest.exists():
                    dest = target_folder / f"{base}_{counter}{ext}"
                    counter += 1

            try:
                if src.is_file():
                    shutil.copy2(src, dest)
                    imported += 1
                elif src.is_dir():
                    shutil.copytree(src, dest)
                    imported += 1
            except Exception as e:
                messagebox.showerror("Import Error", f"Failed to import {src.name}:\n{e}")

        if imported > 0:
            # Notify callback if provided
            if self.on_files_dropped:
                self.on_files_dropped(target_folder, files)
            # Refresh the tree
            self.refresh()

    def load_project(self, project_config: ProjectConfig) -> None:
        """Load a project into the tree."""
        self.project_config = project_config
        self.refresh()

    def refresh(self) -> None:
        """Refresh the file tree."""
        # Clear existing items
        for widget in self.scroll_frame.winfo_children():
            widget.destroy()

        if not self.project_config:
            placeholder = ctk.CTkLabel(
                self.scroll_frame,
                text="No project loaded",
                text_color="gray"
            )
            placeholder.pack(pady=20)
            return

        project_dir = self.project_config.project_dir

        # Create root folders in specific order
        folder_order = ["script", "storyboard", "references", "config"]

        for folder_name in folder_order:
            folder_path = project_dir / folder_name
            if folder_path.exists():
                FileTreeItem(
                    self.scroll_frame,
                    folder_path,
                    depth=0,
                    is_expanded=(folder_name == "script"),  # Auto-expand script
                    on_click=self._on_item_click,
                    on_double_click=self._on_item_double_click,
                    on_right_click=self._show_context_menu
                )

        # Add any other top-level folders/files
        for item in sorted(project_dir.iterdir()):
            if item.name not in folder_order and not item.name.startswith("."):
                if item.is_dir() or item.suffix in [".md", ".txt", ".json"]:
                    FileTreeItem(
                        self.scroll_frame,
                        item,
                        depth=0,
                        on_click=self._on_item_click,
                        on_double_click=self._on_item_double_click,
                        on_right_click=self._show_context_menu
                    )

    def _on_item_click(self, path: Path) -> None:
        """Handle item click."""
        self.selected_path = path
        if self.on_file_select:
            self.on_file_select(path)

    def _on_item_double_click(self, path: Path) -> None:
        """Handle item double click."""
        if self.on_file_open:
            self.on_file_open(path)

    def _show_context_menu(self, path: Path, x: int, y: int) -> None:
        """Show context menu for an item."""
        # Close existing menu
        self._close_context_menu()

        # Create popup menu
        self.context_menu = ctk.CTkFrame(self.winfo_toplevel())
        self.context_menu.place(x=x, y=y)

        # Menu items
        if path.is_file():
            open_btn = ctk.CTkButton(
                self.context_menu,
                text="📂 Open",
                anchor="w",
                fg_color="transparent",
                hover_color=("gray75", "gray25"),
                command=lambda: self._context_open(path)
            )
            open_btn.pack(fill="x", padx=2, pady=2)

        reveal_btn = ctk.CTkButton(
            self.context_menu,
            text="📁 Show in Explorer",
            anchor="w",
            fg_color="transparent",
            hover_color=("gray75", "gray25"),
            command=lambda: self._context_reveal(path)
        )
        reveal_btn.pack(fill="x", padx=2, pady=2)

        # Close menu on click elsewhere
        self.winfo_toplevel().bind("<Button-1>", lambda e: self._close_context_menu(), add="+")

    def _close_context_menu(self) -> None:
        """Close the context menu."""
        if self.context_menu:
            self.context_menu.destroy()
            self.context_menu = None

    def _context_open(self, path: Path) -> None:
        """Open file from context menu."""
        self._close_context_menu()
        if self.on_file_open:
            self.on_file_open(path)

    def _context_reveal(self, path: Path) -> None:
        """Reveal in file explorer."""
        self._close_context_menu()
        import subprocess
        import sys

        if sys.platform == "win32":
            if path.is_file():
                subprocess.run(["explorer", "/select,", str(path)])
            else:
                subprocess.run(["explorer", str(path)])
        elif sys.platform == "darwin":
            subprocess.run(["open", "-R", str(path)])
        else:
            subprocess.run(["xdg-open", str(path.parent)])

