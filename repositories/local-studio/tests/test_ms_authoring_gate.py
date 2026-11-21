from pathlib import Path
from unittest.mock import patch

import pytest

from pipeline.storyatom.packages.planner import plan_packages
from pipeline.storyatom.packages.reader import PackageIncompleteError, PackageManifest
from pipeline.storyatom.packages.registry import PackageRegistry


@pytest.mark.parametrize('only', [None, ['frame_1'], []])
@pytest.mark.parametrize('force', [False, True])
def test_global_authoring_gap_blocks_before_recovery_or_asset_adoption(tmp_path, only, force):
    manifest = PackageManifest(
        path=Path('generation_packages.json'), format='storyatom.generation_packages.v1',
        families=('frame',), package_count=1,
        packages=({'package_kind': 'frame', 'frame_id': 'frame_1', 'provider_ready': True},),
        gaps=({'kind': 'authoring_incomplete', 'where': 'chrono_agent:main',
               'detail': 'Author did not finish'},),
    )
    registry = PackageRegistry.from_manifest(manifest)
    with patch('pipeline.storyatom.packages.planner.resolve_bindings') as resolve:
        with pytest.raises(PackageIncompleteError, match='authoring_incomplete'):
            plan_packages(tmp_path, registry, only=only, force=force, state={})
        resolve.assert_not_called()
