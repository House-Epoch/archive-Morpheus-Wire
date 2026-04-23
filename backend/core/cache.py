"""
Caching Layer for Morpheus Scripts.

Provides in-memory caching with TTL support for:
- Story context (CVAs)
- Emotional library lookups
- Entity profiles
- LLM response caching
"""
import asyncio
import functools
import time
import hashlib
import json
from typing import Any, Optional, Dict
from dataclasses import dataclass, field
from threading import Lock
import logging

logger = logging.getLogger("morpheus.cache")


@dataclass
class CacheEntry:
    """A single cache entry with TTL."""
    value: Any
    created_at: float
    ttl_seconds: float
    hits: int = 0

    def is_expired(self) -> bool:
        """Check if this cache entry has expired."""
        return time.time() - self.created_at > self.ttl_seconds


class MorpheusCache:
    """
    In-memory cache with TTL and automatic cleanup.

    Features:
    - Configurable TTL per key
    - Automatic expiration
    - Hit/miss statistics
    - Thread-safe operations
    """

    def __init__(self, default_ttl: float = 300.0, max_entries: int = 1000):
        """
        Initialize cache.

        Args:
            default_ttl: Default TTL in seconds (5 minutes)
            max_entries: Maximum cache entries before cleanup
        """
        self._cache: Dict[str, CacheEntry] = {}
        self._lock = Lock()
        self._default_ttl = default_ttl
        self._max_entries = max_entries
        self._hits = 0
        self._misses = 0

    def get(self, key: str) -> Optional[Any]:
        """
        Get a value from cache.

        Args:
            key: Cache key

        Returns:
            Cached value or None if not found/expired
        """
        with self._lock:
            entry = self._cache.get(key)
            if entry is None:
                self._misses += 1
                return None

            if entry.is_expired():
                del self._cache[key]
                self._misses += 1
                return None

            entry.hits += 1
            self._hits += 1
            return entry.value

    def set(self, key: str, value: Any, ttl: Optional[float] = None) -> None:
        """
        Set a value in cache.

        Args:
            key: Cache key
            value: Value to cache
            ttl: TTL in seconds (uses default if not specified)
        """
        with self._lock:
            # Cleanup if we're at capacity
            if len(self._cache) >= self._max_entries:
                self._cleanup_expired()

            # If still at capacity after cleanup (no entries had expired),
            # evict the oldest entry so max_entries is actually respected.
            # Otherwise a burst of unique writes would let the cache grow
            # unbounded until TTLs started firing.
            while len(self._cache) >= self._max_entries:
                oldest_key = min(
                    self._cache, key=lambda k: self._cache[k].created_at
                )
                del self._cache[oldest_key]

            self._cache[key] = CacheEntry(
                value=value,
                created_at=time.time(),
                ttl_seconds=ttl or self._default_ttl
            )

    def delete(self, key: str) -> bool:
        """
        Delete a key from cache.

        Returns:
            True if key existed, False otherwise
        """
        with self._lock:
            if key in self._cache:
                del self._cache[key]
                return True
            return False

    def clear(self) -> None:
        """Clear all cache entries."""
        with self._lock:
            self._cache.clear()

    def invalidate_prefix(self, prefix: str) -> int:
        """
        Invalidate all keys with a given prefix.

        Args:
            prefix: Key prefix to match

        Returns:
            Number of keys invalidated
        """
        with self._lock:
            keys_to_delete = [k for k in self._cache if k.startswith(prefix)]
            for key in keys_to_delete:
                del self._cache[key]
            return len(keys_to_delete)

    def _cleanup_expired(self) -> int:
        """Remove expired entries. Returns count of removed entries."""
        expired = [k for k, v in self._cache.items() if v.is_expired()]
        for key in expired:
            del self._cache[key]
        return len(expired)

    def get_stats(self) -> Dict[str, Any]:
        """Get cache statistics."""
        with self._lock:
            total_requests = self._hits + self._misses
            hit_rate = (self._hits / total_requests * 100) if total_requests > 0 else 0

            return {
                "entries": len(self._cache),
                "hits": self._hits,
                "misses": self._misses,
                "hit_rate_percent": round(hit_rate, 2),
                "max_entries": self._max_entries
            }


# Global cache instances
_story_cache = MorpheusCache(default_ttl=600.0)  # 10 minutes for story data
_emotional_cache = MorpheusCache(default_ttl=3600.0)  # 1 hour for emotional library
_llm_cache = MorpheusCache(default_ttl=1800.0, max_entries=500)  # 30 min for LLM responses


def get_story_cache() -> MorpheusCache:
    """Get the story data cache."""
    return _story_cache


def get_emotional_cache() -> MorpheusCache:
    """Get the emotional library cache."""
    return _emotional_cache


def get_llm_cache() -> MorpheusCache:
    """Get the LLM response cache."""
    return _llm_cache


def cache_key(*args, **kwargs) -> str:
    """
    Generate a cache key from arguments.

    Uses a hash of serialized arguments for consistent keys.
    """
    key_data = json.dumps({"args": args, "kwargs": kwargs}, sort_keys=True, default=str)
    return hashlib.sha256(key_data.encode()).hexdigest()[:32]


def cached_story_context(story_id: str, ttl: float = 300.0):
    """
    Decorator to cache story context lookups.

    Works transparently for both synchronous and async functions — async
    functions need to be awaited before their result can be cached, otherwise
    we would store an unawaited coroutine and return an already-exhausted one
    on subsequent hits.

    Usage:
        @cached_story_context("story-123")
        def get_story_context():
            return expensive_lookup()
    """
    def decorator(func):
        cache_name = f"story:{story_id}:{func.__name__}"

        if asyncio.iscoroutinefunction(func):
            @functools.wraps(func)
            async def async_wrapper(*args, **kwargs):
                cache = get_story_cache()
                cached = cache.get(cache_name)
                if cached is not None:
                    logger.debug(f"Cache hit for {cache_name}")
                    return cached
                result = await func(*args, **kwargs)
                cache.set(cache_name, result, ttl)
                return result
            return async_wrapper

        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs):
            cache = get_story_cache()
            cached = cache.get(cache_name)
            if cached is not None:
                logger.debug(f"Cache hit for {cache_name}")
                return cached
            result = func(*args, **kwargs)
            cache.set(cache_name, result, ttl)
            return result
        return sync_wrapper
    return decorator


def cached_llm_response(func):
    """
    Decorator to cache LLM responses.

    Caches based on the full prompt hash. Dispatches to an async wrapper for
    coroutine functions so we cache the awaited result, not the coroutine
    object itself (which would raise ``RuntimeError: cannot reuse already
    awaited coroutine`` on the next cache hit).
    """
    if asyncio.iscoroutinefunction(func):
        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            cache = get_llm_cache()
            key = f"llm:{cache_key(*args, **kwargs)}"
            cached = cache.get(key)
            if cached is not None:
                logger.debug(f"LLM cache hit for {func.__name__}")
                return cached
            result = await func(*args, **kwargs)
            cache.set(key, result)
            return result
        return async_wrapper

    @functools.wraps(func)
    def sync_wrapper(*args, **kwargs):
        cache = get_llm_cache()
        key = f"llm:{cache_key(*args, **kwargs)}"
        cached = cache.get(key)
        if cached is not None:
            logger.debug(f"LLM cache hit for {func.__name__}")
            return cached
        result = func(*args, **kwargs)
        cache.set(key, result)
        return result
    return sync_wrapper


def invalidate_story_cache(story_id: str) -> int:
    """
    Invalidate all cache entries for a story.

    Should be called when story data changes.
    """
    cache = get_story_cache()
    count = cache.invalidate_prefix(f"story:{story_id}")
    logger.info(f"Invalidated {count} cache entries for story {story_id}")
    return count


# Pre-populate emotional library cache on import
def _init_emotional_cache():
    """Initialize emotional library in cache."""
    # This will be populated lazily when first accessed
    pass


_init_emotional_cache()
