#!/usr/bin/env python3
"""Advanced Assistant Test - Test tool execution and agentic reasoning."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "scripts"))

from project_config import ProjectConfig
from prometheus_assistant import GeminiAssistant

def print_section(title):
    """Print a formatted section header."""
    print(f"\n{'='*80}")
    print(f"  {title}")
    print(f"{'='*80}\n")

def test_advanced_assistant():
    """Test assistant with tool execution and complex reasoning."""
    
    print_section("ADVANCED ASSISTANT TEST - TOOL EXECUTION & REASONING")
    
    # Load test project
    try:
        project = ProjectConfig("Tester")
        print(f"✅ Loaded project: {project.project_name}")
    except Exception as e:
        print(f"❌ Failed to load project: {e}")
        return False
    
    # Initialize assistant
    try:
        assistant = GeminiAssistant(project, enable_reasoning=True, enable_agentic=True)
        print(f"✅ Initialized assistant")
    except Exception as e:
        print(f"❌ Failed to initialize assistant: {e}")
        return False
    
    # Advanced tasks that require tool execution
    advanced_tasks = [
        {
            "id": 1,
            "name": "Tool Execution: Read Multiple Files",
            "prompt": "Read both the character_config.json and style_guide.txt files, then compare them. What visual style is applied to each character?"
        },
        {
            "id": 2,
            "name": "Agentic Reasoning: Multi-step Analysis",
            "prompt": "Analyze the project structure, then plan the steps needed to generate a complete storyboard. Break this down into phases and sub-tasks."
        },
        {
            "id": 3,
            "name": "Complex Decomposition: World Building",
            "prompt": "Decompose the world-building requirements for this project. What elements need to be defined? In what order should they be created?"
        },
        {
            "id": 4,
            "name": "Reasoning with Constraints",
            "prompt": "Given the project's visual style and character definitions, what are the constraints for image generation? List technical requirements."
        },
        {
            "id": 5,
            "name": "Synthesis: Complete Workflow",
            "prompt": "Synthesize all project information into a complete workflow for creating the storyboard. What are the critical path items?"
        },
    ]
    
    print_section("ADVANCED TASK LIST")
    for task in advanced_tasks:
        print(f"[{task['id']}] {task['name']}")
    print()
    
    # Execute tasks
    results = []
    for task in advanced_tasks:
        print_section(f"TASK {task['id']}: {task['name']}")
        print(f"Prompt: {task['prompt']}\n")
        
        try:
            response = assistant.chat(task['prompt'])
            
            if isinstance(response, dict):
                message = response.get('message', str(response))
            else:
                message = str(response)
            
            display_msg = message[:400] + "..." if len(message) > 400 else message
            print(f"Response:\n{display_msg}\n")
            
            results.append({
                "task_id": task['id'],
                "task_name": task['name'],
                "status": "✅ SUCCESS",
                "response_length": len(message)
            })
            
        except Exception as e:
            print(f"❌ Error: {e}\n")
            results.append({
                "task_id": task['id'],
                "task_name": task['name'],
                "status": "❌ FAILED",
                "error": str(e)
            })
    
    # Summary
    print_section("ADVANCED TEST SUMMARY")
    successful = sum(1 for r in results if "SUCCESS" in r["status"])
    failed = sum(1 for r in results if "FAILED" in r["status"])
    
    print(f"Total Tasks: {len(results)}")
    print(f"Successful: {successful}")
    print(f"Failed: {failed}")
    print(f"Success Rate: {successful/len(results)*100:.1f}%\n")
    
    print("Task Results:")
    for result in results:
        print(f"  [{result['task_id']}] {result['task_name']}: {result['status']}")
    
    return failed == 0

if __name__ == "__main__":
    success = test_advanced_assistant()
    sys.exit(0 if success else 1)

