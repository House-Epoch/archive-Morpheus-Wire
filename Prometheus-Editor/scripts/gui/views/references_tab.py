"""References Tab - Display reference folders (characters, environments, props).

Layout (Grid View):
┌─────────────────────────────────────────────────────────────────┐
│  🖼️ References                    [Characters][Environments][Props]│
├─────────────────────────────────────────────────────────────────┤
│  ┌─────────┐  ┌─────────┐  ┌─────────┐  ┌─────────┐            │
│  │  img    │  │  img    │  │  img    │  │  img    │            │
│  │ (ratio) │  │ (ratio) │  │ (ratio) │  │ (ratio) │            │
│  │ NAME    │  │ NAME    │  │ NAME    │  │ NAME    │            │
│  │ [TAG]   │  │ [TAG]   │  │ [TAG]   │  │ [TAG]   │            │
│  └─────────┘  └─────────┘  └─────────┘  └─────────┘            │
└─────────────────────────────────────────────────────────────────┘

Layout (Folder Detail View):
┌─────────────────────────────────────────────────────────────────┐
│  ← Back    [MARCUS] Marcus                    [📤 Upload][🔄 Gen]│
├─────────────────────────────────────────────────────────────────┤
│  ┌─────────┐  ┌─────────┐  ┌─────────┐  ┌─────────┐            │
│  │  img    │  │  img    │  │  img    │  │  img    │            │
│  │ (ratio) │  │ (ratio) │  │ (ratio) │  │ (ratio) │            │
│  │ [🗑️]    │  │ [🗑️]    │  │ [🗑️]    │  │ [🗑️]    │            │
│  └─────────┘  └─────────┘  └─────────┘  └─────────┘            │
└─────────────────────────────────────────────────────────────────┘
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Dict, List, Optional, Tuple, Any

import customtkinter as ctk
from PIL import Image

from project_config import ProjectConfig
from tag_system import tag_to_folder_name
from gui.views.world_bible_editor import WorldBibleEditorModal


class ReferencesTab(ctk.CTkFrame):
    """References tab showing character, environment, and prop folders."""

    CARD_WIDTH = 180  # Fixed width for cards
    THUMBNAIL_MAX_HEIGHT = 160  # Max height for thumbnails (preserves aspect ratio)
    CARD_PADDING = 10

    CATEGORIES = ["characters", "environment", "props", "style_reference_moodboard"]
    CATEGORY_LABELS = {
        "characters": "👤 Characters",
        "environment": "🏠 Environments",
        "props": "🎭 Props",
        "style_reference_moodboard": "🎨 Style"
    }
    TAG_PREFIXES = {
        "characters": "",
        "environment": "LOC_",
        "props": "PROP_",
        "style_reference_moodboard": "STYLE_"
    }

    def __init__(self, parent, **kwargs):
        super().__init__(parent, **kwargs)

        self.current_project: Optional[ProjectConfig] = None
        self.omni_mind = None  # OmniMind instance for relationship tracking
        self.current_category: str = "characters"
        self.image_cache: Dict[str, ctk.CTkImage] = {}
        self.folders: List[Path] = []  # List of reference folders
        self.current_folder: Optional[Path] = None  # Currently open folder (detail view)
        self.view_mode: str = "grid"  # "grid" or "detail"
        self.world_bible: Dict[str, Any] = {}  # World bible data for editing

        self._create_ui()

        # Bind resize event for dynamic column layout
        self.bind("<Configure>", self._on_resize)
    
    def _create_ui(self) -> None:
        """Create the references tab UI."""
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        # Header (switches between grid and detail mode)
        self._create_header()

        # Image grid / detail view
        self._create_content_area()

    def _create_header(self) -> None:
        """Create header with title, category filter buttons, and upload button - clean text only."""
        # Clean button style
        btn_style = {
            "corner_radius": 6,
            "border_width": 1,
            "border_color": ("gray70", "gray40"),
            "fg_color": ("gray85", "gray25"),
            "hover_color": ("gray75", "gray35"),
            "text_color": ("gray10", "gray90"),
        }

        self.header = ctk.CTkFrame(self, fg_color="transparent")
        self.header.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 5))
        self.header.grid_columnconfigure(2, weight=1)

        # Grid view header elements
        self.grid_header_frame = ctk.CTkFrame(self.header, fg_color="transparent")
        self.grid_header_frame.grid(row=0, column=0, columnspan=4, sticky="ew")
        self.grid_header_frame.grid_columnconfigure(1, weight=1)

        # Category buttons - clean text only (moved to left, no title/count label)
        btn_frame = ctk.CTkFrame(self.grid_header_frame, fg_color="transparent")
        btn_frame.grid(row=0, column=0, sticky="w")

        # Clean category labels (no icons)
        clean_labels = {
            "characters": "Characters",
            "environment": "Environments",
            "props": "Props",
            "style_reference_moodboard": "Style"
        }

        self.category_buttons = {}
        for i, cat in enumerate(self.CATEGORIES):
            btn = ctk.CTkButton(
                btn_frame,
                text=clean_labels.get(cat, cat),
                width=90,
                command=lambda c=cat: self._select_category(c),
                **btn_style
            )
            btn.grid(row=0, column=i, padx=3)
            self.category_buttons[cat] = btn

        # Highlight default category
        self._update_category_buttons()

        # Action buttons frame (right side of grid header)
        action_frame = ctk.CTkFrame(self.grid_header_frame, fg_color="transparent")
        action_frame.grid(row=0, column=1, sticky="e", padx=5)

        # Extract button - creates folders from WORLD_BIBLE.json
        self.btn_extract = ctk.CTkButton(
            action_frame, text="📥 Extract", width=85,
            command=self._on_extract_references,
            **btn_style
        )
        self.btn_extract.grid(row=0, column=0, padx=3)

        # Generate All button - generates all character sheets
        self.btn_generate_all = ctk.CTkButton(
            action_frame, text="🔄 Generate All", width=100,
            command=self._on_generate_all_references,
            **btn_style
        )
        self.btn_generate_all.grid(row=0, column=1, padx=3)

        # Detail view header elements (hidden initially)
        self.detail_header_frame = ctk.CTkFrame(self.header, fg_color="transparent")
        self.detail_header_frame.grid_columnconfigure(1, weight=1)

        self.btn_back = ctk.CTkButton(
            self.detail_header_frame, text="Back", width=70,
            command=self._back_to_grid,
            **btn_style
        )
        self.btn_back.grid(row=0, column=0, sticky="w")

        self.detail_title = ctk.CTkLabel(
            self.detail_header_frame, text="",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=("gray20", "gray80")
        )
        self.detail_title.grid(row=0, column=1, padx=20, sticky="w")

        self.detail_tag = ctk.CTkLabel(
            self.detail_header_frame, text="",
            text_color=("gray50", "gray60"),
            font=ctk.CTkFont(size=12)
        )
        self.detail_tag.grid(row=0, column=2, sticky="w")

        # Detail view buttons - clean text only
        self.btn_upload_detail = ctk.CTkButton(
            self.detail_header_frame, text="Upload", width=70,
            command=self._on_upload_to_folder,
            **btn_style
        )
        self.btn_upload_detail.grid(row=0, column=3, padx=4, sticky="e")

        self.btn_generate = ctk.CTkButton(
            self.detail_header_frame, text="Generate", width=80,
            command=self._on_generate_reference,
            **btn_style
        )
        self.btn_generate.grid(row=0, column=4, padx=4, sticky="e")

        self.btn_open_folder = ctk.CTkButton(
            self.detail_header_frame, text="Open Folder", width=90,
            command=self._on_open_folder,
            **btn_style
        )
        self.btn_open_folder.grid(row=0, column=5, padx=4, sticky="e")

        self.btn_edit_world_bible = ctk.CTkButton(
            self.detail_header_frame, text="📝 Edit Details", width=100,
            command=self._on_edit_world_bible,
            **btn_style
        )
        self.btn_edit_world_bible.grid(row=0, column=6, padx=4, sticky="e")

        self.btn_delete_folder = ctk.CTkButton(
            self.detail_header_frame, text="Delete", width=70,
            corner_radius=6, border_width=1,
            fg_color="#5a2d27", hover_color="#7a3d37",
            border_color="#8a4a42",
            command=self._on_delete_folder
        )
        self.btn_delete_folder.grid(row=0, column=7, padx=(8, 4), sticky="e")

    def _create_content_area(self) -> None:
        """Create the scrollable content area for grid/detail views."""
        self.content_frame = ctk.CTkScrollableFrame(self)
        self.content_frame.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))

        # Enable drag-drop on the content frame
        self._setup_drag_drop()

        # Placeholder
        self.placeholder = ctk.CTkLabel(
            self.content_frame,
            text="No project loaded",
            text_color="gray"
        )
        self.placeholder.grid(row=0, column=0, pady=50)

    def _setup_drag_drop(self) -> None:
        """Setup drag-drop functionality using tkinterdnd2 if available."""
        try:
            # Try to use tkinterdnd2 for native drag-drop
            from tkinterdnd2 import DND_FILES
            self.content_frame.drop_target_register(DND_FILES)
            self.content_frame.dnd_bind('<<Drop>>', self._on_drop)
            self.content_frame.dnd_bind('<<DragEnter>>', self._on_drag_enter)
            self.content_frame.dnd_bind('<<DragLeave>>', self._on_drag_leave)
            self.has_dnd = True
        except ImportError:
            # tkinterdnd2 not available - drag-drop won't work but upload button will
            self.has_dnd = False

    def _on_drag_enter(self, event) -> None:
        """Visual feedback when dragging over."""
        self.content_frame.configure(border_color="blue", border_width=2)

    def _on_drag_leave(self, event) -> None:
        """Remove visual feedback when leaving."""
        self.content_frame.configure(border_width=0)

    def _on_drop(self, event) -> None:
        """Handle dropped files."""
        self.content_frame.configure(border_width=0)

        if not self.current_project:
            return

        # Parse dropped file paths (tkinterdnd2 format)
        files = self._parse_drop_data(event.data)

        if self.view_mode == "detail" and self.current_folder:
            # In detail view, import to current folder
            self._import_images_to_folder(files, self.current_folder)
        else:
            # In grid view, import to category root
            self._import_images(files)
    
    def load_project(self, project: ProjectConfig, omni_mind=None) -> None:
        """Load references from a project.

        Args:
            project: Project configuration
            omni_mind: Optional OmniMind instance for relationship tracking
        """
        self.current_project = project
        self.omni_mind = omni_mind
        self.image_cache.clear()
        self.folders = []
        self._load_world_bible()
        self._load_references()

    def _load_world_bible(self) -> None:
        """Load world bible data from project."""
        if not self.current_project:
            return

        world_bible_path = self.current_project.script_dir / "WORLD_BIBLE.json"
        if world_bible_path.exists():
            try:
                with open(world_bible_path, 'r', encoding='utf-8') as f:
                    self.world_bible = json.load(f)
            except Exception as e:
                print(f"Error loading world bible: {e}")
                self.world_bible = {}
    
    def _select_category(self, category: str) -> None:
        """Switch to a different category."""
        self.current_category = category
        self._update_category_buttons()
        self._load_references()

    def _update_category_buttons(self) -> None:
        """Update button highlighting for selected category."""
        for cat, btn in self.category_buttons.items():
            if cat == self.current_category:
                btn.configure(fg_color=("gray70", "gray30"))
            else:
                btn.configure(fg_color=ctk.ThemeManager.theme["CTkButton"]["fg_color"])

    def _on_resize(self, event=None) -> None:
        """Handle resize to recalculate column layout."""
        if hasattr(self, '_resize_after_id'):
            self.after_cancel(self._resize_after_id)
        self._resize_after_id = self.after(100, self._relayout_cards)

    def _calculate_columns(self) -> int:
        """Calculate number of columns based on available width."""
        try:
            available_width = self.content_frame.winfo_width()
            if available_width < 100:  # Not yet rendered
                available_width = 800
            card_width = self.CARD_WIDTH + self.CARD_PADDING * 2
            cols = max(1, available_width // card_width)
            return cols
        except:
            return 4

    def _relayout_cards(self) -> None:
        """Relayout cards based on current width."""
        if self.view_mode == "grid" and not self.folders:
            return
        if self.view_mode == "detail" and not self.current_folder:
            return

        cols = self._calculate_columns()

        # Get all card widgets
        cards = [w for w in self.content_frame.winfo_children()
                 if isinstance(w, ctk.CTkFrame) and (hasattr(w, '_folder_path') or hasattr(w, '_image_path'))]

        for idx, card in enumerate(cards):
            row, col = divmod(idx, cols)
            card.grid(row=row, column=col, padx=self.CARD_PADDING, pady=self.CARD_PADDING, sticky="nw")

    def _switch_to_grid_view(self) -> None:
        """Switch to grid view (show all reference folders)."""
        self.view_mode = "grid"
        self.current_folder = None
        self.grid_header_frame.grid(row=0, column=0, columnspan=4, sticky="ew")
        self.detail_header_frame.grid_forget()
        self._load_references()

    def _switch_to_detail_view(self, folder_path: Path) -> None:
        """Switch to detail view (show images in a folder)."""
        self.view_mode = "detail"
        self.current_folder = folder_path
        self.grid_header_frame.grid_forget()
        self.detail_header_frame.grid(row=0, column=0, columnspan=6, sticky="ew")

        # Update detail header
        self.detail_title.configure(text=folder_path.name)
        self.detail_tag.configure(text=self._get_tag_name(folder_path.name))

        self._load_folder_images()

    def _back_to_grid(self) -> None:
        """Go back to grid view from detail view."""
        self._switch_to_grid_view()

    def _load_references(self) -> None:
        """Load reference folders for the current category."""
        # Clear content
        for widget in self.content_frame.winfo_children():
            widget.destroy()
        self.folders = []

        # Loading references...

        if not self.current_project:
            self._show_placeholder("No project loaded")
            return

        # Get directory for category
        category_dir = self._get_category_dir()
        if not category_dir or not category_dir.exists():
            self._show_placeholder(f"No {self.current_category} folder found")
            return

        # Find reference folders (subdirectories)
        self.folders = self._find_reference_folders(category_dir)

        if not self.folders:
            self._show_placeholder(f"No {self.current_category} references found")
            return

        # Create reference cards with dynamic columns
        cols = self._calculate_columns()
        for idx, folder_path in enumerate(self.folders):
            row, col = divmod(idx, cols)
            self._create_reference_card(folder_path, row, col)

    def _get_category_dir(self) -> Optional[Path]:
        """Get the directory for the current category."""
        if not self.current_project:
            return None

        dirs = {
            "characters": self.current_project.characters_dir,
            "environment": self.current_project.environment_dir,
            "props": self.current_project.props_dir,
            "style_reference_moodboard": self.current_project.style_moodboard_dir
        }
        return dirs.get(self.current_category)

    def _find_reference_folders(self, directory: Path) -> List[Path]:
        """Find all reference folders (subdirectories) in a category."""
        folders = []

        if not directory.exists():
            return folders

        for item in sorted(directory.iterdir()):
            if item.is_dir() and not item.name.startswith((".", "_")):
                folders.append(item)

        return folders

    def _get_reference_image(self, folder: Path) -> Optional[Path]:
        """Get the reference image for a folder.

        Priority:
        1. reference.* file
        2. First image in folder
        3. None (empty folder)
        """
        extensions = [".jpg", ".jpeg", ".png", ".webp", ".gif"]

        # Look for reference.* file first
        for ext in extensions:
            ref_file = folder / f"reference{ext}"
            if ref_file.exists():
                return ref_file

        # Fall back to first image in folder
        for ext in extensions:
            for img_file in folder.glob(f"*{ext}"):
                if not img_file.name.startswith((".", "_")):
                    return img_file
            for img_file in folder.glob(f"*{ext.upper()}"):
                if not img_file.name.startswith((".", "_")):
                    return img_file

        return None

    def _get_tag_name(self, folder_name: str) -> str:
        """Generate tag name from folder name."""
        prefix = self.TAG_PREFIXES.get(self.current_category, "")
        # Convert to uppercase and replace spaces with underscores
        tag = folder_name.upper().replace(" ", "_").replace("-", "_")
        return f"[{prefix}{tag}]"

    def _show_placeholder(self, message: str) -> None:
        """Show a placeholder message."""
        placeholder = ctk.CTkLabel(
            self.content_frame,
            text=message,
            text_color="gray"
        )
        placeholder.grid(row=0, column=0, pady=50, columnspan=5)

    def _create_reference_card(self, folder_path: Path, row: int, col: int) -> None:
        """Create a reference card with title above and image below."""
        # Container frame for title + card
        container = ctk.CTkFrame(self.content_frame, fg_color="transparent")
        container.grid(row=row, column=col, padx=self.CARD_PADDING, pady=self.CARD_PADDING, sticky="nw")

        # Reference name (folder name) - ABOVE the card
        name = folder_path.name
        display_name = name[:18] + "..." if len(name) > 18 else name
        name_label = ctk.CTkLabel(
            container,
            text=display_name,
            font=ctk.CTkFont(size=12, weight="bold"),
            wraplength=self.CARD_WIDTH - 20
        )
        name_label.pack(anchor="w", pady=(0, 5))
        name_label.bind("<Button-1>", lambda e, p=folder_path: self._switch_to_detail_view(p))

        # Card frame
        card = ctk.CTkFrame(
            container,
            width=self.CARD_WIDTH,
            corner_radius=8
        )
        card.pack()
        card._folder_path = folder_path  # Store for relayout

        # Get reference image
        ref_image = self._get_reference_image(folder_path)

        if ref_image:
            # Load and display thumbnail with preserved aspect ratio
            try:
                ctk_image, img_size = self._get_thumbnail_preserve_ratio(ref_image)
                img_label = ctk.CTkLabel(card, image=ctk_image, text="")
                img_label.grid(row=0, column=0, padx=10, pady=(10, 5))

                # Single click opens detail view
                img_label.bind("<Button-1>", lambda e, p=folder_path: self._switch_to_detail_view(p))
                card.bind("<Button-1>", lambda e, p=folder_path: self._switch_to_detail_view(p))

            except Exception as e:
                self._create_empty_icon(card, folder_path)
        else:
            # Show empty folder icon
            self._create_empty_icon(card, folder_path)

        # Tag label - BELOW the image
        tag = self._get_tag_name(folder_path.name)
        tag_label = ctk.CTkLabel(
            card,
            text=tag,
            font=ctk.CTkFont(size=10),
            text_color="gray",
            wraplength=self.CARD_WIDTH - 20
        )
        tag_label.grid(row=1, column=0, padx=5, pady=(0, 10))
        tag_label.bind("<Button-1>", lambda e, p=folder_path: self._switch_to_detail_view(p))

        # Store reference info for world bible editing
        card._folder_path = folder_path
        card._reference_type = self.current_category

    def _create_empty_icon(self, card: ctk.CTkFrame, folder_path: Path = None) -> None:
        """Create an empty folder icon placeholder."""
        icon_frame = ctk.CTkFrame(
            card,
            width=self.CARD_WIDTH - 20,
            height=self.THUMBNAIL_MAX_HEIGHT,
            fg_color=("gray85", "gray25")
        )
        icon_frame.grid(row=0, column=0, padx=10, pady=(10, 5))
        icon_frame.grid_propagate(False)

        icon_label = ctk.CTkLabel(
            icon_frame,
            text="📁",
            font=ctk.CTkFont(size=48)
        )
        icon_label.place(relx=0.5, rely=0.5, anchor="center")

        if folder_path:
            icon_frame.bind("<Button-1>", lambda e, p=folder_path: self._switch_to_detail_view(p))
            icon_label.bind("<Button-1>", lambda e, p=folder_path: self._switch_to_detail_view(p))

    def _get_thumbnail_preserve_ratio(self, img_path: Path) -> Tuple[ctk.CTkImage, Tuple[int, int]]:
        """Get or create a cached thumbnail that preserves aspect ratio."""
        cache_key = str(img_path) + "_ratio"

        if cache_key not in self.image_cache:
            pil_image = Image.open(img_path)
            orig_w, orig_h = pil_image.size

            # Calculate size to fit within CARD_WIDTH x THUMBNAIL_MAX_HEIGHT while preserving ratio
            max_w = self.CARD_WIDTH - 20
            max_h = self.THUMBNAIL_MAX_HEIGHT

            ratio = min(max_w / orig_w, max_h / orig_h)
            new_w = int(orig_w * ratio)
            new_h = int(orig_h * ratio)

            pil_image = pil_image.resize((new_w, new_h), Image.Resampling.LANCZOS)

            self.image_cache[cache_key] = (
                ctk.CTkImage(
                    light_image=pil_image,
                    dark_image=pil_image,
                    size=(new_w, new_h)
                ),
                (new_w, new_h)
            )

        return self.image_cache[cache_key]

    def _open_folder(self, folder_path: Path) -> None:
        """Open folder in file explorer."""
        import subprocess
        import sys

        if sys.platform == "win32":
            os.startfile(folder_path)
        elif sys.platform == "darwin":
            subprocess.run(["open", str(folder_path)])
        else:
            subprocess.run(["xdg-open", str(folder_path)])

    # -------------------------------------------------------------------------
    # Detail View Methods
    # -------------------------------------------------------------------------

    def _load_folder_images(self) -> None:
        """Load all images from the current folder for detail view."""
        # Clear content
        for widget in self.content_frame.winfo_children():
            widget.destroy()

        if not self.current_folder or not self.current_folder.exists():
            self._show_placeholder("Folder not found")
            return

        # Find all images in folder (use set to avoid duplicates on case-insensitive filesystems)
        extensions = [".jpg", ".jpeg", ".png", ".webp", ".gif"]
        images_set = set()
        for ext in extensions:
            images_set.update(self.current_folder.glob(f"*{ext}"))
            images_set.update(self.current_folder.glob(f"*{ext.upper()}"))

        # Filter hidden files and sort
        images = sorted([img for img in images_set if not img.name.startswith((".", "_"))])

        if not images:
            self._show_placeholder("No images in folder\n\nDrag & drop or click Upload to add images")
            return

        # Create image cards with dynamic columns
        cols = self._calculate_columns()
        for idx, img_path in enumerate(images):
            row, col = divmod(idx, cols)
            self._create_image_card(img_path, row, col)

    def _create_image_card(self, img_path: Path, row: int, col: int) -> None:
        """Create an image card for detail view with delete button."""
        card = ctk.CTkFrame(
            self.content_frame,
            width=self.CARD_WIDTH,
            corner_radius=8
        )
        card.grid(row=row, column=col, padx=self.CARD_PADDING, pady=self.CARD_PADDING, sticky="nw")
        card._image_path = img_path  # Store for relayout

        # Load and display thumbnail with preserved aspect ratio
        try:
            ctk_image, img_size = self._get_thumbnail_preserve_ratio(img_path)
            img_label = ctk.CTkLabel(card, image=ctk_image, text="", cursor="hand2")
            img_label.grid(row=0, column=0, padx=10, pady=(10, 5))
            # Bind click to open larger view
            img_label.bind("<Button-1>", lambda e, p=img_path: self._open_image_viewer(p))
        except Exception as e:
            error_label = ctk.CTkLabel(card, text="⚠️ Error", text_color="red")
            error_label.grid(row=0, column=0, padx=10, pady=(10, 5))

        # Image name (also clickable)
        name = img_path.name
        display_name = name[:20] + "..." if len(name) > 20 else name
        name_label = ctk.CTkLabel(
            card,
            text=display_name,
            font=ctk.CTkFont(size=10),
            wraplength=self.CARD_WIDTH - 20,
            cursor="hand2"
        )
        name_label.grid(row=1, column=0, padx=5, pady=(2, 0))
        name_label.bind("<Button-1>", lambda e, p=img_path: self._open_image_viewer(p))

        # Indicate if this is the reference image
        is_reference = img_path.stem.lower() == "reference"
        if is_reference:
            ref_badge = ctk.CTkLabel(
                card,
                text="⭐ Reference",
                font=ctk.CTkFont(size=9),
                text_color="gold"
            )
            ref_badge.grid(row=2, column=0, padx=5, pady=(0, 2))

        # Button frame for Archive and Delete
        btn_frame = ctk.CTkFrame(card, fg_color="transparent")
        btn_frame.grid(row=3, column=0, padx=5, pady=(2, 10))

        # Archive button
        btn_archive = ctk.CTkButton(
            btn_frame,
            text="📦",
            width=36,
            height=24,
            fg_color="transparent",
            hover_color=("gray70", "gray30"),
            text_color=("gray40", "gray60"),
            command=lambda p=img_path: self._archive_image(p)
        )
        btn_archive.grid(row=0, column=0, padx=2)

        # Delete button
        btn_delete = ctk.CTkButton(
            btn_frame,
            text="🗑️",
            width=36,
            height=24,
            fg_color="transparent",
            hover_color=("gray70", "gray30"),
            text_color=("gray40", "gray60"),
            command=lambda p=img_path: self._delete_image(p)
        )
        btn_delete.grid(row=0, column=1, padx=2)

    def _archive_image(self, img_path: Path) -> None:
        """Archive an image to the project's archived folder."""
        if not img_path.exists():
            return

        if not self.current_project:
            messagebox.showerror("Error", "No project loaded")
            return

        # Confirm archive
        result = messagebox.askyesno(
            "Archive Image",
            f"Archive this image?\n{img_path.name}\n\n"
            "The image will be moved to the archived folder."
        )

        if result:
            try:
                from datetime import datetime

                # Create archive path: inputs/archived/references/{category}/{folder_name}/
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                archive_dir = self.current_project.inputs_dir / "archived" / "references"
                if self.current_folder:
                    archive_dir = archive_dir / self.current_category / self.current_folder.name
                archive_dir.mkdir(parents=True, exist_ok=True)

                # Archive with timestamp to avoid conflicts
                archive_name = f"{img_path.stem}_{timestamp}{img_path.suffix}"
                archive_path = archive_dir / archive_name

                shutil.move(str(img_path), str(archive_path))

                # Clear from cache
                cache_key = str(img_path) + "_ratio"
                if cache_key in self.image_cache:
                    del self.image_cache[cache_key]

                # Refresh view
                self._load_folder_images()

                messagebox.showinfo(
                    "Archived",
                    f"Image archived to:\n{archive_path.relative_to(self.current_project.project_dir)}"
                )
            except Exception as e:
                messagebox.showerror("Error", f"Failed to archive image:\n{e}")

    def _delete_image(self, img_path: Path) -> None:
        """Delete an image from the folder."""
        if not img_path.exists():
            return

        # Confirm deletion
        result = messagebox.askyesno(
            "Delete Image",
            f"Are you sure you want to delete:\n{img_path.name}?"
        )

        if result:
            try:
                img_path.unlink()
                # Clear from cache
                cache_key = str(img_path) + "_ratio"
                if cache_key in self.image_cache:
                    del self.image_cache[cache_key]
                # Refresh view
                self._load_folder_images()
            except Exception as e:
                messagebox.showerror("Error", f"Failed to delete image:\n{e}")

    def _open_image_viewer(self, img_path: Path) -> None:
        """Open an image in a larger popup viewer using the main window's single viewer."""
        # Get the main window and use its image viewer
        main_window = self.winfo_toplevel()
        if hasattr(main_window, 'open_image_viewer'):
            main_window.open_image_viewer(img_path)
        else:
            messagebox.showerror("Error", "Could not access image viewer")

    def _on_upload_to_folder(self) -> None:
        """Upload images to the current folder (detail view)."""
        if not self.current_folder:
            return

        filetypes = [
            ("Image files", "*.jpg *.jpeg *.png *.webp *.gif"),
            ("All files", "*.*")
        ]

        files = filedialog.askopenfilenames(
            title=f"Select images for {self.current_folder.name}",
            filetypes=filetypes
        )

        if files:
            self._import_images_to_folder(list(files), self.current_folder)

    def _import_images_to_folder(self, file_paths: List[str], target_folder: Path) -> None:
        """Import images to a specific folder."""
        if not target_folder.exists():
            target_folder.mkdir(parents=True, exist_ok=True)

        extensions = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
        imported = 0

        for file_path in file_paths:
            src = Path(file_path)
            if src.suffix.lower() in extensions and src.exists():
                dest = target_folder / src.name

                # Handle duplicate names
                if dest.exists():
                    base = src.stem
                    ext = src.suffix
                    counter = 1
                    while dest.exists():
                        dest = target_folder / f"{base}_{counter}{ext}"
                        counter += 1

                shutil.copy2(src, dest)
                imported += 1

        # Refresh the view
        if imported > 0:
            self._load_folder_images()

    def _on_generate_reference(self) -> None:
        """Generate a new reference image from uploaded images."""
        if not self.current_folder or not self.current_project:
            return

        # Check if there are images to use (use set to avoid duplicates)
        extensions = [".jpg", ".jpeg", ".png", ".webp", ".gif"]
        images_set = set()
        for ext in extensions:
            images_set.update(self.current_folder.glob(f"*{ext}"))
            images_set.update(self.current_folder.glob(f"*{ext.upper()}"))

        images = [img for img in images_set if not img.name.startswith((".", "_"))]

        if not images:
            messagebox.showwarning(
                "No Images",
                "Please upload some reference images first.\n\n"
                "The AI will use these images to generate a consistent reference."
            )
            return

        # Get category-appropriate label
        category_labels = {
            "characters": "character",
            "environment": "environment",
            "props": "prop",
            "style_reference_moodboard": "style"
        }
        category_label = category_labels.get(self.current_category, "reference")

        # Confirm generation
        folder_name = self.current_folder.name
        result = messagebox.askyesno(
            "Generate Reference Sheet",
            f"Generate {category_label} reference sheet for '{folder_name}'?\n\n"
            f"Using {len(images)} input image(s).\n\n"
            "This will use the Gemini API."
        )

        if not result:
            return

        # Run generation in background thread
        import threading

        def run_single_generation():
            from generate_characters import (
                process_character, get_aspect_template_path,
                get_character_reference_template_path, load_world_bible_style, load_world_bible
            )
            from character_labeler import label_character_reference
            from dotenv import load_dotenv

            load_dotenv()
            api_key = self.current_project.get_api_key()

            # Get template paths
            try:
                aspect_template = get_aspect_template_path()
            except FileNotFoundError:
                aspect_template = None
            char_ref_template = get_character_reference_template_path()

            # Load style info and full WORLD_BIBLE
            style_info = load_world_bible_style(self.current_project.project_dir)
            world_bible = load_world_bible(self.current_project.project_dir)

            try:
                # Step 1: Generate reference sheet (same process for all types)
                # process_character works for characters, environments, and props
                success = process_character(
                    self.current_folder, api_key, aspect_template, char_ref_template,
                    force=True, style_info=style_info, world_bible=world_bible
                )

                if success:
                    # Step 2: Label and name the reference (only for characters)
                    # Props and environments don't need labeling
                    if self.current_category == "characters":
                        print(f"\n  📝 Labeling reference for '{folder_name}'...")
                        char_id = self.current_folder.name
                        char_name = char_id.replace("_", " ").title()

                        label_success = label_character_reference(
                            self.current_project, char_id, char_name, api_key
                        )

                        if label_success:
                            print(f"  ✓ Successfully labeled reference for '{folder_name}'")
                        else:
                            print(f"  ⚠ Reference generated but labeling failed (non-critical)")
                    else:
                        print(f"  ✓ Successfully generated {category_label} reference for '{folder_name}'")

                self.after(0, lambda: self._show_single_generation_result(folder_name, success))
            except Exception as e:
                print(f"[ERROR] Failed to generate {folder_name}: {e}")
                self.after(0, lambda: self._show_single_generation_result(folder_name, False, str(e)))

        # Start background thread
        thread = threading.Thread(target=run_single_generation, daemon=True)
        thread.start()

        messagebox.showinfo(
            "Generation Started",
            f"Generating {category_label} reference sheet for '{folder_name}'...\n\n"
            "You will be notified when complete."
        )

    def _on_open_folder(self) -> None:
        """Open the current folder in file explorer."""
        if self.current_folder:
            self._open_folder(self.current_folder)

    def _on_edit_world_bible(self) -> None:
        """Open world bible editor for the current reference."""
        if not self.current_folder or not self.world_bible:
            messagebox.showwarning(
                "No World Bible",
                "World Bible data not available.\n\n"
                "Run the Writer step first to generate the world bible."
            )
            return

        folder_name = self.current_folder.name
        reference_id = self._get_reference_id_from_folder(folder_name)

        if not reference_id:
            messagebox.showwarning(
                "Not Found",
                f"Could not find '{folder_name}' in world bible.\n\n"
                "Make sure the folder name matches the world bible entry."
            )
            return

        # Open editor modal
        editor = WorldBibleEditorModal(
            self.winfo_toplevel(),
            title=folder_name,
            reference_type=self.current_category,
            reference_id=reference_id,
            world_bible_data=self.world_bible,
            on_save=self._on_world_bible_saved
        )

    def _get_reference_id_from_folder(self, folder_name: str) -> Optional[str]:
        """Get the world bible ID for a reference folder."""
        items = self.world_bible.get(self.current_category, [])

        # Try exact match first
        for item in items:
            if item.get("id", "").lower() == folder_name.lower():
                return item.get("id")

        # Try name match
        for item in items:
            if item.get("name", "").lower() == folder_name.lower():
                return item.get("id")

        # Try folder name pattern (e.g., "mei" matches "CHAR_MEI")
        prefix = self.TAG_PREFIXES.get(self.current_category, "")
        expected_id = f"{prefix}{folder_name.upper()}"
        for item in items:
            if item.get("id", "") == expected_id:
                return item.get("id")

        return None

    def _on_world_bible_saved(self, reference_type: str, reference_data: Dict[str, Any]) -> None:
        """Handle world bible save from editor."""
        try:
            # Update world bible data
            items = self.world_bible.get(reference_type, [])
            for i, item in enumerate(items):
                if item.get("id") == reference_data.get("id"):
                    items[i] = reference_data
                    break

            # Save to file
            world_bible_path = self.current_project.script_dir / "WORLD_BIBLE.json"
            world_bible_path.write_text(
                json.dumps(self.world_bible, indent=2, ensure_ascii=False),
                encoding="utf-8"
            )

            messagebox.showinfo("Saved", "World Bible details updated successfully!")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save world bible:\n{e}")

    def _on_delete_folder(self) -> None:
        """Delete the current reference folder."""
        if not self.current_folder or not self.current_folder.exists():
            return

        folder_name = self.current_folder.name
        tag = self._get_tag_name(folder_name)

        # Count images in folder (use set to avoid duplicates)
        extensions = [".jpg", ".jpeg", ".png", ".webp", ".gif"]
        images_set = set()
        for ext in extensions:
            images_set.update(self.current_folder.glob(f"*{ext}"))
            images_set.update(self.current_folder.glob(f"*{ext.upper()}"))
        image_count = len(images_set)

        # Confirm deletion with warning
        result = messagebox.askyesno(
            "Delete Reference Folder",
            f"Are you sure you want to delete the reference folder:\n\n"
            f"📁 {folder_name}\n"
            f"🏷️ {tag}\n"
            f"🖼️ {image_count} image(s)\n\n"
            f"⚠️ This action cannot be undone!",
            icon="warning"
        )

        if result:
            try:
                # Delete the folder and all contents
                shutil.rmtree(self.current_folder)

                # Clear from cache
                for key in list(self.image_cache.keys()):
                    if str(self.current_folder) in key:
                        del self.image_cache[key]

                # Go back to grid view
                self._back_to_grid()

            except Exception as e:
                messagebox.showerror("Error", f"Failed to delete folder:\n{e}")

    def clear(self) -> None:
        """Clear the tab content."""
        self.current_project = None
        self.image_cache.clear()
        self.folders = []
        self.current_folder = None
        self.view_mode = "grid"
        for widget in self.content_frame.winfo_children():
            widget.destroy()
        self._switch_to_grid_view()
        self._show_placeholder("No project loaded")

    def _on_upload(self) -> None:
        """Handle upload button click - open file dialog."""
        if not self.current_project:
            return

        filetypes = [
            ("Image files", "*.jpg *.jpeg *.png *.webp *.gif"),
            ("All files", "*.*")
        ]

        files = filedialog.askopenfilenames(
            title=f"Select images for {self.CATEGORY_LABELS.get(self.current_category, self.current_category)}",
            filetypes=filetypes
        )

        if files:
            self._import_images(list(files))

    def _parse_drop_data(self, data: str) -> List[str]:
        """Parse dropped file paths from tkinterdnd2 format."""
        # Handle Windows paths with spaces (enclosed in braces)
        files = []
        if '{' in data:
            # Parse brace-enclosed paths
            import re
            matches = re.findall(r'\{([^}]+)\}', data)
            files.extend(matches)
            # Also get non-braced paths
            remaining = re.sub(r'\{[^}]+\}', '', data).strip()
            if remaining:
                files.extend(remaining.split())
        else:
            files = data.split()

        return [f for f in files if f]

    def _import_images(self, file_paths: List[str]) -> None:
        """Import images to the current category folder."""
        if not self.current_project:
            return

        target_dir = self._get_category_dir()
        if not target_dir:
            return

        # Ensure target directory exists
        target_dir.mkdir(parents=True, exist_ok=True)

        extensions = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
        imported = 0

        for file_path in file_paths:
            src = Path(file_path)
            if src.suffix.lower() in extensions and src.exists():
                dest = target_dir / src.name

                # Handle duplicate names
                if dest.exists():
                    base = src.stem
                    ext = src.suffix
                    counter = 1
                    while dest.exists():
                        dest = target_dir / f"{base}_{counter}{ext}"
                        counter += 1

                shutil.copy2(src, dest)
                imported += 1

        # Refresh the grid to show new images
        if imported > 0:
            self._load_images()

    def _on_extract_references(self) -> None:
        """Extract character/location/prop names from WORLD_BIBLE.json and create folders."""
        if not self.current_project:
            messagebox.showwarning("No Project", "Please load a project first.")
            return

        import json
        from datetime import datetime
        from json_configurator import JSONConfigurator

        world_bible_path = self.current_project.script_dir / "WORLD_BIBLE.json"
        if not world_bible_path.exists():
            messagebox.showwarning(
                "No World Bible",
                "WORLD_BIBLE.json not found.\n\n"
                "Run the Writer step first to generate the world bible."
            )
            return

        # Use standardized JSON loading via JSONConfigurator
        try:
            configurator = JSONConfigurator(verbose=False)
            result = configurator.repair_and_parse(
                world_bible_path.read_text(encoding="utf-8")
            )
            if not result.success or not result.data:
                raise ValueError("Failed to parse WORLD_BIBLE.json")
            world_bible = result.data
        except Exception as e:
            messagebox.showerror("Parse Error", f"Failed to parse WORLD_BIBLE.json:\n{e}")
            return

        # Extract names from world bible - characters
        characters = []
        for char in world_bible.get("characters", []):
            char_id = char.get("id", "")
            char_name = char.get("name", "")
            folder_name = tag_to_folder_name(char_id)
            if folder_name:
                characters.append((folder_name, char_name))

        # Extract names from world bible - locations
        locations = []
        for loc in world_bible.get("locations", []):
            loc_id = loc.get("id", "")
            loc_name = loc.get("name", "")
            folder_name = tag_to_folder_name(loc_id)
            if folder_name:
                locations.append((folder_name, loc_name))

        # Extract names from world bible - props (NEW)
        props = []
        for prop in world_bible.get("props_resources", []):
            prop_id = prop.get("id", "")
            prop_name = prop.get("name", "")
            folder_name = tag_to_folder_name(prop_id)
            if folder_name:
                props.append((folder_name, prop_name))

        # MERGE with tags from Storyboard_Prompts.txt for consistency
        # This ensures that tags from prompts are also included in the expected folders
        storyboard_path = self.current_project.storyboard_prompts_path
        if storyboard_path.exists():
            try:
                from tag_extraction import extract_tags_from_prompts, categorize_tags
                from tag_system import tag_to_folder_name as ttfn

                prompt_tags_dict = extract_tags_from_prompts(storyboard_path)
                prompt_chars, prompt_envs, prompt_props = categorize_tags(prompt_tags_dict)

                # Add character tags from prompts
                for tag in prompt_chars:
                    folder_name = ttfn(tag)
                    if folder_name and not any(c[0] == folder_name for c in characters):
                        characters.append((folder_name, tag))

                # Add environment tags from prompts
                for tag in prompt_envs:
                    folder_name = ttfn(tag)
                    if folder_name and not any(l[0] == folder_name for l in locations):
                        locations.append((folder_name, tag))

                # Add prop tags from prompts
                for tag in prompt_props:
                    folder_name = ttfn(tag)
                    if folder_name and not any(p[0] == folder_name for p in props):
                        props.append((folder_name, tag))
            except Exception as e:
                print(f"[WARN] Failed to merge prompt tags: {e}")

        # Get reference directories
        chars_dir = self.current_project.characters_dir
        env_dir = self.current_project.environment_dir
        props_dir = self.current_project.props_dir

        # Create folders and track what was created/archived
        created_chars = []
        created_locs = []
        created_props = []
        archived_folders = []

        # Create character folders
        chars_dir.mkdir(parents=True, exist_ok=True)
        expected_char_folders = {c[0] for c in characters}
        for folder_name, display_name in characters:
            folder_path = chars_dir / folder_name
            if not folder_path.exists():
                folder_path.mkdir(parents=True, exist_ok=True)
                created_chars.append(display_name or folder_name)

        # Create location folders
        env_dir.mkdir(parents=True, exist_ok=True)
        expected_loc_folders = {l[0] for l in locations}
        for folder_name, display_name in locations:
            folder_path = env_dir / folder_name
            if not folder_path.exists():
                folder_path.mkdir(parents=True, exist_ok=True)
                created_locs.append(display_name or folder_name)

        # Create prop folders (NEW)
        props_dir.mkdir(parents=True, exist_ok=True)
        expected_prop_folders = {p[0] for p in props}
        for folder_name, display_name in props:
            folder_path = props_dir / folder_name
            if not folder_path.exists():
                folder_path.mkdir(parents=True, exist_ok=True)
                created_props.append(display_name or folder_name)

        # Archive unlisted folders
        archive_dir = self.current_project.inputs_dir / "archived"
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        # Archive unlisted character folders
        if chars_dir.exists():
            for folder in chars_dir.iterdir():
                if folder.is_dir() and folder.name not in expected_char_folders:
                    archive_path = archive_dir / "characters" / f"{folder.name}_{timestamp}"
                    archive_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(folder), str(archive_path))
                    archived_folders.append(f"characters/{folder.name}")

        # Archive unlisted location folders
        if env_dir.exists():
            for folder in env_dir.iterdir():
                if folder.is_dir() and folder.name not in expected_loc_folders:
                    archive_path = archive_dir / "environment" / f"{folder.name}_{timestamp}"
                    archive_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(folder), str(archive_path))
                    archived_folders.append(f"environment/{folder.name}")

        # Archive unlisted prop folders (NEW)
        if props_dir.exists():
            for folder in props_dir.iterdir():
                if folder.is_dir() and folder.name not in expected_prop_folders:
                    archive_path = archive_dir / "props" / f"{folder.name}_{timestamp}"
                    archive_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(folder), str(archive_path))
                    archived_folders.append(f"props/{folder.name}")

        # Build result message
        msg_parts = []
        if created_chars:
            msg_parts.append(f"✅ Created {len(created_chars)} character folder(s):\n  • " + "\n  • ".join(created_chars))
        if created_locs:
            msg_parts.append(f"✅ Created {len(created_locs)} location folder(s):\n  • " + "\n  • ".join(created_locs))
        if created_props:
            msg_parts.append(f"✅ Created {len(created_props)} prop folder(s):\n  • " + "\n  • ".join(created_props))
        if archived_folders:
            msg_parts.append(f"📦 Archived {len(archived_folders)} unlisted folder(s):\n  • " + "\n  • ".join(archived_folders))
        if not msg_parts:
            msg_parts.append("No changes needed - all folders already exist.")

        messagebox.showinfo("Extract Complete", "\n\n".join(msg_parts))

        # Refresh the view
        self._load_references()

    def _on_generate_all_references(self) -> None:
        """Generate reference sheets for ALL folders - same as Extract Characters #2 in launch.bat."""
        if not self.current_project:
            messagebox.showwarning("No Project", "Please load a project first.")
            return

        # Confirm generation - this runs the full extract_characters workflow
        result = messagebox.askyesno(
            "Generate All References",
            "This will run the full Extract Characters workflow:\n\n"
            "1. Scan Storyboard_Prompts.txt for tags\n"
            "2. Create/update reference folders\n"
            "3. Scan for existing reference images\n"
            "4. Generate visual descriptions with Gemini\n"
            "5. Generate multi-angle shots with Nano Banana\n"
            "6. Run character labeler\n\n"
            "This is the same as 'Extract Characters #2' in the terminal.\n\n"
            "Continue?"
        )

        if not result:
            return

        # Run generation in background thread
        import threading

        def run_extraction():
            from extract_references import extract_references
            from dotenv import load_dotenv

            load_dotenv()

            try:
                print("\n" + "="*60)
                print("  GENERATE ALL REFERENCES (GUI)")
                print("  Running unified extract_references with --generate-sheets")
                print("="*60 + "\n")

                extract_references(self.current_project, generate_sheets=True)

                # Show result on main thread
                self.after(0, lambda: self._show_extract_generation_complete())
            except Exception as e:
                print(f"[ERROR] Extract references failed: {e}")
                self.after(0, lambda: self._show_extract_generation_error(str(e)))

        # Start background thread
        thread = threading.Thread(target=run_extraction, daemon=True)
        thread.start()

        messagebox.showinfo(
            "Generation Started",
            "Running full Extract Characters workflow in background.\n\n"
            "This may take several minutes depending on the number of characters/environments.\n\n"
            "Check the console for progress. You will be notified when complete."
        )

    def _show_extract_generation_complete(self) -> None:
        """Show completion message after extract_characters finishes."""
        messagebox.showinfo(
            "Generation Complete",
            "Extract Characters workflow completed!\n\n"
            "• Reference folders created/updated\n"
            "• Visual descriptions generated\n"
            "• Multi-angle shots generated\n"
            "• Character labeler updated config"
        )
        # Refresh the view
        self._load_references()

    def _show_extract_generation_error(self, error: str) -> None:
        """Show error message if extract_characters fails."""
        messagebox.showerror(
            "Generation Failed",
            f"Extract Characters workflow failed:\n\n{error}\n\n"
            "Check the console for details."
        )

    def _show_generation_result(self, success: int, failed: int, skipped: int = 0) -> None:
        """Show generation result and refresh view."""
        # Build result message
        parts = []
        if success > 0:
            parts.append(f"✅ Generated: {success}")
        if skipped > 0:
            parts.append(f"⏭️ Skipped: {skipped} (no input images or already exists)")
        if failed > 0:
            parts.append(f"❌ Failed: {failed}")

        message = "\n".join(parts) if parts else "No folders processed."

        if failed == 0:
            messagebox.showinfo("Generation Complete", message)
        else:
            messagebox.showwarning(
                "Generation Complete",
                f"{message}\n\nCheck console for error details."
            )

        # Refresh the view
        self._load_references()

    def _show_single_generation_result(self, folder_name: str, success: bool, error: str = None) -> None:
        """Show single reference generation result and refresh view."""
        if success:
            messagebox.showinfo(
                "Generation Complete",
                f"✅ Successfully generated reference sheet for '{folder_name}'!"
            )
        else:
            error_msg = f"\n\nError: {error}" if error else ""
            messagebox.showerror(
                "Generation Failed",
                f"❌ Failed to generate reference sheet for '{folder_name}'.{error_msg}\n\n"
                "Check console for details."
            )

        # Refresh the folder view
        self._load_folder_images()
