// Code-issued forms: the host fills text only; IDs, routes, choices and shape are immutable.
// Authority: 01 §§4-5, 02 v0.3, 03 §2, and 10 slots 2-5.
import { buildNodeId, kindOf, isTimePointId } from './level_contract.mjs';
import { allowedKindsForStage, RELATION_RULES, validateGraphChanges, validationFlag } from './graph_validator.mjs';
import { issueTimelinePlacement, compileTimelinePlacement } from './timeline_placement.mjs';

const clone = value => structuredClone(value);
const plain = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const canonicalKey = value => typeof value === 'string' && /^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$/.test(value);
const list = value => value.split(/\r?\n/).map(item => item.trim()).filter(Boolean);
const unique = values => [...new Set(values)];
const textField = (glossary, optional = true, values) => ({ glossary, optional, format: 'text', ...(values ? { values } : {}) });
const referenceField = (glossary, kinds, multiple = false, nullable = false) =>
  ({ glossary, optional: true, format: 'reference', kinds, multiple, nullable });
const baseFields = {
  name: textField('The fullest name stated in the source, with titles attached.', false),
  description: textField('What this node records, in plain words grounded in the source or confirmed knowledge.'),
  confidence: textField('Confidence in this entry, written as a number from zero to one.'),
  basis: textField('Whether source words or interpreted knowledge support this entry.', false, ['source', 'knowledge'])
};
const specialised = {
  media_style: { preset_words: textField('The confirmed preset words that define this media style.') },
  character: {
    cast_kind: textField('A named cast member, one unnamed extra, or a group appearing together.', true, ['cast', 'extra', 'group']),
    appearance_age: textField('The stated age, verbatim; age is identity evidence, not a state.'),
    appearance_hair: textField('The stated hair appearance, verbatim.'),
    appearance_clothing: textField('The stated clothing appearance, verbatim.'),
    appearance_face: textField('The stated face appearance, verbatim.'),
    appearance_condition: textField('The stated bodily condition, verbatim.'),
    appearance_mark: textField('A stated distinguishing mark, verbatim.'),
    marks: textField('Recurring distinguishing details, one stated detail per line.'),
    members: textField('Names given for members of a group, one name per line.'),
    identity_of: referenceField('The cast member whose age identity this is, or none for a base.', ['character'], false, true),
    positioned_at: referenceField('The location where the source states this character is positioned.', ['location']),
    position: textField('The exact source words describing the character position.')
  },
  location: {
    setting: textField('Whether the source states the location is interior or exterior.', true, ['interior', 'exterior']),
    appearance: textField('The stated physical appearance of this location.'),
    contents: textField('Fixed features and sitting props stated here, one item per line.'),
    condition: textField('Physical change to this location stated in this moment.'),
    parent: referenceField('The containing location, or none for a top-level place.', ['location'], false, true)
  },
  prop: {
    appearance: textField('The stated physical appearance of this object.'),
    owner: referenceField('The cast member who owns this prop, or none when it has no owner.', ['character'], false, true),
    state: textField('Held when in use or worn; sitting when set down or unused.', true, ['held', 'sitting']),
    condition: textField('The physical condition stated for this prop in this moment.'),
    held_by: referenceField('The cast member holding or using this prop, when the source shows who.', ['character'])
  },
  wardrobe: {
    appearance: textField('The stated appearance of this distinct outfit.'),
    worn_by: referenceField('Each cast member wearing this outfit.', ['character'], true)
  },
  action: {
    done_by: referenceField('The character, prop or location that causes this action.', ['character', 'prop', 'location']),
    involves: referenceField('The props, characters and locations this action touches or moves.', ['prop', 'character', 'location'], true)
  },
  dialogue: {
    text: textField('The exact speech or on-screen words, verbatim, without summary.', false),
    dialogue_kind: textField('On-screen text has no speaker; spoken dialogue is speech.', true, ['speech', 'on_screen_text']),
    spoken_by: referenceField('The cast member speaking this dialogue.', ['character'])
  },
  faction: {
    members: referenceField('Cast members belonging to this faction.', ['character'], true),
    basis: textField('The shared reason this faction exists.', true, ['workplace', 'uniform', 'allegiance', 'family', 'other'])
  },
  relationship: {
    from: referenceField('The cast member from whom the relationship is described.', ['character']),
    to: referenceField('The other cast member in this relationship.', ['character']),
    relationship_type: textField('The relationship stated or supported by the source.')
  }
};

export function stageKinds(stage, confirmedKinds = []) { return allowedKindsForStage(stage, confirmedKinds); }

function definitions(kind, stage) {
  const result = { ...baseFields, ...(specialised[kind] || {}) };
  if (kind === 'faction') result.evidence_basis = baseFields.basis;
  if (stage === 'extract') {
    delete result.parent;
    delete result.worn_by;
    delete result.identity_of;
  }
  return result;
}

function operationDefinitions(operation, kind) {
  if (operation === 'merge') return {
    merge_members: referenceField('Same-kind nodes the evidence proves are this one thing.', [kind], true),
    reason: textField('One sentence explaining the source evidence for this merge.', false)
  };
  if (operation === 'split') return {
    name: textField('The full name of the group member who now appears alone.', false),
    group: referenceField('The existing group this independently appearing character belongs to.', ['character'])
  };
  if (operation === 'remove') return {
    confirmation: textField('Select remove to remove this node from active truth while preserving history.', false, ['remove'])
  };
  return null;
}

export function defaultEntryDescriptors({ stage, graph, time_points, confirmed_kinds = [] }) {
  const kinds = allowedKindsForStage(stage, confirmed_kinds), points = new Set(time_points.map(point => typeof point === 'string' ? point : point.id));
  const createKinds = stage === 'cleanup' ? kinds.filter(kind => kindOf(kind).level <= 'L4') : kinds;
  const descriptors = createKinds.map(kind => ({ kind }));
  for (const node of graph.nodes) if (kinds.includes(node.kind) &&
    (['living', 'graph_change'].includes(stage) || node.time_points?.some(point => points.has(point)) || ['genre', 'theme'].includes(node.kind))) {
    descriptors.push({ kind: node.kind, target_id: node.id });
  }
  const mergeKinds = stage === 'cleanup' ? ['character', 'location', 'prop'] : ['living', 'rehydrate', 'graph_change'].includes(stage) ? kinds : [];
  for (const kind of mergeKinds) if (graph.nodes.filter(node => node.kind === kind).length > 1) descriptors.push({ kind, operation: 'merge' });
  if (['cleanup', 'rehydrate'].includes(stage) && graph.nodes.some(node => node.kind === 'character' && node.fields?.cast_kind === 'group')) {
    descriptors.push({ kind: 'character', operation: 'split' });
  }
  if (['living', 'rehydrate', 'graph_change'].includes(stage)) for (const kind of kinds) if (graph.nodes.some(node => node.kind === kind)) descriptors.push({ kind, operation: 'remove' });
  return descriptors;
}

function choiceLabel(node) {
  return kindOf(node.kind).label + ': ' + (node.fields?.name || node.fields?.text || node.id);
}

function initialContent(node, key) {
  if (!node) return '';
  if (key === 'name') return node.fields?.name || '';
  if (key.startsWith('appearance_')) return String(node.fields?.appearance?.[key.slice('appearance_'.length)] || '');
  const value = node.fields?.[key];
  return Array.isArray(value) ? value.join('\n') : value == null ? '' : String(value);
}


function buildCatalog(graph, descriptors, pointIds) {
  const nodes = graph.nodes.map(node => ({ label: choiceLabel(node), kind: node.kind, node_id: node.id }));
  const counts = new Map();
  for (const option of nodes) counts.set(option.label, (counts.get(option.label) || 0) + 1);
  for (let index = 0; index < nodes.length; index++) if (counts.get(nodes[index].label) > 1) nodes[index].label += ' choice ' + String(index + 1).padStart(4, '0');
  return {
    nodes,
    entries: descriptors.filter(entry => !entry.target_id && ['write', 'split'].includes(entry.operation)).map(entry => ({
      label: kindOf(entry.kind).label + ' entry ' + entry.entry_id.slice('form_entry_'.length), kind: entry.kind, entry_id: entry.entry_id
    })),
    moments: pointIds.map((time_point_id, index) => ({
      label: 'Moment ' + String(index + 1).padStart(4, '0'), time_point_id
    }))
  };
}

function schemaFor(kind, operation, stage, pointCount) {
  const fields = clone(operationDefinitions(operation, kind) || definitions(kind, stage));
  for (const [key, definition] of Object.entries(fields)) {
    if (definition.format !== 'reference') continue;
    const relation = key === 'parent' ? 'inside' : Object.hasOwn(RELATION_RULES, key) ? key : null;
    if (relation && relation !== 'inside') {
      definition.at_moment = true;
      if (pointCount > 1 && !definition.multiple) { definition.multiple = true; definition.per_time_point_single = true; }
    }
  }
  return { fields, selectors: {
    existing: referenceField('Select an already-known node instead of creating another one.', [kind]),
    born_from: referenceField('Applicable specific parents allowed by the level DAG; pending until living completes.', stage === 'extract' ? [] : kindOf(kind).parents, true),
    time_points: referenceField('The preloaded source moments where this node appears.', ['time_point'], true),
    ...(['merge', 'split'].includes(operation) ? { evidence: referenceField('Source time points that support this merge or split.', ['time_point'], true) } : {})
  } };
}

// entries is code-owned capacity, not a product limit. Every stage may continue with another form.
// Only public_form is sent to the host. Baselines, versions and label-to-ID maps remain in storage.
export function issueNodeForm({ form_id, stage, time_points, graph, entries, source_id, confirmed_kinds = [] }) {
  if (!canonicalKey(form_id) || !form_id.startsWith('form_')) throw new TypeError('A code-issued canonical form ID is required.');
  if (!plain(graph) || !Array.isArray(graph.nodes) || !Array.isArray(graph.time_points)) throw new TypeError('A graph snapshot is required.');
  const kinds = allowedKindsForStage(stage, confirmed_kinds);
  entries ||= defaultEntryDescriptors({ stage, graph, time_points, confirmed_kinds });
  if (!kinds.length || !Array.isArray(entries)) throw new TypeError('A host-filled stage and code-owned entry descriptors are required.');
  const pointIds = time_points.map(point => typeof point === 'string' ? point : point.id);
  if (pointIds.some(id => !isTimePointId(id) || !graph.time_points.some(point => point.id === id))) throw new TypeError('All issued time points must belong to the graph.');
  const baselines = new Map(graph.nodes.map(node => [node.id, node]));
  const descriptors = entries.map((entry, index) => {
    if (!kinds.includes(entry.kind)) throw new TypeError('This stage cannot issue the requested node kind.');
    const node = entry.target_id ? baselines.get(entry.target_id) : null;
    if (entry.target_id && (!node || node.kind !== entry.kind)) throw new TypeError('The issued edit target must exist with the requested kind.');
    const operation = entry.operation || 'write';
    const mergeAllowed = stage === 'cleanup' ? ['character', 'location', 'prop'].includes(entry.kind) : ['living', 'rehydrate', 'graph_change'].includes(stage);
    if (!['write', 'merge', 'split', 'remove'].includes(operation) ||
      (operation === 'merge' && !mergeAllowed) ||
      (operation === 'split' && (!['cleanup', 'rehydrate'].includes(stage) || entry.kind !== 'character' || node)) ||
      (operation === 'remove' && (!['living', 'rehydrate', 'graph_change'].includes(stage) || !node && !graph.nodes.some(item => item.kind === entry.kind)))) {
      throw new TypeError('This operation is not issued in the requested stage.');
    }
    return { entry_id: 'form_entry_' + String(index + 1).padStart(4, '0'), operation, kind: entry.kind, target_id: node?.id || null };
  });
  const catalog = buildCatalog(graph, descriptors, pointIds);
  const nodeLabels = new Map(catalog.nodes.map(option => [option.node_id, option.label]));
  const momentLabels = new Map(catalog.moments.map(option => [option.time_point_id, option.label]));
  const form = {
    form_id, stage, time_points: pointIds, kind_enum: kinds, schema_catalog: {},
    node_catalog: catalog.nodes.map(({ label, kind }) => ({ label, kind })),
    entry_catalog: clone(catalog.entries),
    moment_catalog: catalog.moments.map(({ label }) => ({ label })),
    selection_glossary: {
      references: 'Select exact labels from the catalogs, restricted to the field kinds. For a multiple field, put one selection per line; leave unused fields blank.',
      at_moment: 'For a relation at more than one issued moment, select a node or entry label followed by " at " and its Moment label.',
      none: 'Select none only when the field allows null.',
      position: 'Fixed position text slots follow the issued moment order.'
    },
    entries: [], control: { completion: '' },
    control_glossary: { completion: 'Continue with another batch or mark this stage done.' },
    control_enum: { completion: ['', 'continue', 'done'] }
  };
  for (const descriptor of descriptors) {
    const baseline = baselines.get(descriptor.target_id), key = descriptor.kind + '_' + descriptor.operation;
    const schema = form.schema_catalog[key] ||= schemaFor(descriptor.kind, descriptor.operation, stage, pointIds.length);
    const fields = {};
    if (!descriptor.target_id) fields.existing = '';
    for (const [field, definition] of Object.entries(schema.fields)) {
      if (definition.format === 'reference') {
        const relation = field === 'parent' ? 'inside' : Object.hasOwn(RELATION_RULES, field) ? field : null;
        let selected = [];
        if (relation) {
          for (const edge of baseline?.relations || []) if (edge.relation === relation && nodeLabels.has(edge.target_id)) {
            if (relation === 'inside') {
              if (edge.time_points.some(point => pointIds.includes(point))) selected.push(nodeLabels.get(edge.target_id));
            } else for (const point of edge.time_points) if (momentLabels.has(point)) {
              selected.push(nodeLabels.get(edge.target_id) + (pointIds.length > 1 ? ' at ' + momentLabels.get(point) : ''));
            }
          }
        } else {
          const value = baseline?.fields?.[field];
          const identifiers = Array.isArray(value) ? value : value === undefined ? [] : [value];
          selected = identifiers.map(id => id === null && definition.nullable ? 'none' : nodeLabels.get(id)).filter(Boolean);
        }
        fields[field] = definition.multiple ? unique(selected).join('\n') : selected[0] || '';
      } else fields[field] = field === 'position' && pointIds.length > 1
        ? pointIds.map(point => (baseline?.relations || []).find(edge => edge.relation === 'positioned_at' && edge.time_points.includes(point))?.position || '')
        : initialContent(baseline, field);
    }
    if ('basis' in fields && descriptor.kind !== 'faction' && !fields.basis) fields.basis = 'source';
    if ('evidence_basis' in fields && !fields.evidence_basis) fields.evidence_basis = 'source';
    if (['merge', 'split'].includes(descriptor.operation)) fields.evidence = '';
    fields.born_from = stage === 'extract' ? '' : (baseline?.born_from || []).map(id => nodeLabels.get(id) || momentLabels.get(id)).filter(Boolean).join('\n');
    fields.time_points = catalog.moments.filter(option => stage === 'extract' || baseline?.time_points?.includes(option.time_point_id)).map(option => option.label).join('\n');
    form.entries.push({ ...descriptor, fields });
  }
  if (stage === 'rehydrate') form.timeline_placement = issueTimelinePlacement({ time_points: graph.time_points, source_id });
  return { form_id, stage, public_form: form, private_context: { confirmed_kinds: clone(confirmed_kinds), nodes: clone(graph.nodes), catalog } };
}

export function publicNodeForm(issued) {
  if (!plain(issued?.public_form) || !plain(issued?.private_context)) throw new TypeError('A retained issued form is required.');
  return clone(issued.public_form);
}

function selectorDefinition(form, entry, field) {
  const schema = form.schema_catalog[entry.kind + '_' + entry.operation];
  return schema.fields[field] || schema.selectors[field];
}

// Resolve a single exact text selection. Never materialize the node × moment × entry cross product.
function catalogChoice(issued, entry, field, value) {
  const form = issued.public_form, catalog = issued.private_context.catalog, definition = selectorDefinition(form, entry, field);
  if (!definition || definition.format !== 'reference') return null;
  let label = value, moment;
  if (definition.at_moment) {
    if (catalog.moments.length === 1) moment = catalog.moments[0];
    else {
      const split = value.lastIndexOf(' at Moment ');
      if (split < 0) return null;
      label = value.slice(0, split);
      moment = catalog.moments.find(option => option.label === value.slice(split + 4));
    }
    if (!moment) return null;
  }
  if (label === 'none') return definition.nullable ? { label: value, node_id: null } : null;
  if (definition.kinds.includes('time_point')) {
    const point = catalog.moments.find(option => option.label === label);
    if (point) return { label: value, node_id: point.time_point_id };
  }
  const node = catalog.nodes.find(option => option.label === label && definition.kinds.includes(option.kind));
  if (node && (field === 'existing' || node.node_id !== entry.target_id)) {
    if (field === 'group' && issued.private_context.nodes.find(item => item.id === node.node_id)?.fields?.cast_kind !== 'group') return null;
    return { label: value, node_id: node.node_id, ...(moment ? { time_point_id: moment.time_point_id } : {}) };
  }
  if (field === 'existing' || !['write', 'split'].includes(entry.operation)) return null;
  const target = catalog.entries.find(option => option.label === label && definition.kinds.includes(option.kind) && option.entry_id !== entry.entry_id);
  return target ? { label: value, entry_id: target.entry_id, ...(moment ? { time_point_id: moment.time_point_id } : {}) } : null;
}

function internalFields(form, entry, fields) {
  return Object.fromEntries(Object.entries(fields).map(([field, value]) => [
    field, selectorDefinition(form, entry, field)?.multiple ? list(value) : clone(value)
  ]));
}

function unchangedStructure(issued, filled, mutable, path = '') {
  if (mutable.has(path)) return typeof filled === 'string';
  if (Array.isArray(issued)) return Array.isArray(filled) && issued.length === filled.length && issued.every((value, index) => unchangedStructure(value, filled[index], mutable, path + '/' + index));
  if (plain(issued)) {
    if (!plain(filled)) return false;
    const keys = Object.keys(issued);
    return keys.length === Object.keys(filled).length && keys.every(key => Object.hasOwn(filled, key) && unchangedStructure(issued[key], filled[key], mutable, path + '/' + key));
  }
  return issued === filled;
}

export function compileNodeForm(retained, answer, graph, context = {}) {
  let issued = retained?.public_form, filled = answer;
  const mutable = new Set(['/control/completion']), flags = [], rejectionFlags = [];
  const reject = (code, target, message) => rejectionFlags.push(validationFlag(code, target, message));
  if (!plain(issued) || !Array.isArray(issued.entries) || !plain(retained?.private_context)) {
    return { accepted: false, nodes: [], flags: [validationFlag('unknown_form', 'graph', 'The form must be issued and retained by code.')], done: false };
  }
  issued.entries.forEach((entry, index) => {
    for (const [key, value] of Object.entries(entry.fields)) {
      if (Array.isArray(value)) value.forEach((_, slot) => mutable.add('/entries/' + index + '/fields/' + key + '/' + slot));
      else mutable.add('/entries/' + index + '/fields/' + key);
    }
  });
  issued.timeline_placement?.rows.forEach((_, index) => {
    mutable.add('/timeline_placement/rows/' + index + '/fields/position');
    mutable.add('/timeline_placement/rows/' + index + '/fields/anchor');
  });
  if (!unchangedStructure(issued, filled, mutable)) {
    return { accepted: false, nodes: [], flags: [validationFlag('form_shape_mismatch', issued.form_id, 'Only the issued text fields may change; IDs, choices, entries and JSON shape are owned by code.')], done: false };
  }
  let timeline = {};
  if (issued.timeline_placement) {
    try { timeline = compileTimelinePlacement({ issued: issued.timeline_placement, filled: filled.timeline_placement }); }
    catch (error) {
      return { accepted: false, nodes: [], flags: [validationFlag(error.code.toLowerCase(), issued.form_id, 'Choose a preloaded before, after, or end placement and its applicable existing moment.')], done: false };
    }
  }
  const completion = filled.control.completion;
  if (!issued.control_enum.completion.includes(completion)) reject('invalid_completion', issued.form_id, 'Choose continue or done from the issued control.');
  const done = completion === 'done';
  const publicForm = issued;
  issued = { ...publicForm, context: retained.private_context, entries: publicForm.entries.map(entry => ({
    ...entry, definitions: publicForm.schema_catalog[entry.kind + '_' + entry.operation].fields,
    initial_fields: internalFields(publicForm, entry, entry.fields),
    expected_version: retained.private_context.nodes.find(node => node.id === entry.target_id)?.version || 0
  })) };
  filled = { ...answer, entries: answer.entries.map(entry => ({ ...entry, fields: internalFields(publicForm, entry, entry.fields) })) };
  const baselines = new Map(issued.context.nodes.map(node => [node.id, node]));
  const candidates = new Map();
  const optionFor = (entry, field, value) => {
    if (!value) return null;
    const option = catalogChoice(retained, entry, field, value);
    if (!option) reject('unissued_choice', entry.entry_id, 'Choose only an option preloaded for ' + field + '.');
    return option || null;
  };
  for (let index = 0; index < issued.entries.length; index++) {
    const entry = issued.entries[index], values = filled.entries[index].fields;
    if (JSON.stringify(values) === JSON.stringify(entry.initial_fields)) continue;
    const selected = !entry.target_id && values.existing ? optionFor(entry, 'existing', values.existing)?.node_id : entry.target_id;
    const baseline = selected ? baselines.get(selected) : null;
    if (entry.operation === 'merge' && !baseline) { reject('merge_target_required', entry.entry_id, 'Select the existing member with the fullest source-supported name.'); continue; }
    const name = values.name || baseline?.fields?.name;
    if (entry.operation === 'remove' && !baseline) { reject('remove_target_required', entry.entry_id, 'Select the existing node to remove.'); continue; }
    const id = selected || buildNodeId(entry.kind, name);
    if (!id || !name) { reject('node_name_required', entry.entry_id, 'An actual node entry needs its full name or an issued existing-node selection.'); continue; }
    candidates.set(entry.entry_id, { entry, values, baseline, id, name });
  }
  const resolve = (entry, field, value) => {
    const option = optionFor(entry, field, value);
    if (!option) return undefined;
    if (Object.hasOwn(option, 'node_id')) return option.node_id;
    const candidate = candidates.get(option.entry_id);
    if (!candidate) reject('unused_entry_reference', entry.entry_id, 'The selected new-node entry must be filled in this batch.');
    return candidate?.id;
  };
  const nodes = [], operations = [], audit = [];
  for (const { entry, values, baseline, id, name } of candidates.values()) {
    if (entry.operation !== 'write') {
      operations.push({ entry, values, baseline, id, name });
      continue;
    }
    const fields = { ...clone(baseline?.fields || {}), name }, relations = clone(baseline?.relations || []);
    const at = unique(values.time_points.filter(Boolean).map(value => resolve(entry, 'time_points', value)).filter(Boolean));
    const parents = issued.stage === 'extract' || (baseline && !entry.target_id && values.born_from.every(value => !value)) ? [...(baseline?.born_from || [])]
      : unique(values.born_from.filter(Boolean).map(value => resolve(entry, 'born_from', value)).filter(Boolean));
    const node = { id, kind: entry.kind, expected_version: baseline?.version || entry.expected_version,
      fields, born_from: parents, born_from_pending: parents.length === 0 && !['genre', 'theme'].includes(entry.kind),
      time_points: unique([...(baseline?.time_points || []).filter(point => issued.stage === 'extract' || !entry.target_id || !issued.time_points.includes(point)), ...at]), relations };
    for (let index = relations.length - 1; index >= 0; index--) {
      const retained = relations[index].time_points.filter(point => node.time_points.includes(point));
      if (retained.length) relations[index] = { ...relations[index], time_points: retained };
      else relations.splice(index, 1);
    }
    for (const [field, definition] of Object.entries(entry.definitions)) {
      const value = field === 'name' ? name : values[field];
      const empty = Array.isArray(value) ? value.every(item => !item) : value === '';
      const fieldRelation = field === 'parent' ? 'inside' : Object.hasOwn(RELATION_RULES, field) ? field : null;
      if (fieldRelation && (JSON.stringify(value) !== JSON.stringify(entry.initial_fields[field]) || (!entry.target_id && !empty) || (field === 'positioned_at' && JSON.stringify(values.position) !== JSON.stringify(entry.initial_fields.position)))) {
        for (let index = relations.length - 1; index >= 0; index--) if (relations[index].relation === fieldRelation) {
          const remaining = fieldRelation === 'inside' ? [] : relations[index].time_points.filter(point => !issued.time_points.includes(point));
          if (remaining.length) relations[index] = { ...relations[index], time_points: remaining };
          else relations.splice(index, 1);
        }
      }
      if (empty) {
        if (definition.optional && entry.target_id && JSON.stringify(value) !== JSON.stringify(entry.initial_fields[field])) {
          if (field.startsWith('appearance_')) {
            const component = field.slice('appearance_'.length);
            if (plain(fields.appearance)) delete fields.appearance[component];
            for (const point of issued.time_points) if (plain(fields.appearance_evidence?.[point])) delete fields.appearance_evidence[point][component];
          } else if (!fieldRelation) delete fields[field];
          audit.push({ operation: 'clear', target_id: id, fields: [field], time_points: [...issued.time_points] });
        }
        if (!definition.optional) reject('required_field_empty', id, 'Fill the required ' + field + ' field.');
        else flags.push({ id: 'flag_optional_field_' + id + '_' + field, source: 'system', kind: 'optional_field_empty', target: id,
          message: 'The optional ' + field + ' field is empty.', status: 'open' });
        continue;
      }
      if (definition.values && !definition.values.includes(value)) { reject('invalid_enum', id, 'Choose a preloaded value for ' + field + '.'); continue; }
      if (field === 'confidence') {
        const confidence = Number(value);
        if (!Number.isFinite(confidence) || confidence < 0 || confidence > 1 || !value.trim()) reject('invalid_confidence', id, 'Confidence must be a number between zero and one.');
        else fields.confidence = confidence;
      } else if (definition.format === 'reference') {
        if (fieldRelation && entry.target_id && JSON.stringify(value) === JSON.stringify(entry.initial_fields[field]) &&
          !(field === 'positioned_at' && JSON.stringify(values.position) !== JSON.stringify(entry.initial_fields.position))) continue;
        const selections = (Array.isArray(value) ? value : [value]).filter(Boolean).map(item => ({
          target_id: resolve(entry, field, item), option: optionFor(entry, field, item)
        })).filter(item => item.target_id !== undefined);
        const relation = field === 'parent' ? 'inside' : Object.hasOwn(RELATION_RULES, field) ? field : null;
        if (relation) {
          const perPoint = new Map();
          for (const { target_id, option } of selections.filter(item => item.target_id)) {
            const edge = { relation, target_id, time_points: option.time_point_id ? [option.time_point_id] : at.length ? at : node.time_points };
            const position = Array.isArray(values.position) ? values.position[issued.time_points.indexOf(option.time_point_id)] : values.position;
            if (relation === 'positioned_at' && position) edge.position = position;
            if (definition.per_time_point_single && perPoint.has(option.time_point_id) && perPoint.get(option.time_point_id) !== target_id) {
              reject('multiple_relation_targets', id, 'This relation permits one target per time point.');
            }
            perPoint.set(option.time_point_id, target_id);
            if (!relations.some(item => JSON.stringify(item) === JSON.stringify(edge))) relations.push(edge);
          }
        } else {
          const selected = selections.map(item => item.target_id);
          fields[field] = definition.multiple ? unique(selected) : selected[0] ?? null;
        }
      } else if (field === 'position') {
        // Position is carried on its positioned_at relation, not a second node-level truth.
      } else if (field.startsWith('appearance_')) {
        if (entry.target_id && value === entry.initial_fields[field]) continue;
        const component = field.slice('appearance_'.length);
        const appearance = plain(fields.appearance) ? fields.appearance : {};
        fields.appearance = { ...appearance, [component]: issued.stage === 'extract' && appearance[component] ? appearance[component] : value };
        fields.appearance_evidence = clone(fields.appearance_evidence || {});
        for (const point of at) fields.appearance_evidence[point] = { ...(fields.appearance_evidence[point] || {}), [component]: value };
      } else if (['marks', 'contents', 'members'].includes(field)) {
        fields[field] = issued.stage === 'extract'
          ? unique([...(Array.isArray(fields[field]) ? fields[field] : []), ...list(value)])
          : unique(list(value));
      }
      else {
        if (field === 'condition' && entry.target_id && value === entry.initial_fields[field]) continue;
        fields[field] = value;
        if (field === 'condition') {
          fields.condition_evidence = clone(fields.condition_evidence || {});
          for (const point of at) fields.condition_evidence[point] = value;
        }
      }
    }
    if (entry.kind === 'dialogue' && values.dialogue_kind === 'on_screen_text') {
      const speakers = Array.isArray(values.spoken_by) ? values.spoken_by : [values.spoken_by];
      if (speakers.some(Boolean)) reject('on_screen_text_speaker', id, 'On-screen text must not select a speaker.');
      node.relations = relations.flatMap(relation => {
        if (relation.relation !== 'spoken_by') return [relation];
        const retained = relation.time_points.filter(point => !at.includes(point));
        return retained.length ? [{ ...relation, time_points: retained }] : [];
      });
    }
    nodes.push(node);
  }
  const mutation = compileOperations({ issued, operations, nodes, baselines, resolve, reject, audit });
  if (rejectionFlags.length) return { accepted: false, nodes: [], removals: [], flags: rejectionFlags, done: false };
  const validationContext = {
    ...context, validate_all: context.validate_all || !!context.living_complete, stage: issued.stage,
    confirmed_kinds: issued.context.confirmed_kinds, stage_complete: done, time_points: issued.time_points,
    removals: mutation.removals, structural_rewrites: mutation.structural_rewrites
  };
  const validation = validateGraphChanges(graph, mutation.nodes, validationContext);
  return { accepted: validation.accepted, nodes: validation.accepted ? mutation.nodes : [],
    removals: validation.accepted ? mutation.removals : [], audit: validation.accepted ? audit : [], flags: [...flags, ...validation.flags],
    ...(validation.accepted ? timeline : {}), validation_context: validationContext, done: validation.accepted && done };
}

const referenceFields = ['identity_of', 'owner', 'members', 'from', 'to', 'split_from', 'contents'];
function unionContent(left, right) {
  if (left === undefined) return clone(right);
  if (right === undefined) return clone(left);
  if (JSON.stringify(left) === JSON.stringify(right)) return clone(left);
  if (plain(left) && plain(right)) return Object.fromEntries(unique([...Object.keys(left), ...Object.keys(right)])
    .map(key => [key, unionContent(left[key], right[key])]));
  const values = [...(Array.isArray(left) ? left : [left]), ...(Array.isArray(right) ? right : [right])];
  return [...new Map(values.map(value => [JSON.stringify(value), clone(value)])).values()];
}

function compileOperations({ issued, operations, nodes, baselines, resolve, reject, audit }) {
  const writes = new Map(nodes.map(node => [node.id, node])), removed = new Map(), redirects = new Map(), structural = new Set();
  const editable = id => {
    if (writes.has(id)) return writes.get(id);
    const original = baselines.get(id);
    if (!original) return null;
    const node = { id, kind: original.kind, expected_version: original.version, fields: clone(original.fields),
      born_from: [...original.born_from], born_from_pending: original.born_from_pending,
      time_points: [...original.time_points], relations: clone(original.relations || []) };
    writes.set(id, node); structural.add(id);
    return node;
  };
  const evidenceFor = (entry, values) => unique(values.evidence.filter(Boolean).map(value => resolve(entry, 'evidence', value)).filter(Boolean));
  for (const operation of operations) {
    const { entry, values, baseline, id, name } = operation;
    if (entry.operation === 'remove') {
      if (values.confirmation !== 'remove') { reject('removal_confirmation_required', id, 'Choose remove in the issued removal form.'); continue; }
      removed.set(id, { id, expected_version: baseline.version });
      continue;
    }
    const evidence = evidenceFor(entry, values);
    if (!evidence.length) { reject('operation_evidence_required', id, 'This merge or split needs source evidence time points.'); continue; }
    if (entry.operation === 'split') {
      const groupId = resolve(entry, 'group', values.group), group = baselines.get(groupId);
      if (!group || group.kind !== 'character' || group.fields?.cast_kind !== 'group') {
        reject('split_group_required', id, 'Select the existing group whose member appears independently.'); continue;
      }
      if (baselines.has(id) || writes.has(id)) { reject('split_member_exists', id, 'A split creates a distinct new member; select an existing character through a write form.'); continue; }
      writes.set(id, { id, kind: 'character', expected_version: 0,
        fields: { name, cast_kind: 'cast' }, time_points: evidence,
        born_from: [], born_from_pending: true, relations: [] });
      audit.push({ operation: 'split', target_id: id, group_id: groupId, time_points: evidence });
      continue;
    }
    if (!values.reason.trim()) { reject('merge_reason_required', id, 'Supply the one-sentence source reason for this merge.'); continue; }
    if (!baseline) { reject('merge_target_required', id, 'Select the existing member with the fullest source-supported name as the merge target.'); continue; }
    const members = unique([baseline.id, ...values.merge_members.filter(Boolean).map(value => resolve(entry, 'merge_members', value)).filter(Boolean)]);
    if (members.length < 2 || members.some(member => baselines.get(member)?.kind !== entry.kind)) {
      reject('merge_members_invalid', id, 'Merge at least two existing nodes of the same kind.'); continue;
    }
    if (members.some(member => ['location_black', 'location_intro_screen'].includes(member)) || ['location_black', 'location_intro_screen'].includes(id)) {
      reject('protected_location_merge', id, 'Black and intro-screen locations must never be merged.'); continue;
    }
    if (members.some(member => removed.has(member) || redirects.has(member))) {
      reject('overlapping_mutation', id, 'A member cannot participate in more than one removal or merge in a batch.'); continue;
    }
    const target = editable(id);
    for (const memberId of members) {
      const member = writes.get(memberId) || baselines.get(memberId);
      for (const key of ['contents', 'appearance', 'condition']) if (member.fields[key] !== undefined) target.fields[key] = unionContent(target.fields[key], member.fields[key]);
      for (const key of ['appearance_evidence', 'condition_evidence']) if (member.fields[key] !== undefined) target.fields[key] = unionContent(target.fields[key], member.fields[key]);
      target.born_from = unique([...target.born_from, ...member.born_from]);
      target.time_points = unique([...target.time_points, ...member.time_points]);
      target.relations = [...new Map([...target.relations, ...(member.relations || [])].map(value => [JSON.stringify(value), clone(value)])).values()];
      if (memberId !== id) {
        removed.set(memberId, { id: memberId, expected_version: baselines.get(memberId).version });
        redirects.set(memberId, id);
      }
    }
    delete target.fields.merge_evidence;
    audit.push({ operation: 'merge', target_id: id, members, time_points: evidence, reason: values.reason });
    target.born_from_pending = target.born_from.length === 0 && !['genre', 'theme'].includes(target.kind);
    writes.set(id, target); structural.delete(id);
  }
  const rewrittenValue = value => {
    if (Array.isArray(value)) return unique(value.map(rewrittenValue).filter(item => item !== null));
    if (typeof value === 'string' && redirects.has(value)) return redirects.get(value);
    if (typeof value === 'string' && removed.has(value)) return null;
    return value;
  };
  const candidates = new Map([...baselines, ...writes]);
  for (const [id, original] of candidates) {
    if (removed.has(id)) continue;
    const parents = unique(original.born_from.map(parent => redirects.get(parent) || parent).filter(parent => !removed.has(parent)));
    const relations = [...new Map((original.relations || []).map(relation => ({
      ...clone(relation), target_id: redirects.get(relation.target_id) || relation.target_id
    })).filter(relation => !removed.has(relation.target_id)).map(relation => [JSON.stringify(relation), relation])).values()];
    const fields = clone(original.fields);
    for (const key of referenceFields) if (Object.hasOwn(fields, key)) fields[key] = rewrittenValue(fields[key]);
    if (JSON.stringify(parents) !== JSON.stringify(original.born_from) ||
        JSON.stringify(relations) !== JSON.stringify(original.relations || []) || JSON.stringify(fields) !== JSON.stringify(original.fields)) {
      const node = editable(id);
      node.born_from = parents; node.relations = relations; node.fields = fields;
      node.born_from_pending = !parents.length && !['genre', 'theme'].includes(node.kind);
    }
  }
  const active = new Map([...baselines, ...writes]);
  const children = new Map(), containing = new Map();
  for (const [id, node] of active) {
    if (removed.has(id)) continue;
    for (const relation of node.relations || []) if (relation.relation === 'inside' && !removed.has(relation.target_id)) {
      containing.set(id, relation.target_id);
      children.set(relation.target_id, [...(children.get(relation.target_id) || []), id]);
    }
  }
  const affectedParents = new Set([...writes.values()].filter(node => node.kind === 'location').map(node => node.id));
  for (const id of new Set([...writes.keys(), ...removed.keys()])) {
    for (const node of [baselines.get(id), writes.get(id)].filter(Boolean)) for (const relation of node.relations || []) {
      if (relation.relation === 'inside') affectedParents.add(relation.target_id);
    }
  }
  for (const [id, node] of active) if (node.kind === 'location' && affectedParents.has(id) && !removed.has(id)) {
    const prior = Array.isArray(node.fields.contents) ? node.fields.contents : [];
    const contents = unique([...prior.filter(value => active.get(value)?.kind !== 'location' || containing.get(value) === id), ...(children.get(id) || [])]);
    if (JSON.stringify(prior) !== JSON.stringify(contents)) editable(id).fields.contents = contents;
  }
  for (const id of removed.keys()) {
    if (nodes.some(node => node.id === id)) reject('write_removed_node', id, 'A node cannot be edited and removed in the same form batch.');
    writes.delete(id); structural.delete(id);
  }
  return { nodes: [...writes.values()], removals: [...removed.values()], structural_rewrites: [...structural] };
}