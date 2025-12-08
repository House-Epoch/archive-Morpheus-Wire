#!/usr/bin/env python3
"""Agentic Agent - Main orchestrator implementing full agentic design patterns.

Coordinates all agentic components:
- TaskPlanner: Goal decomposition
- ReasoningOrchestrator: Multi-level reasoning
- ExecutionManager: Concurrent task execution
- StateManager: State and context management
- FeedbackLoop: Learning and adaptation
"""

from typing import Dict, Any, Optional, List
from datetime import datetime
import json

from agentic_task_planner import TaskPlanner, Task, TaskGraph, TaskPriority
from agentic_reasoning_orchestrator import ReasoningOrchestrator, ReasoningPhase
from agentic_execution_manager import ExecutionManager, ExecutionStrategy
from agentic_state_manager import StateManager
from agentic_feedback_loop import FeedbackLoop
from verbose_logger import VerboseLogger


class AgenticAgent:
    """Full-featured agentic agent with reasoning, planning, and learning."""

    def __init__(self, name: str = "Agent", verbose: bool = False):
        self.name = name
        self.verbose = verbose
        self.logger = VerboseLogger("AgenticAgent", verbose=verbose)

        # Core components
        self.planner = TaskPlanner(verbose=verbose)
        self.reasoner = ReasoningOrchestrator(verbose=verbose)
        self.executor = ExecutionManager(max_workers=4, verbose=verbose)
        self.state = StateManager(verbose=verbose)
        self.feedback = FeedbackLoop(verbose=verbose)

        # Session tracking
        self.session_id = datetime.now().isoformat()
        self.current_goal: Optional[str] = None
        self.current_graph: Optional[TaskGraph] = None

    def process_goal(self, goal: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        """Process a user goal through the full agentic loop."""
        self.logger.section(f"PROCESSING GOAL: {goal}")

        self.current_goal = goal
        context = context or {}

        # PHASE 1: PERCEPTION - Understand intent
        self.state.add_message("user", goal)
        trace = self.reasoner.start_reasoning(goal)  # Start trace
        perception_step = self.reasoner.perceive(context)

        # PHASE 2: ANALYSIS - Decompose goal
        analysis_step = self.reasoner.analyze(context)

        # PHASE 3: PLANNING - Create execution plan
        planning_step = self.reasoner.plan(context)

        # Create task graph
        self.current_graph = self.planner.plan_goal(goal, context)
        self.state.set_context("current_graph", self.current_graph.id)

        # PHASE 4: EXECUTION - Execute tasks
        execution_step = self.reasoner.execute(context)

        # Get ready tasks and execute
        ready_tasks = self.current_graph.get_ready_tasks()
        if ready_tasks:
            results = self._execute_tasks(ready_tasks)
        else:
            results = []

        # PHASE 5: REFLECTION - Evaluate and learn
        reflection_step = self.reasoner.reflect({
            "tasks_executed": len(results),
            "success_rate": sum(1 for r in results if r.success) / len(results) if results else 0
        })

        # Compile results
        response = {
            "goal": goal,
            "session_id": self.session_id,
            "reasoning_trace": trace.to_dict() if trace else None,
            "tasks_executed": len(results),
            "execution_results": [r.to_dict() for r in results],
            "state_summary": self.state.get_state_summary(),
            "feedback_summary": self.feedback.get_feedback_summary()
        }

        self.state.add_message("assistant", f"Processed goal: {goal}")
        return response

    def _execute_tasks(self, tasks: List[Task]) -> List[Any]:
        """Execute a list of tasks."""
        results = []
        
        for task in tasks:
            self.state.add_active_task(task.id)
            
            # Create a simple task function
            def task_func(**kwargs):
                return {"task_id": task.id, "status": "completed"}
            
            # Execute task
            result = self.executor.execute_task(task.id, task_func)
            results.append(result)
            
            # Evaluate and learn
            feedback = self.feedback.evaluate_task(task.id, result.to_dict())
            lesson = self.feedback.extract_lesson(feedback)
            
            self.state.complete_task(task.id)

        return results

    def add_tool(self, tool_name: str, tool_func) -> None:
        """Register a tool for use by the agent."""
        self.executor.register_tool(tool_name, tool_func)

    def get_session_summary(self) -> Dict[str, Any]:
        """Get summary of current session."""
        return {
            "session_id": self.session_id,
            "agent_name": self.name,
            "current_goal": self.current_goal,
            "state": self.state.get_state_summary(),
            "feedback": self.feedback.get_feedback_summary(),
            "conversation_history": self.state.get_conversation_history()
        }

    def shutdown(self) -> None:
        """Shutdown the agent."""
        self.executor.shutdown()
        if self.verbose:
            print(f"\n🛑 Agent {self.name} shutdown")


# Example usage
if __name__ == "__main__":
    # Create agent
    agent = AgenticAgent(name="PrometheusAgent", verbose=True)
    
    # Process a goal
    result = agent.process_goal(
        "Create a storyboard for a short film",
        context={"project": "test", "duration": "5 minutes"}
    )
    
    print("\n" + "="*60)
    print("RESULT SUMMARY")
    print("="*60)
    print(json.dumps(result, indent=2, default=str))
    
    # Shutdown
    agent.shutdown()

