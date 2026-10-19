#!/usr/bin/env python3
"""Unicode utilities for cross-platform console output.

Provides safe Unicode character handling for Windows and Unix systems.
Automatically configures UTF-8 encoding on Windows to prevent UnicodeEncodeError.

Usage:
    from unicode_utils import setup_unicode, safe_print, SYMBOLS
    
    setup_unicode()  # Call once at module startup
    safe_print(f"{SYMBOLS['success']} Operation completed")
"""

import sys
import os
import io
from typing import Optional


# ============================================================================
#  UNICODE SYMBOLS DICTIONARY
# ============================================================================

SYMBOLS = {
    # Status indicators
    'success': '✓',
    'error': '✗',
    'success_emoji': '✅',
    'error_emoji': '❌',
    'warning': '⚠️',
    'info': 'ℹ️',
    
    # Progress indicators
    'progress': '⏳',
    'complete': '●',
    'incomplete': '○',
    'in_progress': '◐',
    
    # Box drawing
    'box_top_left': '┌',
    'box_top_right': '┐',
    'box_bottom_left': '└',
    'box_bottom_right': '┘',
    'box_horizontal': '─',
    'box_vertical': '│',
    'box_cross': '┼',
    'box_t_down': '┬',
    'box_t_up': '┴',
    'box_t_right': '├',
    'box_t_left': '┤',
    
    # Emoji
    'rocket': '🚀',
    'brain': '🧠',
    'books': '📚',
    'clipboard': '📋',
    'magnifying_glass': '🔍',
    'globe': '🌐',
    'cache': '💾',
    'puzzle': '🧩',
    'star': '⭐',
    'target': '🎯',
    'play': '▶️',
    'thinking': '💭',
    'reasoning': '⚡',
    'mirror': '🪞',
    'scale': '⚖️',
}


# ============================================================================
#  UNICODE SETUP FUNCTION
# ============================================================================

def setup_unicode() -> None:
    """Configure UTF-8 encoding for console output on Windows.

    This function should be called once at the start of any script
    that uses Unicode characters. It prevents UnicodeEncodeError on Windows
    when printing characters like ✓, ✗, ✅, ❌, etc.

    Safe to call multiple times - only configures if needed.
    """
    if sys.platform == "win32":
        try:
            # Reconfigure stdout/stderr with UTF-8 encoding
            # Use reconfigure() if available (Python 3.7+), otherwise wrap
            if hasattr(sys.stdout, 'reconfigure'):
                sys.stdout.reconfigure(encoding='utf-8', errors='replace')
            if hasattr(sys.stderr, 'reconfigure'):
                sys.stderr.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            # If reconfigure fails, try wrapping (but be careful not to break file handles)
            try:
                if not isinstance(sys.stdout, io.TextIOWrapper) or sys.stdout.encoding.lower() != 'utf-8':
                    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
                if not isinstance(sys.stderr, io.TextIOWrapper) or sys.stderr.encoding.lower() != 'utf-8':
                    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')
            except Exception:
                # If all else fails, just set environment variable
                pass

        # Set environment variable for subprocess calls
        os.environ['PYTHONIOENCODING'] = 'utf-8'


def safe_print(*args, **kwargs) -> None:
    """Print with automatic Unicode error handling.
    
    Falls back to ASCII representation if Unicode fails.
    
    Args:
        *args: Arguments to print
        **kwargs: Keyword arguments for print()
    """
    try:
        print(*args, **kwargs)
    except UnicodeEncodeError:
        # Fallback: replace Unicode characters with ASCII equivalents
        fallback_args = []
        for arg in args:
            if isinstance(arg, str):
                # Replace common Unicode characters with ASCII
                safe_str = arg
                for unicode_char, ascii_char in [
                    ('✓', '[OK]'),
                    ('✗', '[FAIL]'),
                    ('✅', '[OK]'),
                    ('❌', '[ERROR]'),
                    ('⚠️', '[WARN]'),
                    ('ℹ️', '[INFO]'),
                    ('⏳', '[...]'),
                    ('●', '[*]'),
                    ('○', '[ ]'),
                    ('◐', '[~]'),
                    ('─', '-'),
                    ('│', '|'),
                    ('┌', '+'),
                    ('┐', '+'),
                    ('└', '+'),
                    ('┘', '+'),
                ]:
                    safe_str = safe_str.replace(unicode_char, ascii_char)
                fallback_args.append(safe_str)
            else:
                fallback_args.append(arg)
        
        print(*fallback_args, **kwargs)


# ============================================================================
#  AUTO-SETUP ON IMPORT
# ============================================================================

# Automatically setup Unicode when this module is imported
setup_unicode()

