import test from 'node:test'
import assert from 'node:assert/strict'
import { run } from '../logic.mjs'
test('金额精度', () => {
  for (const [text, s] of [
    ['123.45', '壹佰贰拾叁元肆角伍分'],
    ['-1.995', '负贰元整'],
    ['0', '零元整'],
    ['100010001.01', '壹亿零壹万零壹元零壹分'],
  ])
    assert.equal(run({ text }), s)
  assert.throws(() => run({ text: '1000000000000' }))
  assert.throws(() => run({ text: '999999999999.995' }))
  assert.equal(run({ text: '0.50' }), '零元伍角')
})
