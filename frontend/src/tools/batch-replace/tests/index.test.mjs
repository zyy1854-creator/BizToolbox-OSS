import test from 'node:test'
import assert from 'node:assert/strict'
import { run } from '../logic.mjs'
test('顺序字面替换', () => {
  assert.equal(run({ text: '甲乙甲', rules: '甲=>A\n乙=>B' }), 'ABA')
  assert.equal(run({ text: 'AA', rules: 'A=>' }), '')
  assert.throws(() => run({ text: 'AA', rules: '=>A' }))
  assert.equal(run({ text: '甲乙', rules: '甲=>A\r\n\n乙=>B\n' }), 'AB')
  assert.throws(() => run({ text: '甲', rules: '\r\n ' }))
})
