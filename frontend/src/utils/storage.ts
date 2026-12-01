/**
 * Per-browser conveniences only (e.g. remembering the approver name to pre-fill a form).
 * Never used for business data. Storage can be unavailable (private mode, blocked site data).
 */
export function readLocal(key: string): string {
  try {
    return window.localStorage.getItem(key) ?? ''
  } catch {
    return ''
  }
}

export function writeLocal(key: string, value: string): void {
  try {
    window.localStorage.setItem(key, value)
  } catch {
    // ignore: only a convenience
  }
}
