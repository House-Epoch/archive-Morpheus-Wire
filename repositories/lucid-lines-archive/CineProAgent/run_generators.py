"""
CineProAgent - Generator Test Runner
Run all four document generators with Grok 4.1 Fast.

Usage:
    py run_generators.py           # Run all generators
    py run_generators.py image     # Run single generator
    py run_generators.py video dialogue  # Run multiple
"""

import os
import sys
import json
from datetime import datetime
from pathlib import Path

# Ensure UTF-8 output on Windows
if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

# Load environment
from dotenv import load_dotenv
load_dotenv()

from shared import (
    get_client,
    get_test_input_json,
    ensure_output_dir,
    extract_json_from_response
)


def run_generator(generator_type: str) -> dict:
    """Run a single generator and save outputs."""
    print(f"\n{'='*70}")
    print(f"  {generator_type.upper()} GENERATOR")
    print(f"{'='*70}\n")

    client = get_client(generator_type)
    print(f"Model: {client.config.name}")
    print(f"Settings: temp={client.config.temperature}, top_p={client.config.top_p}")

    test_input = get_test_input_json()
    print(f"Input: {len(test_input)} chars")

    print("\nCalling API...")
    response = client.call(test_input)

    if response.error:
        print(f"ERROR: {response.error}")
        return {"generator": generator_type, "success": False, "error": response.error}

    print(f"Latency: {response.latency_ms/1000:.2f}s")
    print(f"Tokens: {response.input_tokens} in / {response.output_tokens} out")
    print(f"Cost: ${response.estimate_cost():.4f}")

    # Save outputs
    output_dir = ensure_output_dir(generator_type)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    raw_path = Path(output_dir) / f"{generator_type}_raw_{timestamp}.txt"
    with open(raw_path, 'w', encoding='utf-8') as f:
        f.write(response.content)

    parsed = extract_json_from_response(response.content)
    if parsed:
        json_path = Path(output_dir) / f"{generator_type}_prompts_{timestamp}.json"
        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump(parsed, f, indent=2, ensure_ascii=False)
        print(f"Saved: {json_path.name}")

    return {
        "generator": generator_type,
        "success": True,
        "latency_ms": response.latency_ms,
        "input_tokens": response.input_tokens,
        "output_tokens": response.output_tokens,
        "cost": response.estimate_cost()
    }


def main():
    all_generators = ["image", "video", "dialogue", "sound"]

    # Parse command line args
    if len(sys.argv) > 1:
        generators = [g for g in sys.argv[1:] if g in all_generators]
        if not generators:
            print(f"Valid generators: {', '.join(all_generators)}")
            return
    else:
        generators = all_generators

    print("="*70)
    print("  CineProAgent - Grok 4.1 Fast Generator Test")
    print(f"  Running: {', '.join(generators)}")
    print("="*70)

    results = []
    for gen in generators:
        try:
            result = run_generator(gen)
            results.append(result)
        except Exception as e:
            print(f"ERROR: {e}")
            results.append({"generator": gen, "success": False, "error": str(e)})

    # Summary
    print("\n" + "="*70)
    print("  SUMMARY")
    print("="*70)
    print(f"\n{'Generator':<12} {'Status':<8} {'Latency':<10} {'Tokens':<15} {'Cost':<10}")
    print("-"*60)

    total_cost = 0
    for r in results:
        if r.get("success"):
            print(f"{r['generator']:<12} {'OK':<8} {r['latency_ms']/1000:.2f}s{'':<4} "
                  f"{r['input_tokens']}/{r['output_tokens']:<8} ${r['cost']:.4f}")
            total_cost += r['cost']
        else:
            print(f"{r['generator']:<12} {'FAILED':<8} {'-':<10} {'-':<15} {'-':<10}")

    print("-"*60)
    print(f"{'TOTAL':<12} {'':<8} {'':<10} {'':<15} ${total_cost:.4f}")
    print(f"\nOutputs: outputs/<generator>/")


if __name__ == "__main__":
    main()
