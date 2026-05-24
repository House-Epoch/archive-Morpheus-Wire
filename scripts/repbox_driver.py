"""Crash-resilient REP-Box driver for the dev-Railway UI walkthrough.

Why this exists
---------------
REP-Box's Chromium tab dies under sustained Page.evaluate scripting
("Page.evaluate: Target crashed"). Multi-step UI walks against the
deployed studio routinely lost progress mid-test, and the auth
re-bootstrap is enough boilerplate that I kept rebuilding it inline.

This module exposes a `Driver` that:
  * Owns a browser session id (creates if missing, recreates on crash)
  * Auto-runs the dev-URL sign-in flow on every (re)create
  * Wraps `evaluate` / `click` / `navigate` with crash detection +
    one-shot recovery (recreate session, re-auth, replay the last
    navigate, retry the action)
  * Logs every action + result to /tmp/repbox_walk_log.jsonl so
    debriefs survive even when the browser doesn't

Usage
-----
    drv = Driver(name="walkthrough", target="https://web-dev-7e7d.up.railway.app")
    drv.boot()
    drv.navigate("/")
    drv.click('[data-testid=project-card-transferpoint_1777694895192]')
    state = drv.evaluate("document.title")
    drv.close()

Env / settings
--------------
  * REP-Box URL read from REPBOX_URL, defaulting to http://localhost:8000.
  * Auth creds read from ~/.claude/.env via standard naming
    (MORPHEUSWIRE_DEV_USER_EMAIL / MORPHEUSWIRE_DEV_USER_PASSWORD).
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

SANDBOX = os.environ.get("REPBOX_URL", "http://localhost:8000").rstrip("/")
LOG_PATH = Path("/tmp/repbox_walk_log.jsonl")


def _env(key: str) -> str:
    """Read a key from ~/.claude/.env (matches the project convention)."""
    p = Path.home() / ".claude" / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.startswith(f"{key}="):
                return line[len(key) + 1:].strip()
    return os.environ.get(key, "")


def _log(event: str, **fields) -> None:
    """One-line JSON event to /tmp/repbox_walk_log.jsonl. Cheap, append-only,
    survives every browser crash so the post-mortem is reconstructible."""
    payload = {"ts": time.time(), "event": event, **fields}
    with LOG_PATH.open("a") as f:
        f.write(json.dumps(payload) + "\n")


@dataclass
class Driver:
    name: str
    target: str  # base URL (no trailing slash)
    viewport_width: int = 1440
    viewport_height: int = 900
    session_id: str | None = None
    last_path: str = "/"
    auth_email: str = field(default_factory=lambda: _env("MORPHEUSWIRE_DEV_USER_EMAIL"))
    auth_pass: str = field(default_factory=lambda: _env("MORPHEUSWIRE_DEV_USER_PASSWORD"))

    # ─── transport ────────────────────────────────────────────────────────

    def _post(self, path: str, payload: dict, timeout: int = 30) -> dict:
        body = json.dumps(payload).encode()
        req = urllib.request.Request(
            f"{SANDBOX}{path}",
            data=body,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            body = e.read().decode()[:200]
            return {"http_error": e.code, "detail": body}

    def _delete(self, path: str) -> dict:
        req = urllib.request.Request(f"{SANDBOX}{path}", method="DELETE")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return json.loads(r.read())
        except Exception:
            return {}

    # ─── session lifecycle ────────────────────────────────────────────────

    def boot(self) -> None:
        """Create a fresh session + auth + land on /. Idempotent — calling
        on an already-booted Driver tears down + reboots."""
        if self.session_id:
            self._delete(f"/browser/sessions/{self.session_id}")
            self.session_id = None
        resp = self._post("/browser/sessions", {
            "name": self.name,
            "viewport_width": self.viewport_width,
            "viewport_height": self.viewport_height,
        })
        sid = (resp.get("session") or {}).get("session_id")
        if not sid:
            raise RuntimeError(f"REP-Box session create failed: {resp}")
        self.session_id = sid
        _log("session_created", sid=sid, name=self.name)
        self._navigate_raw(f"{self.target}/#access-form")
        self._auth()

    def close(self) -> None:
        if self.session_id:
            self._delete(f"/browser/sessions/{self.session_id}")
            _log("session_closed", sid=self.session_id)
            self.session_id = None

    # ─── auth flow ────────────────────────────────────────────────────────

    def _auth(self) -> None:
        if not self.auth_email or not self.auth_pass:
            raise RuntimeError("MORPHEUSWIRE_DEV_USER_EMAIL/PASSWORD not set in ~/.claude/.env")
        # Email step
        self._evaluate_raw(
            "(function(){"
            "var i=document.querySelector('input[type=\"email\"]');"
            "var s=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;"
            f"s.call(i,{json.dumps(self.auth_email)});"
            "i.dispatchEvent(new Event('input',{bubbles:true}));"
            "return 'ok';"
            "})()"
        )
        time.sleep(0.5)
        self._click_raw("main > section:nth-of-type(5) > div > form > button")
        time.sleep(2)
        # Password step
        self._evaluate_raw(
            "(function(){"
            "var p=document.querySelector('input[type=\"password\"]');"
            "var s=Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;"
            f"s.call(p,{json.dumps(self.auth_pass)});"
            "p.dispatchEvent(new Event('input',{bubbles:true}));"
            "return 'ok';"
            "})()"
        )
        self._click_raw("section:nth-of-type(5) > div > div:nth-of-type(2) > form > button")
        time.sleep(7)
        _log("authed", email=self.auth_email)

    # ─── raw verbs (no recovery) ──────────────────────────────────────────

    def _evaluate_raw(self, script: str) -> dict:
        return self._post(
            f"/browser/sessions/{self.session_id}/action",
            {"action": "evaluate", "script": script},
        )

    def _click_raw(self, selector: str) -> dict:
        return self._post(
            f"/browser/sessions/{self.session_id}/action",
            {"action": "click", "selector": selector},
        )

    def _navigate_raw(self, url: str, wait_until: str = "networkidle") -> dict:
        self.last_path = url[len(self.target):] if url.startswith(self.target) else url
        return self._post(
            f"/browser/sessions/{self.session_id}/navigate",
            {"url": url, "wait_until": wait_until},
            timeout=45,
        )

    # ─── crash detection + recovery wrappers ──────────────────────────────

    def _is_crashed(self, response: dict) -> bool:
        detail = str(response.get("detail") or "").lower()
        return "target crashed" in detail or "page.evaluate" in detail and "crashed" in detail

    def _recover(self) -> None:
        _log("recovering", sid=self.session_id)
        self.boot()
        if self.last_path and self.last_path != "/#access-form":
            self._navigate_raw(self.target.rstrip("/") + self.last_path)
            time.sleep(2)

    def evaluate(self, script: str, *, retries: int = 1) -> object:
        for attempt in range(retries + 1):
            r = self._evaluate_raw(script)
            if self._is_crashed(r):
                _log("evaluate_crashed", attempt=attempt, script=script[:120])
                if attempt < retries:
                    self._recover()
                    continue
                return None
            _log("evaluate_ok", result_type=type(r.get("result")).__name__)
            return r.get("result")
        return None

    def click(self, selector: str, *, retries: int = 1) -> bool:
        for attempt in range(retries + 1):
            r = self._click_raw(selector)
            if self._is_crashed(r):
                _log("click_crashed", attempt=attempt, selector=selector)
                if attempt < retries:
                    self._recover()
                    continue
                return False
            ok = bool(r.get("success"))
            _log("click", selector=selector, ok=ok)
            return ok
        return False

    def navigate(self, path: str, *, wait_until: str = "networkidle") -> bool:
        url = path if path.startswith("http") else (self.target.rstrip("/") + path)
        r = self._navigate_raw(url, wait_until=wait_until)
        if self._is_crashed(r):
            _log("navigate_crashed", path=path)
            self._recover()
            r = self._navigate_raw(url, wait_until=wait_until)
        ok = bool((r.get("navigation") or {}).get("ok"))
        _log("navigate", path=path, ok=ok)
        return ok

    # ─── higher-level helpers ─────────────────────────────────────────────

    def fill_input(self, selector: str, value: str) -> bool:
        """Set an input's value via the React-aware property descriptor +
        dispatch input/change so React picks up the change. Plain `fill`
        from Playwright doesn't work because React's controlled-input
        bookkeeping ignores the value mutation otherwise."""
        v_js = json.dumps(value)
        script = (
            "(function(){"
            f"var el=document.querySelector({json.dumps(selector)});"
            "if(!el)return false;"
            "var proto=el.tagName==='TEXTAREA'?window.HTMLTextAreaElement:window.HTMLInputElement;"
            "var s=Object.getOwnPropertyDescriptor(proto.prototype,'value').set;"
            f"s.call(el,{v_js});"
            "el.dispatchEvent(new Event('input',{bubbles:true}));"
            "el.dispatchEvent(new Event('change',{bubbles:true}));"
            "return true;"
            "})()"
        )
        return bool(self.evaluate(script))


if __name__ == "__main__":
    """Smoke-run from CLI: boot, sign in, dump current title."""
    drv = Driver(name="repbox-driver-smoke", target="https://web-dev-7e7d.up.railway.app")
    try:
        drv.boot()
        title = drv.evaluate("document.title")
        url = drv.evaluate("location.href")
        print(f"  title: {title}")
        print(f"  url:   {url}")
        print(f"  log:   {LOG_PATH}")
    finally:
        drv.close()
