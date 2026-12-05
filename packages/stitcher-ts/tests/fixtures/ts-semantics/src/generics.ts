function identity<T>(value: T): T {
  return value;
}

export function useGenerics(): number {
  const value = identity<number>(1);
  const map = new Map<string, number>();
  map.set('value', value);
  return map.get('value') ?? 0;
}
