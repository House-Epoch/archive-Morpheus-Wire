from types import SimpleNamespace

from pipeline.storyatom.packages.execute import ExecutionReport, _emit_clip_activity


def test_paid_subset_does_not_hide_a_required_blocked_clip(monkeypatch):
    markers = []
    monkeypatch.setattr('pipeline.storyatom.packages.execute.emit_activity', lambda **row: markers.append(row))
    playable = [SimpleNamespace(identity=f'clip_{index}', kind='clip') for index in range(1, 6)]
    report = ExecutionReport(planned=playable, completed=['clip_1', 'clip_2', 'clip_3', 'clip_4'],
        progress_clip_ids=[*(row.identity for row in playable), 'clip_6'], progress_completed_clip_ids=['clip_1'])
    _emit_clip_activity(report, playable[-1])
    assert markers == [{'kind': 'clip', 'id': 'clip_5', 'action': 'render', 'done': 4, 'total': 6}]
    assert len(report.planned) == 5  # counter visibility cannot widen paid selection
