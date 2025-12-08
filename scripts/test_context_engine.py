#!/usr/bin/env python3
"""Test suite for context engine components."""

import unittest
import tempfile
import os
from pathlib import Path

from context_indexer import CodeIndexer, CodeElement, FileIndex
from semantic_search import SemanticSearch, SearchResult
from context_engine import ContextEngine, ContextCache
from agentic_context_integration import AgenticContextIntegration


class TestCodeIndexer(unittest.TestCase):
    """Test CodeIndexer component."""

    def setUp(self):
        """Set up test fixtures."""
        self.temp_dir = tempfile.mkdtemp()
        self.indexer = CodeIndexer(self.temp_dir, verbose=False)

    def test_indexer_creation(self):
        """Test indexer creation."""
        self.assertIsNotNone(self.indexer)
        self.assertEqual(self.indexer.workspace_root, Path(self.temp_dir))

    def test_parse_python_file(self):
        """Test Python file parsing."""
        # Create test Python file
        test_file = Path(self.temp_dir) / "test.py"
        test_file.write_text("""
def hello_world():
    '''Say hello to the world.'''
    print("Hello, World!")

class MyClass:
    '''A test class.'''
    def method(self):
        pass

import os
from pathlib import Path
""")

        # Index the file
        file_index = self.indexer.index_file(test_file)

        # Verify results
        self.assertIsNotNone(file_index)
        self.assertEqual(len(file_index.functions), 2)  # hello_world + method
        self.assertEqual(len(file_index.classes), 1)
        self.assertEqual(len(file_index.imports), 2)

    def test_search_by_name(self):
        """Test searching by name."""
        # Create test file
        test_file = Path(self.temp_dir) / "test.py"
        test_file.write_text("def test_function(): pass")
        self.indexer.index_file(test_file)

        # Search
        results = self.indexer.search_by_name("test")
        self.assertGreater(len(results), 0)

    def test_get_statistics(self):
        """Test getting statistics."""
        # Create test file
        test_file = Path(self.temp_dir) / "test.py"
        test_file.write_text("def func1(): pass\ndef func2(): pass\nclass MyClass: pass")
        self.indexer.index_file(test_file)

        # Get stats
        stats = self.indexer.get_statistics()
        self.assertEqual(stats["total_files"], 1)
        self.assertEqual(stats["total_functions"], 2)
        self.assertEqual(stats["total_classes"], 1)


class TestSemanticSearch(unittest.TestCase):
    """Test SemanticSearch component."""

    def setUp(self):
        """Set up test fixtures."""
        self.search = SemanticSearch(verbose=False)
        
        # Create mock index
        self.mock_index = {}
        file_index = FileIndex(file_path="test.py")
        
        elem1 = CodeElement(
            name="execute_task",
            type="function",
            docstring="Execute a single task",
            file_path="test.py"
        )
        elem2 = CodeElement(
            name="TaskExecutor",
            type="class",
            docstring="Executes tasks in parallel",
            file_path="test.py"
        )
        
        file_index.functions.append(elem1)
        file_index.classes.append(elem2)
        self.mock_index["test.py"] = file_index
        
        self.search.set_index(self.mock_index)

    def test_search_creation(self):
        """Test search creation."""
        self.assertIsNotNone(self.search)

    def test_search_by_name(self):
        """Test searching by name."""
        results = self.search.search("execute task", top_k=5)
        self.assertGreater(len(results), 0)

    def test_search_results_ranking(self):
        """Test that results are ranked by relevance."""
        results = self.search.search("task execution", top_k=5)
        if len(results) > 1:
            # Results should be sorted by relevance
            for i in range(len(results) - 1):
                self.assertGreaterEqual(
                    results[i].relevance_score,
                    results[i + 1].relevance_score
                )


class TestContextCache(unittest.TestCase):
    """Test ContextCache component."""

    def test_cache_creation(self):
        """Test cache creation."""
        cache = ContextCache(max_size=10)
        self.assertEqual(cache.max_size, 10)

    def test_cache_put_get(self):
        """Test cache put and get."""
        cache = ContextCache(max_size=10)
        cache.put("key1", "value1")
        
        result = cache.get("key1")
        self.assertEqual(result, "value1")

    def test_cache_miss(self):
        """Test cache miss."""
        cache = ContextCache(max_size=10)
        result = cache.get("nonexistent")
        self.assertIsNone(result)

    def test_cache_lru_eviction(self):
        """Test LRU eviction."""
        cache = ContextCache(max_size=2)
        cache.put("key1", "value1")
        cache.put("key2", "value2")
        cache.put("key3", "value3")
        
        # key1 should be evicted
        self.assertIsNone(cache.get("key1"))
        self.assertIsNotNone(cache.get("key2"))
        self.assertIsNotNone(cache.get("key3"))

    def test_cache_statistics(self):
        """Test cache statistics."""
        cache = ContextCache(max_size=10)
        cache.put("key1", "value1")
        cache.get("key1")  # hit
        cache.get("key2")  # miss
        
        stats = cache.get_stats()
        self.assertEqual(stats["hits"], 1)
        self.assertEqual(stats["misses"], 1)


class TestContextEngine(unittest.TestCase):
    """Test ContextEngine component."""

    def setUp(self):
        """Set up test fixtures."""
        self.temp_dir = tempfile.mkdtemp()
        
        # Create test files
        test_file = Path(self.temp_dir) / "test.py"
        test_file.write_text("""
def process_data():
    '''Process input data.'''
    pass

class DataProcessor:
    '''Processes data efficiently.'''
    pass
""")
        
        self.engine = ContextEngine(self.temp_dir, verbose=False)

    def test_engine_creation(self):
        """Test engine creation."""
        self.assertIsNotNone(self.engine)

    def test_engine_initialization(self):
        """Test engine initialization."""
        stats = self.engine.initialize()
        self.assertTrue(self.engine.indexed)
        self.assertGreater(stats["total_files"], 0)

    def test_search_code(self):
        """Test code search."""
        self.engine.initialize()
        results = self.engine.search_code("process data", top_k=5)
        self.assertIsInstance(results, list)

    def test_get_context(self):
        """Test getting context."""
        self.engine.initialize()
        context = self.engine.get_context("data processing")
        self.assertIn("query", context)
        self.assertIn("results", context)

    def test_cache_effectiveness(self):
        """Test cache effectiveness."""
        self.engine.initialize()
        
        # First search
        self.engine.search_code("test", top_k=5)
        stats1 = self.engine.cache.get_stats()
        
        # Second search (should hit cache)
        self.engine.search_code("test", top_k=5)
        stats2 = self.engine.cache.get_stats()
        
        self.assertGreater(stats2["hits"], stats1["hits"])


class TestAgenticContextIntegration(unittest.TestCase):
    """Test AgenticContextIntegration component."""

    def setUp(self):
        """Set up test fixtures."""
        self.temp_dir = tempfile.mkdtemp()
        
        # Create test file
        test_file = Path(self.temp_dir) / "test.py"
        test_file.write_text("""
def execute_task():
    '''Execute a task.'''
    pass

def parallel_execution():
    '''Execute tasks in parallel.'''
    pass
""")
        
        self.integration = AgenticContextIntegration(self.temp_dir, verbose=False)

    def test_integration_creation(self):
        """Test integration creation."""
        self.assertIsNotNone(self.integration)

    def test_integration_initialization(self):
        """Test integration initialization."""
        stats = self.integration.initialize()
        self.assertGreater(stats["total_files"], 0)

    def test_get_context_for_goal(self):
        """Test getting context for goal."""
        self.integration.initialize()
        context = self.integration.get_context_for_goal("execute tasks")
        self.assertIn("results", context)

    def test_make_context_aware_decision(self):
        """Test making context-aware decision."""
        self.integration.initialize()
        decision = self.integration.make_context_aware_decision(
            decision_point="execution strategy",
            options=["parallel", "sequential"],
            goal="execute tasks efficiently"
        )
        self.assertIsNotNone(decision.decision)
        self.assertGreater(decision.confidence, 0)

    def test_get_code_suggestions(self):
        """Test getting code suggestions."""
        self.integration.initialize()
        suggestions = self.integration.get_code_suggestions("task execution", max_suggestions=3)
        self.assertIsInstance(suggestions, list)

    def test_decision_history(self):
        """Test decision history tracking."""
        self.integration.initialize()
        
        # Make a decision
        self.integration.make_context_aware_decision(
            decision_point="test",
            options=["option1", "option2"],
            goal="test goal"
        )
        
        # Check history
        history = self.integration.get_decision_history()
        self.assertEqual(len(history), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)

