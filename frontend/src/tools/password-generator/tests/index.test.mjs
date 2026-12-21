import test from 'node:test'
import assert from 'node:assert/strict'
import { run } from '../logic.mjs'
test('密码长度和字符集', () => {
  for (const length of [8, 12, 64])
    assert.match(run({ length, upper: true }), new RegExp('^[A-Z]{' + length + '}$'))
  assert.throws(() => run({ length: 12 }))
  assert.throws(() => run({ length: 7, digit: true }))
})
