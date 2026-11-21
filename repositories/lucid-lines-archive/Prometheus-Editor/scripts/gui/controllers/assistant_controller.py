"""Assistant Controller - Manages GeminiAssistant with threading.

Handles:
- Background LLM calls via ThreadPoolExecutor
- Chat history persistence
- Conversation management
- Project context priming on load
"""

from __future__ import annotations

import queue
from concurrent.futures import ThreadPoolExecutor, Future
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from project_config import ProjectConfig
from prometheus_assistant import GeminiAssistant
from gui.models.chat_history import ChatHistory, Conversation, Message


def generate_project_context_primer(project: ProjectConfig) -> str:
    """Generate a context primer with key file locations for the assistant.

    This is injected as a system-level context when a project is loaded,
    so the assistant knows where to find everything without getting lost.
    """
    lines = [
        "=" * 60,
        "PROJECT CONTEXT PRIMER",
        "=" * 60,
        f"Project: {project.project_name}",
        f"Root: {project.project_dir}",
        "",
        "KEY DIRECTORIES:",
        "-" * 40,
    ]

    # Input directories
    lines.append("📁 INPUTS (reference materials):")
    if project.inputs_dir.is_dir():
        lines.append(f"   inputs/                    - All input materials")
    lines.append(f"   inputs/characters/         - Character reference sheets")
    lines.append(f"   inputs/environment/        - Location/environment references")
    lines.append(f"   inputs/props/              - Prop references")
    lines.append(f"   inputs/branding/           - Brand assets (logo, products)")
    lines.append(f"   inputs/style_reference_moodboard/ - Style references")
    lines.append(f"   inputs/script/             - All script documents")

    # Script files
    lines.append("")
    lines.append("📄 SCRIPT FILES (in inputs/script/):")
    lines.append("-" * 40)

    script_files = [
        ("pitch.md", "Original story pitch/concept"),
        ("STORY_DOCUMENT.md", "Full story document from Writer"),
        ("Beat_Up.md", "Beat breakdown with shot details"),
        ("SHOT_LIST.md", "Shot list with timing/framing"),
        ("Storyboard_Prompts.txt", "Final prompts for image generation"),
        ("WORLD_BIBLE.json", "Characters, locations, props definitions"),
    ]

    for filename, desc in script_files:
        path = project.script_dir / filename
        status = "✓" if path.exists() else "○"
        lines.append(f"   {status} {filename:<28} - {desc}")

    # Output directories
    lines.append("")
    lines.append("📁 OUTPUT (generated content):")
    lines.append("-" * 40)
    lines.append(f"   output/                    - All generated output")
    lines.append(f"   output/storyboard_images/  - Generated storyboard images")
    lines.append(f"   output/archived_storyboards/ - Previous versions")
    lines.append(f"   output/logs/               - Generation logs")

    # Config
    lines.append("")
    lines.append("⚙️ CONFIG:")
    lines.append("-" * 40)
    lines.append(f"   config/                    - Project configuration")
    char_config_status = "✓" if project.character_config_path.exists() else "○"
    lines.append(f"   {char_config_status} config/character_config.json - Character tag mappings")

    # Current assets summary
    lines.append("")
    lines.append("📊 CURRENT ASSETS:")
    lines.append("-" * 40)

    characters = project.list_characters()
    environments = project.list_environments()
    props = project.list_props()

    lines.append(f"   Characters: {len(characters)}")
    if characters:
        lines.append(f"      → {', '.join(characters[:5])}" + ("..." if len(characters) > 5 else ""))

    lines.append(f"   Environments: {len(environments)}")
    if environments:
        lines.append(f"      → {', '.join(environments[:5])}" + ("..." if len(environments) > 5 else ""))

    lines.append(f"   Props: {len(props)}")
    if props:
        lines.append(f"      → {', '.join(props[:5])}" + ("..." if len(props) > 5 else ""))

    # Count storyboard images
    storyboard_count = 0
    if project.storyboard_images_dir.is_dir():
        storyboard_count = len([f for f in project.storyboard_images_dir.iterdir()
                                if f.is_file() and f.suffix.lower() in {'.jpg', '.jpeg', '.png', '.webp'}])
    lines.append(f"   Storyboard Images: {storyboard_count}")

    # Pipeline status
    lines.append("")
    lines.append("🔄 PIPELINE STATUS:")
    lines.append("-" * 40)

    pipeline_steps = [
        (project.script_dir / "pitch.md", "Step 0: Pitch"),
        (project.story_document_path, "Step 1: Story Document"),
        (project.beat_document_path, "Step 2: Beat Writer"),
        (project.script_dir / "SHOT_LIST.md", "Step 3: Shot List"),
        (project.storyboard_prompts_path, "Step 4: Storyboard Prompts"),
    ]

    for path, step_name in pipeline_steps:
        status = "✓ Complete" if path.exists() else "○ Not started"
        lines.append(f"   {step_name}: {status}")

    lines.append("")
    lines.append("=" * 60)
    lines.append("Use these paths when reading/writing files.")
    lines.append("All paths are RELATIVE to the project root.")
    lines.append("=" * 60)

    return "\n".join(lines)


class AssistantController:
    """Controller for the Prometheus Assistant with threading support."""
    
    def __init__(self, result_queue: queue.Queue):
        """Initialize the controller.
        
        Args:
            result_queue: Queue for sending results back to the UI thread
        """
        self.result_queue = result_queue
        self.executor = ThreadPoolExecutor(max_workers=1)  # Single thread for LLM
        
        self.project: Optional[ProjectConfig] = None
        self.assistant: Optional[GeminiAssistant] = None
        self.chat_history: Optional[ChatHistory] = None
        self._active_future: Optional[Future] = None
    
    def load_project(self, project: ProjectConfig) -> None:
        """Load a project and initialize the assistant.

        Args:
            project: Project configuration
        """
        self.project = project
        self.chat_history = ChatHistory(project.project_dir)

        # Initialize assistant (may fail if no API key)
        try:
            self.assistant = GeminiAssistant(project)

            # Generate and inject project context primer
            # This primes the assistant with key file locations before any conversation
            context_primer = generate_project_context_primer(project)
            self._inject_context_primer(context_primer)

            # Restore conversation history if available
            active_conv = self.chat_history.get_active()
            if active_conv:
                self._restore_conversation(active_conv)

            self._send_result("assistant_ready", {
                "success": True,
                "project": project.project_name,
                "has_history": len(self.chat_history.conversations) > 0
            })
        except Exception as e:
            self._send_result("assistant_ready", {
                "success": False,
                "error": str(e)
            })

    def _send_log(self, message: str) -> None:
        """Send a verbose log message to the UI."""
        self._send_result("assistant_log", {"message": message})

    def _send_task(self, task_id: str, name: str, status: str,
                   parent_id: str = None, description: str = "") -> None:
        """Send a task status update to the UI.

        Args:
            task_id: Unique identifier for the task
            name: Display name of the task
            status: Task status (PENDING, IN_PROGRESS, COMPLETE, FAILED)
            parent_id: Optional parent task ID for hierarchical tasks
            description: Optional task description
        """
        self._send_result("assistant_task", {
            "id": task_id,
            "name": name,
            "status": status,
            "parent_id": parent_id,
            "description": description
        })

    def _send_status(self, text: str) -> None:
        """Send a status label update to the UI."""
        self._send_result("assistant_status", {"text": text})

    def _send_reasoning(self, phase: str, content: str, confidence: float = 1.0,
                        details: dict = None) -> None:
        """Send a reasoning step to the UI for transparency display."""
        self._send_result("assistant_reasoning", {
            "phase": phase,
            "content": content,
            "confidence": confidence,
            "details": details or {}
        })

    def _send_tool_call(self, call_id: str, tool_name: str, args: dict,
                        status: str = "executing") -> None:
        """Send a tool call notification to the UI."""
        self._send_result("assistant_tool_call", {
            "call_id": call_id,
            "tool_name": tool_name,
            "args": args,
            "status": status
        })

    def _send_tool_result(self, call_id: str, status: str, result: dict = None,
                          error: str = None, duration_ms: int = None) -> None:
        """Send a tool call result to the UI."""
        self._send_result("assistant_tool_result", {
            "call_id": call_id,
            "status": status,
            "result": result,
            "error": error,
            "duration_ms": duration_ms
        })

    def _inject_context_primer(self, context_primer: str) -> None:
        """Inject project context primer into the assistant's conversation history.

        This is added as a hidden system-level exchange that primes the assistant
        with knowledge of the project structure before any user interaction.
        """
        if not self.assistant:
            return

        # Add as a "user" message that provides context, followed by acknowledgment
        primer_message = f"""[SYSTEM CONTEXT - Project Loaded]

{context_primer}

Please acknowledge you understand the project structure and are ready to help."""

        acknowledgment = """I understand the project structure. I can see:

• The input directories for characters, environments, props, and scripts
• The current pipeline status showing which steps are complete
• The output directories for generated storyboard images

I'm ready to help you with this project. What would you like to do?"""

        # Inject as conversation history (not saved to chat history file)
        self.assistant.conversation_history = [
            {
                "role": "user",
                "parts": [{"text": primer_message}]
            },
            {
                "role": "model",
                "parts": [{"text": acknowledgment}]
            }
        ]
    
    def _restore_conversation(self, conversation: Conversation) -> None:
        """Restore assistant conversation history from saved conversation.

        Preserves the context primer (first 2 messages) and appends saved history.
        """
        if not self.assistant:
            return

        # Keep the context primer (first 2 messages) if present
        primer_messages = []
        if len(self.assistant.conversation_history) >= 2:
            # Check if first message is the context primer
            first_msg = self.assistant.conversation_history[0]
            if first_msg.get("role") == "user":
                text = first_msg.get("parts", [{}])[0].get("text", "")
                if "[SYSTEM CONTEXT - Project Loaded]" in text:
                    primer_messages = self.assistant.conversation_history[:2]

        # Rebuild with primer + saved conversation
        self.assistant.conversation_history = primer_messages.copy()

        for msg in conversation.messages:
            role = "user" if msg.role == "user" else "model"
            self.assistant.conversation_history.append({
                "role": role,
                "parts": [{"text": msg.content}]
            })
    
    def send_message(self, message: str) -> None:
        """Send a message to the assistant in a background thread.

        Args:
            message: User message to send
        """
        if not self.assistant:
            self._send_result("chat", {
                "success": False,
                "error": "Assistant not initialized. Check API key."
            })
            return

        if self._active_future and not self._active_future.done():
            self._send_result("chat", {
                "success": False,
                "error": "Please wait for the current response."
            })
            return

        # Save user message to history
        if self.chat_history:
            self.chat_history.add_message("user", message)

        # Prime UI state for verbose reasoning
        self._send_log("🧭 Parsing request and setting up agent context...")
        self._send_task("intent", "Intent analysis", "IN_PROGRESS")
        self._send_task("context", "Context retrieval", "PENDING")
        self._send_task("omni", "Omni-Mind scan", "PENDING")
        self._send_task("llm", "Model response", "PENDING")
        self._send_status("Analyzing message...")

        # Submit to background thread
        self._active_future = self.executor.submit(self._chat_worker, message)
    
    def _chat_worker(self, message: str) -> None:
        """Background worker for chat requests."""
        try:
            augmented_message = message

            # Send intent reasoning step
            self._send_reasoning("intent", f"Analyzing user request: {message[:100]}...")

            # Context engine snapshot
            if self.assistant and self.assistant.has_context_engine():
                self._send_task("context", "Context retrieval", "IN_PROGRESS")
                snapshot = self.assistant.get_context_snapshot(message)
                if snapshot and snapshot.get("summary"):
                    self._send_log("📚 Context Engine found relevant files:")
                    self._send_log(snapshot["summary"])
                    self._send_reasoning("context", f"Found relevant context",
                                         details={"files": snapshot.get("files", [])})
                    augmented_message = f"{message}\n\n[Project Context]\n{snapshot['summary']}"
                self._send_task("context", "Context retrieval", "COMPLETE")

            # Omni-Mind quick signals
            if self.assistant and self.assistant.has_omni_mind():
                self._send_task("omni", "Omni-Mind scan", "IN_PROGRESS")
                signals = self.assistant.get_omni_signals(message)
                if signals:
                    self._send_log("🕸️ Omni-Mind related tags:")
                    self._send_log(signals)
                    self._send_reasoning("context", f"Omni-Mind found related tags",
                                         details={"signals": signals[:200]})
                    augmented_message = f"{augmented_message}\n\n[Omni-Mind Signals]\n{signals}"
                self._send_task("omni", "Omni-Mind scan", "COMPLETE")

            self._send_task("intent", "Intent analysis", "COMPLETE")
            self._send_task("llm", "Model response", "IN_PROGRESS")
            self._send_status("Working on response...")

            # Send planning reasoning step
            self._send_reasoning("planning", "Determining best approach and tools to use...")

            # Call the assistant
            response = self.assistant.chat(augmented_message)

            # Save assistant response to history
            if self.chat_history:
                self.chat_history.add_message("assistant", response)

            self._send_result("chat", {
                "success": True,
                "result": response
            })

            # Surface execution trace and reasoning summary
            if self.assistant:
                trace = self.assistant.get_last_trace()
                for item in trace:
                    self._send_log(f"• {item}")
                    # Also send as execution reasoning
                    if "Calling" in item or "Tool" in item:
                        self._send_reasoning("execution", item)

                summary = self.assistant.get_reasoning_summary()
                if summary.get("enabled"):
                    self._send_log(
                        f"💭 Reasoning steps: {summary.get('total_steps', 0)} | "
                        f"Confidence ~{summary.get('avg_confidence', 0):.2f}"
                    )
                    # Send reflection
                    self._send_reasoning("reflection",
                        f"Completed with {summary.get('total_steps', 0)} reasoning steps",
                        confidence=summary.get('avg_confidence', 1.0))

            self._send_task("llm", "Model response", "COMPLETE")
            self._send_status("Ready")

        except Exception as e:
            self._send_result("chat", {
                "success": False,
                "error": str(e)
            })
            self._send_task("llm", "Model response", "FAILED")
            self._send_reasoning("reflection", f"Error occurred: {str(e)}", confidence=0.0)
    
    def new_conversation(self) -> Conversation:
        """Start a new conversation.

        Clears conversation history but preserves the context primer.
        """
        if self.chat_history:
            conv = self.chat_history.new_conversation()

            # Re-inject context primer (clears history but keeps project context)
            if self.assistant and self.project:
                context_primer = generate_project_context_primer(self.project)
                self._inject_context_primer(context_primer)

            return conv
        return None
    
    def get_conversations(self) -> List[Dict[str, str]]:
        """Get list of conversations for display."""
        if self.chat_history:
            return self.chat_history.get_conversation_list()
        return []
    
    def switch_conversation(self, conversation_id: str) -> Optional[Conversation]:
        """Switch to a different conversation."""
        if not self.chat_history:
            return None
        
        conv = self.chat_history.set_active(conversation_id)
        if conv and self.assistant:
            self._restore_conversation(conv)
        return conv
    
    def get_active_conversation(self) -> Optional[Conversation]:
        """Get the currently active conversation."""
        if self.chat_history:
            return self.chat_history.get_active()
        return None
    
    def _send_result(self, callback_type: str, data: Dict[str, Any]) -> None:
        """Send a result to the UI thread via queue."""
        self.result_queue.put((callback_type, data))
    
    def shutdown(self) -> None:
        """Shutdown the controller and save state."""
        if self.chat_history:
            self.chat_history.save()
        self.executor.shutdown(wait=False)

