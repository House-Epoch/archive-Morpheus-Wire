"""Higgsfield AI MCP Subscription Adapter for Morpheus Wire.

Enables Morpheus Wire to drive cinematic keyframe still generation and
video clip rendering directly through the user's Higgsfield AI Model Context
Protocol (MCP) subscription server (over stdio or SSE/HTTP) instead of
paying for third-party cloud API routes (Replicate or Higgsfield REST API).
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import os
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx

from pipeline.llm.local_cli_adapters import CONFIG_FILE, get_local_cli_manager

logger = logging.getLogger("morpheus.media.higgsfield_mcp")


@dataclass
class MCPConnectionStatus:
    enabled: bool
    provider: str = "higgsfield"
    transport: str = "stdio"  # "stdio" | "sse"
    command: str = "npx -y @higgsfield/mcp-server"
    endpoint: str = "http://localhost:3001/sse"
    connected: bool = False
    message: str = ""
    tools: List[str] = field(default_factory=list)
    image_tool: str = "generate_image"
    video_tool: str = "generate_video"
    latency_ms: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class HiggsfieldMCPAdapter:
    """Bridges Morpheus frame and video directors to Higgsfield MCP server."""

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.cli_mgr = get_local_cli_manager()
        self.config = config or self.cli_mgr.config.get("media_mcp", {})

    def reload_config(self) -> None:
        self.config = self.cli_mgr._load_config().get("media_mcp", {})

    def is_enabled(self) -> bool:
        return bool(self.config.get("enabled", False))

    def get_transport(self) -> str:
        return self.config.get("transport", "stdio").lower().strip()

    def get_command(self) -> str:
        return self.config.get("command", "npx -y @higgsfield/mcp-server").strip()

    def get_endpoint(self) -> str:
        return self.config.get("endpoint", "http://localhost:3001/sse").strip()

    def update_config(
        self,
        enabled: Optional[bool] = None,
        transport: Optional[str] = None,
        command: Optional[str] = None,
        endpoint: Optional[str] = None,
        image_tool: Optional[str] = None,
        video_tool: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Update and persist MCP configuration settings."""
        cfg = self.cli_mgr.config.setdefault("media_mcp", {})
        if enabled is not None:
            cfg["enabled"] = bool(enabled)
        if transport is not None:
            cfg["transport"] = transport
        if command is not None:
            cfg["command"] = command
        if endpoint is not None:
            cfg["endpoint"] = endpoint
        if image_tool is not None:
            cfg["image_tool"] = image_tool
        if video_tool is not None:
            cfg["video_tool"] = video_tool

        self.cli_mgr.save_config()
        self.config = cfg
        return self.config

    def test_connection(self) -> MCPConnectionStatus:
        """Probe the configured MCP server and discover media generation tools."""
        self.reload_config()
        transport = self.get_transport()
        command = self.get_command()
        endpoint = self.get_endpoint()
        enabled = self.is_enabled()
        img_tool = self.config.get("image_tool", "generate_image")
        vid_tool = self.config.get("video_tool", "generate_video")

        status = MCPConnectionStatus(
            enabled=enabled,
            transport=transport,
            command=command,
            endpoint=endpoint,
            image_tool=img_tool,
            video_tool=vid_tool,
        )

        t0 = time.time()
        try:
            if transport == "stdio":
                connected, msg, tools = self._test_stdio(command)
            else:
                connected, msg, tools = self._test_sse(endpoint)

            latency = round((time.time() - t0) * 1000, 1)
            status.connected = connected
            status.message = msg
            status.tools = tools
            status.latency_ms = latency

            # Auto-detect tools if known aliases are present
            for t in tools:
                tl = t.lower()
                if any(k in tl for k in ["image", "still", "frame", "text_to_image"]):
                    status.image_tool = t
                if any(k in tl for k in ["video", "clip", "motion", "seedance", "animate"]):
                    status.video_tool = t

        except Exception as exc:
            status.connected = False
            status.message = f"MCP probe failed: {exc}"

        return status

    def _test_stdio(self, command: str) -> Tuple[bool, str, List[str]]:
        """Run stdio JSON-RPC handshake with child process."""
        if not command:
            return False, "No stdio command specified", []

        try:
            proc = subprocess.Popen(
                command,
                shell=True,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
        except Exception as exc:
            return False, f"Failed to spawn MCP server command: {exc}", []

        try:
            init_req = {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "morpheus-wire", "version": "1.0.0"},
                },
            }
            if proc.stdin is None or proc.stdout is None:
                return False, "Process pipes not available", []

            proc.stdin.write(json.dumps(init_req) + "\n")
            proc.stdin.flush()

            line = proc.stdout.readline()
            if not line:
                stderr = proc.stderr.read() if proc.stderr else ""
                return False, f"Server exited with no response. Stderr: {stderr[:150]}", []

            init_resp = json.loads(line)
            if "error" in init_resp:
                return False, f"Initialize error: {init_resp['error']}", []

            # Call tools/list
            tools_req = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
            proc.stdin.write(json.dumps(tools_req) + "\n")
            proc.stdin.flush()

            tools_line = proc.stdout.readline()
            tools_resp = json.loads(tools_line)
            tools_list = [t.get("name", "") for t in tools_resp.get("result", {}).get("tools", [])]

            return True, f"MCP stdio server online. Discovered {len(tools_list)} tools.", tools_list

        except Exception as exc:
            return False, f"JSON-RPC communication error: {exc}", []
        finally:
            try:
                proc.terminate()
            except Exception:
                pass

    def _test_sse(self, endpoint: str) -> Tuple[bool, str, List[str]]:
        """Test HTTP/SSE MCP endpoint."""
        if not endpoint:
            return False, "No SSE/HTTP endpoint specified", []

        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.get(endpoint)
                if resp.status_code in [200, 307, 308]:
                    return True, f"Endpoint reachable ({resp.status_code})", ["generate_image", "generate_video"]
                return False, f"Endpoint returned status {resp.status_code}", []
        except Exception as exc:
            return False, f"Connection error: {exc}", []

    async def generate_frame(
        self,
        prompt: str,
        aspect_ratio: str = "16:9",
        references: Optional[List[Path]] = None,
        output_path: Optional[Path] = None,
    ) -> Path:
        """Generate a cinematic still using Higgsfield MCP."""
        if not self.is_enabled():
            raise RuntimeError("Higgsfield MCP is not enabled in configuration.")

        if output_path is None:
            raise ValueError("output_path must be specified.")

        output_path = Path(output_path).resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)

        tool_name = self.config.get("image_tool", "generate_image")
        ref_b64s = []
        if references:
            for r in references:
                if r.is_file() and r.stat().st_size > 0:
                    try:
                        b64 = base64.b64encode(r.read_bytes()).decode("utf-8")
                        mime = "image/jpeg" if r.suffix.lower() in [".jpg", ".jpeg"] else "image/png"
                        ref_b64s.append(f"data:{mime};base64,{b64}")
                    except Exception:
                        pass

        args = {
            "prompt": prompt,
            "aspect_ratio": aspect_ratio,
            "reference_images": ref_b64s,
        }

        result = await self._call_tool(tool_name, args)
        await self._save_media_result(result, output_path, is_video=False)
        return output_path

    async def generate_video_clip(
        self,
        prompt: str,
        frame_image_path: Path,
        references: Optional[List[Path]] = None,
        suggested_duration: float = 5.0,
        media_style: str = "live_clear",
        output_path: Optional[Path] = None,
    ) -> Path:
        """Generate a video clip from keyframe still using Higgsfield MCP (Seedance 2.5)."""
        if not self.is_enabled():
            raise RuntimeError("Higgsfield MCP is not enabled in configuration.")

        if output_path is None:
            raise ValueError("output_path must be specified.")

        output_path = Path(output_path).resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)

        tool_name = self.config.get("video_tool", "generate_video")

        frame_b64 = ""
        if frame_image_path.is_file():
            b64 = base64.b64encode(frame_image_path.read_bytes()).decode("utf-8")
            mime = "image/jpeg" if frame_image_path.suffix.lower() in [".jpg", ".jpeg"] else "image/png"
            frame_b64 = f"data:{mime};base64,{b64}"

        args = {
            "prompt": prompt,
            "image": frame_b64,
            "image_path": str(frame_image_path),
            "duration": suggested_duration,
            "style": media_style,
        }

        result = await self._call_tool(tool_name, args)
        await self._save_media_result(result, output_path, is_video=True)
        return output_path

    async def _call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Any:
        """Call a tool on the configured MCP server."""
        transport = self.get_transport()
        timeout = float(self.config.get("timeout_seconds", 300))

        if transport == "stdio":
            return await self._call_tool_stdio(tool_name, arguments, timeout)
        else:
            return await self._call_tool_sse(tool_name, arguments, timeout)

    async def _call_tool_stdio(self, tool_name: str, arguments: Dict[str, Any], timeout: float) -> Any:
        command = self.get_command()
        loop = asyncio.get_running_loop()

        def _run_rpc():
            proc = subprocess.Popen(
                command,
                shell=True,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            try:
                # 1. Initialize
                init_req = {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {"name": "morpheus-wire", "version": "1.0.0"},
                    },
                }
                proc.stdin.write(json.dumps(init_req) + "\n")
                proc.stdin.flush()
                proc.stdout.readline()

                # 2. Call tool
                call_req = {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": tool_name, "arguments": arguments},
                }
                proc.stdin.write(json.dumps(call_req) + "\n")
                proc.stdin.flush()

                resp_line = proc.stdout.readline()
                if not resp_line:
                    stderr = proc.stderr.read() if proc.stderr else ""
                    raise RuntimeError(f"MCP server exited without output. Stderr: {stderr}")

                data = json.loads(resp_line)
                if "error" in data:
                    raise RuntimeError(f"MCP Tool error: {data['error']}")
                return data.get("result", {})
            finally:
                try:
                    proc.terminate()
                except Exception:
                    pass

        return await asyncio.wait_for(loop.run_in_executor(None, _run_rpc), timeout=timeout)

    async def _call_tool_sse(self, tool_name: str, arguments: Dict[str, Any], timeout: float) -> Any:
        endpoint = self.get_endpoint()
        call_req = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        }
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(endpoint, json=call_req)
            resp.raise_for_status()
            data = resp.json()
            if "error" in data:
                raise RuntimeError(f"MCP Tool error: {data['error']}")
            return data.get("result", {})

    async def _save_media_result(self, result: Any, target_path: Path, is_video: bool = False) -> None:
        """Decode or download generated media from MCP result to target file."""
        if not result:
            raise RuntimeError("Empty response received from MCP media tool.")

        # Check content array in standard MCP format: {"content": [{"type": "image", "data": "..."}, ...]}
        content = result.get("content", [])
        if isinstance(content, list) and content:
            item = content[0]
            # Base64 data
            if item.get("type") in ["image", "resource", "blob"] and "data" in item:
                raw_bytes = base64.b64decode(item["data"])
                target_path.write_bytes(raw_bytes)
                return

            # Text that may be a file path, data URI, or URL
            text_val = item.get("text", "").strip()
            if text_val:
                if text_val.startswith("data:"):
                    # Extract base64
                    comma_idx = text_val.find(",")
                    if comma_idx != -1:
                        raw_bytes = base64.b64decode(text_val[comma_idx + 1 :])
                        target_path.write_bytes(raw_bytes)
                        return

                if text_val.startswith("http://") or text_val.startswith("https://"):
                    async with httpx.AsyncClient(timeout=60.0) as client:
                        resp = await client.get(text_val)
                        resp.raise_for_status()
                        target_path.write_bytes(resp.content)
                        return

                # Local file path
                cand = Path(text_val)
                if cand.is_file():
                    shutil.copyfile(cand, target_path)
                    return

        # Check top-level keys like "image_path", "video_path", "url"
        url = result.get("url") or result.get("video_url") or result.get("image_url")
        if url and (url.startswith("http://") or url.startswith("https://")):
            async with httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                target_path.write_bytes(resp.content)
                return

        path_val = result.get("path") or result.get("image_path") or result.get("video_path")
        if path_val and Path(path_val).is_file():
            shutil.copyfile(Path(path_val), target_path)
            return

        raise RuntimeError(f"Could not extract generated media from MCP result: {str(result)[:200]}")


_global_mcp_adapter: Optional[HiggsfieldMCPAdapter] = None


def get_higgsfield_mcp_adapter() -> HiggsfieldMCPAdapter:
    global _global_mcp_adapter
    if _global_mcp_adapter is None:
        _global_mcp_adapter = HiggsfieldMCPAdapter()
    return _global_mcp_adapter
