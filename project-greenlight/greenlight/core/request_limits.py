"""
Request limits and validation for Project Greenlight.

Configures maximum request sizes to prevent DoS attacks and
validates uploaded files for type and content.
"""

import logging
from pathlib import Path
from typing import Optional

from fastapi import HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware

from .constants import (
    MAX_REQUEST_BODY_SIZE,
    MAX_FILE_SIZE,
    MAX_TEXT_CONTENT_SIZE,
    MAX_JSON_PAYLOAD_SIZE,
)

logger = logging.getLogger(__name__)


# =============================================================================
# ALLOWED FILE TYPES
# =============================================================================

ALLOWED_IMAGE_TYPES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}

ALLOWED_DOCUMENT_TYPES = {
    "application/pdf": ".pdf",
    "text/plain": ".txt",
    "text/markdown": ".md",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
}

ALLOWED_UPLOAD_TYPES = {**ALLOWED_IMAGE_TYPES, **ALLOWED_DOCUMENT_TYPES}

# Magic bytes for file type verification
FILE_SIGNATURES = {
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"\xff\xd8\xff": "image/jpeg",
    b"RIFF": "image/webp",  # WebP starts with RIFF....WEBP
    b"GIF87a": "image/gif",
    b"GIF89a": "image/gif",
    b"%PDF": "application/pdf",
}


# =============================================================================
# MIDDLEWARE
# =============================================================================

class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    """
    Middleware to limit request body size based on content type.
    
    Allows larger requests for file uploads, smaller for JSON APIs.
    """
    
    async def dispatch(self, request: Request, call_next):
        content_length = request.headers.get("content-length")
        content_type = request.headers.get("content-type", "")
        
        if content_length:
            size = int(content_length)
            
            # Determine limit based on content type
            if "multipart/form-data" in content_type:
                limit = MAX_REQUEST_BODY_SIZE
                limit_name = "upload"
            elif "application/json" in content_type:
                limit = MAX_JSON_PAYLOAD_SIZE
                limit_name = "JSON"
            elif "text/" in content_type:
                limit = MAX_TEXT_CONTENT_SIZE
                limit_name = "text"
            else:
                limit = MAX_REQUEST_BODY_SIZE
                limit_name = "request"
            
            if size > limit:
                logger.warning(
                    f"Request too large: {size} bytes (limit: {limit} bytes for {limit_name})"
                )
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail=f"Request body too large. Maximum size for {limit_name} is {limit // (1024*1024)}MB",
                )
        
        return await call_next(request)


# =============================================================================
# FILE VALIDATION
# =============================================================================

def validate_file_type(
    filename: str,
    content_type: str,
    allowed_types: Optional[dict] = None,
) -> None:
    """
    Validate that a file has an allowed extension and content type.
    
    Args:
        filename: Original filename
        content_type: Declared MIME type
        allowed_types: Dict of allowed MIME types to extensions (default: ALLOWED_UPLOAD_TYPES)
    
    Raises:
        HTTPException: If file type is not allowed
    """
    allowed = allowed_types or ALLOWED_UPLOAD_TYPES
    
    # Check extension
    ext = Path(filename).suffix.lower()
    valid_exts = set(allowed.values())
    
    if ext not in valid_exts:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File type not allowed. Allowed extensions: {', '.join(sorted(valid_exts))}",
        )
    
    # Check content type
    if content_type not in allowed:
        # Allow some common mismatches
        if content_type == "application/octet-stream" and ext in valid_exts:
            pass  # Accept generic binary if extension matches
        else:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Content type '{content_type}' not allowed",
            )


def validate_file_content(file_bytes: bytes, expected_type: str) -> bool:
    """
    Validate file content by checking magic bytes.
    
    Args:
        file_bytes: First few bytes of the file
        expected_type: Expected MIME type
    
    Returns:
        True if content appears valid, False otherwise
    """
    for signature, mime_type in FILE_SIGNATURES.items():
        if file_bytes.startswith(signature):
            # For WebP, need additional check
            if mime_type == "image/webp" and b"WEBP" not in file_bytes[:12]:
                continue
            return mime_type == expected_type
    
    # Allow text files (no reliable magic bytes)
    if expected_type.startswith("text/"):
        try:
            file_bytes.decode("utf-8")
            return True
        except UnicodeDecodeError:
            return False
    
    # Unknown file type - accept if we can't verify
    return True


def validate_image_file(filename: str, content_type: str, file_bytes: bytes) -> None:
    """
    Validate an uploaded image file.
    
    Args:
        filename: Original filename
        content_type: Declared MIME type  
        file_bytes: File content (first 8KB is sufficient for validation)
    
    Raises:
        HTTPException: If validation fails
    """
    # Check size
    if len(file_bytes) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Image too large. Maximum size is {MAX_FILE_SIZE // (1024*1024)}MB",
        )
    
    # Check type
    validate_file_type(filename, content_type, ALLOWED_IMAGE_TYPES)
    
    # Verify content
    if not validate_file_content(file_bytes[:8192], content_type):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File content does not match declared type",
        )


def validate_document_file(filename: str, content_type: str, file_bytes: bytes) -> None:
    """
    Validate an uploaded document file.
    
    Args:
        filename: Original filename
        content_type: Declared MIME type
        file_bytes: File content
    
    Raises:
        HTTPException: If validation fails
    """
    # Check size
    if len(file_bytes) > MAX_TEXT_CONTENT_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Document too large. Maximum size is {MAX_TEXT_CONTENT_SIZE // (1024*1024)}MB",
        )
    
    # Check type
    validate_file_type(filename, content_type, ALLOWED_DOCUMENT_TYPES)
    
    # Verify content for PDFs
    if content_type == "application/pdf":
        if not validate_file_content(file_bytes[:8], content_type):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid PDF file",
            )


def sanitize_filename(filename: str) -> str:
    """
    Sanitize a filename to prevent path traversal attacks.
    
    Args:
        filename: Original filename
    
    Returns:
        Sanitized filename
    """
    # Remove path components
    name = Path(filename).name
    
    # Remove any non-alphanumeric characters except safe ones
    safe_chars = set(".-_")
    sanitized = "".join(
        c for c in name
        if c.isalnum() or c in safe_chars
    )
    
    # Ensure it's not empty
    if not sanitized or sanitized.startswith("."):
        sanitized = "file" + sanitized
    
    return sanitized
