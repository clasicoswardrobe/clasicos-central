/** GST state codes (the first two digits of a GSTIN), as the API validates them. */
export const STATES: Record<string, string> = {
  "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh",
  "05": "Uttarakhand", "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh",
  "10": "Bihar", "11": "Sikkim", "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur",
  "15": "Mizoram", "16": "Tripura", "17": "Meghalaya", "18": "Assam", "19": "West Bengal",
  "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh", "24": "Gujarat",
  "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka",
  "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
  "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
  "96": "Foreign Country", "97": "Other Territory",
};

export const STATE_OPTIONS = Object.entries(STATES)
  .sort(([, a], [, b]) => a.localeCompare(b))
  .map(([code, name]) => ({ value: code, label: `${name} (${code})` }));

export function stateName(code: string | null | undefined): string {
  return code ? `${STATES[code] ?? code} (${code})` : "—";
}

/** The state's name alone, for reading (lists); forms keep the code for GST. */
export function stateLabel(code: string | null | undefined): string {
  return code ? STATES[code] ?? code : "—";
}

const GSTIN_RE = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/;

/** Format check only; the API also checks it against the location's state. */
export function gstinState(gstin: string): { valid: boolean; state: string | null } {
  const g = gstin.trim().toUpperCase();
  const valid = GSTIN_RE.test(g) && g.slice(0, 2) in STATES;
  return { valid, state: g.length >= 2 && g.slice(0, 2) in STATES ? g.slice(0, 2) : null };
}

/** "+919876543210" -> "+91 98765 43210" (Phase 2, 5.5). */
export function formatPhone(e164: string | null | undefined): string {
  if (!e164) return "—";
  const m = /^\+91(\d{5})(\d{5})$/.exec(e164);
  return m ? `+91 ${m[1]} ${m[2]}` : e164;
}

/** A 10-digit Indian mobile, with or without +91 / 0. Returns the 10 digits or null. */
export function parseIndianMobile(input: string): string | null {
  const d = input.replace(/[\s\-()]/g, "").replace(/^(\+91|0091|91(?=\d{10}$)|0(?=\d{10}$))/, "");
  return /^[6-9]\d{9}$/.test(d) ? d : null;
}
