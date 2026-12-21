/**
 * Drafts of unfinished invoices, purchases and counts (Phase 2, 8.5).
 *
 * Kept in IndexedDB on this device only, encrypted with AES-GCM. The key comes from GET /me
 * (draft_key) and is held in memory only, imported as non-extractable. The server rotates it on
 * sign-out and password change, so drafts left behind can no longer be read; we also delete them.
 */

const DB = "clasicos-drafts";
const STORE = "drafts";
let key: CryptoKey | null = null;

export type DraftKind = "invoice" | "purchase" | "count" | "expense";

export async function setDraftKey(b64: string | null | undefined): Promise<void> {
  if (!b64) {
    key = null;
    return;
  }
  const raw = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
  key = await crypto.subtle.importKey("raw", raw, "AES-GCM", false, ["encrypt", "decrypt"]);
}

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE);
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function run<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await open();
  try {
    return await new Promise<T>((resolve, reject) => {
      const tx = db.transaction(STORE, mode);
      const req = fn(tx.objectStore(STORE));
      tx.oncomplete = () => resolve(req.result);
      tx.onerror = () => reject(tx.error);
    });
  } finally {
    db.close();
  }
}

const id = (kind: DraftKind, name: string) => `${kind}:${name}`;

export async function saveDraft(kind: DraftKind, name: string, data: unknown): Promise<void> {
  if (!key) return; // not signed in: nothing is stored
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const plain = new TextEncoder().encode(JSON.stringify({ v: 1, savedAt: Date.now(), data }));
  const sealed = new Uint8Array(await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, plain));
  await run("readwrite", (s) => s.put({ iv, sealed }, id(kind, name)));
}

export async function loadDraft<T>(kind: DraftKind, name: string): Promise<{ data: T; savedAt: number } | null> {
  if (!key) return null;
  const rec = await run<{ iv: Uint8Array<ArrayBuffer>; sealed: Uint8Array<ArrayBuffer> } | undefined>("readonly", (s) => s.get(id(kind, name)));
  if (!rec) return null;
  try {
    const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv: rec.iv }, key, rec.sealed);
    const parsed = JSON.parse(new TextDecoder().decode(plain)) as { savedAt: number; data: T };
    return { data: parsed.data, savedAt: parsed.savedAt };
  } catch {
    await deleteDraft(kind, name); // sealed with an old key: unreadable, so remove it
    return null;
  }
}

export async function deleteDraft(kind: DraftKind, name: string): Promise<void> {
  await run("readwrite", (s) => s.delete(id(kind, name)));
}

/** Sign-out: every draft on this device goes, and the key is forgotten. */
export async function clearDrafts(): Promise<void> {
  key = null;
  try {
    await run("readwrite", (s) => s.clear());
  } catch {
    /* no database yet */
  }
}
