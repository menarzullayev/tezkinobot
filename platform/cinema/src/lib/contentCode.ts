/** ADR-024 display helpers — reel code vs internal streaming bridge id. */

export interface CodeDisplayInput {
  direct_code?: string | null;
  custom_code?: string | null;
  numeric_id?: number | null;
}

/** User-facing reel code (direct platform slot). Falls back to numeric_id until backfill. */
export function reelCode(data: CodeDisplayInput): string {
  if (data.direct_code) return data.direct_code;
  if (data.numeric_id != null) return String(data.numeric_id);
  return "—";
}

/** Internal bridge id (as-* / merlin-*). Shown separately; never substituted for reel code. */
export function internalBridgeId(data: CodeDisplayInput): string | null {
  const id = data.custom_code?.trim();
  return id ? id : null;
}

/** Download list prefix — reel code when minted, else numeric_id. */
export function downloadStartCode(data: CodeDisplayInput): string {
  if (data.direct_code) return data.direct_code;
  if (data.numeric_id != null) return String(data.numeric_id);
  return "";
}
