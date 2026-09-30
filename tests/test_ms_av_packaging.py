"""Real Docker ignore matching and copied-artifact import; not an image build."""
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_filtered_runtime_evidence_is_packaged_and_importable(tmp_path):
    go = shutil.which('go')
    if not go:
        pytest.skip('Packaging verification requires test-only Go/Moby matcher; Dockerfile still enforces real image import')
    # Runtime imports can point TMPDIR at uncreated application scratch. This
    # packaging subprocess owns a pytest directory and must use that instead.
    env = {**os.environ, 'GOTMPDIR': str(tmp_path)}
    result = subprocess.run([go, 'run', '.', str(ROOT), str(tmp_path)], cwd=ROOT/'tests/docker_context',
                            capture_output=True, text=True, timeout=120, env=env)
    assert result.returncode == 0, result.stderr
    assert set(result.stdout.splitlines()) == {
        'pipeline/directing/av_profiles.py',
        'pipeline/directing/data/ms-full-av-primary-evidence.json',
        'legal/privacy-policy.md'}
    evidence = tmp_path/'pipeline/directing/data/ms-full-av-primary-evidence.json'
    assert evidence.read_bytes() == (ROOT/'pipeline/directing/data/ms-full-av-primary-evidence.json').read_bytes()
    probe = "import runpy,json,sys; m=runpy.run_path(sys.argv[1]); print(json.dumps([m['profile'](m['AV'])['evidence_sha256'],m['profile'](m['AUDIO'])['evidence_sha256']]))"
    imported = subprocess.run([sys.executable, '-c', probe, str(tmp_path/'pipeline/directing/av_profiles.py')],
                              cwd=ROOT, capture_output=True, text=True, timeout=30, check=True)
    checksum = hashlib.sha256(json.dumps(json.loads(evidence.read_text()), sort_keys=True,
                                         ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
    assert json.loads(imported.stdout) == [checksum, checksum]
    dockerfile = (ROOT/'Dockerfile').read_text()
    assert 'from pipeline.directing.av_profiles import AV, AUDIO, profile; profile(AV); profile(AUDIO)' in dockerfile
