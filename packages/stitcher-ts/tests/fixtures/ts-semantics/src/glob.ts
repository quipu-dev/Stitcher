export const single = import.meta.glob<{ default: unknown }>('./*.ts');
export const many = import.meta.glob<{ default: unknown }>(
  ['./cards/*.ts', './plans/*.json'],
  { eager: true },
);
