// Checks for the kiosk source-link QR codes (ADR-045). Runs the real src/qr.ts with Node's
// type stripping: `npm run check:qr`. A phone scan on the Pi is the end-to-end check.
import assert from 'node:assert/strict'
import { qrMatrix, qrPath, qrPayload } from '../src/qr.ts'

let passed = 0
const check = (name, fn) => { fn(); passed++; console.log(`PASS ${name}`) }

const DAP = 'https://www.directoalpaladar.com/recetas-de-carnes-y-aves/pollo-al-chilindron-receta-clasica'

check('payload is exactly the original recipe address', () => {
  assert.equal(qrPayload(DAP), DAP)
  assert.equal(qrPayload('https://www.themealdb.com/meal/52772'), 'https://www.themealdb.com/meal/52772')
  assert.equal(qrPayload('https://example.com/a?b=1#c'), 'https://example.com/a?b=1#c')   // query and fragment kept
})

check('non-ASCII is percent-encoded, never altered otherwise', () => {
  assert.equal(qrPayload('https://example.es/receta/jamón'), 'https://example.es/receta/jam%C3%B3n')
  assert.ok(/^[\x20-\x7e]+$/.test(qrPayload('https://example.es/año/ñame')))
})

check('unsafe or unusable links are refused', () => {
  for (const bad of ['javascript:alert(1)', 'data:text/html,x', 'ftp://example.com/x', 'https://user:pw@example.com/',
    'not a url', '', null, undefined]) assert.equal(qrPayload(bad), null, String(bad))
})

const isFinder = (m, r0, c0) => {
  for (let r = 0; r < 7; r++) for (let c = 0; c < 7; c++) {
    const edge = r === 0 || r === 6 || c === 0 || c === 6
    const core = r >= 2 && r <= 4 && c >= 2 && c <= 4
    if (m[r0 + r][c0 + c] !== (edge || core)) return false
  }
  return true
}

check('matrix is a valid QR layout: square, version size, three finder patterns', () => {
  const m = qrMatrix(DAP)
  const n = m.length
  assert.ok(m.every((row) => row.length === n))
  assert.equal((n - 17) % 4, 0)                    // 21, 25, 29, … modules
  assert.ok(n >= 21 && n <= 77)                      // a recipe URL fits a small version
  assert.ok(isFinder(m, 0, 0) && isFinder(m, 0, n - 7) && isFinder(m, n - 7, 0))
})

check('deterministic, and different addresses give different codes', () => {
  assert.deepEqual(qrMatrix(DAP), qrMatrix(DAP))
  assert.notDeepEqual(qrMatrix(DAP), qrMatrix(DAP + '-2'))
})

check('SVG path draws exactly the dark modules', () => {
  const m = qrMatrix('https://example.com/')
  const dark = m.flat().filter(Boolean).length
  assert.equal((qrPath(m).match(/M/g) ?? []).length, dark)
  assert.ok(!/[<>"']/.test(qrPath(m)))               // a plain path string, nothing to inject
})

console.log(`All ${passed} QR checks passed`)
