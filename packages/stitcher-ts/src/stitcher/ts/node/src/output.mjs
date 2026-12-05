import fs from 'node:fs';

/**
 * Locale-independent string comparison.
 *
 * `localeCompare` changes ordering with the host locale and would make two
 * exports differ byte-for-byte. All map/status ordering uses codepoint order.
 */
export function compareText(a, b) {
  if (a === b) return 0;
  return a < b ? -1 : 1;
}

export function writeJson(filePath, data) {
  fs.writeFileSync(filePath, `${JSON.stringify(data, null, 2)}\n`, 'utf8');
}

function canonicalize(value) {
  if (Array.isArray(value)) return value.map(canonicalize);
  if (value && typeof value === 'object') {
    const sorted = {};
    for (const key of Object.keys(value).sort(compareText)) {
      sorted[key] = canonicalize(value[key]);
    }
    return sorted;
  }
  return value;
}

export function writeJsonl(filePath, rows) {
  const handle = fs.openSync(filePath, 'w');
  try {
    let count = 0;
    for (const row of rows) {
      fs.writeSync(handle, `${JSON.stringify(canonicalize(row))}\n`, null, 'utf8');
      count += 1;
    }
    return count;
  } finally {
    fs.closeSync(handle);
  }
}

export function sortFiles(files) {
  return [...files].sort((a, b) => compareText(a.path, b.path));
}

export function sortSymbols(symbols) {
  return [...symbols].sort(
    (a, b) =>
      compareText(a.file_id, b.file_id) ||
      a.range.start[0] - b.range.start[0] ||
      a.range.start[1] - b.range.start[1] ||
      compareText(a.logical_path ?? '', b.logical_path ?? '') ||
      compareText(a.id, b.id),
  );
}

export function sortReferences(references) {
  return [...references].sort(
    (a, b) =>
      compareText(a.source_file_id, b.source_file_id) ||
      a.range.start[0] - b.range.start[0] ||
      a.range.start[1] - b.range.start[1] ||
      a.range.end[0] - b.range.end[0] ||
      a.range.end[1] - b.range.end[1] ||
      compareText(a.kind, b.kind) ||
      compareText(a.edge_kind ?? '', b.edge_kind ?? '') ||
      compareText(a.target_fqn ?? '', b.target_fqn ?? '') ||
      compareText(a.target_id ?? '', b.target_id ?? ''),
  );
}

const SCOPE_KIND_ORDER = {
  module: 0,
  namespace: 1,
  class: 2,
  function: 3,
  catch: 4,
  for: 5,
  block: 6,
};

export function sortScopes(scopes) {
  return [...scopes].sort(
    (a, b) =>
      compareText(a.file_id, b.file_id) ||
      (SCOPE_KIND_ORDER[a.kind] ?? 9) - (SCOPE_KIND_ORDER[b.kind] ?? 9) ||
      compareText(a.id, b.id),
  );
}

export function sortEdges(edges) {
  return [...edges].sort(
    (a, b) =>
      compareText(a.source, b.source) ||
      compareText(a.kind, b.kind) ||
      compareText(a.target, b.target) ||
      a.range.start[0] - b.range.start[0] ||
      a.range.start[1] - b.range.start[1] ||
      a.range.end[0] - b.range.end[0] ||
      a.range.end[1] - b.range.end[1],
  );
}

export function countBy(items, key) {
  const counts = {};
  for (const item of items) {
    const value = item[key] ?? 'unknown';
    counts[value] = (counts[value] || 0) + 1;
  }
  return counts;
}
