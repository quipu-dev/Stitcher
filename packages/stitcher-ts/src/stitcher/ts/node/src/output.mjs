import fs from 'node:fs';

export function writeJson(filePath, data) {
  fs.writeFileSync(filePath, `${JSON.stringify(data, null, 2)}\n`, 'utf8');
}

export function sortSymbols(symbols) {
  return [...symbols].sort(
    (a, b) =>
      a.file.localeCompare(b.file) ||
      a.lineno - b.lineno ||
      a.col_offset - b.col_offset ||
      a.logical_path.localeCompare(b.logical_path) ||
      a.id.localeCompare(b.id),
  );
}

export function sortReferences(references) {
  return [...references].sort(
    (a, b) =>
      a.source_file.localeCompare(b.source_file) ||
      a.lineno - b.lineno ||
      a.col_offset - b.col_offset ||
      a.kind.localeCompare(b.kind) ||
      (a.target_id ?? '').localeCompare(b.target_id ?? ''),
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
