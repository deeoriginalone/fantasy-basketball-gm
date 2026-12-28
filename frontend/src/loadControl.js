// V2.2.1 — frontend load control: latest-request guard (PERF-06), bounded LRU caches (PERF-08) and the horizon
// debounce (PERF-07). Pure helpers; the page wires them to React state and AbortControllers.

export const HORIZON_DEBOUNCE_MS = 250;
export const CLIENT_CACHE_LIMIT = 16;

/** Each begin() supersedes every earlier token, so a slower older response can never overwrite a newer selection. */
export function createLatestGuard() {
  let current = 0;
  return {
    begin(key = null) {
      current += 1;
      return { id: current, key };
    },
    isCurrent(token) {
      return Boolean(token) && token.id === current;
    },
  };
}

/** A small Map-backed LRU cache; get() refreshes recency and set() evicts the least recently used entry. */
export function boundedCache(max = CLIENT_CACHE_LIMIT) {
  if (!Number.isInteger(max) || max < 1) throw new RangeError("boundedCache needs a positive integer size");
  const entries = new Map();
  return {
    get(key) {
      if (!entries.has(key)) return undefined;
      const value = entries.get(key);
      entries.delete(key);
      entries.set(key, value);
      return value;
    },
    peek(key) {
      return entries.get(key);
    },
    set(key, value) {
      if (entries.has(key)) entries.delete(key);
      entries.set(key, value);
      while (entries.size > max) entries.delete(entries.keys().next().value);
      return this;
    },
    has(key) {
      return entries.has(key);
    },
    delete(key) {
      return entries.delete(key);
    },
    clear() {
      entries.clear();
    },
    keys() {
      return [...entries.keys()];
    },
    /** A plain-object copy for React state (render-time lookups by key). */
    snapshot() {
      return Object.fromEntries(entries);
    },
    get size() {
      return entries.size;
    },
    get max() {
      return max;
    },
  };
}

/** Trailing debounce: rapid calls fire once, with the last value, `ms` after the last call. */
export function createDebouncer(fn, ms = HORIZON_DEBOUNCE_MS, set = setTimeout, clear = clearTimeout) {
  let timer = null;
  const debounced = (value) => {
    if (timer !== null) clear(timer);
    timer = set(() => {
      timer = null;
      fn(value);
    }, ms);
  };
  debounced.cancel = () => {
    if (timer !== null) clear(timer);
    timer = null;
  };
  return debounced;
}
