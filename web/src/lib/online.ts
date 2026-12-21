/** Connection state for the offline banner: the browser's flag plus what our own requests saw. */

let lastFetchFailed = false;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

export function isOnline(): boolean {
  return (typeof navigator === "undefined" || navigator.onLine) && !lastFetchFailed;
}

export function noteFetchResult(ok: boolean): void {
  const failed = !ok;
  if (failed !== lastFetchFailed) {
    lastFetchFailed = failed;
    emit();
  }
}

export function onOnlineChange(fn: () => void): () => void {
  listeners.add(fn);
  const on = () => {
    lastFetchFailed = false;
    fn();
  };
  window.addEventListener("online", on);
  window.addEventListener("offline", fn);
  return () => {
    listeners.delete(fn);
    window.removeEventListener("online", on);
    window.removeEventListener("offline", fn);
  };
}
