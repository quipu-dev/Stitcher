import { sortEdges } from './output.mjs';

function targetOf(reference) {
  if (reference.target_id) return reference.target_id;
  if (reference.resolution === 'asset') {
    return `asset:${reference.module_specifier || reference.target_fqn || '?'}`;
  }
  if (reference.module_specifier) {
    return `module:${reference.module_specifier}`;
  }
  if (reference.resolution === 'external' && reference.target_fqn) {
    return `external:${reference.target_fqn}`;
  }
  if (reference.resolution === 'unresolved') {
    const file = reference.source_file_id.startsWith('file:')
      ? reference.source_file_id.slice('file:'.length)
      : reference.source_file_id;
    return `unresolved:${file}:${reference.range.start[0]}:${reference.range.start[1]}`;
  }
  if (reference.target_fqn) return `symbol:${reference.target_fqn}`;
  return 'symbol:?';
}

export function collectEdges({ symbols, references }) {
  const edges = [];
  const seen = new Set();

  const add = (edge) => {
    const key = [
      edge.source,
      edge.kind,
      edge.target,
      edge.range.start[0],
      edge.range.start[1],
      edge.range.end[0],
      edge.range.end[1],
      edge.module_specifier || '',
      edge.imported_name || '',
      edge.is_reexport ? '1' : '0',
    ].join('\u0000');
    if (seen.has(key)) return;
    seen.add(key);
    edges.push(edge);
  };

  for (const symbol of symbols) {
    if (symbol.kind === 'module') continue;
    add({
      source: symbol.file_id,
      target: symbol.id,
      kind: 'contains',
      range: symbol.range,
      resolution: 'internal',
      scope_id: symbol.scope_id,
      module_specifier: null,
      module_specifier_range: null,
      imported_name: null,
      local_name: null,
      is_type_only: false,
      is_reexport: false,
      import_kind: null,
    });
    if (symbol.exported) {
      add({
        source: symbol.file_id,
        target: symbol.id,
        kind: 'exports',
        range: symbol.range,
        resolution: 'internal',
        scope_id: symbol.scope_id,
        module_specifier: null,
        module_specifier_range: null,
        imported_name: null,
        local_name: null,
        is_type_only: false,
        is_reexport: false,
        import_kind: null,
      });
    }
  }

  for (const reference of references) {
    add({
      source: reference.source_file_id,
      target: targetOf(reference),
      kind: reference.edge_kind || 'references',
      range: reference.range,
      resolution: reference.resolution || 'unresolved',
      scope_id: reference.scope_id,
      module_specifier: reference.module_specifier,
      module_specifier_range: reference.module_specifier_range || null,
      imported_name: reference.imported_name,
      local_name: reference.local_name,
      is_type_only: reference.is_type_only,
      is_reexport: reference.is_reexport,
      import_kind: reference.import_kind,
    });
  }

  return sortEdges(edges);
}
