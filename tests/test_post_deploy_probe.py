from types import SimpleNamespace

import pytest

from scripts import post_deploy_probe as probe


@pytest.mark.parametrize("returncode,stdout", [(1, ""), (0, ""), (1, "CLI unauthorized")])
def test_missing_log_evidence_never_passes(monkeypatch, returncode, stdout):
    monkeypatch.setattr(probe.subprocess, "run", lambda *a, **kw: SimpleNamespace(
        returncode=returncode, stdout=stdout))
    assert probe.check_stalls(100, "web")["ok"] is False


@pytest.mark.parametrize("line", [
    'event="event_loop_stall" data={"service":"web-gateway","diagnosis":"blocked"}',
    '{"event": "event_loop_stall", "service": "web-gateway", "diagnosis": "blocked"}',
    '{"event":"event_loop_stall"}',
])
def test_gateway_or_unattributed_stall_never_passes(monkeypatch, line):
    monkeypatch.setattr(probe.subprocess, "run", lambda *a, **kw: SimpleNamespace(
        returncode=0, stdout=line))
    assert probe.check_stalls(100, "web")["ok"] is False


def test_readable_clean_logs_pass(monkeypatch):
    monkeypatch.setattr(probe.subprocess, "run", lambda *a, **kw: SimpleNamespace(
        returncode=0, stdout='{"event":"gateway_request"}\n'))
    assert probe.check_stalls(100, "web")["ok"] is True
