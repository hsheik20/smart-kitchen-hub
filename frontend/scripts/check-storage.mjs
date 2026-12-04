#!/usr/bin/env node
// Saved-data migration checks (M4.1a, ADR-040): runs the real src/storage.ts migration on representative
// pre-M4.1a saved data. No dependencies (Node type stripping). Exit code 1 on any failure.
import { readFileSync } from 'node:fs'
import { migrateStoredState, namespacedRecipeId, STORAGE_VERSION } from '../src/storage.ts'

const v2 = JSON.parse(readFileSync(new URL('./fixtures/saved_state_v2_pre_m41a.json', import.meta.url), 'utf8'))
delete v2._comment
const failures = []
const check = (label, ok) => { if (!ok) failures.push(label); console.log(`${ok ? 'PASS' : 'FAIL'} ${label}`) }
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)
const without = (obj, key) => { const { [key]: _drop, ...rest } = obj; return rest }

const { state, notice } = migrateStoredState(structuredClone(v2))
check('v2 → v3: version bumped, no reset notice', state.version === 3 && STORAGE_VERSION === 3 && notice === null)
check('inventory kept exactly (all 3 items, amounts, thresholds, used-up state)', same(state.inventory, v2.inventory))
check('grocery recipe sources namespaced; manual item untouched',
  same(state.groceries.map((g) => g.recipe_id), ['seed:sweet-potato-skillet', 'seed:zucchini-rice', null]))
check('grocery items otherwise unchanged (purchase/transfer history kept; missing transferred_at → null)',
  same(state.groceries.map((g) => without(g, 'recipe_id')), v2.groceries.map((g) => without({ ...g, transferred_at: g.transferred_at ?? null }, 'recipe_id'))))
check('cooking position kept, recipe id namespaced',
  same(state.prefs.lastCooking, { recipeId: 'seed:sheet-pan-chicken', title: 'Sheet-Pan Chicken and Sweet Potato', step: 3 }))
check('other preferences kept', state.prefs.servings === 3 && state.prefs.maxMinutes === 45 && state.prefs.assumeStaples === true && state.prefs.devicePreview === true)
check('undo record kept, recipe id namespaced, lines unchanged',
  state.lastDeduction.batch.recipe_id === 'seed:chicken-rice-bowl' && same(state.lastDeduction.batch.lines, v2.lastDeduction.batch.lines)
  && state.lastDeduction.recipe_title === v2.lastDeduction.recipe_title)
check('input object not modified', v2.version === 2 && v2.groceries[0].recipe_id === 'sweet-potato-skillet')

const again = migrateStoredState(structuredClone(state))
check('idempotent: migrating v3 data again changes nothing', same(again.state, state) && again.notice === null)
check('already-namespaced ids from other providers are left alone',
  namespacedRecipeId('themealdb:52772') === 'themealdb:52772' && namespacedRecipeId('seed:x') === 'seed:x' && namespacedRecipeId('x') === 'seed:x')

const v1 = migrateStoredState({ version: 1, inventory: v2.inventory, prefs: { servings: 3, lastCooking: { recipeId: 'zucchini-rice', title: 'x', step: 2 } } })
check('v1 still migrates (inventory kept, empty grocery list, ids namespaced)',
  v1.state.version === 3 && v1.state.inventory.length === 3 && v1.state.groceries.length === 0 && v1.state.prefs.lastCooking.recipeId === 'seed:zucchini-rice')
const future = migrateStoredState({ version: 99, inventory: v2.inventory })
check('unknown future version resets with a notice (unchanged behaviour)', future.state.inventory.length === 0 && !!future.notice)
check('null / non-object data resets with a notice', !!migrateStoredState(null).notice && !!migrateStoredState('x').notice)

if (failures.length) { console.error(`\n${failures.length} storage check(s) failed`); process.exit(1) }
console.log('\nAll storage migration checks passed')
