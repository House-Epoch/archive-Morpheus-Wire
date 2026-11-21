#!/usr/bin/env python3
"""Context Indexer - Indexes and catalogs code in the workspace.

Scans files, extracts code structure, and builds an efficient index
for semantic search and context retrieval.
"""

import os
import re
from pathlib import Path
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field
from datetime import datetime
import json


@dataclass
class CodeElement:
    """Represents a code element (function, class, etc)."""
    name: str
    type: str  # "function", "class", "import", "variable"
    signature: str = ""
    docstring: str = ""
    line_start: int = 0
    line_end: int = 0
    file_path: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "name": self.name,
            "type": self.type,
            "signature": self.signature,
            "docstring": self.docstring,
            "line_start": self.line_start,
            "line_end": self.line_end,
            "file_path": self.file_path,
            "metadata": self.metadata
        }


@dataclass
class FileIndex:
    """Index for a single file."""
    file_path: str
    functions: List[CodeElement] = field(default_factory=list)
    classes: List[CodeElement] = field(default_factory=list)
    imports: List[CodeElement] = field(default_factory=list)
    variables: List[CodeElement] = field(default_factory=list)
    file_size: int = 0
    line_count: int = 0
    last_updated: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "file_path": self.file_path,
            "functions": [f.to_dict() for f in self.functions],
            "classes": [c.to_dict() for c in self.classes],
            "imports": [i.to_dict() for i in self.imports],
            "variables": [v.to_dict() for v in self.variables],
            "file_size": self.file_size,
            "line_count": self.line_count,
            "last_updated": self.last_updated
        }


class CodeIndexer:
    """Indexes code in the workspace."""

    def __init__(self, workspace_root: str = ".", verbose: bool = False):
        self.workspace_root = Path(workspace_root)
        self.verbose = verbose
        self.index: Dict[str, FileIndex] = {}
        self.file_extensions = {".py", ".js", ".ts", ".java", ".cpp", ".c", ".go", ".rb"}

    def index_workspace(self) -> Dict[str, FileIndex]:
        """Index all code files in workspace."""
        if self.verbose:
            print(f"📑 Indexing workspace: {self.workspace_root}")

        for file_path in self.workspace_root.rglob("*"):
            if file_path.is_file() and file_path.suffix in self.file_extensions:
                self.index_file(file_path)

        if self.verbose:
            print(f"✅ Indexed {len(self.index)} files")

        return self.index

    def index_file(self, file_path: Path) -> Optional[FileIndex]:
        """Index a single file."""
        try:
            with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()

            file_index = FileIndex(file_path=str(file_path))
            file_index.file_size = len(content)
            file_index.line_count = len(content.split("\n"))

            # Parse based on file type
            if file_path.suffix == ".py":
                self._parse_python(content, file_index)
            elif file_path.suffix in {".js", ".ts"}:
                self._parse_javascript(content, file_index)

            self.index[str(file_path)] = file_index

            if self.verbose:
                print(f"  ✓ {file_path.name}: {len(file_index.functions)} functions, {len(file_index.classes)} classes")

            return file_index

        except Exception as e:
            if self.verbose:
                print(f"  ✗ Error indexing {file_path}: {e}")
            return None

    def _parse_python(self, content: str, file_index: FileIndex) -> None:
        """Parse Python file."""
        lines = content.split("\n")

        # Find functions
        func_pattern = r"^\s*def\s+(\w+)\s*\((.*?)\)"
        for i, line in enumerate(lines):
            match = re.match(func_pattern, line)
            if match:
                func_name = match.group(1)
                signature = match.group(2)
                docstring = self._extract_docstring(lines, i + 1)
                
                func = CodeElement(
                    name=func_name,
                    type="function",
                    signature=signature,
                    docstring=docstring,
                    line_start=i + 1,
                    file_path=file_index.file_path
                )
                file_index.functions.append(func)

        # Find classes
        class_pattern = r"^\s*class\s+(\w+)\s*(?:\((.*?)\))?"
        for i, line in enumerate(lines):
            match = re.match(class_pattern, line)
            if match:
                class_name = match.group(1)
                bases = match.group(2) or ""
                docstring = self._extract_docstring(lines, i + 1)
                
                cls = CodeElement(
                    name=class_name,
                    type="class",
                    signature=bases,
                    docstring=docstring,
                    line_start=i + 1,
                    file_path=file_index.file_path
                )
                file_index.classes.append(cls)

        # Find imports
        import_pattern = r"^\s*(?:from|import)\s+(.+)"
        for i, line in enumerate(lines):
            match = re.match(import_pattern, line)
            if match:
                import_stmt = match.group(1)
                imp = CodeElement(
                    name=import_stmt,
                    type="import",
                    line_start=i + 1,
                    file_path=file_index.file_path
                )
                file_index.imports.append(imp)

    def _parse_javascript(self, content: str, file_index: FileIndex) -> None:
        """Parse JavaScript/TypeScript file."""
        lines = content.split("\n")

        # Find functions
        func_pattern = r"(?:function|const|let|var)\s+(\w+)\s*(?:=\s*)?(?:function|\()"
        for i, line in enumerate(lines):
            match = re.search(func_pattern, line)
            if match:
                func_name = match.group(1)
                func = CodeElement(
                    name=func_name,
                    type="function",
                    line_start=i + 1,
                    file_path=file_index.file_path
                )
                file_index.functions.append(func)

        # Find classes
        class_pattern = r"class\s+(\w+)\s*(?:extends\s+(\w+))?"
        for i, line in enumerate(lines):
            match = re.search(class_pattern, line)
            if match:
                class_name = match.group(1)
                base = match.group(2) or ""
                cls = CodeElement(
                    name=class_name,
                    type="class",
                    signature=base,
                    line_start=i + 1,
                    file_path=file_index.file_path
                )
                file_index.classes.append(cls)

    def _extract_docstring(self, lines: List[str], start_line: int) -> str:
        """Extract docstring from code."""
        if start_line >= len(lines):
            return ""

        docstring = ""
        in_docstring = False
        quote_type = None

        for i in range(start_line, min(start_line + 20, len(lines))):
            line = lines[i].strip()

            if not in_docstring:
                if line.startswith('"""') or line.startswith("'''"):
                    quote_type = line[:3]
                    in_docstring = True
                    docstring = line[3:]
                    if line.endswith(quote_type) and len(line) > 6:
                        return docstring[:-3]
                else:
                    break
            else:
                if quote_type in line:
                    docstring += " " + line.split(quote_type)[0]
                    break
                else:
                    docstring += " " + line

        return docstring.strip()

    def get_file_index(self, file_path: str) -> Optional[FileIndex]:
        """Get index for a specific file."""
        return self.index.get(file_path)

    def search_by_name(self, name: str) -> List[CodeElement]:
        """Search for code elements by name."""
        results = []
        for file_index in self.index.values():
            for func in file_index.functions:
                if name.lower() in func.name.lower():
                    results.append(func)
            for cls in file_index.classes:
                if name.lower() in cls.name.lower():
                    results.append(cls)
        return results

    def get_statistics(self) -> Dict[str, Any]:
        """Get indexing statistics."""
        total_files = len(self.index)
        total_functions = sum(len(f.functions) for f in self.index.values())
        total_classes = sum(len(f.classes) for f in self.index.values())
        total_lines = sum(f.line_count for f in self.index.values())

        return {
            "total_files": total_files,
            "total_functions": total_functions,
            "total_classes": total_classes,
            "total_lines": total_lines,
            "avg_functions_per_file": total_functions / total_files if total_files > 0 else 0,
            "avg_classes_per_file": total_classes / total_files if total_files > 0 else 0
        }

