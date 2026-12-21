/**
 * Settings for this device (Phase 2, 14.3): the default location the owner chose for this phone
 * or tablet. An id, not business data, so it is the one thing kept in localStorage.
 */
const KEY = "cc.device.location";

export function deviceLocation(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

export function setDeviceLocation(id: string | null): void {
  if (id) localStorage.setItem(KEY, id);
  else localStorage.removeItem(KEY);
  window.dispatchEvent(new Event("cc-device-location"));
}
