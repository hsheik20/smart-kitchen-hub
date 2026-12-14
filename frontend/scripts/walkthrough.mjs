#!/usr/bin/env node
// Repeatable browser walkthrough of the demo journeys (no npm dependencies).
// Drives a locally installed Chrome/Chromium over the DevTools protocol using Node's built-in WebSocket.
//
// Prerequisites: backend on 127.0.0.1:8000 and `npm run dev` on 127.0.0.1:5173.
// Usage:  npm run walkthrough            (screenshots + report to <tmp>/skh-walkthrough)
//         node scripts/walkthrough.mjs --out ./some/dir
// Env:    CHROME_PATH=/path/to/chrome    BASE_URL=http://127.0.0.1:5173/
// Exit code is 1 if any check fails. Clears this app's localStorage in a throwaway browser profile only.
// Section 12 (Scan with phone) runs only when the backend was started with SKH_PHONE_SCAN=on SKH_PHONE_SCAN_HOST=127.0.0.1;
// otherwise it is reported as SKIP.
import { spawn } from 'node:child_process'
import { mkdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const args = process.argv.slice(2)
const OUT = args.includes('--out') ? args[args.indexOf('--out') + 1] : join(tmpdir(), 'skh-walkthrough')
const BASE = process.env.BASE_URL ?? 'http://127.0.0.1:5173/'
const CHROME = process.env.CHROME_PATH ?? '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
const PORT = 9333
mkdirSync(OUT, { recursive: true })
const PROFILE = join(OUT, 'chrome-profile')
rmSync(PROFILE, { recursive: true, force: true })

try { await fetch(BASE) } catch { console.error(`Frontend not reachable at ${BASE}. Start the backend and \`npm run dev\` first.`); process.exit(2) }

const chrome = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${PORT}`, `--user-data-dir=${PROFILE}`, '--no-first-run',
  '--no-default-browser-check', '--disable-extensions', '--hide-scrollbars', '--window-size=1280,720', 'about:blank'], { stdio: 'ignore' })
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
let targets = []
for (let i = 0; i < 50 && !targets.some((t) => t.type === 'page'); i++) {
  try { targets = await (await fetch(`http://127.0.0.1:${PORT}/json/list`)).json() } catch { await sleep(200) }
}
const ws = new WebSocket(targets.find((t) => t.type === 'page').webSocketDebuggerUrl)
await new Promise((r) => ws.addEventListener('open', r))

let seq = 0
const pending = new Map()
const problems = []
ws.addEventListener('message', (ev) => {
  const m = JSON.parse(ev.data)
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id) }
  if (m.method === 'Runtime.exceptionThrown') problems.push('EXCEPTION ' + (m.params.exceptionDetails.exception?.description ?? m.params.exceptionDetails.text))
  if (m.method === 'Runtime.consoleAPICalled' && ['error', 'warning'].includes(m.params.type)) problems.push(`console.${m.params.type} ` + m.params.args.map((a) => a.value ?? a.description).join(' '))
  if (m.method === 'Log.entryAdded' && ['error', 'warning'].includes(m.params.entry.level)) {
    const e = m.params.entry
    // 409 from the deliberate undo-conflict check is expected.
    // 415 from the deliberate "not a photo" upload check is expected too.
    const expected = (e.text.includes('409') && (e.url ?? '').includes('/api/deductions/undo')) || (e.text.includes('415') && (e.url ?? '').includes('/api/scans'))
    if (!expected) problems.push(`log.${e.level} ${e.text} ${e.url ?? ''}`)
  }
})
const send = (method, params = {}) => new Promise((resolve, reject) => {
  const n = ++seq
  pending.set(n, (m) => (m.error ? reject(new Error(`${method}: ${m.error.message}`)) : resolve(m.result)))
  ws.send(JSON.stringify({ id: n, method, params }))
})
const ev = async (expr) => {
  const r = await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true })
  if (r.exceptionDetails) throw new Error((r.exceptionDetails.exception?.description ?? r.exceptionDetails.text).split('\n')[0])
  return r.result.value
}
const viewport = (width, height, mobile = false) => send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile })
const shot = async (name) => {
  await sleep(350)
  const { data } = await send('Page.captureScreenshot', { format: 'png' })
  writeFileSync(join(OUT, `${name}.png`), Buffer.from(data, 'base64'))
}
const HELPERS = `window.__t = {
  all(s){ return [...document.querySelectorAll(s)] },
  q(s){ const e=document.querySelector(s); if(!e) throw new Error('missing '+s); return e },
  byText(text, sel='button,a', root=document){ const e=[...root.querySelectorAll(sel)].find(x=>x.textContent.replace(/\\s+/g,' ').trim().includes(text)); if(!e) throw new Error('not found: '+text+' in '+sel); return e },
  click(text, sel){ const e=this.byText(text, sel); if(e.disabled) throw new Error('disabled: '+text); e.click(); return true },
  set(el, v){ const p = el.tagName==='SELECT'?HTMLSelectElement.prototype:HTMLInputElement.prototype; Object.getOwnPropertyDescriptor(p,'value').set.call(el,v); el.dispatchEvent(new Event(el.tagName==='SELECT'?'change':'input',{bubbles:true})) },
  row(name){ const r=[...document.querySelectorAll('.verify-row')].find(x=>x.querySelector('strong').textContent.trim().toLowerCase()===name); if(!r) throw new Error('row '+name); return r },
  state(){ return JSON.parse(localStorage.getItem('skh.state')) },
  inv(name){ const i=this.state().inventory.find(x=>x.display_name.toLowerCase()===name); return i ? (i.availability==='out'?'OUT ':'')+(i.quantity.amount===null?'unknown':i.quantity.amount+' '+i.quantity.unit)+' '+i.quantity.accuracy : 'none' },
  overflow(){ const m=document.querySelector('.main'); return { page: m.scrollHeight>m.clientHeight+1 ? m.scrollHeight+'/'+m.clientHeight : 'fits', hscroll: document.documentElement.scrollWidth>innerWidth,
    inner: [...document.querySelectorAll('.scroll-y, .recipe-view.fit .panel, .cook-main, .cook-side, .sheet-body')].filter(e=>e.scrollHeight>e.clientHeight+1).map(e=>e.className.split(' ')[0]),
    clipped: [...document.querySelectorAll('.main *:not(.sr-only):not(input[type=file])')].filter(e=>e.scrollWidth>e.clientWidth+1 && getComputedStyle(e).overflowX!=='visible' && e.clientWidth>0).map(e=>e.className.split(' ')[0]||e.tagName),
    offscreen: [...document.querySelectorAll('.main button, .main a.btn')].filter(e=>{const r=e.getBoundingClientRect(), m=document.querySelector('.main').getBoundingClientRect(); return r.width>0 && (r.right>m.right+1 || r.left<m.left-1)}).map(e=>e.textContent.trim().slice(0,20)) } },
  small(){ return [...document.querySelectorAll('button, a.btn, input:not([type=checkbox]):not([type=radio]), select, .nav a')].filter(e=>{const r=e.getBoundingClientRect(); return r.width>0 && r.height>0 && r.height<44}).map(e=>(e.getAttribute('aria-label')||e.textContent.trim()||e.tagName).slice(0,30)+':'+Math.round(e.getBoundingClientRect().height)) },
}`
const load = async (path = '', reload = true) => {
  await send('Page.navigate', { url: BASE + path }); await sleep(300)
  if (reload) { await send('Page.reload', { ignoreCache: true }) }
  await sleep(1100); await ev(HELPERS)
}
const hash = async (h) => { await ev(`location.hash=${JSON.stringify(h)}`); await sleep(800) }

const log = []
let failures = 0
const check = async (label, fn, expect) => {
  try {
    const v = await fn()
    if (expect && !expect(v)) { failures++; log.push(`FAIL ${label} → ${JSON.stringify(v)}`) } else log.push(`PASS ${label}${v !== undefined ? ' → ' + JSON.stringify(v) : ''}`)
  } catch (e) { failures++; log.push(`FAIL ${label}: ${e.message}`) }
}
const layout = {}
const measure = async (name) => {
  const o = await ev('__t.overflow()')
  layout[name] = o
  if (o.hscroll || o.clipped.length || o.offscreen.length) { failures++; log.push(`FAIL layout ${name}: horizontal overflow ${JSON.stringify(o)}`) }
}

await send('Runtime.enable'); await send('Log.enable'); await send('Page.enable')
await viewport(1280, 720)
await load(''); await ev('localStorage.clear()'); await load('')

// ---------------------------------------------------------------- 1. scan → kitchen
await check('home: demo labels', () => ev(`__t.all('.home-status .badge').map(b=>b.textContent).join(', ')`), (v) => v.includes('Scanning is simulated'))
await check('touch targets ≥44px on home', () => ev('__t.small()'), (v) => v.length === 0)
await shot('01-home'); await measure('home')
await hash('#/scan')
await check('scan: simulated banner', () => ev(`__t.q('.banner-demo').textContent`), (v) => v.includes('SIMULATED SCAN'))
await check('scan: choose + verify + save', async () => {
  await ev(`__t.click('Load sample suggestions')`)
  for (const t of ['Olive Oil', 'tofu']) { await ev(`__t.set(__t.q('#typed'), ${JSON.stringify(t)})`); await sleep(80); await ev(`__t.click('Add','form button')`); await sleep(120) }
  await ev(`__t.click('Next: verify amounts')`); await sleep(250)
  const fill = async (name, acc, amount, unit) => {
    await ev(`__t.byText(${JSON.stringify(acc)}, '.segmented button', __t.row(${JSON.stringify(name)})).click()`); await sleep(60)
    if (amount) { await ev(`__t.set(__t.row(${JSON.stringify(name)}).querySelector('input'), ${JSON.stringify(amount)})`); await ev(`__t.set(__t.row(${JSON.stringify(name)}).querySelector('select'), ${JSON.stringify(unit)})`) }
  }
  await fill('chicken', 'Exact', '250', 'g'); await fill('zucchini', 'Exact', '2', 'each'); await fill('sweet potato', 'Unknown')
  await fill('rice', 'Estimate', '1', 'kg'); await fill('oil', 'Exact', '500', 'ml'); await fill('tofu', 'Exact', '1', 'package')
  await shot('02-scan-verify'); await measure('scan-verify')
  await ev(`__t.click('Save','.action-bar button')`); await sleep(300)
  return ev(`__t.state().inventory.length`)
}, (v) => v === 6)
await check('unknown amount saved as null', () => ev(`__t.inv('sweet potato')`), (v) => v === 'unknown unknown')
await check('persistence after refresh', async () => { await load('#/kitchen'); return ev(`__t.all('.inv-card').length`) }, (v) => v === 6)
await shot('03-kitchen'); await measure('kitchen')

// ---------------------------------------------------------------- 2. recipe shortage → grocery
await hash('#/recipes'); await sleep(500)
await check('recipe cards show the match basis; seed recipes are fully checkable (M4.2)', async () => {
  const cards = await ev(`__t.all('.recipe-card').map(c=>[c.querySelector('.match-meter span').textContent, c.querySelector('.line-basis')?.textContent ?? '', c.querySelectorAll('.line-cant:not(.line-optional)').length, c.querySelector('h2').textContent.replace(/^#\\d+\\s*/, ''), c.querySelector('.line-optional')?.textContent.replace(/\\s+/g,' ').trim() ?? ''])`)
  return cards
}, (v) => v.length === 4 && v.every(([pct, basis, cant]) => /^\d+%$/.test(pct) && /^Match based on all \d+ required ingredients$/.test(basis) && cant === 0)
  && v.filter((c) => c[4]).map((c) => c[3] + ': ' + c[4]).join() === 'Garlic Zucchini Rice: Optional can’t check: fresh basil (not in the ingredient catalog)')
await check('top 5 / 10 / all: numbered cards, "showing N of M", ordering rules listed, ratings excluded (M4.4)', async () => {
  const before = [await ev(`__t.all('.recipe-card h2 .rank').map(e=>e.textContent).join()`), await ev(`__t.q('.top-bar .showing').textContent`),
    await ev(`__t.all('.top-bar [role=radio]').map(b=>b.textContent+(b.getAttribute('aria-checked')==='true'?'*':'')).join()`)]
  await ev(`__t.all('.top-bar button').find(b=>b.textContent.includes('How recipes are ordered')).click()`); await sleep(200)
  const rules = await ev(`__t.all('.ranking-rules li').map(l=>l.textContent)`)
  await ev(`__t.all('.top-bar button').find(b=>b.textContent.includes('How recipes are ordered')).click()`); await sleep(100)
  return [...before, rules.length, rules[rules.length - 1]]
}, (v) => v[0] === '#1,#2,#3,#4' && /^Showing 4 of 4 · /.test(v[1]) && v[2] === 'Top 5*,Top 10,All' && v[3] === 13 && v[4] === 'Ratings are never used for ordering.')
await check('recipe card adds missing items to grocery list', async () => {
  await ev(`__t.q('[aria-label*="for Sweet Potato Skillet"]').click()`); await sleep(700)
  return ev(`__t.state().groceries.map(g=>g.display_name+'='+(g.quantity.display_text||g.quantity.amount))`)
}, (v) => v.join() === 'onion=1 small,salt=1/4 tsp')
await check('grocery wording keeps recipe text', async () => { await hash('#/grocery'); const t = await ev(`__t.all('.grocery-qty').map(e=>e.textContent)`); await hash('#/recipes'); return t }, (v) => v.join() === '1 small,1/4 tsp')
await shot('04-recipes-toast'); await measure('recipes')
await measure('recipe-view')
await check('recipe view: shortage keeps backend shortfall; unknown dup skipped', async () => {
  await hash('#/recipe/chicken-rice-bowl'); await sleep(600)
  await ev(`__t.click('missing to grocery list')`); await sleep(700)
  return [await ev(`__t.q('.toast').textContent`), await ev(`(()=>{const g=__t.state().groceries.find(x=>x.ingredient_id==='chicken'); return g.quantity.amount+' '+g.quantity.unit+' '+g.source})()`)]
}, (v) => v[1] === '50 g recipe_shortfall' && v[0].includes('Already on the list: salt'))
await hash('#/grocery')
const addManual = async (name, acc, amount, unit) => {
  await ev(`__t.click('Add item','.header-actions button')`); await sleep(250)
  await ev(`__t.set(__t.q('#grocery-name'), ${JSON.stringify(name)})`); await sleep(80)
  await ev(`__t.byText(${JSON.stringify(acc)}, '.sheet .segmented button').click()`); await sleep(60)
  if (amount) { await ev(`__t.set(__t.q('.sheet .qty-fields input'), ${JSON.stringify(amount)})`); await ev(`__t.set(__t.q('.sheet .qty-fields select'), ${JSON.stringify(unit)})`) }
  await ev(`__t.click('Save','.sheet-foot button')`); await sleep(700)
}
await check('manual add combines compatible duplicate (50 g + 1 lb)', async () => {
  await addManual('Chicken', 'Exact', '1', 'lb')
  return ev(`__t.state().groceries.filter(g=>g.ingredient_id==='chicken').map(g=>g.quantity.amount+' '+g.quantity.unit)`)
}, (v) => v.join() === '503.592 g')
await check('incompatible duplicate kept separate, not merged', async () => {
  await addManual('chicken', 'Exact', '2', 'each')
  return ev(`__t.state().groceries.filter(g=>g.ingredient_id==='chicken').map(g=>g.quantity.amount+' '+g.quantity.unit+' | '+(g.note||''))`)
}, (v) => v.length === 2 && v[1].includes('Kept separate'))
await check('edit → remove grocery item with confirmation', async () => {
  await ev(`__t.all('[aria-label="Edit chicken"]').pop().click()`); await sleep(250)
  await ev(`__t.click('Remove','.sheet-foot button')`); await sleep(100)
  await ev(`__t.click('Confirm remove','.sheet-foot button')`); await sleep(300)
  return ev(`__t.state().groceries.filter(g=>g.ingredient_id==='chicken').length`)
}, (v) => v === 1)
await check('manual add rice 2 cups (incompatible with kitchen grams)', async () => { await addManual('rice', 'Exact', '2', 'cup'); return ev(`__t.state().groceries.length`) }, (v) => v === 4)
await shot('05-grocery'); await measure('grocery')
await check('touch targets ≥44px on grocery', () => ev('__t.small()'), (v) => v.length === 0)
await check('mark purchased offers My Kitchen; "Not now" keeps the purchase and does NOT change inventory', async () => {
  const before = await ev(`JSON.stringify(__t.state().inventory)`)
  const titles = []
  for (const n of ['onion', 'boneless chicken breast', 'rice']) {
    await ev(`__t.q('[aria-label="Mark purchased: ${n}"]').click()`); await sleep(200)
    titles.push(await ev(`__t.q('.sheet-head h2').textContent.trim()`))
    if (n === 'onion') await shot('06a-offer-sheet')
    await ev(`__t.click('Not now','.sheet-foot button')`); await sleep(150)
  }
  return [await ev(`__t.state().groceries.filter(g=>g.purchased).length`), before === await ev(`JSON.stringify(__t.state().inventory)`), titles]
}, (v) => v[0] === 3 && v[1] === true && v[2].every((t) => t.startsWith('Add ') && t.endsWith('to My Kitchen?')))
await check('purchased state persists after refresh', async () => { await load('#/grocery'); return ev(`__t.all('.grocery-row.is-bought').length`) }, (v) => v === 3)
await shot('06-grocery-purchased')
await check('move to My Kitchen: review shows add / new / conflict', async () => {
  await ev(`__t.click('Add to My Kitchen…')`); await sleep(300)
  await shot('07-move-step1')
  await ev(`__t.click('Review','.sheet-foot button')`); await sleep(700)
  await shot('08-move-step2')
  return ev(`__t.all('.move-list li').map(li=>li.textContent.replace(/\\s+/g,' ').trim().slice(0,80))`)
}, (v) => v.some((t) => t.includes('253.592 g') === false && t.includes('753.592 g')) && v.some((t) => t.includes('New in My Kitchen')) && v.some((t) => t.includes("Units can't be combined")))
await check('confirm move: kitchen updated, conflict kept kitchen amount, items stay in Purchased marked "In My Kitchen"', async () => {
  await ev(`__t.click('Add to My Kitchen','.sheet-foot button')`); await sleep(700)
  return [await ev(`__t.inv('chicken')`), await ev(`__t.inv('onion')`), await ev(`__t.inv('rice')`), await ev(`__t.state().groceries.length`),
    await ev(`__t.state().groceries.filter(g=>g.transferred_at).length`), await ev(`__t.all('.grocery-row .badge-sage').length`), await ev(`__t.all('.move-bar').length`)]
}, (v) => v[0] === '753.592 g exact' && v[1] === '1 each exact' && v[2] === '1 kg estimated' && v[3] === 4 && v[4] === 3 && v[5] === 3 && v[6] === 0)
await shot('08a-grocery-in-kitchen')
await check('tapping a transferred item again cannot add it twice', async () => {
  const before = await ev(`JSON.stringify(__t.state().inventory)`)
  const btn = await ev(`(()=>{const b=__t.q('[aria-label="onion: purchased and added to My Kitchen"]'); b.click(); return b.disabled})()`); await sleep(200)
  return [btn, before === await ev(`JSON.stringify(__t.state().inventory)`), await ev(`__t.all('.sheet').length`)]
}, (v) => v[0] === true && v[1] === true && v[2] === 0)

// ---------------------------------------------------------------- 3. cook → review → confirm → undo
await check('guided cooking to finish offers review', async () => {
  await hash('#/cook/chicken-rice-bowl/1'); await sleep(600)
  for (let i = 0; i < 4; i++) { await ev(`__t.q('.cook-nav .btn-primary').click()`); await sleep(250) }
  return ev(`__t.q('.cook-done').textContent`)
}, (v) => v.includes('Review inventory usage'))
await shot('09-cook-done')
await check('review: deductible vs not deductible', async () => {
  await ev(`__t.click('Review inventory usage')`); await sleep(1000)
  return { will: await ev(`__t.all('.review-panel:first-child .review-text strong').map(e=>e.textContent)`), wont: await ev(`__t.all('.review-panel:last-child li').map(e=>e.textContent.replace(/\\s+/g,' ').slice(0,60))`) }
}, (v) => v.will.length === 4 && v.wont.length === 1 && v.wont[0].startsWith('salt') && v.wont[0].includes('Not in My Kitchen'))
await shot('10-review'); await measure('review')
await check('touch targets ≥44px on review', () => ev('__t.small()'), (v) => v.length === 0)
await check('nothing changes before confirm', () => ev(`__t.inv('chicken')`), (v) => v === '753.592 g exact')
await check('confirm with oil unticked', async () => {
  await ev(`__t.q('[aria-label="Deduct cooking oil"]').click()`); await sleep(100)
  await ev(`__t.click('Update My Kitchen','.action-bar button')`); await sleep(900)
  return [await ev(`__t.inv('chicken')`), await ev(`__t.inv('rice')`), await ev(`__t.inv('zucchini')`), await ev(`__t.inv('oil')`), await ev(`__t.inv('sweet potato')`)]
}, (v) => v.join('|') === '453.592 g exact|0.85 kg estimated|1 each exact|500 ml exact|unknown unknown')
await shot('11-review-done')
await check('undo survives refresh and restores exactly', async () => {
  await load('#/kitchen')
  const banner = await ev(`__t.q('.banner-info').textContent`)
  await ev(`__t.click('Undo','.banner button')`); await sleep(800)
  return [banner.includes('Updated after cooking'), await ev(`__t.inv('chicken')`), await ev(`__t.inv('rice')`), await ev(`__t.inv('zucchini')`), await ev(`__t.state().lastDeduction`)]
}, (v) => v[0] && v[1] === '753.592 g exact' && v[2] === '1 kg estimated' && v[3] === '2 each exact' && v[4] === null)
await check('insufficient stock → used up (unknown, never negative); undo refused after later edit', async () => {
  // Cook for 12 servings: needs 1800 g chicken; kitchen has 753.592 g.
  await ev(`(()=>{const s=__t.state(); s.prefs.servings=12; localStorage.setItem('skh.state', JSON.stringify(s))})()`)
  await load('#/review/chicken-rice-bowl')
  const warn = await ev(`__t.q('.review-panel').textContent`)
  await ev(`__t.click('Update My Kitchen','.action-bar button')`); await sleep(900)
  const after = await ev(`__t.inv('chicken')`)
  await hash('#/kitchen'); await sleep(400)
  await ev(`__t.q('[aria-label="Edit zucchini"]').click()`); await sleep(250)
  await ev(`__t.byText('Have it','.sheet .segmented button').click()`); await ev(`__t.byText('Exact','.sheet .qty-editor .segmented button').click()`)
  await ev(`__t.set(__t.q('.sheet .qty-fields input'),'5')`); await ev(`__t.set(__t.q('.sheet .qty-fields select'),'each')`)
  await ev(`__t.click('Save','.sheet-foot button')`); await sleep(400)
  await ev(`__t.click('Undo','.banner button')`); await sleep(800)
  const msg = await ev(`__t.q('.banner-warn').textContent`)
  await ev(`__t.click('Dismiss','.banner button')`); await sleep(200)
  return [warn.includes('Used up'), after, msg.includes('zucchini (changed since cooking)'), await ev(`__t.state().lastDeduction`)]
}, (v) => v[0] && v[1] === 'OUT unknown unknown' && v[2] && v[3] === null)
await ev(`(()=>{const s=__t.state(); s.prefs.servings=2; localStorage.setItem('skh.state', JSON.stringify(s))})()`)

// ---------------------------------------------------------------- 4. display modes
await load('#/review/chicken-rice-bowl')
await viewport(1600, 960)
await check('device preview toggles on', async () => { await ev(`__t.click('Device preview')`); await sleep(600); return ev(`document.documentElement.dataset.display`) }, (v) => v === 'framed')
await shot('12-framed-review')
await hash('#/grocery'); await shot('13-framed-grocery')
await viewport(1280, 720)
await load('?mode=kiosk#/grocery')
await check('kiosk: no bezel or toggle', () => ev(`[document.documentElement.dataset.display, !!document.querySelector('.bezel'), !!document.querySelector('.preview-btn')]`), (v) => v.join() === 'kiosk,false,false')
await shot('14-kiosk-grocery'); await measure('kiosk-grocery')
await viewport(390, 844, true)
await load('#/grocery'); await shot('15-phone-grocery'); await measure('phone-grocery')
await load('#/review/chicken-rice-bowl'); await shot('16-phone-review'); await measure('phone-review')
await load('#/'); await shot('17-phone-home')
await viewport(1280, 720)

// ---------------------------------------------------------------- 4b. photo scan (simulated suggestions, M3.2) at the Pi's size
const GOOD = join(OUT, 'scan-test.png'), BAD = join(OUT, 'not-a-photo.jpg')
writeFileSync(GOOD, Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==', 'base64'))
writeFileSync(BAD, 'this is a text file with a .jpg name, not a photo')
const setFile = async (path) => {
  const { root } = await send('DOM.getDocument')
  const { nodeId } = await send('DOM.querySelector', { nodeId: root.nodeId, selector: 'input[type=file]' })
  await send('DOM.setFileInputFiles', { nodeId, files: [path] }); await sleep(900)
}
await viewport(1024, 564)
await load('?mode=kiosk#/scan')
await check('photo mode: labelled simulated', async () => {
  await ev(`__t.click('From a photo','.segmented button')`); await sleep(200)
  return [await ev(`__t.q('.banner-demo').textContent`), await ev(`__t.q('.scan-photo .badge-demo').textContent`)]
}, (v) => v[0].includes('not analysed') && v[0].includes('fixed demo list') && v[1].includes('Simulated recognition'))
await check('photo: no camera on this machine → upload offered, no Take photo button', async () => {
  await sleep(400)
  return [await ev(`__t.q('.camera-note').textContent`), await ev(`__t.all('.scan-photo button').some(b=>b.textContent.includes('Take photo'))`)]
}, (v) => v[0].includes('No camera is set up') && v[1] === false)
await check('photo: fake .jpg rejected by the server (415), nothing suggested', async () => {
  await setFile(BAD)
  return [await ev(`__t.q('.scan-photo .field-error').textContent`), await ev(`__t.all('.photo-frame img').length`), await ev(`__t.all('.chip-list li').length`)]
}, (v) => v[0].includes('JPEG, PNG or WebP') && v[1] === 0 && v[2] === 0)
await check('photo: preview + simulated suggestions in Selected (unmapped kept)', async () => {
  await setFile(GOOD)
  return [await ev(`__t.q('.photo-frame img').naturalWidth`), await ev(`__t.q('.sim-results').textContent`),
    await ev(`__t.all('.chip-list li').map(li=>li.textContent.replace(/\\s+/g,' ').trim())`)]
}, (v) => v[0] === 1 && v[1].includes('SIMULATED RESULTS') && v[2].join('|') === 'chickendemo|zucchinidemo|ricedemo|lemongrassdemonot in catalog')
await shot('19-photo-scan'); await measure('photo-scan')
await check('touch targets ≥44px on photo scan', () => ev('__t.small()'), (v) => v.length === 0)
await check('photo: correct suggestions (remove zucchini, add onion), set amounts, save', async () => {
  const zucchiniBefore = await ev(`__t.inv('zucchini')`), riceBefore = await ev(`__t.inv('rice')`)
  await ev(`__t.q('[aria-label="Remove zucchini"]').click()`); await sleep(100)
  await ev(`__t.set(__t.q('#typed'), 'onion')`); await sleep(80); await ev(`__t.click('Add','form button')`); await sleep(150)
  await ev(`__t.click('Next: verify amounts')`); await sleep(300)
  const badges = await ev(`__t.all('.verify-row .badge-demo').length`)
  await ev(`__t.byText('Exact', '.segmented button', __t.row('chicken')).click()`); await sleep(60)
  await ev(`__t.set(__t.row('chicken').querySelector('input'), '300')`); await ev(`__t.set(__t.row('chicken').querySelector('select'), 'g')`)
  await shot('20-photo-verify'); await measure('photo-verify')
  await ev(`__t.click('Save','.action-bar button')`); await sleep(300)
  const raw = await ev(`localStorage.getItem('skh.state')`)
  return [badges, await ev(`__t.inv('chicken')`), await ev(`__t.inv('onion')`), await ev(`__t.inv('lemongrass')`), zucchiniBefore === await ev(`__t.inv('zucchini')`) && riceBefore === await ev(`__t.inv('rice')`) && !riceBefore.startsWith('unknown'),
    /blob:|data:image|scan-test/.test(raw), await ev(`__t.q('.scan-saved').textContent`)]
}, (v) => v[0] === 3 && v[1] === '300 g exact' && v[2] === 'unknown unknown' && v[3] === 'unknown unknown' && v[4] === true && v[5] === false && v[6].includes('simulated'))
await viewport(1280, 720)

// ---------------------------------------------------------------- 5. reset + storage migration
await load('#/')
await shot('18-home-with-data'); await measure('home-with-data')
await check('reset demo data (with confirmation)', async () => {
  await ev(`__t.click('Reset demo data')`); await sleep(250)
  await shot('19-reset-confirm')
  await ev(`__t.click('Clear everything','.sheet-foot button')`); await sleep(300)
  const s = await ev('__t.state()')
  return [s.inventory.length, s.groceries.length, s.lastDeduction, s.prefs.devicePreview]
}, (v) => v[0] === 0 && v[1] === 0 && v[2] === null && v[3] === true)
await check('v1 storage migrates (inventory kept, empty grocery list)', async () => {
  await ev(`localStorage.setItem('skh.state', JSON.stringify({version:1, inventory:[{id:'a',ingredient_id:'rice',display_name:'rice',availability:'available',quantity:{amount:'1',unit:'kg',accuracy:'exact'},low_stock_threshold:null,created_at:'x',updated_at:'x'}], prefs:{servings:3}}))`)
  await load('#/kitchen')
  const s = await ev('__t.state()')
  return [s.version, s.inventory.length, s.groceries.length, s.prefs.servings]
}, (v) => v[0] === 3 && v[1] === 1 && v[2] === 0 && v[3] === 3)

// ---------------------------------------------------------------- 6. inventory saved before the catalog grew (ADR-039)
// The backend test fixture (browser v2 data saved before M4.2) plus one compatible pair for "Combine".
const preM42 = JSON.parse(readFileSync(new URL('../../backend/tests/fixtures/saved_state_pre_m42.json', import.meta.url), 'utf8'))
delete preM42._comment
preM42.inventory.push({ id: '7f1c2a9e-0008-4c1e-9a10-000000000008', ingredient_id: null, display_name: 'oranges', availability: 'available',
  quantity: { amount: '3', unit: 'each', accuracy: 'exact' }, low_stock_threshold: null, created_at: '2026-11-29T20:26:00.000Z', updated_at: '2026-11-29T20:26:00.000Z' })
const conflictBanners = `__t.all('.banner').map(b=>b.querySelector('strong')?.textContent ?? '').filter(t=>t.includes('now count as'))`
const chooseFor = (name) => ev(`__t.all('.banner').find(b=>b.textContent.includes('now count as ${name}')).querySelector('button').click()`)
await viewport(1024, 564)
await check('old saved data: every item kept, 3 conflicts shown, nothing changed yet', async () => {
  await ev(`localStorage.setItem('skh.state', ${JSON.stringify(JSON.stringify(preM42))})`)
  await load('#/kitchen')
  return [await ev(`__t.all('.inv-card').length`), await ev(conflictBanners), await ev(`__t.all('.inv-card .badge').filter(b=>b.textContent.includes('Needs a choice')).length`),
    JSON.stringify(await ev('__t.state().inventory')) === JSON.stringify(preM42.inventory)]
}, (v) => v[0] === 8 && v.at(1).join('|') === '2 items now count as banana|2 items now count as orange|2 items now count as water' && v[2] === 6 && v[3] === true)
await shot('21-kitchen-conflicts'); await measure('kitchen-conflicts')
await check('old saved data: Recipes still load and point to My Kitchen', async () => {
  await hash('#/recipes'); await sleep(400)
  return [await ev(`__t.all('.recipe-card').length`), await ev(`__t.all('.banner strong').map(s=>s.textContent)`), await ev(`document.body.textContent.includes('Something went wrong')`)]
}, (v) => v[0] === 4 && v[1].includes('Some items in My Kitchen need a choice') && v[2] === false)
await check('conflict: compatible amounts can be combined after confirming (2 + 3 each)', async () => {
  await hash('#/kitchen'); await chooseFor('orange'); await sleep(700)
  await shot('22-conflict-combine'); await measure('conflict-sheet')
  const preview = await ev(`__t.q('.conflict-result').textContent.replace(/\\s+/g,' ')`)
  await ev(`__t.click('Combine','.sheet-foot button')`); await sleep(300)
  return [preview, await ev(`__t.inv('orange')`), await ev(`__t.inv('oranges')`), await ev('__t.state().inventory.length')]
}, (v) => v[0].includes('→ 5 whole') && v[1] === '5 each exact' && v[2] === 'none' && v[3] === 7)
await check('conflict: incompatible units are never combined; keep separate keeps both amounts', async () => {
  await chooseFor('banana'); await sleep(700)
  const combineDisabled = await ev(`(__t.byText('Combine into one','.segmented button').click(), new Promise(r=>setTimeout(()=>r(__t.byText('Combine','.sheet-foot button').disabled),100)))`)
  const why = await ev(`__t.q('.sheet .field-error').textContent`)
  await ev(`__t.byText('Keep separate','.segmented button').click()`); await sleep(100)
  await shot('23-conflict-separate'); await measure('conflict-sheet-separate')
  const smallTargets = await ev('__t.small()')
  const rowHeights = await ev(`__t.all('.conflict-choice label').map(l=>Math.round(l.getBoundingClientRect().height))`)
  if (smallTargets.length || rowHeights.some((h) => h < 44)) throw new Error('touch targets too small: ' + JSON.stringify([smallTargets, rowHeights]))
  await ev(`__t.click('Keep separate','.sheet-foot button')`); await sleep(300)
  const s = await ev('__t.state().inventory')
  const b = s.find(i=>i.display_name==='banana'), bs = s.find(i=>i.display_name==='bananas')
  return [combineDisabled, why, b.ingredient_id, !!b.unlinked, bs.ingredient_id, bs.unlinked, await ev(`__t.inv('banana')`), await ev(`__t.inv('bananas')`)]
}, (v) => v[0] === true && /can.t|unit/i.test(v[1]) && v[2] === 'banana' && v[3] === false && v[4] === null && v[5] === true && v[6] === '3 each exact' && v[7] === '500 g estimated')
await check('conflict: unknown amount is never combined; water resolved, all conflicts gone, nothing lost', async () => {
  await chooseFor('water'); await sleep(700)
  await ev(`__t.click('Keep separate','.sheet-foot button')`); await sleep(400)
  return [await ev(conflictBanners), await ev(`__t.all('.inv-card').length`), await ev(`__t.all('.inv-card .badge').filter(b=>b.textContent==='Kept separate').length`),
    await ev(`__t.inv('water')`), await ev(`__t.inv('purified water')`), await ev(`__t.inv('tofu')`)]
}, (v) => v[0].length === 0 && v[1] === 7 && v[2] === 2 && v[3] === '2 l estimated' && v[4] === 'unknown unknown' && v[5] === 'unknown unknown')
await shot('24-kitchen-resolved'); await measure('kitchen-resolved')
await check('after resolving: Recipes have no conflict notice and kept-separate items are not used', async () => {
  await hash('#/recipes'); await sleep(400)
  return [await ev(`__t.all('.banner strong').map(s=>s.textContent).includes('Some items in My Kitchen need a choice')`), await ev(`__t.all('.hint').map(h=>h.textContent).find(t=>t.startsWith('Not used for matching')) ?? ''`)]
}, (v) => v[0] === false && v[1].includes('bananas') && v[1].includes('purified water') && v[1].includes('tofu'))
await viewport(1280, 720)

// ---------------------------------------------------------------- 7. provider registry: namespaced ids (M4.1a, ADR-040)
const v2Saved = JSON.parse(readFileSync(new URL('./fixtures/saved_state_v2_pre_m41a.json', import.meta.url), 'utf8'))
delete v2Saved._comment
await check('v2 saved data (bare recipe ids) opens as v3 with kitchen, grocery, cooking and undo history kept', async () => {
  await ev(`localStorage.setItem('skh.state', ${JSON.stringify(JSON.stringify(v2Saved))})`)
  await load('#/')
  const s = await ev('__t.state()')
  const tile = await ev(`__t.all('a.tile').map(a=>a.getAttribute('href')).find(h=>h.startsWith('#/cook/'))`)
  return [s.version, s.inventory.length, JSON.stringify(s.inventory) === JSON.stringify(v2Saved.inventory), s.groceries.map(g=>g.recipe_id).join(),
    s.prefs.lastCooking.recipeId, s.prefs.lastCooking.step, s.lastDeduction.batch.recipe_id, tile]
}, (v) => v[0] === 3 && v[1] === 3 && v[2] === true && v[3] === 'seed:sweet-potato-skillet,seed:zucchini-rice,' && v[4] === 'seed:sheet-pan-chicken'
  && v[5] === 3 && v[6] === 'seed:chicken-rice-bowl' && v[7] === '#/cook/seed%3Asheet-pan-chicken/3')
await check('continue cooking opens the migrated recipe at the saved step', async () => {
  await ev(`__t.all('a.tile').find(a=>a.getAttribute('href').startsWith('#/cook/')).click()`); await sleep(900)
  return [await ev('location.hash'), await ev(`document.body.textContent.includes('Sheet-Pan Chicken and Sweet Potato')`), await ev(`document.body.textContent.includes('Something went wrong')`)]
}, (v) => v[0] === '#/cook/seed%3Asheet-pan-chicken/3' && v[1] === true && v[2] === false)
await check('an old bare-id link still opens the recipe, with creator and provider shown and no invented publisher', async () => {
  await hash('#/recipe/chicken-rice-bowl'); await sleep(400)
  const dts = await ev(`__t.all('.attribution dt').map(e=>e.textContent)`), dds = await ev(`__t.all('.attribution dd').map(e=>e.textContent)`)
  return [await ev(`__t.q('h1').textContent`), dts.join('|'), dds.join('|')]
}, (v) => v[0].includes('Chicken & Vegetable Rice Bowl') && v[1] === 'Creator|Provider' && v[2] === 'Smart Kitchen Hub project (sample data)|Smart Kitchen Hub sample recipes')
await check('recipes show a quiet source-status line; cards link with namespaced ids', async () => {
  await hash('#/recipes'); await sleep(400)
  return [await ev(`__t.q('.sources-line').textContent.replace(/\\s+/g,' ').trim()`), await ev(`__t.all('.recipe-card a.btn-primary').map(a=>a.getAttribute('href'))`)]
}, (v) => v[0] === 'Recipe sources:Smart Kitchen Hub sample recipes · 4' && v[1].length === 4 && v[1].every((h) => h.startsWith('#/recipe/seed%3A')))
await shot('25-recipes-sources'); await measure('recipes-sources')

// ---------------------------------------------------------------- 8. Beginner / Experienced guidance (M4.5, ADR-047)
await check('hub tips sit beside unchanged creator steps, labelled; no numbers in tip text; Beginner has the overview (M4.5)', async () => {
  await ev(`localStorage.setItem('skh.state', JSON.stringify({...JSON.parse(localStorage.getItem('skh.state')), prefs: {...JSON.parse(localStorage.getItem('skh.state')).prefs, skillLevel: 'beginner'}}))`)
  await hash('#/recipes'); await sleep(200); await hash('#/recipe/seed%3Azucchini-rice'); await sleep(900)
  const steps = await ev(`__t.all('.step-list li > div > p:first-child').map(p=>p.textContent)`)
  const api = await ev(`fetch('/api/recipes/seed%3Azucchini-rice/full').then(r=>r.json()).then(d=>d.steps.map(s=>s.text))`)
  const tips = await ev(`__t.all('.hub-tip').map(t=>t.getAttribute('aria-label')+' | '+t.textContent)`)
  const overview = await ev(`__t.all('.before-start li').length`)
  const checked = await ev(`__t.q('.level-switch [aria-checked=true]').textContent`)
  return [JSON.stringify(steps) === JSON.stringify(api), tips.length, tips.every((x) => x.startsWith('Smart Kitchen Hub tip:')),
    tips.some((x) => /\d/.test(x.split(' | ')[1])), overview, checked]
}, (v) => v[0] === true && v[1] >= 4 && v[2] && v[3] === false && v[4] >= 3 && v[5] === 'Beginner')
await shot('26-guidance-beginner'); await measure('guidance-beginner')
await check('Experienced: shorter tips, shorter overview, safety kept; choice is saved', async () => {
  const before = await ev(`__t.all('.hub-tip').map(t=>t.textContent).join('').length`)
  await ev(`__t.all('.level-switch button').find(b=>b.textContent==='Experienced').click()`); await sleep(700)
  const after = await ev(`__t.all('.hub-tip').map(t=>t.textContent).join('').length`)
  const safety = await ev(`__t.all('.hub-tip.safety').length`)
  return [before, after, safety, await ev(`__t.all('.before-start li').length`), await ev(`__t.state().prefs.skillLevel`)]
}, (v) => v[1] < v[0] && v[2] >= 1 && v[3] === 1 && v[4] === 'experienced')
await check('guided cooking shows the tips for the current step', async () => {
  await hash('#/cook/seed%3Azucchini-rice/3'); await sleep(800)
  const r = [await ev(`__t.all('.cook-main .hub-tip').map(t=>t.getAttribute('aria-label')).join()`), await ev(`__t.q('.cook-main .step-text').textContent.startsWith('Sauté')`)]
  await ev(`__t.all('.level-switch button').find(b=>b.textContent==='Beginner').click()`); await sleep(300)
  return r
}, (v) => v[0].includes('Sautéing') && v[0].includes('Garlic burns quickly') && v[1] === true)
await shot('27-guidance-cook'); await measure('guidance-cook')

// ---------------------------------------------------------------- 9. meal, cuisine and dish filters (ADR-048, ADR-056)
const tapChip = (label) => ev(`__t.all('.discover-bar [role=radio]').find(b=>b.textContent===${JSON.stringify(label)}).click()`)
await check('meal chips: Dinner keeps the 4 sample recipes (main dishes) and shows the filter; Breakfast explains the empty result and offers Clear filters', async () => {
  await hash('#/recipes'); await sleep(500)
  const chips = await ev(`__t.all('.discover-bar [role=radio]').map(b=>b.textContent)`)
  await tapChip('Dinner'); await sleep(700)
  const dinner = [await ev(`__t.all('.recipe-card').length`), await ev(`__t.q('.top-bar .showing').textContent`)]
  await tapChip('Breakfast'); await sleep(700)
  const breakfast = [await ev(`__t.all('.recipe-card').length`), await ev(`__t.q('.empty h2')?.textContent ?? ''`),
    await ev(`__t.q('.empty p')?.textContent.replace(/\\s+/g,' ') ?? ''`)]
  await ev(`__t.all('.empty button').find(b=>b.textContent==='Clear filters').click()`); await sleep(700)
  return [chips.join('|'), ...dinner, ...breakfast, await ev(`__t.all('.recipe-card').length`), await ev(`__t.state().prefs.occasion`)]
}, (v) => v[0] === 'Any meal|Breakfast|Lunch|Dinner|Snack' && v[1] === 4 && /· Dinner ·/.test(v[2]) && v[3] === 0
  && v[4] === 'No recipes match these filters' && /^No recipe is listed as Breakfast( within \d+ min)?\. All recipes were searched, including ones that use nothing from My Kitchen\./.test(v[5])
  && v[6] === 4 && v[7] === null)
await check('cuisine sheet: 19 large choices with regions labelled; sample recipes have no cuisine, so Indian shows none', async () => {
  await ev(`__t.q('.cuisine-btn').click()`); await sleep(300)
  const opts = await ev(`__t.all('.cuisine-chip').map(b=>b.textContent)`)
  const sizes = await ev(`__t.all('.cuisine-chip').map(b=>b.offsetHeight)`)
  await ev(`__t.all('.cuisine-chip').find(b=>b.textContent.startsWith('Indian')).click()`); await sleep(700)
  const r = [opts.length, opts.filter((o) => o.includes('region:')).length, Math.min(...sizes), await ev(`__t.all('.recipe-card').length`),
    await ev(`__t.q('.cuisine-btn').textContent.trim()`)]
  await hash('#/recipe/seed%3Azucchini-rice'); await sleep(700)
  r.push(await ev(`__t.all('.ing-list .badge').length`))     // kitchen checks still found while a filter is on
  await hash('#/recipes'); await sleep(300)
  await ev(`__t.q('.cuisine-btn').click()`); await sleep(200)
  await ev(`__t.all('.cuisine-chip').find(b=>b.textContent==='Any cuisine').click()`); await sleep(600)
  r.push(await ev(`__t.all('.recipe-card').length`))
  return r
}, (v) => v[0] === 19 && v[1] === 5 && v[2] >= 44 && v[3] === 0 && v[4] === 'Cuisine: Indian' && v[5] > 0 && v[6] === 4)
await check('dish sheet: Rice keeps the 2 sample rice dishes (title rule); a Baking group lists the 7 baking types; the recipe page says where each tag came from', async () => {
  await ev(`__t.q('.dish-btn').click()`); await sleep(300)
  const opts = await ev(`__t.all('.cuisine-chip').map(b=>b.textContent)`)
  const hint = await ev(`__t.q('.sheet .hint').textContent`)
  const baking = await ev(`(()=>{const h=[...document.querySelectorAll('.dish-heading')].find(x=>x.textContent==='Baking'); return h ? [...h.parentElement.querySelectorAll('.cuisine-chip')].map(b=>b.textContent).join('|') : ''})()`)
  if (baking !== 'Bread|Cake|Cookies|Pastries|Pies & Tarts|Muffins & Scones|Brownies & Bars') throw new Error('Baking group: ' + baking)
  await ev(`__t.all('.cuisine-chip').find(b=>b.textContent==='Rice').click()`); await sleep(700)
  const r = [opts.length, /Vegetarian and vegan are the source/.test(hint), await ev(`__t.all('.recipe-card').length`), await ev(`__t.q('.dish-btn').textContent.trim()`)]
  await hash('#/recipe/seed%3Azucchini-rice'); await sleep(700)
  r.push(await ev(`__t.q('.recipe-tags')?.textContent ?? ''`))
  await hash('#/recipes'); await sleep(300)
  await ev(`__t.q('.dish-btn').click()`); await sleep(200)
  await ev(`__t.all('.cuisine-chip').find(b=>b.textContent==='Any dish').click()`); await sleep(600)
  r.push(await ev(`__t.all('.recipe-card').length`))
  return r
}, (v) => v[0] === 24 && v[1] && v[2] === 2 && v[3] === 'Dish: Rice' && v[4].includes('Rice (title says "rice")')
  && v[4].includes('Dinner (main dish (marked as a main))') && v[5] === 4)
await check('Clear filters: one tap resets meal, dish and time limit; servings, staples, Top N, My Kitchen and grocery list unchanged', async () => {
  await hash('#/recipes'); await sleep(400)
  const keep = `(()=>{const s=__t.state(); return JSON.stringify([s.prefs.servings, s.prefs.assumeStaples, s.prefs.topN, s.inventory, s.groceries])})()`
  const before = await ev(keep)
  const none = await ev(`!!document.querySelector('.clear-filters')`)                       // hidden while no filter is on
  await tapChip('Dinner'); await sleep(400)
  await ev(`__t.all('.filters [role=radio]').find(b=>b.textContent==='≤ 30').click()`); await sleep(400)
  await ev(`__t.q('.dish-btn').click()`); await sleep(200)
  await ev(`__t.all('.cuisine-chip').find(b=>b.textContent==='Rice').click()`); await sleep(600)
  const label = await ev(`__t.q('.clear-filters').textContent.trim()`)
  const height = await ev(`__t.q('.clear-filters').offsetHeight`)
  await ev(`__t.q('.clear-filters').click()`); await sleep(800)
  const p = await ev(`JSON.stringify(['occasion','dish','cuisine','maxMinutes'].map(k=>__t.state().prefs[k]))`)
  return [none, label, height, p, await ev(`!!document.querySelector('.clear-filters')`), await ev(`__t.all('.recipe-card').length`),
    await ev(`__t.q('.dish-btn').textContent.trim()`), (await ev(keep)) === before]
}, (v) => v[0] === false && v[1] === 'Clear filters (3)' && v[2] >= 44 && v[3] === '[null,null,null,null]' && v[4] === false
  && v[5] === 4 && v[6] === 'Dish: Any' && v[7] === true)
await check('recipe search: a touch-sized search field (text clear of the icon and ✕ at 1024×600) finds recipes by name, ✕ and Clear filters empty it, no match is explained; My Kitchen and grocery list unchanged', async () => {
  await hash('#/recipes'); await sleep(400)
  const keep = `(()=>{const s=__t.state(); return JSON.stringify([s.prefs.servings, s.prefs.assumeStaples, s.prefs.topN, s.inventory, s.groceries])})()`
  const before = await ev(keep)
  const field = await ev(`(()=>{const i=__t.q('#recipe-search'); return [i.type, i.offsetHeight, i.getAttribute('aria-label'), i.getBoundingClientRect().top < __t.q('.discover-bar').getBoundingClientRect().top]})()`)
  const type = async (v) => { await ev(`__t.set(__t.q('#recipe-search'), ${JSON.stringify(v)})`); await sleep(1000) }
  // At the Pi's 1024×600: text and placeholder start right of the icon and end left of the ✕ (Dec 15 fix)
  await viewport(1024, 600); await sleep(300)
  await type('chocolate chip cookies with walnuts and raisins')
  const gap = await ev(`(()=>{const i=__t.q('#recipe-search'), cs=getComputedStyle(i), r=i.getBoundingClientRect(),
    ic=__t.q('.recipe-search-icon').getBoundingClientRect(), x=__t.q('.recipe-search-clear').getBoundingClientRect();
    return [Math.round(r.left+parseFloat(cs.paddingLeft)-ic.right), Math.round(x.left-(r.right-parseFloat(cs.paddingRight)))]})()`)
  await viewport(1280, 720); await sleep(300)
  await type('zucchini')
  const found = [await ev(`__t.all('.recipe-card h2').map(h=>h.textContent).join('|')`), await ev(`__t.state().prefs.query`)]
  await ev(`__t.q('.recipe-search-clear').click()`); await sleep(800)
  const cleared = [await ev(`__t.q('#recipe-search').value`), await ev(`__t.state().prefs.query`), await ev(`__t.all('.recipe-card').length`)]
  await type('rice')
  const withRice = [await ev(`__t.all('.recipe-card').length`), await ev(`__t.q('.clear-filters').textContent.trim()`)]
  await ev(`__t.q('.clear-filters').click()`); await sleep(800)
  const afterClear = [await ev(`__t.q('#recipe-search').value`), await ev(`__t.state().prefs.query`), await ev(`__t.all('.recipe-card').length`)]
  await type('pizza')
  const none = [await ev(`__t.q('.empty h2')?.textContent ?? ''`), await ev(`__t.q('.empty p')?.textContent.replace(/\\s+/g,' ') ?? ''`)]
  await ev(`__t.q('.recipe-search-clear').click()`); await sleep(800)
  return [...field, ...found, ...cleared, ...withRice, ...afterClear, ...none, (await ev(keep)) === before, ...gap]
}, (v) => v[17] >= 8 && v[18] >= 0 && v[0] === 'search' && v[1] >= 44 && v[2] === 'Search recipes by name' && v[3] === true
  && v[4].includes('Garlic Zucchini Rice') && !v[4].includes('Sweet Potato') && v[5] === 'zucchini'
  && v[6] === '' && v[7] === null && v[8] === 4 && v[9] === 2 && v[10] === 'Clear filters (1)'
  && v[11] === '' && v[12] === null && v[13] === 4
  && v[14] === 'No recipes match these filters' && /^No recipe is named “pizza”/.test(v[15]) && v[16] === true)
await shot('28-filters'); await measure('filters')

const secs = (mmss) => { const [m, s] = String(mmss).split(':').map(Number); return m * 60 + s }
// ---------------------------------------------------------------- 10. Gordon + timers (ADR-049; simulated mode, no key in tests)
await ev(`window.__sent = []; if (!window.__origFetch) { window.__origFetch = window.fetch; window.fetch = (u, o) => { if (String(u).includes('/api/assistant/chat')) window.__sent.push(JSON.parse(o.body)); return window.__origFetch(u, o) } }`)
await check('Gordon at 512 px: labelled simulated, no sideways scroll, nav item present', async () => {
  await viewport(512, 600); await hash('#/gordon'); await sleep(800)
  return [await ev(`!!__t.all('.nav a').find(a=>a.textContent.includes('Gordon'))`), await ev(`__t.q('.gordon .badge').textContent`),
    await ev(`__t.q('.gordon-label').textContent.startsWith('Simulated Gordon')`), await ev(`document.documentElement.scrollWidth <= window.innerWidth`),
    await ev(`__t.q('.gordon-share input').checked`)]
}, (v) => v[0] && v[1] === 'Simulated' && v[2] && v[3] && v[4] === false)
await shot('29-gordon-512'); await measure('gordon-512')
await check('a chat timer starts locally and keeps counting across screens with the network blocked; no kitchen sent while sharing is off', async () => {
  await ev(`__t.all('.gordon-quick button').find(b=>b.textContent==='Set a timer for 10 minutes').click()`); await sleep(1200)
  const reply = await ev(`__t.all('.gordon-msg.assistant p').map(p=>p.textContent).pop()`)
  const sentKitchen = await ev(`window.__sent.map(b=>'kitchen' in b && b.kitchen !== undefined)`)
  const t1 = await ev(`__t.q('.timer-pill .timer-left')?.textContent`)
  await ev(`window.__blockNet = true; window.__f2 = window.fetch; window.fetch = () => Promise.reject(new TypeError('offline'))`)
  await hash('#/recipes'); await sleep(2300)
  const t2 = await ev(`__t.q('.timer-pill .timer-left')?.textContent`)
  await ev(`window.fetch = window.__f2`)
  return [reply, sentKitchen.join(), t1, t2]
}, (v) => v[0].startsWith('(Simulated) Timer started') && v[1] === 'false' && /^(10:00|9:5\d)$/.test(v[2]) && v[3] && secs(v[3]) < secs(v[2]))
await check('kitchen names are sent only after turning sharing on; chat text is never saved to browser storage', async () => {
  await hash('#/gordon'); await sleep(500)
  await ev(`__t.q('.gordon-share input').click()`); await sleep(100)
  await ev(`(()=>{const i=__t.q('.gordon-input input'); const set=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set; set.call(i,'What can I use instead of buttermilk?'); i.dispatchEvent(new Event('input',{bubbles:true}))})()`)
  await ev(`__t.q('.gordon-input button').click()`); await sleep(1000)
  const last = await ev(`window.__sent[window.__sent.length-1]`)
  const stored = await ev(`JSON.stringify(localStorage) + JSON.stringify(sessionStorage)`)
  await ev(`__t.q('.gordon-share input').click()`)
  return [Array.isArray(last.kitchen) && last.kitchen.length > 0, stored.includes('buttermilk'), stored.includes('Gordon')]
}, (v) => v[0] === true && v[1] === false && v[2] === false)
await check('converter: exact same-kind conversion; weight to volume refused', async () => {
  await ev(`__t.q('.gordon-tools').open = true`); await sleep(100)
  const setVal = (sel, val) => ev(`(()=>{const e=__t.q(${JSON.stringify(sel)}); const p=e.tagName==='SELECT'?HTMLSelectElement.prototype:HTMLInputElement.prototype; Object.getOwnPropertyDescriptor(p,'value').set.call(e,${JSON.stringify(val)}); e.dispatchEvent(new Event(e.tagName==='SELECT'?'change':'input',{bubbles:true}))})()`)
  await setVal('.converter input', '2'); await setVal('.converter select[aria-label="From unit"]', 'cup'); await setVal('.converter select[aria-label="To unit"]', 'ml')
  await ev(`__t.all('.converter button').find(b=>b.textContent==='Convert').click()`); await sleep(500)
  const a = await ev(`__t.q('.converter-out').textContent`)
  await setVal('.converter input', '100'); await setVal('.converter select[aria-label="From unit"]', 'g'); await setVal('.converter select[aria-label="To unit"]', 'cup')
  await ev(`__t.all('.converter button').find(b=>b.textContent==='Convert').click()`); await sleep(500)
  return [a, await ev(`__t.q('.converter-out').textContent`)]
}, (v) => v[0] === '2 cup = 473.176 ml' && v[1].includes('density'))
await check('"Ask Gordon" on a recipe opens Gordon with that recipe as context', async () => {
  await viewport(1280, 720); await hash('#/recipe/seed%3Azucchini-rice'); await sleep(800)
  await ev(`__t.all('.recipe-actions button').find(b=>b.textContent.includes('Ask Gordon')).click()`); await sleep(400)
  await ev(`__t.all('.sheet .gordon-quick button').find(b=>b.textContent.startsWith('Convert')).click()`); await sleep(900)
  const last = await ev(`window.__sent[window.__sent.length-1]`)
  const r = [await ev(`!!__t.q('.sheet .gordon')`), last.recipe_id, await ev(`__t.all('.sheet .gordon-msg.assistant p').map(p=>p.textContent).pop()`)]
  await ev(`__t.q('.sheet [aria-label=Close]').click()`); await sleep(200)
  await ev(`__t.all('.timer-pill button').forEach(b=>b.click())`)
  return r
}, (v) => v[0] && v[1] === 'seed:zucchini-rice' && v[2] === '(Simulated) 2 cup = 473.176 ml.')

// ---------------------------------------------------------------- 11. split-screen cooking (ADR-050)
// The side-window endpoints are replaced in this throwaway browser by a small stand-in, so no real window
// opens; the backend's own rules (known recipes only, no URL from the app, kiosk never closed) are pytest-tested.
const SIDE_MOCK = `(() => {
  const S = window.__side = { enabled: true, open: false, calls: [], closeFails: false, showing: 'original' }
  const orig = window.fetch.bind(window)
  const json = (b, status = 200) => new Response(JSON.stringify(b), { status, headers: { 'Content-Type': 'application/json' } })
  const st = () => ({ enabled: S.enabled, open: S.open, recipe_id: S.open ? 'seed:zucchini-rice' : null,
    url: S.open ? (S.showing === 'provider' ? 'https://www.themealdb.com/meal/52772' : 'https://www.example-recipes.com/zucchini-rice') : null,
    showing: S.open ? S.showing : null, site_name: S.open ? (S.showing === 'provider' ? 'TheMealDB' : 'Example Recipes') : null, message: 'stand-in' })
  window.fetch = async (u, o = {}) => {
    const url = String(u)
    if (url.includes('/api/side-window')) {
      S.calls.push({ path: url.slice(url.indexOf('/api/')), method: o.method || 'GET', body: o.body ?? null })
      if (url.endsWith('/open')) { S.open = true; return json(st()) }
      if (url.endsWith('/close')) { if (S.closeFails) return json({ detail: 'stand-in failure' }, 500); S.open = false; return json(st()) }
      return json(st())
    }
    const r = await orig(u, o)
    if (url.includes('/api/recipes/seed%3Azucchini-rice/full')) {
      const d = await r.json()
      Object.assign(d.source, { is_sample_data: false, original_url: 'https://www.example-recipes.com/zucchini-rice', publisher: 'Example Recipes' })
      return json(d)
    }
    return r
  }
})()`
const { identifier: sideMockId } = await send('Page.addScriptToEvaluateOnNewDocument', { source: SIDE_MOCK })
const sideCalls = () => ev(`window.__side.calls.filter(c=>c.method==='POST').map(c=>c.path+' '+(c.body??''))`)
await check('kiosk: "Cook from the original" opens the website for this recipe id only (no address sent) and the Hub moves to the left half', async () => {
  await viewport(1024, 600); await load('?mode=kiosk#/recipe/seed%3Azucchini-rice'); await sleep(600)
  await ev(`__t.click('Cook from the original', '.recipe-actions button')`); await sleep(900)
  const box = await ev(`(()=>{const r=__t.q('.split-app').getBoundingClientRect(); return [Math.round(r.left), Math.round(r.width)]})()`)
  const beyond = await ev(`__t.all('.split-app button, .split-app input, .split-app a, .split-app .gordon-quick').filter(e=>!e.closest('.gordon-quick button')).filter(e=>{const r=e.getBoundingClientRect(); return r.width>0 && r.right>513}).map(e=>e.textContent.trim().slice(0,20))`)
  return [await ev('location.hash'), (await sideCalls()).join(), box.join(), beyond.join(), await ev(`document.querySelectorAll('.nav').length`),
    await ev(`__t.q('.original-close').textContent.trim()`), await ev(`__t.q('.split-app .gordon.compact .badge').textContent`),
    await ev(`__t.q('.original-source').textContent.includes('example-recipes.com/zucchini-rice') && __t.q('.original-source').textContent.includes('Example Recipes')`),
    await ev(`(()=>{const o=__t.q('.original-screen'); return o.scrollWidth<=o.clientWidth})()`)]
}, (v) => v[0] === '#/original/seed%3Azucchini-rice' && v[1] === '/api/side-window/open {"recipe_id":"seed:zucchini-rice"}' && v[2] === '0,512'
  && v[3] === '' && v[4] === 0 && v[5] === 'Close website' && v[6] === 'Simulated' && v[7] === true && v[8] === true)
await shot('31-split-left-half'); 
await check('split view: Gordon timer runs in the left half; nothing smaller than 44 px to tap', async () => {
  await ev(`__t.all('.split-app .gordon-quick button').find(b=>b.textContent==='Set a timer for 10 minutes').click()`); await sleep(1200)
  const pill = await ev(`(()=>{const p=__t.q('.split-app .timer-pill'); const r=p.getBoundingClientRect(); return [p.querySelector('.timer-left').textContent, Math.round(r.right)]})()`)
  const small = await ev(`__t.small().filter(x=>!x.startsWith('Ask Gordon'))`)
  return [pill[0], pill[1] <= 512, small.join()]
}, (v) => /^(10:00|9:5\d)$/.test(v[0]) && v[1] === true && v[2] === '')
await shot('32-split-timer')
await check('closing the website with its own × is noticed: the Hub returns to the full-width recipe and the timer keeps running', async () => {
  await ev(`window.__side.open = false`); await sleep(2600)
  return [await ev('location.hash'), await ev(`document.querySelectorAll('.split-app').length`), await ev(`document.querySelectorAll('.nav').length`),
    await ev(`__t.q('.toast').textContent`), await ev(`!!__t.q('.timer-pill')`)]
}, (v) => v[0] === '#/recipe/seed%3Azucchini-rice' && v[1] === 0 && v[2] === 1 && v[3].includes('closed') && v[4] === true)
await check('"Close website" closes it and restores full width; a failed close still returns, with the × advice', async () => {
  await ev(`__t.click('Cook from the original', '.recipe-actions button')`); await sleep(900)
  await ev(`__t.click('Close website', '.original-close')`); await sleep(700)
  const a = [await ev('location.hash'), (await sideCalls()).slice(-1)[0]]
  await ev(`__t.click('Cook from the original', '.recipe-actions button')`); await sleep(900)
  await ev(`window.__side.closeFails = true`); await ev(`__t.click('Close website', '.original-close')`); await sleep(700)
  const b = [await ev('location.hash'), await ev(`__t.q('.toast').textContent`)]
  await ev(`window.__side.closeFails = false; window.__side.open = false`)
  await ev(`__t.all('.timer-pill button').forEach(b=>b.click())`)
  return [...a, ...b]
}, (v) => v[0] === '#/recipe/seed%3Azucchini-rice' && v[1] === '/api/side-window/close ' && v[2] === '#/recipe/seed%3Azucchini-rice' && v[3].includes('×'))
await check('TheMealDB page on the right: the Hub names TheMealDB as the site shown and keeps the original source, without calling TheMealDB the creator', async () => {
  await ev(`window.__side.showing = 'provider'`)
  await ev(`__t.click('Cook from the original', '.recipe-actions button')`); await sleep(2600)
  const text = await ev(`__t.q('.original-shown').textContent.replace(/\\s+/g,' ')`)
  return [text.includes('this recipe on TheMealDB, the recipe database this app uses'), text.includes('themealdb.com/meal/52772'),
    text.includes('original source as example-recipes.com/zucchini-rice'), /TheMealDB.{0,20}creator/i.test(text),
    await ev(`__t.q('.original-source dl').textContent.includes('Example Recipes')`)]
}, (v) => v[0] && v[1] && v[2] && v[3] === false && v[4])
await shot('31b-split-themealdb')
await check('"Close and choose another recipe" closes the website and opens the recipe recommendations at full width', async () => {
  await ev(`__t.click('Close and choose another recipe', '.original-another')`); await sleep(700)
  const r = [await ev('location.hash'), (await sideCalls()).slice(-1)[0], await ev(`document.querySelectorAll('.split-app').length`),
    await ev(`document.querySelectorAll('.nav').length`), await ev(`__t.q('.toast').textContent`)]
  await ev(`window.__side.showing = 'original'; window.__side.open = false`)
  return r
}, (v) => v[0] === '#/recipes' && v[1] === '/api/side-window/close ' && v[2] === 0 && v[3] === 1 && v[4].includes('Choose another recipe'))
await send('Page.removeScriptToEvaluateOnNewDocument', { identifier: sideMockId })
await check('no "Cook from the original" button when the device has split-screen off, or outside the kiosk', async () => {
  await load('?mode=kiosk#/recipe/seed%3Azucchini-rice'); await sleep(600)
  const kioskOff = await ev(`__t.all('.recipe-actions button').some(b=>b.textContent.includes('Cook from the original'))`)
  await viewport(1280, 720); await load('#/recipe/seed%3Azucchini-rice'); await sleep(600)
  return [kioskOff, await ev(`__t.all('.recipe-actions button').some(b=>b.textContent.includes('Cook from the original'))`)]
}, (v) => v[0] === false && v[1] === false)

// ---------------------------------------------------------------- 12. scan with phone (ADR-052)
// A second, phone-sized tab opens the code from the kiosk's QR and uploads a photo through the real phone listener.
const phoneOn = await ev(`fetch('/api/phone-scan').then(r=>r.json()).then(j=>j.enabled).catch(()=>false)`)
if (!phoneOn) {
  log.push('SKIP 12. scan with phone: backend not started with SKH_PHONE_SCAN=on SKH_PHONE_SCAN_HOST=127.0.0.1')
} else {
  const tab = await (await fetch(`http://127.0.0.1:${PORT}/json/new?about:blank`, { method: 'PUT' })).json()
  const pws = new WebSocket(tab.webSocketDebuggerUrl)
  await new Promise((r) => pws.addEventListener('open', r))
  let pseq = 0; const ppend = new Map()
  pws.addEventListener('message', (e) => { const m = JSON.parse(e.data); if (m.id && ppend.has(m.id)) { ppend.get(m.id)(m); ppend.delete(m.id) } })
  const psend = (method, params = {}) => new Promise((res, rej) => { const n = ++pseq; ppend.set(n, (m) => (m.error ? rej(new Error(m.error.message)) : res(m.result))); pws.send(JSON.stringify({ id: n, method, params })) })
  const pev = async (expr) => { const r = await psend('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true }); if (r.exceptionDetails) throw new Error(r.exceptionDetails.text); return r.result.value }
  const pgo = async (url) => { await psend('Page.navigate', { url }); await sleep(900) }
  await psend('Page.enable'); await psend('Runtime.enable')
  await psend('Emulation.setDeviceMetricsOverride', { width: 390, height: 844, deviceScaleFactor: 2, mobile: true })
  const qrUrl = async () => ev(`__t.q('.phone-scan svg.qr-code').getAttribute('data-payload')`)

  await viewport(1024, 564); await load('?mode=kiosk#/scan')
  await ev(`__t.click('From a photo','.segmented button')`); await sleep(700)
  const before = await ev(`__t.state().inventory.length`)
  await check('kiosk: "Scan with phone" sits beside Choose photo; the sheet shows a single-use code, steps, countdown and Cancel', async () => {
    const buttons = await ev(`__t.all('.scan-photo .photo-side button, .scan-photo .photo-side label.btn').map(b=>b.textContent.trim())`)
    await ev(`__t.click('Scan with phone', '.scan-photo button')`); await sleep(900)
    return [buttons.join('|'), await qrUrl(), await ev(`__t.q('.phone-status').textContent.trim()`),
      await ev(`__t.q('.phone-scan').textContent.includes('Code works once')`), await ev(`!!__t.byText('Cancel', '.sheet-foot button')`),
      await ev(`__t.q('.phone-note').textContent.includes('not encrypted')`)]
  }, (v) => v[0].includes('Choose photo') && v[0].includes('Scan with phone') && /^http:\/\/127\.0\.0\.1:8001\/p\/[\w-]{32,}$/.test(v[1])
    && v[2] === 'Waiting for your phone…' && v[3] && v[4] && v[5])
  await shot('33-phone-scan-sheet')
  let code = await qrUrl()
  await check('phone page: large touch buttons; a photo is prepared, sent and recognised; the phone says to check the Hub', async () => {
    await pgo(code)
    const sizes = await pev(`[...document.querySelectorAll('.btn')].filter(b=>!b.hidden).map(b=>Math.round(b.getBoundingClientRect().height))`)
    const { root } = await psend('DOM.getDocument')
    const { nodeId } = await psend('DOM.querySelector', { nodeId: root.nodeId, selector: '#lib' })
    await psend('DOM.setFileInputFiles', { nodeId, files: [GOOD] }); await sleep(900)
    const ready = await pev(`[!document.getElementById('preview').hidden, !document.getElementById('send').hidden, document.getElementById('msg').textContent]`)
    await pev(`document.getElementById('send').click()`); await sleep(1500)
    return [sizes.join(), ...ready, await pev(`document.getElementById('msg').textContent`), await pev(`document.documentElement.scrollWidth <= innerWidth`)]
  }, (v) => v[0].split(',').every((h) => +h >= 48) && v[1] && v[2] && v[3].includes('Send it') && v[4].startsWith('Done.') && v[4].includes('Check them on the Hub') && v[5])
  await psend('Page.captureScreenshot', { format: 'png' }).then(({ data }) => writeFileSync(join(OUT, '34-phone-page-done.png'), Buffer.from(data, 'base64')))
  await check('kiosk: the sheet closes and the phone photo lands in the existing confirmation list; nothing added to My Kitchen yet', async () => {
    await sleep(1800)
    return [await ev(`document.querySelectorAll('.sheet').length`), await ev(`__t.q('.sim-results').textContent.includes('Photo from your phone.')`),
      await ev(`__t.all('.chip-list li').length`), await ev(`__t.q('.photo-frame img').getAttribute('src').startsWith('data:image/jpeg')`),
      await ev(`__t.state().inventory.length`)]
  }, (v) => v[0] === 0 && v[1] === true && v[2] > 0 && v[3] === true && v[4] === before)
  await shot('35-phone-scan-confirm')
  await check('the used code no longer works on the phone; a wrong code is refused', async () => {
    await pgo(code)
    const used = await pev(`document.getElementById('msg').textContent`)
    await pgo('http://127.0.0.1:8001/p/not-a-real-code-but-long-enough-xxxxxxxx')
    return [used, await pev(`document.getElementById('msg').textContent`), await pev(`!!document.getElementById('cam')`)]
  }, (v) => v[0].includes('already been used') && v[1].includes("isn't valid") && v[2] === false)
  await check('Cancel on the Hub closes the sheet and stops the code at once', async () => {
    await ev(`__t.click('Scan with phone', '.scan-photo button')`); await sleep(900)
    code = await qrUrl()
    await ev(`__t.click('Cancel', '.sheet-foot button')`); await sleep(500)
    await pgo(code)
    return [await ev(`document.querySelectorAll('.sheet').length`), await pev(`document.getElementById('msg').textContent`)]
  }, (v) => v[0] === 0 && v[1].includes('cancelled'))
  await check('confirming adds the phone suggestions to My Kitchen only after Save', async () => {
    await ev(`__t.click('Next: verify amounts')`); await sleep(400)
    await ev(`__t.click('Save','.action-bar button')`); await sleep(700)
    return [before, await ev(`__t.state().inventory.length`)]
  }, (v) => v[1] > v[0])
  pws.close(); await fetch(`http://127.0.0.1:${PORT}/json/close/${tab.id}`)
}

log.push('', 'LAYOUT (page = .main overflow; inner = regions that scroll inside their panel):', ...Object.entries(layout).map(([k, v]) => `  ${k}: ${JSON.stringify(v)}`))
log.push('', 'CONSOLE / EXCEPTIONS:', ...(problems.length ? problems : ['  none']))
log.push('', `${failures === 0 ? 'ALL CHECKS PASSED' : failures + ' CHECK(S) FAILED'} · screenshots in ${OUT}`)
writeFileSync(join(OUT, 'report.txt'), log.join('\n'))
console.log(log.join('\n'))
ws.close(); chrome.kill(); await sleep(500)
try { rmSync(PROFILE, { recursive: true, force: true }) } catch { /* Chrome may still hold files */ }
process.exit(failures || problems.length ? 1 : 0)
