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


def test_production_log_probe_does_not_inherit_a_developer_railway_link(monkeypatch):
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        return SimpleNamespace(returncode=0, stdout='{"event":"gateway_request"}\n')

    monkeypatch.setattr(probe.subprocess, "run", run)
    result = probe.check_stalls(100, "web")
    assert commands[-1] == ["railway", "logs", "-n", "100", "--service", "web", "--environment", "production"]
    assert result["environment"] == "production"
    assert result["service"] == "web"
    result = probe.check_stalls(100, "web", "dev")
    assert commands[-1][-2:] == ["--environment", "dev"]
    assert result["environment"] == "dev"


@pytest.mark.parametrize("output,expected", [("3 skipped", False), ("2 passed, 1 skipped", False),
                                            ("3 passed", True), ("3 passed, 1 failed", False)])
def test_smoke_must_execute_all_three_required_checks(monkeypatch, output, expected):
    monkeypatch.setenv("TEST_ACCOUNT_USER", "test@example.com")
    monkeypatch.setenv("TEST_USER_PASSWORD", "test-password")
    monkeypatch.setattr(probe.subprocess, "run", lambda *a, **kw: SimpleNamespace(
        returncode=0, stdout=output, stderr=""))
    assert probe.check_smoke("https://dev.example.com")["ok"] is expected
