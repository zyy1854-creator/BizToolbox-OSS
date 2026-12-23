import test from 'node:test'
import assert from 'node:assert/strict'
import { run } from '../logic.mjs'
test('UTC 时间戳', () => {
  assert.equal(run({ text: '1704067200' }), run({ text: '1704067200000', unit: '毫秒' }))
  assert.match(run({ text: '0' }), /^1970-01-01/)
  assert.throws(() => run({ text: 'abc' }))
  assert.equal(run({ text: '2024-01-01 12:00', mode: '日期转时间戳' }), '1704110400')
  assert.throws(() => run({ text: '2023-02-29 12:00', mode: '日期转时间戳' }))
})
