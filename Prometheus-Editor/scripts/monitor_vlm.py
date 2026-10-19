#!/usr/bin/env python3
"""Monitor VLM Force Edit - Run with timeout alerts and notifications.

Project-agnostic version that works with any project in projects/ folder.

Usage:
    python monitor_vlm.py <project_name> [start_shot] [timeout_minutes]
    python monitor_vlm.py Genscape_Journey_of_Creator_and_IP 6.4 2
"""

from __future__ import annotations

import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

# Add scripts directory to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from project_config import ProjectConfig


def notify(title: str, message: str):
    """Send a Windows toast notification."""
    try:
        ps_script = f'''
        [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
        [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null
        $template = @"
        <toast>
            <visual>
                <binding template="ToastText02">
                    <text id="1">{title}</text>
                    <text id="2">{message}</text>
                </binding>
            </visual>
        </toast>
"@
        $xml = New-Object Windows.Data.Xml.Dom.XmlDocument
        $xml.LoadXml($template)
        $toast = [Windows.UI.Notifications.ToastNotification]::new($xml)
        [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier("VLM Monitor").Show($toast)
        '''
        subprocess.run(["powershell", "-Command", ps_script], 
                      capture_output=True, timeout=10)
    except Exception as e:
        print(f"[NOTIFY] Failed: {e}")


class VLMMonitor:
    """Monitor VLM force edit process with logging and notifications."""
    
    def __init__(self, project: ProjectConfig):
        self.project = project
        self.log_file = None
        self._setup_logging()
    
    def _setup_logging(self):
        """Set up log file."""
        self.project.logs_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.log_file = self.project.logs_dir / f"vlm_force_edit_{timestamp}.log"
    
    def log(self, message: str):
        """Log to console and file."""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{timestamp}] {message}"
        print(line)
        if self.log_file:
            with self.log_file.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
    
    def run(self, start_shot: str = "1.1", timeout_minutes: float = 2.0):
        """Run VLM force edit with monitoring."""
        
        script_path = Path(__file__).resolve().parent / "vlm_force_edit.py"
        
        self.log(f"Starting VLM Force Edit for {self.project.project_name}")
        self.log(f"Start shot: {start_shot}")
        self.log(f"Timeout alert: {timeout_minutes} minutes")
        self.log(f"Log file: {self.log_file}")
        
        notify("VLM Monitor Started", f"Processing {self.project.project_name} from shot {start_shot}")
        
        # Start subprocess
        cmd = [sys.executable, str(script_path), self.project.project_name, start_shot]
        
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1
            )
            
            last_output_time = time.time()
            timeout_seconds = timeout_minutes * 60
            
            while True:
                # Check if process ended
                retcode = proc.poll()
                if retcode is not None:
                    # Process finished
                    remaining = proc.stdout.read()
                    if remaining:
                        for line in remaining.splitlines():
                            self.log(line)
                    
                    if retcode == 0:
                        self.log("Process completed successfully!")
                        notify("VLM Complete", f"{self.project.project_name} finished successfully")
                    else:
                        self.log(f"Process exited with code {retcode}")
                        notify("VLM Error", f"Process exited with code {retcode}")
                    break
                
                # Read output
                try:
                    line = proc.stdout.readline()
                    if line:
                        self.log(line.rstrip())
                        last_output_time = time.time()
                except:
                    pass
                
                # Check for timeout
                elapsed = time.time() - last_output_time
                if elapsed > timeout_seconds:
                    self.log(f"WARNING: No output for {elapsed:.1f}s (timeout: {timeout_seconds}s)")
                    notify("VLM Timeout Alert", f"No output for {elapsed:.0f} seconds")
                    last_output_time = time.time()  # Reset to avoid spam
                
                time.sleep(0.1)
                
        except KeyboardInterrupt:
            self.log("Interrupted by user")
            proc.terminate()
            notify("VLM Interrupted", "Process was stopped by user")
        except Exception as e:
            self.log(f"Error: {e}")
            notify("VLM Error", str(e))


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    
    if not args:
        print("Usage: python monitor_vlm.py <project_name> [start_shot] [timeout_minutes]")
        print("\nAvailable projects:")
        for p in ProjectConfig.list_projects():
            print(f"  - {p}")
        sys.exit(1)
    
    project_name = args[0]
    start_shot = args[1] if len(args) > 1 else "1.1"
    timeout_minutes = float(args[2]) if len(args) > 2 else 2.0
    
    config = ProjectConfig(project_name)
    monitor = VLMMonitor(config)
    monitor.run(start_shot=start_shot, timeout_minutes=timeout_minutes)

