// QR codes for opening a recipe's original page on a phone from the kiosk (M4.3b, ADR-045).
// Pure functions (no DOM) so `npm run check:qr` can test them in Node.
import qrcode from 'qrcode-generator'

/** The exact text a QR code will hold for a source link, or null if it isn't a plain http(s) URL.
 *  `new URL(...).href` percent-encodes anything non-ASCII, so the code only ever holds ASCII
 *  (byte mode) and scans back to the same address. Nothing is added, shortened or tracked. */
export function qrPayload(url: string | null | undefined): string | null {
  if (!url) return null
  let u: URL
  try {
    u = new URL(url)
  } catch {
    return null
  }
  if (u.protocol !== 'http:' && u.protocol !== 'https:') return null
  if (u.username || u.password) return null
  return u.href
}

/** Dark/light modules of the QR code for `text` (error correction M, smallest version that fits). */
export function qrMatrix(text: string): boolean[][] {
  const qr = qrcode(0, 'M')
  qr.addData(text, 'Byte')
  qr.make()
  const n = qr.getModuleCount()
  return Array.from({ length: n }, (_, r) => Array.from({ length: n }, (_, c) => qr.isDark(r, c)))
}

/** One SVG path ("M x y h1 v1 h-1 z" per dark module) for a matrix: rendered as a React <path>,
 *  never injected as HTML. */
export function qrPath(matrix: boolean[][]): string {
  let d = ''
  matrix.forEach((row, r) => row.forEach((dark, c) => { if (dark) d += `M${c} ${r}h1v1h-1z` }))
  return d
}
