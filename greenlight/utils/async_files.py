"""
Async file operations for Project Greenlight.

Wraps synchronous file I/O using aiofiles to prevent blocking
the event loop during file operations.
"""

import json
from pathlib import Path
from typing import Any, Union

try:
    import aiofiles
    HAS_AIOFILES = True
except ImportError:
    HAS_AIOFILES = False


async def async_read_bytes(path: Path) -> bytes:
    """Read file as bytes asynchronously."""
    if HAS_AIOFILES:
        async with aiofiles.open(path, "rb") as f:
            return await f.read()
    else:
        return path.read_bytes()


async def async_read_text(path: Path, encoding: str = "utf-8") -> str:
    """Read file as text asynchronously."""
    if HAS_AIOFILES:
        async with aiofiles.open(path, "r", encoding=encoding) as f:
            return await f.read()
    else:
        return path.read_text(encoding=encoding)


async def async_write_bytes(path: Path, data: bytes) -> None:
    """Write bytes to file asynchronously."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if HAS_AIOFILES:
        async with aiofiles.open(path, "wb") as f:
            await f.write(data)
    else:
        path.write_bytes(data)


async def async_write_text(
    path: Path, 
    content: str, 
    encoding: str = "utf-8",
    mkdir: bool = True,
) -> None:
    """Write text to file asynchronously."""
    if mkdir:
        path.parent.mkdir(parents=True, exist_ok=True)
    if HAS_AIOFILES:
        async with aiofiles.open(path, "w", encoding=encoding) as f:
            await f.write(content)
    else:
        path.write_text(content, encoding=encoding)


async def async_write_json(
    path: Path,
    data: Any,
    encoding: str = "utf-8",
    indent: int = 2,
    mkdir: bool = True,
) -> None:
    """Write JSON data to file asynchronously."""
    content = json.dumps(data, indent=indent, default=str)
    await async_write_text(path, content, encoding=encoding, mkdir=mkdir)


async def async_read_json(path: Path, encoding: str = "utf-8") -> Any:
    """Read and parse JSON file asynchronously."""
    content = await async_read_text(path, encoding=encoding)
    return json.loads(content)


def sync_read_bytes(path: Path) -> bytes:
    """Synchronous read for use in sync contexts (callbacks)."""
    return path.read_bytes()


def sync_read_text(path: Path, encoding: str = "utf-8") -> str:
    """Synchronous text read for use in sync contexts."""
    return path.read_text(encoding=encoding)


def sync_write_bytes(path: Path, data: bytes) -> None:
    """Synchronous write for use in sync contexts."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def sync_write_text(path: Path, content: str, encoding: str = "utf-8") -> None:
    """Synchronous text write for use in sync contexts."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding=encoding)
