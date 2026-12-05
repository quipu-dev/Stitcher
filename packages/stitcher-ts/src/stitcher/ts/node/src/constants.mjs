export const CODE_EXT = /\.(tsx?|mts|cts|jsx?)$/i;

const ASSET_EXT =
  /\.(json|css|scss|sass|less|svg|png|jpe?g|gif|webp|avif|ico|woff2?|ttf|otf|mp4|webm|pdf)(?:[?#].*)?$/i;

const ASSET_QUERY = /(?:[?&](?:raw|url|worker|inline|sharedworker)(?:&|$))/;

export function isAssetSpecifier(spec) {
  if (!spec) return false;
  if (ASSET_QUERY.test(spec)) return true;
  return ASSET_EXT.test(spec);
}

export function isRelativeSpecifier(spec) {
  return spec.startsWith('.') || spec.startsWith('/');
}

export function isPathAlias(spec) {
  return spec.startsWith('@/') || spec.startsWith('~/');
}

export function isCodeFile(filePath) {
  return CODE_EXT.test(filePath);
}
