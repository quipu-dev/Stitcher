export const localValue = 1;
const aliased = 2;
export { aliased as renamed };
export { shared as sharedAlias } from './shared';
export * from './shared';
