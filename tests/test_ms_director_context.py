import json
import subprocess
import sys
import unittest

from storyatom.contracts import ContractError
from storyatom.package.director_context import compile_director_context
from storyatom.package.projected_store import ProjectedStore


def graph():
    rows = [
        ('scene_0001', {'number': 1}),
        ('chr_0001', {'description': 'Empty room before the rain.'}),
        ('chr_0002', {'description': 'Rain begins.'}),
        ('frame_scene_0001_0001', {'container_id': 'scene_0001', 'delivery_order': 1,
            'chr_ids': ['chr_0001', 'chr_0002'], 'composition': 'An empty room, rain at the window.'}),
        ('frame_scene_0001_0002', {'container_id': 'scene_0001', 'delivery_order': 2,
            'chr_ids': ['chr_0002'], 'composition': 'Rain reflected in the empty room.'}),
    ]
    return {'nodes': [{'cid': cid, 'type': cid.split('_')[0], 'scope': 'full-feature',
        'authored_by': 'frame_agent' if cid.startswith('frame_') else 'story_owner',
        'fields': fields} for cid, fields in rows]}


class DirectorContextTests(unittest.TestCase):
    def export(self, value=None, **kwargs):
        return compile_director_context(ProjectedStore(value or graph()),
            target_id='frame_scene_0001_0001', scope='full-feature', **kwargs)

    def test_exact_source_and_many_to_many_coverage_survive_rehydration(self):
        value = graph()
        first = self.export(value)
        second = self.export(json.loads(json.dumps(value)))
        self.assertEqual(first, second)
        self.assertEqual(first['coverage_edges'][0]['chr_ids'], ['chr_0001', 'chr_0002'])
        other = compile_director_context(ProjectedStore(value), target_id='frame_scene_0001_0002', scope='full-feature')
        self.assertEqual(other['coverage_edges'][0]['chr_ids'], ['chr_0002'])
        authored = next(row for row in first['authored_sources'] if row['object_id'] == 'frame_scene_0001_0001')
        self.assertEqual(authored['fields'], value['nodes'][3]['fields'])

    def test_complete_sources_do_not_fabricate_director_readiness(self):
        result = self.export()
        self.assertTrue(result['source_closure_complete'])
        self.assertFalse(result['director_ready'])
        self.assertIn('FrameIntent', [row['contract'] for row in result['required_director_contracts']])
        self.assertNotIn('frame_intent', result)

    def test_missing_explicit_edge_and_cross_scope_fail_closed(self):
        value = graph()
        value['nodes'][1]['scope'] = 'comic'
        result = self.export(value)
        self.assertFalse(result['source_closure_complete'])
        self.assertIn('chr_0001', result['unresolved_required_ids'])

    def test_missing_coverage_is_a_named_owner_gap(self):
        value = graph()
        del value['nodes'][3]['fields']['chr_ids']
        result = self.export(value)
        finding = next(row for row in result['gaps'] if row['code'] == 'COVERAGE_MAPPING_MISSING')
        self.assertEqual((finding['object_id'], finding['pointer'], finding['owner']),
            ('frame_scene_0001_0001', '/chr_ids', 'frame_agent'))

    def test_prose_is_not_promoted_to_required_reference(self):
        value = graph()
        value['nodes'][3]['fields']['composition'] = 'A note mentions cast_not_in_this_shot as background discussion.'
        self.assertNotIn('cast_not_in_this_shot', self.export(value)['required_ids'])

    def test_provenance_agent_tags_are_not_story_handles_but_story_edges_remain(self):
        value = graph()
        value['nodes'][3]['fields']['tags'] = {'wave': '6', 'kind': 'render', 'authored_by': 'frame_agent'}
        value['nodes'][3]['fields']['authored_by'] = 'cast_agent'
        self.assertTrue(self.export(value)['source_closure_complete'])
        value['nodes'][3]['fields']['tags']['lane'] = 'lane_9'
        self.assertIn('lane_9', self.export(value)['unresolved_required_ids'])
        value['nodes'][3]['fields']['cast_id'] = 'cast_missing'
        self.assertIn('cast_missing', self.export(value)['unresolved_required_ids'])

    def test_changed_source_changes_digest_and_overflow_is_explicit(self):
        before = self.export()
        value = graph()
        value['nodes'][1]['fields']['description'] = 'An authored correction.'
        self.assertNotEqual(before['source_context_sha256'], self.export(value)['source_context_sha256'])
        with self.assertRaisesRegex(ContractError, 'CONTEXT_OVERFLOW'):
            self.export(max_objects=1)

    def test_subprocess_uses_graph_projection_without_local_project_path(self):
        request = {'operation': 'director_context', 'projected_graph': graph(),
                   'target_id': 'frame_scene_0001_0001', 'scope': 'full-feature'}
        response = subprocess.run([sys.executable, '-m', 'storyatom.contracts'],
            input=json.dumps(request), text=True, capture_output=True, check=False)
        self.assertEqual(response.returncode, 0, response.stdout)
        self.assertTrue(json.loads(response.stdout)['result']['source_closure_complete'])


if __name__ == '__main__':
    unittest.main()
