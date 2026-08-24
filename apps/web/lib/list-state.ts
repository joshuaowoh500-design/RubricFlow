export function positiveInt(value: string | null, fallback: number, maximum = Number.MAX_SAFE_INTEGER) {
  const parsed = Number(value);
  return Number.isInteger(parsed) && parsed > 0 ? Math.min(parsed, maximum) : fallback;
}

export function allowedValue<T extends string>(value: string | null, allowed: readonly T[], fallback: T): T {
  return allowed.includes(value as T) ? value as T : fallback;
}

export function uuidValue(value: string | null) {
  return value && /^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(value)
    ? value
    : "";
}

export function replaceListQuery(
  pathname: string,
  current: URLSearchParams,
  updates: Record<string, string | number | null>,
) {
  const next = new URLSearchParams(current);
  for (const [key, value] of Object.entries(updates)) {
    const isDefaultPage = key.toLowerCase().endsWith("page") && value === 1;
    const isDefaultPageSize = key.toLowerCase().endsWith("pagesize") && value === 25;
    if (value === null || value === "" || isDefaultPage || isDefaultPageSize) next.delete(key);
    else next.set(key, String(value));
  }
  const query = next.toString();
  return query ? `${pathname}?${query}` : pathname;
}
