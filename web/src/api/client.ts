import { noteServerTime } from "../lib/clock";
import { noteFetchResult } from "../lib/online";

/**
 * The one way the app talks to the API (Phase 2, section 8).
 * - Same origin, the httpOnly session cookie, and the X-CSRF header on every request.
 * - GET: up to 3 retries with backoff (1, 3, 8 s) on network errors and 5xx.
 * - Writes are retried only when they carry an Idempotency-Key, with the same key, and never on 4xx.
 * - Every error becomes an ApiError with the server's code; field errors are keyed by field path.
 */

export const API_BASE = "/api/v1";
const BACKOFF_MS = [1000, 3000, 8000];

export type ErrorCode =
  | "validation_failed"
  | "unauthenticated"
  | "forbidden"
  | "not_found"
  | "conflict"
  | "insufficient_stock"
  | "rate_limited"
  | "duplicate_request"
  | "network"
  | "server";

export interface ErrorDetail {
  field?: string | null;
  message?: string;
  [k: string]: unknown;
}

export class ApiError extends Error {
  constructor(
    public code: ErrorCode,
    message: string,
    public status: number,
    public details: unknown = undefined,
    public retryAfterS: number | null = null,
  ) {
    super(message);
  }

  /** { "lines[0].qty": "Must be a whole number" } for placing messages under inputs. */
  get fieldErrors(): Record<string, string> {
    const out: Record<string, string> = {};
    if (Array.isArray(this.details)) {
      for (const d of this.details as ErrorDetail[]) {
        if (d && typeof d.field === "string" && d.message && !(d.field in out)) out[d.field] = d.message;
      }
    }
    return out;
  }

  get detailList(): ErrorDetail[] {
    return Array.isArray(this.details) ? (this.details as ErrorDetail[]) : [];
  }
}

type Query = Record<string, string | number | boolean | string[] | null | undefined>;

export interface RequestOptions {
  query?: Query;
  body?: unknown;
  idempotencyKey?: string;
  signal?: AbortSignal;
  /** Called before each retry, so the UI can say "Saving… (try 2)". */
  onRetry?: (attempt: number) => void;
  retries?: number;
  raw?: boolean;
}

let onUnauthenticated: (() => void) | null = null;
export function setUnauthenticatedHandler(fn: (() => void) | null): void {
  onUnauthenticated = fn;
}

export function buildUrl(path: string, query?: Query): string {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) {
    if (Array.isArray(v)) v.forEach((x) => qs.append(k, x));
    else if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  const s = qs.toString();
  return `${API_BASE}${path}${s ? `?${s}` : ""}`;
}

const sleep = (ms: number, signal?: AbortSignal) =>
  new Promise<void>((resolve, reject) => {
    const t = setTimeout(resolve, ms);
    signal?.addEventListener("abort", () => {
      clearTimeout(t);
      reject(new DOMException("Aborted", "AbortError"));
    });
  });

async function toError(res: Response): Promise<ApiError> {
  let body: { error?: { code?: string; message?: string; details?: unknown } } = {};
  try {
    body = await res.json();
  } catch {
    /* not JSON */
  }
  const code = (body.error?.code as ErrorCode | undefined) ?? (res.status >= 500 ? "server" : "conflict");
  const retryAfter = Number(res.headers.get("retry-after"));
  return new ApiError(
    code,
    body.error?.message ?? res.statusText ?? "Request failed",
    res.status,
    body.error?.details,
    Number.isFinite(retryAfter) && retryAfter > 0 ? retryAfter : code === "rate_limited" ? 60 : null,
  );
}

export async function request<T>(method: string, path: string, opts: RequestOptions = {}): Promise<T> {
  const isGet = method === "GET";
  const canRetry = isGet || !!opts.idempotencyKey;
  const max = opts.retries ?? (canRetry ? BACKOFF_MS.length : 0);
  const headers: Record<string, string> = { "X-CSRF": "1", Accept: "application/json" };
  let body: BodyInit | undefined;
  if (opts.body instanceof FormData) body = opts.body;
  else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  if (opts.idempotencyKey) headers["Idempotency-Key"] = opts.idempotencyKey;

  for (let attempt = 0; ; attempt++) {
    let res: Response;
    try {
      res = await fetch(buildUrl(path, opts.query), {
        method,
        headers,
        body,
        credentials: "same-origin",
        signal: opts.signal,
      });
    } catch (e) {
      if ((e as Error).name === "AbortError") throw e;
      noteFetchResult(false);
      if (attempt < max) {
        opts.onRetry?.(attempt + 2);
        await sleep(BACKOFF_MS[attempt] ?? 8000, opts.signal);
        continue;
      }
      throw new ApiError("network", "No connection", 0);
    }
    noteFetchResult(true);
    noteServerTime(res.headers.get("x-server-time"));
    if (res.ok) {
      if (opts.raw) return res as unknown as T;
      if (res.status === 204) return undefined as T;
      return (await res.json()) as T;
    }
    if (res.status >= 500 && attempt < max) {
      opts.onRetry?.(attempt + 2);
      await sleep(BACKOFF_MS[attempt] ?? 8000, opts.signal);
      continue;
    }
    const err = await toError(res);
    if (err.code === "unauthenticated" && path !== "/auth/login") onUnauthenticated?.();
    throw err;
  }
}

export const api = {
  get: <T>(path: string, query?: Query, opts: Omit<RequestOptions, "query"> = {}) =>
    request<T>("GET", path, { ...opts, query }),
  post: <T>(path: string, body?: unknown, opts: Omit<RequestOptions, "body"> = {}) =>
    request<T>("POST", path, { ...opts, body: body ?? {} }),
  put: <T>(path: string, body?: unknown, opts: Omit<RequestOptions, "body"> = {}) =>
    request<T>("PUT", path, { ...opts, body }),
  patch: <T>(path: string, body?: unknown, opts: Omit<RequestOptions, "body"> = {}) =>
    request<T>("PATCH", path, { ...opts, body }),
  del: <T = void>(path: string, opts: Omit<RequestOptions, "body"> = {}) => request<T>("DELETE", path, opts),
};

/** Fetch a PDF and share it (phones) or download it (desktop). */
export async function sharePdf(path: string, filename: string): Promise<"shared" | "downloaded"> {
  const res = await request<Response>("GET", path, { raw: true });
  const blob = await res.blob();
  const file = new File([blob], filename, { type: "application/pdf" });
  const nav = navigator as Navigator & { canShare?: (d: ShareData) => boolean };
  if (nav.share && nav.canShare?.({ files: [file] })) {
    try {
      await nav.share({ files: [file], title: filename });
      return "shared";
    } catch (e) {
      if ((e as Error).name === "AbortError") return "shared";
    }
  }
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
  return "downloaded";
}

/**
 * Upload with progress (fetch cannot report upload progress). Retries up to 3 times on failure; with an
 * Idempotency-Key every retry sends the same key, so a retried upload is never saved twice.
 */
export function upload<T>(path: string, form: FormData, onProgress: (pct: number) => void, idempotencyKey?: string): Promise<T> {
  const attemptOnce = () =>
    new Promise<T>((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", buildUrl(path));
      xhr.setRequestHeader("X-CSRF", "1");
      if (idempotencyKey) xhr.setRequestHeader("Idempotency-Key", idempotencyKey);
      xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(Math.round((e.loaded / e.total) * 100));
      xhr.onload = () => {
        noteFetchResult(true);
        noteServerTime(xhr.getResponseHeader("x-server-time"));
        let parsed: unknown = null;
        try {
          parsed = JSON.parse(xhr.responseText);
        } catch {
          /* empty */
        }
        if (xhr.status >= 200 && xhr.status < 300) resolve(parsed as T);
        else {
          const e = (parsed as { error?: { code?: ErrorCode; message?: string; details?: unknown } })?.error;
          reject(new ApiError(e?.code ?? (xhr.status >= 500 ? "server" : "conflict"), e?.message ?? "Upload failed",
            xhr.status, e?.details));
        }
      };
      xhr.onerror = () => {
        noteFetchResult(false);
        reject(new ApiError("network", "No connection", 0));
      };
      xhr.send(form);
    });
  return (async () => {
    for (let attempt = 0; ; attempt++) {
      try {
        return await attemptOnce();
      } catch (e) {
        const err = e as ApiError;
        const transient = err.code === "network" || err.code === "server";
        if (!transient || attempt >= BACKOFF_MS.length) throw err;
        onProgress(0);
        await sleep(BACKOFF_MS[attempt] ?? 8000);
      }
    }
  })();
}
