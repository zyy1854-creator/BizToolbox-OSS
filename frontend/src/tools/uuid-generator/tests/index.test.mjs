import test from 'node:test'
import assert from 'node:assert/strict'
import { run } from '../logic.mjs'
test('UUID v4', () => {
  assert.match(run({ count: 1 }), /^[a-f0-9]{8}-[a-f0-9]{4}-4...-[89ab]...-[a-f0-9]{12}$/)
  assert.equal(new Set(run({ count: 2 }).split('\n')).size, 2)
  assert.throws(() => run({ count: 0 }))
})
