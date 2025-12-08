"""Chat History Model - Persistence for assistant conversations.

Stores chat history in JSON format at:
    projects/{project_name}/config/chat_history.json

Schema:
{
    "version": 1,
    "conversations": [...],
    "active_conversation_id": "..."
}
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid


@dataclass
class Message:
    """A single message in a conversation."""
    role: str  # "user" or "assistant"
    content: str
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> Message:
        return cls(
            role=data["role"],
            content=data["content"],
            timestamp=data.get("timestamp", datetime.now().isoformat())
        )


@dataclass
class Conversation:
    """A conversation containing multiple messages."""
    id: str = field(default_factory=lambda: f"conv_{datetime.now().strftime('%Y%m%d_%H%M%S')}")
    started: str = field(default_factory=lambda: datetime.now().isoformat())
    title: str = "New Conversation"
    messages: List[Message] = field(default_factory=list)
    
    def add_message(self, role: str, content: str) -> Message:
        """Add a message to the conversation."""
        msg = Message(role=role, content=content)
        self.messages.append(msg)
        
        # Auto-title from first user message
        if self.title == "New Conversation" and role == "user" and content:
            self.title = content[:50] + ("..." if len(content) > 50 else "")
        
        return msg
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "started": self.started,
            "title": self.title,
            "messages": [m.to_dict() for m in self.messages]
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> Conversation:
        return cls(
            id=data["id"],
            started=data.get("started", datetime.now().isoformat()),
            title=data.get("title", "Untitled"),
            messages=[Message.from_dict(m) for m in data.get("messages", [])]
        )
    
    def to_gemini_format(self) -> List[Dict[str, Any]]:
        """Convert to Gemini API conversation format."""
        return [
            {"role": m.role, "parts": [{"text": m.content}]}
            for m in self.messages
        ]


class ChatHistory:
    """Manages chat history persistence for a project."""
    
    VERSION = 1
    MAX_CONVERSATIONS = 50  # Limit to prevent file bloat
    
    def __init__(self, project_path: Path):
        """Initialize chat history for a project.
        
        Args:
            project_path: Path to the project root directory
        """
        self.project_path = Path(project_path)
        self.config_dir = self.project_path / "config"
        self.history_file = self.config_dir / "chat_history.json"
        
        self.conversations: List[Conversation] = []
        self.active_conversation_id: Optional[str] = None
        
        self._load()
    
    def _load(self) -> None:
        """Load chat history from disk."""
        if not self.history_file.exists():
            return
        
        try:
            with open(self.history_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            
            # Version check for future migrations
            version = data.get("version", 1)
            
            self.conversations = [
                Conversation.from_dict(c) 
                for c in data.get("conversations", [])
            ]
            self.active_conversation_id = data.get("active_conversation_id")
            
        except (json.JSONDecodeError, KeyError) as e:
            print(f"Warning: Could not load chat history: {e}")
            self.conversations = []
            self.active_conversation_id = None
    
    def save(self) -> None:
        """Save chat history to disk."""
        # Ensure config directory exists
        self.config_dir.mkdir(parents=True, exist_ok=True)
        
        # Trim old conversations if needed
        if len(self.conversations) > self.MAX_CONVERSATIONS:
            self.conversations = self.conversations[-self.MAX_CONVERSATIONS:]
        
        data = {
            "version": self.VERSION,
            "conversations": [c.to_dict() for c in self.conversations],
            "active_conversation_id": self.active_conversation_id
        }
        
        with open(self.history_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    
    def new_conversation(self) -> Conversation:
        """Create and activate a new conversation."""
        conv = Conversation()
        self.conversations.append(conv)
        self.active_conversation_id = conv.id
        self.save()
        return conv
    
    @property
    def active_conversation(self) -> Optional[Conversation]:
        """Get the currently active conversation."""
        if not self.active_conversation_id:
            return None
        for conv in self.conversations:
            if conv.id == self.active_conversation_id:
                return conv
        return None

    def get_active(self) -> Optional[Conversation]:
        """Get the currently active conversation (method alias for property)."""
        return self.active_conversation

    def get_or_create_active(self) -> Conversation:
        """Get active conversation or create a new one."""
        conv = self.active_conversation
        if conv is None:
            conv = self.new_conversation()
        return conv

    def set_active(self, conversation_id: str) -> Optional[Conversation]:
        """Set the active conversation by ID.

        Returns:
            The activated Conversation if found, None otherwise
        """
        for conv in self.conversations:
            if conv.id == conversation_id:
                self.active_conversation_id = conversation_id
                self.save()
                return conv
        return None

    def delete_conversation(self, conversation_id: str) -> bool:
        """Delete a conversation by ID.

        Returns:
            True if conversation was found and deleted
        """
        for i, conv in enumerate(self.conversations):
            if conv.id == conversation_id:
                del self.conversations[i]
                if self.active_conversation_id == conversation_id:
                    self.active_conversation_id = (
                        self.conversations[-1].id if self.conversations else None
                    )
                self.save()
                return True
        return False

    def add_message(self, role: str, content: str) -> Message:
        """Add a message to the active conversation.

        Creates a new conversation if none is active.
        """
        conv = self.get_or_create_active()
        msg = conv.add_message(role, content)
        self.save()
        return msg

    def get_conversation_list(self) -> List[Dict[str, str]]:
        """Get list of conversations for display.

        Returns:
            List of dicts with id, title, started, message_count
        """
        return [
            {
                "id": c.id,
                "title": c.title,
                "started": c.started,
                "message_count": len(c.messages)
            }
            for c in reversed(self.conversations)  # Most recent first
        ]

