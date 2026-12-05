export function useExternalCalls(): Promise<number> {
  const max = Math.max(1, 2);
  return Promise.resolve<number>(max);
}
