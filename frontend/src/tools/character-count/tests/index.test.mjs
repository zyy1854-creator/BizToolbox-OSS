import test from 'node:test'
import assert from 'node:assert/strict'
import { run } from '../logic.mjs'
import { checked } from '../../../shared/limits.mjs'
test('超长输入', () => assert.throws(() => checked({ text: '中'.repeat(10001) }, 10000)))
test('码点', () => {
  assert.match(run({ text: '中 A' }), /3\n/)
  assert.match(run({ text: '😀' }), /1\n/)
})
