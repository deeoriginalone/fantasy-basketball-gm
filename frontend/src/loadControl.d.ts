export const HORIZON_DEBOUNCE_MS: 250;
export const CLIENT_CACHE_LIMIT: number;
export interface LatestToken { id: number; key: unknown }
export interface LatestGuard { begin(key?: unknown): LatestToken; isCurrent(token: LatestToken | null | undefined): boolean }
export function createLatestGuard(): LatestGuard;
export interface BoundedCache<V> {
  get(key: string): V | undefined;
  peek(key: string): V | undefined;
  set(key: string, value: V): BoundedCache<V>;
  has(key: string): boolean;
  delete(key: string): boolean;
  clear(): void;
  keys(): string[];
  snapshot(): Record<string, V>;
  readonly size: number;
  readonly max: number;
}
export function boundedCache<V>(max?: number): BoundedCache<V>;
export interface Debounced<T> { (value: T): void; cancel(): void }
export function createDebouncer<T>(fn: (value: T) => void, ms?: number,
  set?: (fn: () => void, ms: number) => unknown, clear?: (id: unknown) => void): Debounced<T>;
