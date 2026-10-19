// Representative host-sized form fixtures; no deployment credentials or source copying.
import { issueNodeForm, publicNodeForm } from '../service/node_forms.mjs';
export function createCompactFormFixture({ stage = 'cleanup', node_count = stage === 'cleanup' ? 100 : 200 } = {}) {
  const time_points = Array.from({ length: 30 }, (_, index) => ({
    id: 'time_point_' + String(index + 1).padStart(4, '0'), timeline_order: index,
    source_id: 'source_form_benchmark', source_ordinal: index,
    text: 'A short source passage containing the details for this particular moment.'
  }));
  const nodes = Array.from({ length: node_count }, (_, index) => {
    const kind = ['character', 'location', 'prop', 'action', 'dialogue'][index % 5];
    const name = 'source_entity_' + String(index + 1).padStart(4, '0');
    return { id: kind + '_' + name, kind, version: 1, fields: { name,
      description: 'The source identifies this entity and its activity in the moment.',
      ...(kind === 'dialogue' ? { text: 'The source words spoken in this moment.' } : {})
    }, born_from: [], born_from_pending: true, time_points: [time_points[index % 30].id], relations: [] };
  });
  const graph = { revision: 1, nodes, time_points };
  const issued = issueNodeForm({ form_id: 'form_run_benchmark_0001_2', stage, time_points: time_points.map(point => point.id), graph });
  const form = publicNodeForm(issued), filled = structuredClone(form);
  const row = filled.entries.find(entry => entry.target_id === nodes[0].id);
  row.fields.description = 'The source confirms this character waits patiently.';
  filled.control.completion = 'continue';
  return { graph, time_points, stage, issued, form, filled,
    context: { stage, time_points: time_points.map(point => point.id), stage_complete: false, living_complete: false } };
}
