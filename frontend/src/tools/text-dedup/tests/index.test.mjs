import test from 'node:test'
import assert from 'node:assert/strict'
import { run } from '../logic.mjs'
import { checked } from '../../../shared/limits.mjs'
test('超长输入', () => assert.throws(() => checked({ text: '中'.repeat(10001) }, 10000)))
test('去重', () => {
  assert.equal(run({ text: '甲\n乙\n甲' }), '甲\n乙')
  assert.equal(run({ text: '甲\n\n\n乙' }), '甲\n\n乙')
})
