#!/usr/bin/env python3
"""Prometheus Writer (PW) - Agentic Story Development Loop.

This script orchestrates the three-authority narrative development process
using the consolidated PROMETHEUS_WRITER_MASTER.md system prompt:

- Logos Authority (LA): Structure, plot architecture, scene sequence
- Ethos Authority (EA): Character voices, wounds, arcs, dialogue
- Pathos Authority (PA): Sensory immersion, tension, emotional impact

The loop continues until all three authorities reach homeostasis (80/100+).

Activation: Init PW

Usage:
    python prometheus_writer.py <project_name>
    python prometheus_writer.py <project_name> --api claude  # Use Claude API
    python prometheus_writer.py <project_name> --api gemini  # Use Gemini API
    python prometheus_writer.py <project_name> --manual  # Generate prompts for manual use

NOTE: LEGACY IMPLEMENTATION
    This module is an older experimental implementation of Prometheus Writer.
    It has been superseded by prometheus_writer.py and the Prometheus UI pipeline
    (scripts/prometheus_ui.py) and is not invoked by modern launchers.
    It is kept only for archival/reference use.
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib import request, error

# Add scripts directory to path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from project_config import ProjectConfig, find_workspace_root


# ============================================================================
#  DATA STRUCTURES
# ============================================================================

@dataclass
class AuthorityResponse:
    """Response from an authority pass."""
    authority: str  # LA, EA, PA
    iteration: int
    rank: int
    previous_rank: int
    delta: int
    status: str  # CONTINUE or SATISFIED
    analysis: str
    expanded_content: str
    notes: str
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class LoopState:
    """Current state of the Prometheus Writer loop."""
    iteration: int = 0
    pitch_content: str = ""
    script_content: str = ""
    notes_log: List[Dict] = field(default_factory=list)
    la_rank: int = 0
    ea_rank: int = 0
    pa_rank: int = 0
    la_satisfied: bool = False
    ea_satisfied: bool = False
    pa_satisfied: bool = False

    @property
    def homeostasis_reached(self) -> bool:
        """Check if all authorities are satisfied with 80+ rank."""
        return (self.la_satisfied and self.ea_satisfied and self.pa_satisfied and
                self.la_rank >= 80 and self.ea_rank >= 80 and self.pa_rank >= 80)

    @property
    def average_rank(self) -> float:
        """Average rank across all authorities."""
        return (self.la_rank + self.ea_rank + self.pa_rank) / 3


# ============================================================================
#  PROMPT LOADING
# ============================================================================

def load_master_prompt() -> str:
    """Load the consolidated Prometheus Writer master prompt."""
    workspace = find_workspace_root()
    master_path = workspace / "Master_Script_Agent_Prompts" / "PROMETHEUS_WRITER_MASTER.md"

    if not master_path.exists():
        raise FileNotFoundError(f"Master prompt not found: {master_path}")

    return master_path.read_text(encoding="utf-8")


def extract_authority_section(master_prompt: str, authority: str) -> str:
    """Extract the relevant authority section from the master prompt.

    The master prompt contains all three authorities. This extracts the
    specific section needed for each pass, plus the common framework.
    """
    authority_names = {
        "LA": "LOGOS",
        "EA": "ETHOS",
        "PA": "PATHOS"
    }

    if authority not in authority_names:
        raise ValueError(f"Unknown authority: {authority}")

    auth_name = authority_names[authority]

    # Build a focused prompt for this authority pass
    # Include: System identity, Socratic foundation, specific authority section, workflow, evaluation

    lines = master_prompt.split('\n')

    # Extract key sections
    sections = {
        'header': [],
        'socratic': [],
        'authority': [],
        'workflow': [],
        'evaluation': []
    }

    current_section = 'header'
    in_target_authority = False

    for line in lines:
        # Track which major section we're in
        if '# PART 1: THE SOCRATIC FOUNDATION' in line:
            current_section = 'socratic'
        elif '# PART 2: THE THREE-AUTHORITY SYSTEM' in line:
            current_section = 'authority_intro'
        elif f'## 2.2 LOGOS AUTHORITY' in line:
            current_section = 'logos'
            in_target_authority = (authority == 'LA')
        elif f'## 2.3 ETHOS AUTHORITY' in line:
            current_section = 'ethos'
            in_target_authority = (authority == 'EA')
        elif f'## 2.4 PATHOS AUTHORITY' in line:
            current_section = 'pathos'
            in_target_authority = (authority == 'PA')
        elif '# PART 3: THE COMPLETE WORKFLOW' in line:
            current_section = 'workflow'
            in_target_authority = False
        elif '# PART 4: QUALITY EVALUATION' in line:
            current_section = 'evaluation'
        elif '# PART 5:' in line or '# PART 6:' in line or '# PART 7:' in line:
            current_section = 'other'

        # Collect relevant sections
        if current_section == 'header':
            sections['header'].append(line)
        elif current_section == 'socratic':
            sections['socratic'].append(line)
        elif current_section == 'authority_intro':
            sections['authority'].append(line)
        elif in_target_authority:
            sections['authority'].append(line)
        elif current_section == 'workflow':
            sections['workflow'].append(line)
        elif current_section == 'evaluation':
            sections['evaluation'].append(line)

    # Combine into focused prompt
    focused_prompt = '\n'.join(sections['header'])
    focused_prompt += '\n\n' + '\n'.join(sections['socratic'][:50])  # First part of Socratic
    focused_prompt += '\n\n---\n\n## YOUR CURRENT AUTHORITY: ' + auth_name + '\n\n'
    focused_prompt += '\n'.join(sections['authority'])
    focused_prompt += '\n\n' + '\n'.join(sections['evaluation'])

    return focused_prompt


def load_rank_instruction() -> str:
    """Load the ranking instruction prompt."""
    workspace = find_workspace_root()
    rank_path = workspace / "Master_Script_Agent_Prompts" / "RANK_PROMPT_INSTRUCTION.md"

    if not rank_path.exists():
        raise FileNotFoundError(f"Rank instruction not found: {rank_path}")

    return rank_path.read_text(encoding="utf-8")


# ============================================================================
#  API CLIENTS
# ============================================================================

def call_gemini_api(prompt: str, api_key: str) -> str:
    """Call Gemini API for text generation using unified client."""
    try:
        from api_clients import GeminiClient

        client = GeminiClient(api_key, timeout=120)
        response = client.generate_text(prompt, temperature=0.7, max_tokens=8192)
        return response.text

    except ImportError:
        # Fallback to direct API call
        url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"

        body = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.7,
                "maxOutputTokens": 8192
            }
        }

        headers = {
            "Content-Type": "application/json",
            "x-goog-api-key": api_key
        }

        data = json.dumps(body).encode("utf-8")
        req = request.Request(url, data=data, headers=headers, method="POST")

        try:
            with request.urlopen(req, timeout=120) as resp:
                result = json.loads(resp.read().decode("utf-8"))

            candidates = result.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                if parts:
                    return parts[0].get("text", "")
            return ""
        except error.HTTPError as e:
            msg = e.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"Gemini API error {e.code}: {msg}")


def call_claude_api(prompt: str, api_key: str) -> str:
    """Call Claude API for text generation using unified client."""
    import time
    start_time = time.time()
    print(f"[API] Calling Claude API...")

    try:
        from api_clients import AnthropicClient

        client = AnthropicClient(api_key, timeout=None)  # No timeout
        response = client.generate_text(prompt, max_tokens=8192)

        elapsed = time.time() - start_time
        print(f"[API] Claude response received in {elapsed:.1f}s")
        return response.text

    except ImportError:
        # Fallback to direct API call
        url = "https://api.anthropic.com/v1/messages"

        body = {
            "model": "claude-sonnet-4-5-20250929",  # Updated to Sonnet 4.5
            "max_tokens": 8192,
            "messages": [{"role": "user", "content": prompt}]
        }

        headers = {
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01"
        }

        data = json.dumps(body).encode("utf-8")
        req = request.Request(url, data=data, headers=headers, method="POST")

        try:
            with request.urlopen(req, timeout=120) as resp:
                result = json.loads(resp.read().decode("utf-8"))

            content = result.get("content", [])
            if content:
                return content[0].get("text", "")
            return ""
        except error.HTTPError as e:
            msg = e.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"Claude API error {e.code}: {msg}")


# ============================================================================
#  RESPONSE PARSING
# ============================================================================

def parse_authority_response(response: str, authority: str, iteration: int,
                             previous_rank: int) -> AuthorityResponse:
    """Parse the authority response to extract rank, status, and expanded content."""

    # Extract rank
    rank_match = re.search(r'<RANK>(\d+)</RANK>', response)
    rank = int(rank_match.group(1)) if rank_match else 0

    # Extract status
    status_match = re.search(r'<STATUS>(CONTINUE|SATISFIED)</STATUS>', response)
    status = status_match.group(1) if status_match else "CONTINUE"

    # Extract iteration if present
    iter_match = re.search(r'<ITERATION>(\d+)</ITERATION>', response)
    resp_iteration = int(iter_match.group(1)) if iter_match else iteration

    # Extract expanded content - this is the actual story written by the authority
    expanded_content = ""
    content_match = re.search(
        r'<EXPANDED_CONTENT>\s*(.*?)\s*</EXPANDED_CONTENT>',
        response,
        re.DOTALL
    )
    if content_match:
        expanded_content = content_match.group(1).strip()

    # Extract analysis section if present
    analysis = response
    analysis_match = re.search(
        r'<ANALYSIS>\s*(.*?)\s*</ANALYSIS>',
        response,
        re.DOTALL
    )
    if analysis_match:
        analysis = analysis_match.group(1).strip()

    delta = rank - previous_rank

    return AuthorityResponse(
        authority=authority,
        iteration=resp_iteration,
        rank=rank,
        previous_rank=previous_rank,
        delta=delta,
        status=status,
        analysis=analysis,
        expanded_content=expanded_content,
        notes=""
    )


# ============================================================================
#  PROMETHEUS WRITER CORE
# ============================================================================

class PrometheusWriter:
    """Orchestrates the three-authority narrative development loop."""

    def __init__(self, project: ProjectConfig, api_mode: str = "gemini"):
        self.project = project
        self.api_mode = api_mode
        self.state = LoopState()
        self.max_iterations = 10

        # Paths
        self.pitch_path = project.script_dir / "pitch.md"
        self.script_path = project.script_dir / "STORY_DOCUMENT.md"
        self.notes_path = project.script_dir / "pw_notes.json"
        self.log_path = project.logs_dir / "prometheus_writer.log"

        # Load master prompt and extract authority sections
        self.master_prompt = load_master_prompt()
        self.la_prompt = extract_authority_section(self.master_prompt, "LA")
        self.ea_prompt = extract_authority_section(self.master_prompt, "EA")
        self.pa_prompt = extract_authority_section(self.master_prompt, "PA")
        self.rank_instruction = load_rank_instruction()

    def load_pitch(self) -> str:
        """Load the current pitch content."""
        if self.pitch_path.exists():
            return self.pitch_path.read_text(encoding="utf-8")
        return ""

    def save_script(self, content: str):
        """Save the current script state."""
        self.script_path.write_text(content, encoding="utf-8")

    def save_notes(self):
        """Save the notes log."""
        with self.notes_path.open("w", encoding="utf-8") as f:
            json.dump(self.state.notes_log, f, indent=2)

    def log(self, message: str):
        """Log a message."""
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        log_line = f"[{timestamp}] {message}\n"
        print(log_line.strip())

        self.project.logs_dir.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(log_line)

    def build_authority_prompt(self, authority: str, include_rank: bool = True) -> str:
        """Build the full prompt for an authority pass."""

        # Get base prompt
        if authority == "LA":
            base_prompt = self.la_prompt
        elif authority == "EA":
            base_prompt = self.ea_prompt
        else:
            base_prompt = self.pa_prompt

        # Build context
        context = f"""
## CURRENT CONTENT STATE

### Pitch/Script Content:
```
{self.state.script_content or self.state.pitch_content}
```

### Previous Notes:
{json.dumps(self.state.notes_log[-3:] if self.state.notes_log else [], indent=2)}

### Current Iteration: {self.state.iteration}
### Current Ranks: LA={self.state.la_rank}, EA={self.state.ea_rank}, PA={self.state.pa_rank}
"""

        # Combine
        full_prompt = f"{base_prompt}\n\n---\n\n{context}"

        if include_rank and self.state.iteration > 0:
            full_prompt += f"\n\n---\n\n{self.rank_instruction}"

        return full_prompt

    def call_api(self, prompt: str) -> str:
        """Call the configured API."""
        api_key = self.project.get_api_key()

        if self.api_mode == "claude":
            claude_key = os.getenv("ANTHROPIC_API_KEY") or os.getenv("CLAUDE_API_KEY")
            if not claude_key:
                raise RuntimeError("ANTHROPIC_API_KEY or CLAUDE_API_KEY not set")
            return call_claude_api(prompt, claude_key)
        else:
            return call_gemini_api(prompt, api_key)

    def run_authority_pass(self, authority: str) -> AuthorityResponse:
        """Run a single authority pass."""
        self.log(f"Running {authority} pass (iteration {self.state.iteration})")

        # Get previous rank
        if authority == "LA":
            prev_rank = self.state.la_rank
        elif authority == "EA":
            prev_rank = self.state.ea_rank
        else:
            prev_rank = self.state.pa_rank

        # Build and send prompt
        prompt = self.build_authority_prompt(authority)

        if self.api_mode == "manual":
            # Save prompt for manual use
            prompt_path = self.project.script_dir / f"pw_prompt_{authority}_{self.state.iteration}.md"
            prompt_path.write_text(prompt, encoding="utf-8")
            self.log(f"Saved prompt to {prompt_path}")

            # Wait for response file
            response_path = self.project.script_dir / f"pw_response_{authority}_{self.state.iteration}.md"
            self.log(f"Waiting for response at {response_path}")
            return AuthorityResponse(
                authority=authority,
                iteration=self.state.iteration,
                rank=0,
                previous_rank=prev_rank,
                delta=0,
                status="CONTINUE",
                analysis="Manual mode - awaiting response",
                expanded_content="",
                notes=""
            )

        # Call API
        response_text = self.call_api(prompt)

        # Parse response
        response = parse_authority_response(
            response_text, authority, self.state.iteration, prev_rank
        )

        # Update state
        if authority == "LA":
            self.state.la_rank = response.rank
            self.state.la_satisfied = response.status == "SATISFIED"
        elif authority == "EA":
            self.state.ea_rank = response.rank
            self.state.ea_satisfied = response.status == "SATISFIED"
        else:
            self.state.pa_rank = response.rank
            self.state.pa_satisfied = response.status == "SATISFIED"

        # Log notes
        self.state.notes_log.append({
            "authority": authority,
            "iteration": self.state.iteration,
            "rank": response.rank,
            "status": response.status,
            "timestamp": response.timestamp
        })

        self.log(f"{authority} complete: rank={response.rank}, status={response.status}")

        return response

    def _create_pitch_template(self) -> str:
        """Create a default pitch template."""
        return f"""# {self.project.project_name} - Pitch

## Logline
[One sentence that captures the essence of your story]

## Synopsis
[2-3 paragraphs describing the story, characters, and key events]

## Characters
- **[Character Name]**: [Brief description]

## Setting
[Describe the world, time period, and atmosphere]

## Themes
- [Theme 1]
- [Theme 2]

## Visual Style
[Describe the intended visual style, mood, and aesthetic]

---
*Edit this file to develop your story pitch*
"""

    def run_loop(self) -> bool:
        """Run the full Prometheus Writer loop."""
        self.log("=" * 60)
        self.log("PROMETHEUS WRITER - Starting Development Loop")
        self.log("=" * 60)

        # Create pitch file if it doesn't exist
        if not self.pitch_path.exists():
            self.log("No pitch.md found. Creating template...")
            self.pitch_path.parent.mkdir(parents=True, exist_ok=True)
            self.pitch_path.write_text(self._create_pitch_template(), encoding="utf-8")
            self.log(f"Created pitch template at: {self.pitch_path}")
            self.log("Please edit the pitch file and run again.")
            return False

        # Load initial content
        self.state.pitch_content = self.load_pitch()
        if not self.state.pitch_content.strip():
            self.log("ERROR: pitch.md is empty. Please add content to the pitch file.")
            return False

        self.state.script_content = self.state.pitch_content

        while not self.state.homeostasis_reached and self.state.iteration < self.max_iterations:
            self.state.iteration += 1
            self.log(f"\n--- ITERATION {self.state.iteration} ---")

            # Run each authority in sequence
            la_response = self.run_authority_pass("LA")
            if la_response.expanded_content:
                self.state.script_content = la_response.expanded_content

            ea_response = self.run_authority_pass("EA")
            if ea_response.expanded_content:
                self.state.script_content = ea_response.expanded_content

            pa_response = self.run_authority_pass("PA")
            if pa_response.expanded_content:
                self.state.script_content = pa_response.expanded_content

            # Save progress
            self.save_script(self.state.script_content)
            self.save_notes()

            # Report status
            self.log(f"Iteration {self.state.iteration} complete:")
            self.log(f"  LA: {self.state.la_rank}/100 ({'✓' if self.state.la_satisfied else '○'})")
            self.log(f"  EA: {self.state.ea_rank}/100 ({'✓' if self.state.ea_satisfied else '○'})")
            self.log(f"  PA: {self.state.pa_rank}/100 ({'✓' if self.state.pa_satisfied else '○'})")
            self.log(f"  Average: {self.state.average_rank:.1f}/100")

        if self.state.homeostasis_reached:
            self.log("\n" + "=" * 60)
            self.log("HOMEOSTASIS REACHED - Script development complete!")
            self.log("=" * 60)
            return True
        else:
            self.log("\n" + "=" * 60)
            self.log(f"Max iterations ({self.max_iterations}) reached without homeostasis")
            self.log("=" * 60)
            return False


# ============================================================================
#  CLI ENTRY POINT
# ============================================================================

def main():
    import argparse

    parser = argparse.ArgumentParser(description="Prometheus Writer - Agentic Story Development")
    parser.add_argument("project", help="Project name")
    parser.add_argument("--api", choices=["gemini", "claude", "manual"], default="gemini",
                        help="API to use: gemini, claude, or manual (generates prompts)")
    parser.add_argument("--max-iterations", type=int, default=10,
                        help="Maximum loop iterations")

    args = parser.parse_args()

    try:
        config = ProjectConfig(args.project)
    except ValueError as e:
        print(f"Error: {e}")
        sys.exit(1)

    writer = PrometheusWriter(config, api_mode=args.api)
    writer.max_iterations = args.max_iterations

    success = writer.run_loop()
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()

