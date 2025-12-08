#!/usr/bin/env python3
"""API Usage Logger - Simple logging and checkpoint summaries for API usage.

Features:
- Tracks requests per API tier
- Logs to daily JSON files
- Prints summaries at checkpoints
- No live rate limiting - just logging

Usage:
    from api_monitor import get_logger, print_final_summary
    
    logger = get_logger("gemini-image")
    logger.log_request(success=True, response_time=2.5)
    logger.print_checkpoint("After shot 10")
    print_final_summary()
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from dataclasses import dataclass, field, asdict
from typing import Dict, Optional, List


# ============================================================================
#  TERMINAL COLORS
# ============================================================================

class Colors:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    GREEN = "\033[92m"
    YELLOW = "\033[93m"
    RED = "\033[91m"
    CYAN = "\033[96m"
    GRAY = "\033[90m"


# ============================================================================
#  API TIER CONFIGURATIONS
# ============================================================================

@dataclass
class APITier:
    """Configuration for an API tier."""
    name: str
    rpm: int  # Requests per minute (reference)
    rpd: int  # Requests per day (reference)


API_TIERS: Dict[str, APITier] = {
    "gemini-image": APITier(name="Gemini 3 Pro Image", rpm=20, rpd=250),
    "gemini-flash": APITier(name="Gemini 2.5 Flash", rpm=1000, rpd=10000),
    "gemini-pro": APITier(name="Gemini 2.5 Pro", rpm=60, rpd=1000),
    "nano-banana": APITier(name="Nano Banana Pro", rpm=30, rpd=500),
}


# ============================================================================
#  USAGE LOGGER
# ============================================================================

@dataclass
class DailyUsage:
    """Daily usage statistics."""
    date: str
    tier: str
    total_requests: int = 0
    successful: int = 0
    failed: int = 0
    total_response_time: float = 0.0
    errors: List[str] = field(default_factory=list)
    
    @property
    def avg_response_time(self) -> float:
        return self.total_response_time / self.successful if self.successful > 0 else 0.0
    
    @property
    def success_rate(self) -> float:
        return (self.successful / self.total_requests * 100) if self.total_requests > 0 else 100.0


class APILogger:
    """Simple API usage logger with checkpoint summaries."""
    
    def __init__(self, tier_name: str, log_dir: Optional[Path] = None):
        if tier_name not in API_TIERS:
            raise ValueError(f"Unknown tier: {tier_name}. Available: {list(API_TIERS.keys())}")
        
        self.tier = API_TIERS[tier_name]
        self.tier_name = tier_name
        
        # Logging
        self.log_dir = log_dir or Path("logs/api_usage")
        self.log_dir.mkdir(parents=True, exist_ok=True)
        
        # Session stats
        self.session_start = datetime.now()
        self.session_requests = 0
        self.session_successful = 0
        self.session_failed = 0
        self.session_response_time = 0.0
        self.session_errors: List[str] = []
        
        # Load daily usage
        self.daily = self._load_daily()
    
    def _get_log_path(self) -> Path:
        """Get path to today's log file."""
        date_str = datetime.now().strftime("%Y-%m-%d")
        return self.log_dir / f"{self.tier_name}_{date_str}.json"
    
    def _load_daily(self) -> DailyUsage:
        """Load or create daily usage."""
        log_path = self._get_log_path()
        date_str = datetime.now().strftime("%Y-%m-%d")
        
        if log_path.exists():
            try:
                data = json.loads(log_path.read_text())
                return DailyUsage(
                    date=data.get("date", date_str),
                    tier=data.get("tier", self.tier_name),
                    total_requests=data.get("total_requests", 0),
                    successful=data.get("successful", 0),
                    failed=data.get("failed", 0),
                    total_response_time=data.get("total_response_time", 0.0),
                    errors=data.get("errors", [])
                )
            except (json.JSONDecodeError, KeyError):
                pass
        
        return DailyUsage(date=date_str, tier=self.tier_name)
    
    def _save_daily(self) -> None:
        """Save daily usage to file."""
        log_path = self._get_log_path()
        data = {
            "date": self.daily.date,
            "tier": self.daily.tier,
            "tier_name": self.tier.name,
            "limits": {"rpm": self.tier.rpm, "rpd": self.tier.rpd},
            "total_requests": self.daily.total_requests,
            "successful": self.daily.successful,
            "failed": self.daily.failed,
            "total_response_time": self.daily.total_response_time,
            "avg_response_time": self.daily.avg_response_time,
            "success_rate": self.daily.success_rate,
            "errors": self.daily.errors[-50:],  # Keep last 50 errors
            "last_updated": datetime.now().isoformat()
        }
        log_path.write_text(json.dumps(data, indent=2))
    
    def log_request(self, success: bool = True, response_time: float = 0.0,
                    error: Optional[str] = None) -> None:
        """Log a completed request."""
        # Update session stats
        self.session_requests += 1
        if success:
            self.session_successful += 1
            self.session_response_time += response_time
        else:
            self.session_failed += 1
            if error:
                self.session_errors.append(error)
        
        # Update daily stats
        self.daily.total_requests += 1
        if success:
            self.daily.successful += 1
            self.daily.total_response_time += response_time
        else:
            self.daily.failed += 1
            if error:
                self.daily.errors.append(f"{datetime.now().strftime('%H:%M:%S')}: {error}")
    
    def print_checkpoint(self, label: str = "") -> None:
        """Print a checkpoint summary."""
        c = Colors
        elapsed = (datetime.now() - self.session_start).total_seconds()
        
        print(f"\n{c.CYAN}{'─'*50}{c.RESET}")
        print(f"{c.CYAN}  📊 {self.tier.name} - {label or 'Checkpoint'}{c.RESET}")
        print(f"{c.CYAN}{'─'*50}{c.RESET}")
        print(f"  {c.GRAY}Session:{c.RESET} {self.session_requests} requests in {elapsed:.0f}s")
        print(f"  {c.GRAY}Success:{c.RESET} {self.session_successful} | {c.GRAY}Failed:{c.RESET} {self.session_failed}")
        if self.session_successful > 0:
            avg = self.session_response_time / self.session_successful
            print(f"  {c.GRAY}Avg response:{c.RESET} {avg:.1f}s")
        print(f"  {c.GRAY}Daily total:{c.RESET} {self.daily.total_requests}/{self.tier.rpd}")
        
        # Warning if approaching limit
        pct = (self.daily.total_requests / self.tier.rpd) * 100
        if pct >= 80:
            print(f"  {c.RED}⚠ {pct:.0f}% of daily limit used!{c.RESET}")
        elif pct >= 50:
            print(f"  {c.YELLOW}⚠ {pct:.0f}% of daily limit used{c.RESET}")
        
        print(f"{c.CYAN}{'─'*50}{c.RESET}")
        
        # Save to disk
        self._save_daily()
    
    def print_summary(self) -> None:
        """Print final session summary."""
        c = Colors
        elapsed = (datetime.now() - self.session_start).total_seconds()
        
        print(f"\n{c.CYAN}{'='*50}{c.RESET}")
        print(f"{c.CYAN}  📊 {self.tier.name} - SESSION COMPLETE{c.RESET}")
        print(f"{c.CYAN}{'='*50}{c.RESET}")
        print(f"  Duration: {elapsed:.0f}s ({elapsed/60:.1f} min)")
        print(f"  Requests: {self.session_requests}")
        print(f"  Success: {self.session_successful} ({self.session_successful/max(1,self.session_requests)*100:.0f}%)")
        print(f"  Failed: {self.session_failed}")
        if self.session_successful > 0:
            avg = self.session_response_time / self.session_successful
            print(f"  Avg response: {avg:.1f}s")
        print(f"  Daily total: {self.daily.total_requests}/{self.tier.rpd}")
        print(f"{c.CYAN}{'='*50}{c.RESET}")
        
        # Save final stats
        self._save_daily()
    
    # Compatibility methods - no artificial delays needed
    # Requests are naturally sequential (wait for response before next request)
    def wait_if_needed(self) -> float:
        """No-op - requests are sequential by design."""
        return 0.0

    def start_request(self) -> None:
        """No-op for compatibility."""
        pass

    def end_request(self) -> None:
        """No-op for compatibility."""
        pass
    
    def record_request(self, success: bool = True, response_time: float = 0.0,
                       error: Optional[str] = None) -> None:
        """Alias for log_request for compatibility."""
        self.log_request(success, response_time, error)
    
    def save_and_close(self) -> None:
        """Print summary and save."""
        self.print_summary()
    
    def print_heads_up(self, remaining_tasks: int, task_name: str = "tasks",
                       avg_requests_per_task: float = 1.0) -> None:
        """Print forecast before starting work."""
        c = Colors
        needed = int(remaining_tasks * avg_requests_per_task)
        available = self.tier.rpd - self.daily.total_requests
        
        print(f"\n{c.CYAN}{'─'*50}{c.RESET}")
        print(f"{c.CYAN}  📊 {self.tier.name} - FORECAST{c.RESET}")
        print(f"{c.CYAN}{'─'*50}{c.RESET}")
        print(f"  {c.GRAY}Remaining {task_name}:{c.RESET} {remaining_tasks}")
        print(f"  {c.GRAY}Est. requests needed:{c.RESET} ~{needed}")
        print(f"  {c.GRAY}Available today:{c.RESET} {available}/{self.tier.rpd}")
        
        if needed <= available:
            print(f"  {c.GREEN}✓ Can complete today{c.RESET}")
        else:
            print(f"  {c.YELLOW}⚠ May hit daily limit ({needed} > {available}){c.RESET}")
        
        print(f"{c.CYAN}{'─'*50}{c.RESET}\n")


# ============================================================================
#  GLOBAL REGISTRY
# ============================================================================

_loggers: Dict[str, APILogger] = {}


def get_logger(tier_name: str, log_dir: Optional[Path] = None) -> APILogger:
    """Get or create a shared logger instance."""
    if tier_name not in _loggers:
        _loggers[tier_name] = APILogger(tier_name, log_dir)
    return _loggers[tier_name]


# Alias for compatibility
def get_monitor(tier_name: str, log_dir: Optional[Path] = None) -> APILogger:
    """Alias for get_logger for backward compatibility."""
    return get_logger(tier_name, log_dir)


def print_final_summary() -> None:
    """Print summary for all active loggers."""
    for logger in _loggers.values():
        logger.print_summary()


def close_all_monitors() -> None:
    """Alias for print_final_summary for compatibility."""
    print_final_summary()


# ============================================================================
#  CLI
# ============================================================================

if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="View API usage logs")
    parser.add_argument("--tier", default="gemini-image", help="API tier to view")
    args = parser.parse_args()
    
    logger = get_logger(args.tier)
    logger.print_checkpoint("Current Status")

