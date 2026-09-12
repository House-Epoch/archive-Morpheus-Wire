"""The Morpheus read projection consumes real published Story Atom receipts."""
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from core.vendor_pins import vendors_root
from pipeline.storyatom.authoring_checkpoint import OUTLINE_WAVES, preserved_chrono_frontier, unfinished_authorship

SEED = '''
import shutil,sys
from tests.test_chrono_publication import ChronoPublicationTests
case=ChronoPublicationTests();case.setUp()
try:
    case.publish()
    case.store.close()
    shutil.copyfile(case.path,sys.argv[1])
finally:
    case.doCleanups()
'''


@pytest.fixture
def checkpoint(tmp_path):
    sandbox = tmp_path/'publication'
    sandbox.mkdir()
    subprocess.run([sys.executable, '-c', SEED, str(sandbox/'store.db')], cwd=vendors_root()/'story_atom', check=True, capture_output=True)
    return sandbox


def test_paid_failure_remains_unchanged_but_published_chrono_is_accepted(checkpoint):
    with sqlite3.connect(checkpoint/'store.db') as con:
        before = con.execute('select * from authoring_calls').fetchall()
        assert con.execute('select status from authoring_calls').fetchone()[0] == 'incomplete'
    assert unfinished_authorship(checkpoint, 'feature-length') == ()
    assert preserved_chrono_frontier(checkpoint, OUTLINE_WAVES, 'feature-length') == ('3.2','3.4','3.5')
    with sqlite3.connect(checkpoint/'store.db') as con:
        assert con.execute('select * from authoring_calls').fetchall() == before


@pytest.mark.parametrize('change', [
    "UPDATE nodes SET body='changed' WHERE cid='chr_0001' AND is_current=1",
    "UPDATE edges SET is_current=1 WHERE from_cid='chr_0002'",
    "UPDATE authoring_publications SET accepted_artifact='changed'",
])
def test_changed_artifact_cannot_become_an_ordinary_retry(checkpoint, change):
    with sqlite3.connect(checkpoint/'store.db') as con:
        con.execute(change)
    assert unfinished_authorship(checkpoint, 'feature-length') == ('chrono_agent:main',)
    with pytest.raises(ValueError, match='provider retry is prohibited'):
        preserved_chrono_frontier(checkpoint, OUTLINE_WAVES, 'feature-length')
