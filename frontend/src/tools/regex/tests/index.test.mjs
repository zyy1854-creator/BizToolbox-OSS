import test from 'node:test'
import assert from 'node:assert/strict'
import { run } from '../logic.mjs'
test('正则全局与零宽', () => {
  assert.equal(run({ pattern: '[0-9]+', text: 'a12b3' }), '1 · 12\n4 · 3')
  assert.equal(run({ pattern: '^', text: 'abc' }), '0 · （空匹配）')
  assert.throws(() => run({ pattern: '(', text: 'abc' }))
  assert.throws(() => run({ pattern: 'a{,2}', text: 'aa' }), /Unicode/)
})
