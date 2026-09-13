# Worker checkpoint test: unfrozen-run artifact

Branch `codex/pipeline-contract-alignment`, candidate base `fed20a1a2f402203aa0e8a03adfc53e15ef6d8e9`.

The initial Windows full run imported the worker before concurrent checkpoint-policy edits shifted its source offsets. The integration owner confirmed those edits occurred during that run. `inspect.getsource` consequently combined imported code offsets with changed source. The checkpoint message and `include_story_atom_store=True` remain present in the actual function.

No test or production change is retained. The unchanged test file passed independently before investigation (34 passed, 2.39s), and after restoring the exact original test:

```text
python -m pytest tests/test_worker_pipeline_command.py -q
.................................. [100%]
34 passed in 1.98s
Exit code: 0

git diff -- tests/test_worker_pipeline_command.py
No diff
Exit code: 0
```

This isolated result does not substitute for the immutable final-candidate full run. No deployment, migration, provider request or paid operation occurred.
