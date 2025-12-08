#!/usr/bin/env python3
"""Comprehensive Assistant Test - Test the full assistant with task list."""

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

def test_assistant():
    """Test the assistant with a comprehensive task list."""
    
    print_section("PROMETHEUS ASSISTANT COMPREHENSIVE TEST")
    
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
        print(f"✅ Initialized assistant with reasoning and agentic enabled")
    except Exception as e:
        print(f"❌ Failed to initialize assistant: {e}")
        return False
    
    # Define task list
    tasks = [
        {
            "id": 1,
            "name": "Analyze Project Structure",
            "prompt": "Analyze the Tester project structure. What files and folders are present? What is the purpose of each?"
        },
        {
            "id": 2,
            "name": "Review Character Config",
            "prompt": "Read and summarize the character_config.json file. What characters are defined? What are their key attributes?"
        },
        {
            "id": 3,
            "name": "Check Style Guide",
            "prompt": "Read the style_guide.txt file. What visual style is defined for this project?"
        },
        {
            "id": 4,
            "name": "Multi-step Task: Plan Content",
            "prompt": "Break down the steps needed to create a complete storyboard for this project. What are the key phases?"
        },
        {
            "id": 5,
            "name": "Complex Analysis: World Building",
            "prompt": "Analyze the project's world-building elements. What themes, settings, and character arcs are present?"
        },
    ]
    
    print_section("TASK LIST")
    for task in tasks:
        print(f"[{task['id']}] {task['name']}")
    print()
    
    # Execute tasks
    results = []
    for task in tasks:
        print_section(f"EXECUTING TASK {task['id']}: {task['name']}")
        print(f"Prompt: {task['prompt']}\n")
        
        try:
            # Send message to assistant
            response = assistant.chat(task['prompt'])
            
            # Extract response
            if isinstance(response, dict):
                message = response.get('message', str(response))
            else:
                message = str(response)
            
            # Truncate for display
            display_msg = message[:500] + "..." if len(message) > 500 else message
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
    print_section("TEST SUMMARY")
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
    success = test_assistant()
    sys.exit(0 if success else 1)

