"""
Lucid Lines AI - Prompt Loader
Loads and manages external prompt templates from markdown files.
"""

import re
import logging
from pathlib import Path
from typing import Dict, Optional, Any
from functools import lru_cache

from ..config import PROMPTS_DIR

logger = logging.getLogger(__name__)


class PromptLoader:
    """
    Loads prompt templates from external markdown files.
    Supports variable substitution and caching.
    """
    
    _instance: Optional["PromptLoader"] = None
    _cache: Dict[str, str] = {}
    
    def __new__(cls) -> "PromptLoader":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._cache = {}
        return cls._instance
    
    @staticmethod
    def _parse_template(content: str) -> Dict[str, str]:
        """
        Parse a prompt template file.
        Supports sections marked with ## headers.
        """
        sections = {}
        current_section = "main"
        current_content = []
        
        for line in content.split("\n"):
            if line.startswith("## "):
                # Save previous section
                if current_content:
                    sections[current_section] = "\n".join(current_content).strip()
                # Start new section
                current_section = line[3:].strip().lower().replace(" ", "_")
                current_content = []
            else:
                current_content.append(line)
        
        # Save last section
        if current_content:
            sections[current_section] = "\n".join(current_content).strip()
        
        return sections
    
    def load(self, template_path: str) -> str:
        """
        Load a prompt template by path relative to prompts directory.
        
        Args:
            template_path: Path like "extraction/entity_extraction.md"
        
        Returns:
            Template content as string
        """
        if template_path in self._cache:
            return self._cache[template_path]
        
        full_path = PROMPTS_DIR / template_path
        
        if not full_path.exists():
            logger.warning(f"Prompt template not found: {template_path}")
            return ""
        
        try:
            content = full_path.read_text(encoding="utf-8")
            self._cache[template_path] = content
            return content
        except Exception as e:
            logger.error(f"Error loading prompt template {template_path}: {e}")
            return ""
    
    def load_section(self, template_path: str, section: str) -> str:
        """Load a specific section from a prompt template."""
        content = self.load(template_path)
        sections = self._parse_template(content)
        return sections.get(section.lower().replace(" ", "_"), "")
    
    def render(self, template_path: str, variables: Dict[str, Any]) -> str:
        """
        Load and render a template with variable substitution.
        
        Variables are marked as {{variable_name}} in templates.
        """
        content = self.load(template_path)
        return self.substitute(content, variables)
    
    @staticmethod
    def substitute(template: str, variables: Dict[str, Any]) -> str:
        """
        Substitute variables in a template string.
        
        Supports:
        - {{variable}} - Simple substitution
        - {{variable|default}} - With default value
        """
        def replace_var(match):
            var_expr = match.group(1)
            if "|" in var_expr:
                var_name, default = var_expr.split("|", 1)
                return str(variables.get(var_name.strip(), default.strip()))
            return str(variables.get(var_expr.strip(), match.group(0)))
        
        return re.sub(r'\{\{([^}]+)\}\}', replace_var, template)
    
    def clear_cache(self) -> None:
        """Clear the template cache."""
        self._cache.clear()
    
    def list_templates(self, category: Optional[str] = None) -> list:
        """List available templates, optionally filtered by category."""
        search_dir = PROMPTS_DIR / category if category else PROMPTS_DIR
        
        if not search_dir.exists():
            return []
        
        templates = []
        for path in search_dir.rglob("*.md"):
            rel_path = path.relative_to(PROMPTS_DIR)
            templates.append(str(rel_path))
        
        return sorted(templates)


# Global instance
prompt_loader = PromptLoader()

