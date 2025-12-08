"""World Bible Editor Modal - Edit world bible details for references.

Allows editing of world bible information associated with reference cards
(characters, locations, etc.) with a modal dialog interface.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional, Callable, Dict, Any

import customtkinter as ctk


class WorldBibleEditorModal(ctk.CTkToplevel):
    """Modal dialog for editing world bible details."""

    def __init__(
        self,
        parent,
        title: str,
        reference_type: str,  # "characters", "locations", "props", etc.
        reference_id: str,
        world_bible_data: Dict[str, Any],
        on_save: Optional[Callable] = None
    ):
        super().__init__(parent)
        
        self.title(f"Edit {title}")
        self.geometry("600x500")
        self.resizable(True, True)
        
        self.reference_type = reference_type
        self.reference_id = reference_id
        self.world_bible_data = world_bible_data
        self.on_save = on_save
        self.result = None
        
        # Find the reference data
        self.reference_data = self._find_reference_data()
        
        # Create UI
        self._create_widgets()
        
        # Make modal
        self.transient(parent)
        self.grab_set()
        self.focus()
    
    def _find_reference_data(self) -> Dict[str, Any]:
        """Find the reference data in world bible."""
        items = self.world_bible_data.get(self.reference_type, [])
        for item in items:
            if item.get("id") == self.reference_id:
                return item
        return {}
    
    def _create_widgets(self) -> None:
        """Create the editor widgets."""
        # Main frame
        main_frame = ctk.CTkFrame(self, fg_color="transparent")
        main_frame.pack(fill="both", expand=True, padx=15, pady=15)
        main_frame.grid_columnconfigure(0, weight=1)
        
        # Title
        title_label = ctk.CTkLabel(
            main_frame,
            text=f"Editing: {self.reference_data.get('name', self.reference_id)}",
            font=ctk.CTkFont(size=14, weight="bold")
        )
        title_label.grid(row=0, column=0, sticky="w", pady=(0, 10))
        
        # Scrollable content area
        scroll_frame = ctk.CTkScrollableFrame(main_frame, fg_color="transparent")
        scroll_frame.grid(row=1, column=0, sticky="nsew", pady=(0, 10))
        main_frame.grid_rowconfigure(1, weight=1)
        
        # Description field
        desc_label = ctk.CTkLabel(
            scroll_frame,
            text="Description:",
            font=ctk.CTkFont(size=11, weight="bold")
        )
        desc_label.pack(anchor="w", pady=(0, 5))
        
        self.desc_textbox = ctk.CTkTextbox(
            scroll_frame,
            height=150,
            wrap="word",
            font=ctk.CTkFont(size=11)
        )
        self.desc_textbox.pack(fill="both", expand=True, pady=(0, 15))
        self.desc_textbox.insert("1.0", self.reference_data.get("description", ""))
        
        # Atmosphere field (if available)
        if "atmosphere" in self.reference_data:
            atm_label = ctk.CTkLabel(
                scroll_frame,
                text="Atmosphere:",
                font=ctk.CTkFont(size=11, weight="bold")
            )
            atm_label.pack(anchor="w", pady=(0, 5))
            
            self.atm_textbox = ctk.CTkTextbox(
                scroll_frame,
                height=100,
                wrap="word",
                font=ctk.CTkFont(size=11)
            )
            self.atm_textbox.pack(fill="both", expand=True, pady=(0, 15))
            self.atm_textbox.insert("1.0", self.reference_data.get("atmosphere", ""))
        
        # Button frame
        btn_frame = ctk.CTkFrame(main_frame, fg_color="transparent")
        btn_frame.grid(row=2, column=0, sticky="ew")
        btn_frame.grid_columnconfigure(0, weight=1)
        
        # Save button
        save_btn = ctk.CTkButton(
            btn_frame,
            text="💾 Save Changes",
            command=self._on_save
        )
        save_btn.grid(row=0, column=0, sticky="e", padx=(5, 0))
        
        # Cancel button
        cancel_btn = ctk.CTkButton(
            btn_frame,
            text="Cancel",
            fg_color="gray",
            command=self.destroy
        )
        cancel_btn.grid(row=0, column=1, sticky="e", padx=(5, 0))
    
    def _on_save(self) -> None:
        """Save changes to world bible."""
        # Update reference data
        self.reference_data["description"] = self.desc_textbox.get("1.0", "end-1c")
        
        if hasattr(self, 'atm_textbox'):
            self.reference_data["atmosphere"] = self.atm_textbox.get("1.0", "end-1c")
        
        # Call callback if provided
        if self.on_save:
            self.on_save(self.reference_type, self.reference_data)
        
        self.result = self.reference_data
        self.destroy()

