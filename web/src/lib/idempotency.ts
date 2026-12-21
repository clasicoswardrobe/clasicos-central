import { useCallback, useRef } from "react";

/**
 * One Idempotency-Key per submission (Phase 2, 4.9).
 *
 * The key is made when the form opens. Every retry of the same submission reuses it, so a
 * dropped connection can never create a second invoice. After a failed save, if the user
 * changes the form, the next save gets a new key; if nothing changed, the key stays.
 */
export class SubmissionKey {
  private key = newKey();
  private sentBody: string | null = null;

  /** The key to send with this body. */
  for(body: unknown): string {
    const json = stableJson(body);
    if (this.sentBody !== null && this.sentBody !== json) this.key = newKey();
    this.sentBody = json;
    return this.key;
  }

  /** After a successful save the form starts over with a fresh key. */
  reset(): void {
    this.key = newKey();
    this.sentBody = null;
  }

  get current(): string {
    return this.key;
  }
}

export function useSubmissionKey(): SubmissionKey {
  const ref = useRef<SubmissionKey | null>(null);
  if (ref.current === null) ref.current = new SubmissionKey();
  return ref.current;
}

export function newKey(): string {
  return crypto.randomUUID();
}

/** JSON with sorted object keys, so two equal bodies always compare equal. */
export function stableJson(v: unknown): string {
  return JSON.stringify(v, (_k, val) =>
    val && typeof val === "object" && !Array.isArray(val)
      ? Object.fromEntries(Object.entries(val as Record<string, unknown>).sort(([a], [b]) => a.localeCompare(b)))
      : val,
  );
}

export function useStableCallback<T extends (...args: never[]) => unknown>(fn: T): T {
  const ref = useRef(fn);
  ref.current = fn;
  return useCallback(((...args) => ref.current(...args)) as T, []);
}
