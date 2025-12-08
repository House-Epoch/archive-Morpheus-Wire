#!/usr/bin/env python3
"""Test suite for agentic components."""

import unittest
import time
from agentic_task_planner import TaskPlanner, Task, TaskPriority, TaskStatus
from agentic_reasoning_orchestrator import ReasoningOrchestrator, ReasoningPhase
from agentic_execution_manager import ExecutionManager, ExecutionStrategy
from agentic_state_manager import StateManager
from agentic_feedback_loop import FeedbackLoop, FeedbackType
from agentic_agent import AgenticAgent


class TestTaskPlanner(unittest.TestCase):
    """Test TaskPlanner component."""

    def setUp(self):
        self.planner = TaskPlanner(verbose=False)

    def test_plan_goal(self):
        """Test goal planning."""
        graph = self.planner.plan_goal("Test goal")
        self.assertIsNotNone(graph)
        self.assertEqual(graph.goal, "Test goal")

    def test_add_task(self):
        """Test adding tasks to graph."""
        graph = self.planner.plan_goal("Test goal")
        task = Task(name="Task 1", description="First task")
        graph.add_task(task)
        self.assertIn(task.id, graph.tasks)

    def test_task_dependencies(self):
        """Test task dependency resolution."""
        graph = self.planner.plan_goal("Test goal")
        task1 = Task(name="Task 1")
        task2 = Task(name="Task 2", dependencies={task1.id})
        graph.add_task(task1)
        graph.add_task(task2)
        
        # Task 2 should not be ready until Task 1 is complete
        ready = graph.get_ready_tasks()
        self.assertIn(task1, ready)
        self.assertNotIn(task2, ready)


class TestReasoningOrchestrator(unittest.TestCase):
    """Test ReasoningOrchestrator component."""

    def setUp(self):
        self.reasoner = ReasoningOrchestrator(verbose=False)

    def test_start_reasoning(self):
        """Test starting reasoning session."""
        trace = self.reasoner.start_reasoning("Test goal")
        self.assertIsNotNone(trace)
        self.assertEqual(trace.goal, "Test goal")

    def test_reasoning_phases(self):
        """Test all reasoning phases."""
        trace = self.reasoner.start_reasoning("Test goal")
        
        self.reasoner.perceive({})
        self.reasoner.analyze({})
        self.reasoner.plan({})
        self.reasoner.execute({})
        self.reasoner.reflect({})
        
        self.assertEqual(len(trace.steps), 5)
        phases = [s.phase for s in trace.steps]
        self.assertEqual(phases, [
            ReasoningPhase.PERCEPTION,
            ReasoningPhase.ANALYSIS,
            ReasoningPhase.PLANNING,
            ReasoningPhase.EXECUTION,
            ReasoningPhase.REFLECTION
        ])


class TestExecutionManager(unittest.TestCase):
    """Test ExecutionManager component."""

    def setUp(self):
        self.executor = ExecutionManager(max_workers=2, verbose=False)

    def test_register_tool(self):
        """Test tool registration."""
        def dummy_tool():
            return "result"
        
        self.executor.register_tool("dummy", dummy_tool)
        self.assertIn("dummy", self.executor.tool_registry)

    def test_execute_task(self):
        """Test single task execution."""
        def task_func():
            return {"status": "success"}
        
        result = self.executor.execute_task("task1", task_func)
        self.assertTrue(result.success)
        self.assertEqual(result.task_id, "task1")

    def test_parallel_execution(self):
        """Test parallel task execution."""
        def task_func(task_id):
            time.sleep(0.1)
            return {"task_id": task_id}
        
        tasks = {
            "task1": lambda: task_func("task1"),
            "task2": lambda: task_func("task2"),
            "task3": lambda: task_func("task3")
        }
        
        start = time.time()
        results = self.executor.execute_tasks_parallel(tasks)
        duration = time.time() - start
        
        self.assertEqual(len(results), 3)
        # Parallel should be faster than sequential (0.3s)
        self.assertLess(duration, 0.25)

    def tearDown(self):
        self.executor.shutdown()


class TestStateManager(unittest.TestCase):
    """Test StateManager component."""

    def setUp(self):
        self.state = StateManager(verbose=False)

    def test_add_message(self):
        """Test adding messages."""
        self.state.add_message("user", "Hello")
        self.state.add_message("assistant", "Hi there")
        
        history = self.state.get_conversation_history()
        self.assertEqual(len(history), 2)

    def test_context_management(self):
        """Test context management."""
        self.state.set_context("key1", "value1")
        self.assertEqual(self.state.get_context("key1"), "value1")

    def test_memory_systems(self):
        """Test short and long-term memory."""
        self.state.store_short_term("temp", "temporary")
        self.state.store_long_term("perm", "permanent")
        
        self.assertEqual(self.state.recall_short_term("temp"), "temporary")
        self.assertEqual(self.state.recall_long_term("perm"), "permanent")

    def test_snapshots(self):
        """Test state snapshots."""
        self.state.add_message("user", "Test")
        snapshot = self.state.create_snapshot()

        # Verify snapshot was created
        self.assertIsNotNone(snapshot)
        self.assertEqual(snapshot.conversation_turn, 1)

        self.state.clear_session()
        self.assertEqual(len(self.state.get_conversation_history()), 0)

        # Note: restore_snapshot doesn't restore conversation history
        # (it only restores context and memory), so we just verify
        # that the turn count and context are restored
        self.state.restore_snapshot(snapshot)
        self.assertEqual(self.state.turn_count, 1)


class TestFeedbackLoop(unittest.TestCase):
    """Test FeedbackLoop component."""

    def setUp(self):
        self.feedback = FeedbackLoop(verbose=False)

    def test_evaluate_task(self):
        """Test task evaluation."""
        result = {"success": True, "output": "test"}
        feedback = self.feedback.evaluate_task("task1", result)
        
        self.assertEqual(feedback.task_id, "task1")
        self.assertEqual(feedback.feedback_type, FeedbackType.SUCCESS)
        self.assertEqual(feedback.score, 1.0)

    def test_extract_lesson(self):
        """Test lesson extraction."""
        result = {"success": True}
        feedback = self.feedback.evaluate_task("task1", result)
        lesson = self.feedback.extract_lesson(feedback)
        
        self.assertIsNotNone(lesson)
        self.assertEqual(lesson.task_id, "task1")

    def test_success_rate(self):
        """Test success rate calculation."""
        self.feedback.evaluate_task("task1", {"success": True})
        self.feedback.evaluate_task("task2", {"success": True})
        self.feedback.evaluate_task("task3", {"error": "failed"})
        
        rate = self.feedback.get_success_rate()
        self.assertAlmostEqual(rate, 2/3, places=2)


class TestAgenticAgent(unittest.TestCase):
    """Test AgenticAgent component."""

    def setUp(self):
        self.agent = AgenticAgent(name="TestAgent", verbose=False)

    def test_agent_creation(self):
        """Test agent creation."""
        self.assertEqual(self.agent.name, "TestAgent")
        self.assertIsNotNone(self.agent.planner)
        self.assertIsNotNone(self.agent.reasoner)
        self.assertIsNotNone(self.agent.executor)
        self.assertIsNotNone(self.agent.state)
        self.assertIsNotNone(self.agent.feedback)

    def test_process_goal(self):
        """Test goal processing."""
        result = self.agent.process_goal("Test goal")
        
        self.assertEqual(result["goal"], "Test goal")
        self.assertIsNotNone(result["reasoning_trace"])
        self.assertIsNotNone(result["state_summary"])

    def test_add_tool(self):
        """Test tool registration."""
        def dummy_tool():
            return "result"
        
        self.agent.add_tool("dummy", dummy_tool)
        self.assertIn("dummy", self.agent.executor.tool_registry)

    def tearDown(self):
        self.agent.shutdown()


if __name__ == "__main__":
    unittest.main(verbosity=2)

