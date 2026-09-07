import json
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
from pipeline.storyatom.cli import current_failure_detail


def test_current_vendor_failure_survives_usage_log_noise(tmp_path):
    start = datetime.now(timezone.utc)
    result = SimpleNamespace(sandbox_dir=tmp_path, project_id='story', phases=('6','7','8'))
    status = {'project_id':'story', 'status':'failed', 'waves':['6','7','8'],
              'updated_at':(start+timedelta(seconds=1)).isoformat(),
              'error':'AuthoringWaveFailed: unresolved prop_fan'}
    (tmp_path/'status.json').write_text(json.dumps(status))
    assert current_failure_detail(result, start) == status['error']
    status['updated_at'] = (start-timedelta(seconds=1)).isoformat()
    (tmp_path/'status.json').write_text(json.dumps(status))
    assert current_failure_detail(result, start) == ''


def test_other_invocation_and_malformed_status_are_not_reported(tmp_path):
    start = datetime.now(timezone.utc)
    result = SimpleNamespace(sandbox_dir=tmp_path, project_id='story', phases=('6','7','8'))
    for value in ([], {'project_id':'other','status':'failed','waves':['6','7','8'],
                       'updated_at':(start+timedelta(seconds=1)).isoformat(),'error':'old'}):
        (tmp_path/'status.json').write_text(json.dumps(value))
        assert current_failure_detail(result, start) == ''
