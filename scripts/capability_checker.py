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
        "description": "Run the Prometheus Director pipeline to generate storyboard PROMPTS (text)",
        "valid_input_sources": ["beat", "prompts"],
        "capabilities": [
            "Generate Storyboard_Prompts.txt from beat sheet",
            "Refine existing prompts in Storyboard_Prompts.txt"
        ],
        "cannot_do": [
            "Generate images (use generate_storyboard for that)",
            "Edit existing files directly",
            "Generate from 'story' input source"
        ],
        "limitations": [
            "Only generates/refines TEXT prompts, not images",
            "Does not generate storyboard images",
            "Valid input_source values: 'beat' or 'prompts' only"
        ],
        "alternatives_when_cannot": [
            "Use generate_storyboard to create images from prompts",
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
    },
    "generate_storyboard": {
        "description": "Generate storyboard images from Storyboard_Prompts.txt",
        "can_create_new": True,
        "requires_prompts_file": True,
        "valid_generators": ["seedream", "gemini"],
        "capabilities": [
            "Generate images for all shots in Storyboard_Prompts.txt",
            "Generate images for a range of shots (start_shot to end_shot)",
            "Use character reference images for consistency",
            "Archive existing images before regenerating"
        ],
        "limitations": [
            "Requires Storyboard_Prompts.txt to exist with valid prompts",
            "Requires API keys (REPLICATE_API_TOKEN for seedream, GEMINI_API_KEY for gemini)",
            "Cannot edit existing images (use edit_image for that)"
        ],
        "alternatives_when_cannot": [
            "Use run_prometheus_director to create Storyboard_Prompts.txt first",
            "Use edit_image to modify existing storyboard images"
        ]
    },
    "regenerate_shots": {
        "description": "Regenerate specific shots by their IDs",
        "can_create_new": True,
        "requires_prompts_file": True,
        "valid_generators": ["seedream", "gemini"],
        "capabilities": [
            "Regenerate specific shots without regenerating the entire storyboard",
            "Useful for fixing individual shots that didn't turn out well"
        ],
        "limitations": [
            "Requires Storyboard_Prompts.txt to exist",
            "Shot IDs must exist in the prompts file"
        ]
    },
    "create_task_plan": {
        "description": "Create a structured task plan for complex multi-step goals",
        "capabilities": [
            "Break down complex goals into hierarchical tasks",
            "Create parent tasks with subtasks",
            "Track task status and progress"
        ],
        "limitations": [
            "Only one task plan active at a time",
            "Task plan is session-based (not persisted)"
        ]
    },
    "update_task_status": {
        "description": "Update the status of a task in the current plan",
        "valid_statuses": ["not_started", "in_progress", "complete", "failed", "cancelled"],
        "limitations": [
            "Requires an existing task plan",
            "Task ID must exist in the plan"
        ]
    },
    "get_task_plan": {
        "description": "Get the current task plan and progress",
        "capabilities": [
            "View all tasks and their statuses",
            "See progress percentage",
            "Check remaining tasks"
        ]
    },
    "validate_storyboard_format": {
        "description": "Validate and auto-fix storyboard prompt format before generation",
        "capabilities": [
            "Detect format issues in Storyboard_Prompts.txt",
            "Auto-fix markdown format (## Shot X.Y) to standard format (SHOT X.Y | Title)",
            "Auto-fix numbered format (X.Y - Title) to standard format",
            "Report shot count and validation errors"
        ],
        "auto_fix_formats": ["markdown", "numbered", "bracketed"],
        "expected_format": "SHOT X.Y | Title\\nPrompt:\\n[content]\\nAspect Ratio: 16:9",
        "notes": [
            "This validation runs automatically before generate_storyboard",
            "Can be called explicitly to check format without generating"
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
        elif tool_name in ["generate_storyboard", "regenerate_shots"]:
            return self._validate_storyboard_generation(tool_name, args, cap)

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

    def _validate_storyboard_generation(self, tool_name: str, args: Dict, cap: Dict) -> ValidationResult:
        """Validate storyboard generation tool arguments."""
        # Check generator is valid
        generator = args.get("generator", "seedream")
        valid_generators = cap.get("valid_generators", ["seedream", "gemini"])

        if generator and generator not in valid_generators:
            return ValidationResult(
                status=ValidationStatus.INVALID_ARGS,
                can_execute=False,
                message=f"Invalid generator '{generator}'. Valid options: {valid_generators}",
                alternatives=[f"Use one of: {', '.join(valid_generators)}"],
                details={"invalid_arg": "generator", "provided": generator, "valid": valid_generators}
            )

        # For regenerate_shots, check shot_ids is provided
        if tool_name == "regenerate_shots":
            shot_ids = args.get("shot_ids", [])
            if not shot_ids:
                return ValidationResult(
                    status=ValidationStatus.MISSING_REQUIRED,
                    can_execute=False,
                    message="regenerate_shots requires 'shot_ids' - a list of shot IDs to regenerate",
                    alternatives=["Use generate_storyboard to generate all shots"],
                    details={"missing": "shot_ids"}
                )

        return ValidationResult(
            status=ValidationStatus.VALID,
            can_execute=True,
            message=f"{tool_name} validated successfully"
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

