"""Prometheus Director GUI - Main Entry Point.

Launch the graphical interface for Prometheus Director.

Usage:
    python -m gui.main
    # or from scripts directory:
    python gui/main.py
"""

from __future__ import annotations

import sys
import queue
from pathlib import Path

# Ensure scripts directory is in path
scripts_dir = Path(__file__).parent.parent
if str(scripts_dir) not in sys.path:
    sys.path.insert(0, str(scripts_dir))

# Load environment variables from .env file
try:
    from dotenv import load_dotenv
    # Load from project root (parent of scripts directory)
    env_path = scripts_dir.parent / ".env"
    if env_path.exists():
        load_dotenv(env_path)
    else:
        # Also try scripts directory
        load_dotenv(scripts_dir / ".env")
except ImportError:
    pass  # python-dotenv not installed, rely on system env vars

try:
    import customtkinter as ctk
except ImportError:
    print("CustomTkinter not installed. Please run:")
    print("  pip install customtkinter")
    sys.exit(1)

from gui.views.main_window import MainWindow


class PrometheusGUI:
    """Main application class for Prometheus Director GUI."""
    
    def __init__(self):
        """Initialize the application."""
        # Set appearance mode and color theme
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        
        # Create result queue for thread communication
        self.result_queue: queue.Queue = queue.Queue()
        
        # Create main window
        self.window = MainWindow(self.result_queue)
        
        # Start queue polling
        self._poll_queue()
    
    def _poll_queue(self) -> None:
        """Poll the result queue for background task results."""
        try:
            while True:
                try:
                    callback_type, data = self.result_queue.get_nowait()
                    self.window.handle_result(callback_type, data)
                except queue.Empty:
                    break
        except Exception as e:
            print(f"Queue polling error: {e}")
        
        # Schedule next poll (100ms)
        self.window.after(100, self._poll_queue)
    
    def run(self) -> None:
        """Start the application main loop."""
        self.window.mainloop()


def main():
    """Entry point for the GUI application."""
    print("Starting Prometheus Director GUI...")
    app = PrometheusGUI()
    app.run()


if __name__ == "__main__":
    main()

