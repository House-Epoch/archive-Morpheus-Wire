"""Capability Checker - Validates tool capabilities and provides clear error messages.

This module ensures the assistant clearly communicates what it can and cannot do,
preventing confusion between tool capabilities and user expectations.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any
from enum import Enum


class ValidationStatus(Enum):
    """Status of capability validation."""
    VALID = "valid"
    INVALID_ARGS = "invalid_args"
    CANNOT_DO = "cannot_do"
    MISSING_REQUIRED = "missing_required"
    REQUIRES_EXISTING = "requires_existing"


@dataclass
class ValidationResult:
    """Result of capability validation."""
    status: ValidationStatus
    can_execute: bool
    message: str
    alternatives: List[str] = field(default_factory=list)
    details: Dict[str, Any] = field(default_factory=dict)


# Tool capability definitions
TOOL_CAPABILITIES = {
    "edit_image": {
        "description": "Edit an existing image using AI",
        "can_create_new": False,
        "requires_existing_file": True,
        "valid_formats": [".jpg", ".jpeg", ".png", ".webp"],
        "limitations": [
            "Cannot create images from scratch",
            "Cannot generate new reference images",
            "Requires an existing image file to edit"
        ],
        "alternatives_when_cannot": [
            "Use an external image generation tool (DALL-E, Midjourney, etc.)",
            "Provide an existing image to edit",
            "Use run_prometheus_director to generate storyboard images from prompts"
        ]
    },
    "edit_images_batch": {
        "description": "Edit multiple existing images using AI",
        "can_create_new": False,
        "requires_existing_file": True,
        "valid_formats": [".jpg", ".jpeg", ".png", ".webp"],
        "limitations": [
            "Cannot create images from scratch",
            "Requires existing image files to edit"
        ],
        "alternatives_when_cannot": [
            "Use run_prometheus_director to generate storyboard images first",
            "Provide existing images to edit"
        ]
    },
    "run_prometheus_director": {
        "description": "Run the Prometheus Director pipeline to generate storyboard images",
        "valid_input_sources": ["beat", "prompts"],
        "cannot_do": [
            "Edit existing files directly",
            "Generate from 'story' input source",
            "Modify Storyboard_Prompts.txt content"
        ],
        "limitations": [
            "Only generates NEW images from beat sheet or prompts",
            "Does not edit existing storyboard images",
            "Does not modify text files"
        ],
        "alternatives_when_cannot": [
            "Use write_file to edit Storyboard_Prompts.txt directly",
            "Use edit_image to modify existing storyboard images"
        ]
    },
    "write_file": {
        "description": "Write or update a text file",
        "can_create_new": True,
        "can_overwrite": True,
        "valid_for": ["text files", "config files", "scripts", "prompts"],
        "limitations": [
            "Cannot write binary files",
            "Cannot write images"
        ]
    },
    "read_file": {
        "description": "Read a text file",
        "limitations": [
            "Cannot read binary files",
            "Cannot read images (use analyze_image instead)"
        ]
    },
    "analyze_image": {
        "description": "Analyze an image using AI vision",
        "requires_existing_file": True,
        "valid_formats": [".jpg", ".jpeg", ".png", ".webp", ".gif"],
        "limitations": [
            "Cannot modify the image",
            "Cannot generate new images"
        ]
    }
}


class CapabilityChecker:
    """Validates tool capabilities and arguments before execution."""
    
    def __init__(self):
        self.capabilities = TOOL_CAPABILITIES
    
    def validate(self, tool_name: str, args: Dict[str, Any]) -> ValidationResult:
        """Validate if a tool can execute with the given arguments."""
        
        # Check if tool exists in our capability definitions
        if tool_name not in self.capabilities:
            # Unknown tool - allow execution (might be a valid tool we don't track)
            return ValidationResult(
                status=ValidationStatus.VALID,
                can_execute=True,
                message=f"Tool '{tool_name}' will be executed"
            )
        
        cap = self.capabilities[tool_name]
        
        # Specific validations per tool
        if tool_name == "run_prometheus_director":
            return self._validate_prometheus_director(args, cap)
        elif tool_name in ["edit_image", "edit_images_batch"]:
            return self._validate_image_edit(tool_name, args, cap)
        elif tool_name == "write_file":
            return self._validate_write_file(args, cap)
        
        # Default: allow execution
        return ValidationResult(
            status=ValidationStatus.VALID,
            can_execute=True,
            message=f"Tool '{tool_name}' validated successfully"
        )
    
    def _validate_prometheus_director(self, args: Dict, cap: Dict) -> ValidationResult:
        """Validate run_prometheus_director arguments."""
        input_source = args.get("input_source", "")
        valid_sources = cap.get("valid_input_sources", [])

        if input_source and input_source not in valid_sources:
            return ValidationResult(
                status=ValidationStatus.INVALID_ARGS,
                can_execute=False,
                message=f"Invalid input_source '{input_source}'. Valid options: {valid_sources}",
                alternatives=cap.get("alternatives_when_cannot", []),
                details={"invalid_arg": "input_source", "provided": input_source, "valid": valid_sources}
            )

        return ValidationResult(
            status=ValidationStatus.VALID,
            can_execute=True,
            message="run_prometheus_director validated successfully"
        )

    def _validate_image_edit(self, tool_name: str, args: Dict, cap: Dict) -> ValidationResult:
        """Validate image editing tool arguments."""
        from pathlib import Path

        # Check if image path is provided
        image_path = args.get("image_path") or args.get("image_paths", [])

        if not image_path:
            return ValidationResult(
                status=ValidationStatus.MISSING_REQUIRED,
                can_execute=False,
                message="Image editing requires an existing image file path",
                alternatives=cap.get("alternatives_when_cannot", []),
                details={"missing": "image_path"}
            )

        # For single image
        if isinstance(image_path, str):
            path = Path(image_path)
            if not path.suffix.lower() in cap.get("valid_formats", []):
                return ValidationResult(
                    status=ValidationStatus.INVALID_ARGS,
                    can_execute=False,
                    message=f"Invalid image format '{path.suffix}'. Valid: {cap['valid_formats']}",
                    alternatives=cap.get("alternatives_when_cannot", [])
                )

        return ValidationResult(
            status=ValidationStatus.VALID,
            can_execute=True,
            message=f"{tool_name} validated successfully"
        )

    def _validate_write_file(self, args: Dict, cap: Dict) -> ValidationResult:
        """Validate write_file arguments."""
        path = args.get("path", "")

        if not path:
            return ValidationResult(
                status=ValidationStatus.MISSING_REQUIRED,
                can_execute=False,
                message="write_file requires a 'path' argument",
                details={"missing": "path"}
            )

        return ValidationResult(
            status=ValidationStatus.VALID,
            can_execute=True,
            message="write_file validated successfully"
        )

    def get_tool_limitations(self, tool_name: str) -> List[str]:
        """Get the limitations of a specific tool."""
        if tool_name in self.capabilities:
            return self.capabilities[tool_name].get("limitations", [])
        return []

    def get_tool_alternatives(self, tool_name: str) -> List[str]:
        """Get alternatives when a tool cannot do what's requested."""
        if tool_name in self.capabilities:
            return self.capabilities[tool_name].get("alternatives_when_cannot", [])
        return []

    def format_capability_error(self, result: ValidationResult) -> str:
        """Format a validation error into a user-friendly message."""
        lines = [f"❌ {result.message}"]

        if result.alternatives:
            lines.append("\n**Alternatives:**")
            for alt in result.alternatives:
                lines.append(f"  • {alt}")

        return "\n".join(lines)

