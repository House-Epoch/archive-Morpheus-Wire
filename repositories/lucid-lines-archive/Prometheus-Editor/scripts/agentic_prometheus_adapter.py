#!/usr/bin/env python3
"""Agentic Prometheus Adapter - Bridges agentic components with Prometheus Assistant.

Provides integration layer between the new agentic architecture and the existing
Prometheus Assistant, enabling intelligent reasoning, planning, and multi-tasking.
"""

from typing import Dict, Any, Optional, Callable, List
from datetime import datetime
import json

from agentic_agent import AgenticAgent
from agentic_task_planner import Task, TaskPriority
from verbose_logger import VerboseLogger


class AgenticPrometheusAdapter:
    """Adapter that integrates agentic capabilities with Prometheus Assistant."""

    def __init__(self, project_name: str, verbose: bool = False):
        self.project_name = project_name
        self.verbose = verbose
        self.logger = VerboseLogger("AgenticPrometheusAdapter", verbose=verbose)

        # Create agentic agent
        self.agent = AgenticAgent(
            name=f"Prometheus-{project_name}",
            verbose=verbose
        )

        # Tool registry for Prometheus-specific operations
        self.prometheus_tools: Dict[str, Callable] = {}

        # Session tracking
        self.session_id = datetime.now().isoformat()
        self.last_result: Optional[Dict[str, Any]] = None

    def register_prometheus_tool(self, tool_name: str, tool_func: Callable) -> None:
        """Register a Prometheus-specific tool."""
        self.prometheus_tools[tool_name] = tool_func
        self.agent.add_tool(tool_name, tool_func)
        self.logger.success(f"Registered Prometheus tool: {tool_name}")

    def process_user_request(self, request: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        """Process a user request through the agentic loop."""
        context = context or {}
        context["project"] = self.project_name
        context["timestamp"] = datetime.now().isoformat()

        self.logger.log('info', f"Processing request: {request}")
        
        # Process through agentic agent
        result = self.agent.process_goal(request, context)
        self.last_result = result
        
        return result

    def get_reasoning_explanation(self) -> Optional[str]:
        """Get human-readable explanation of reasoning."""
        if not self.last_result or not self.last_result.get("reasoning_trace"):
            return None
        
        trace = self.last_result["reasoning_trace"]
        explanation = f"Goal: {trace['goal']}\n\nReasoning Steps:\n"
        
        for i, step in enumerate(trace["steps"], 1):
            explanation += f"\n{i}. {step['phase'].upper()} ({step['level']})\n"
            explanation += f"   Reasoning: {step['reasoning']}\n"
            explanation += f"   Conclusion: {step['conclusion']}\n"
            explanation += f"   Confidence: {step['confidence']:.1%}\n"
        
        return explanation

    def get_execution_summary(self) -> Optional[str]:
        """Get summary of execution results."""
        if not self.last_result:
            return None
        
        summary = f"Execution Summary:\n"
        summary += f"Tasks Executed: {self.last_result['tasks_executed']}\n"
        
        if self.last_result["execution_results"]:
            success_count = sum(1 for r in self.last_result["execution_results"] if r["success"])
            summary += f"Success Rate: {success_count}/{len(self.last_result['execution_results'])}\n"
        
        feedback = self.last_result.get("feedback_summary", {})
        summary += f"Overall Success Rate: {feedback.get('overall_success_rate', 0):.1%}\n"
        
        return summary

    def get_state_summary(self) -> Optional[str]:
        """Get summary of current agent state."""
        if not self.last_result:
            return None
        
        state = self.last_result.get("state_summary", {})
        summary = f"Agent State:\n"
        summary += f"Conversation Turns: {state.get('turn_count', 0)}\n"
        summary += f"Active Tasks: {state.get('active_tasks', 0)}\n"
        summary += f"Completed Tasks: {state.get('completed_tasks', 0)}\n"
        summary += f"Context Keys: {', '.join(state.get('context_keys', []))}\n"
        summary += f"History Length: {state.get('history_length', 0)}\n"
        
        return summary

    def enable_agentic_mode(self) -> None:
        """Enable agentic reasoning mode."""
        self.logger.log('info', "Agentic mode enabled")

    def disable_agentic_mode(self) -> None:
        """Disable agentic reasoning mode."""
        self.logger.log('info', "Agentic mode disabled")

    def get_session_info(self) -> Dict[str, Any]:
        """Get session information."""
        return {
            "session_id": self.session_id,
            "project": self.project_name,
            "agent_name": self.agent.name,
            "tools_registered": len(self.prometheus_tools),
            "last_result": self.last_result is not None
        }

    def shutdown(self) -> None:
        """Shutdown the adapter and agent."""
        self.agent.shutdown()
        self.logger.log('info', f"Adapter for {self.project_name} shutdown")


class AgenticPrometheusIntegration:
    """High-level integration for Prometheus Assistant with agentic capabilities."""

    def __init__(self, verbose: bool = False):
        self.verbose = verbose
        self.logger = VerboseLogger("AgenticPrometheusIntegration", verbose=verbose)
        self.adapters: Dict[str, AgenticPrometheusAdapter] = {}

    def create_adapter(self, project_name: str) -> AgenticPrometheusAdapter:
        """Create an adapter for a project."""
        adapter = AgenticPrometheusAdapter(project_name, verbose=self.verbose)
        self.adapters[project_name] = adapter
        self.logger.success(f"Created adapter for project: {project_name}")
        return adapter

    def get_adapter(self, project_name: str) -> Optional[AgenticPrometheusAdapter]:
        """Get adapter for a project."""
        return self.adapters.get(project_name)

    def process_request(self, project_name: str, request: str,
                       context: Dict[str, Any] = None) -> Dict[str, Any]:
        """Process a request for a project."""
        adapter = self.get_adapter(project_name)
        if not adapter:
            adapter = self.create_adapter(project_name)
        
        return adapter.process_user_request(request, context)

    def shutdown_all(self) -> None:
        """Shutdown all adapters."""
        for adapter in self.adapters.values():
            adapter.shutdown()
        if self.verbose:
            print("🛑 All adapters shutdown")


# Example usage
if __name__ == "__main__":
    # Create integration
    integration = AgenticPrometheusIntegration(verbose=True)
    
    # Create adapter for a project
    adapter = integration.create_adapter("TestProject")
    
    # Register some example tools
    def example_tool_1():
        return {"status": "success", "data": "example"}
    
    def example_tool_2():
        return {"status": "success", "data": "another example"}
    
    adapter.register_prometheus_tool("example_tool_1", example_tool_1)
    adapter.register_prometheus_tool("example_tool_2", example_tool_2)
    
    # Process a request
    result = adapter.process_user_request(
        "Analyze the project structure and create a plan",
        context={"analysis_type": "structure"}
    )
    
    # Print results
    print("\n" + "="*60)
    print("REASONING EXPLANATION")
    print("="*60)
    print(adapter.get_reasoning_explanation())
    
    print("\n" + "="*60)
    print("EXECUTION SUMMARY")
    print("="*60)
    print(adapter.get_execution_summary())
    
    print("\n" + "="*60)
    print("STATE SUMMARY")
    print("="*60)
    print(adapter.get_state_summary())
    
    # Shutdown
    integration.shutdown_all()

