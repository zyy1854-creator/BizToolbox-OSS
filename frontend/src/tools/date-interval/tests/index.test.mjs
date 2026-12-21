import test from 'node:test'
import assert from 'node:assert/strict'
import { run } from '../logic.mjs'
test('闰年跨年', () => {
  assert.equal(run({ start: '2024-02-28', end: '2024-03-01' }), '2 天')
  assert.equal(run({ start: '2023-12-31', end: '2024-01-01' }), '1 天')
  assert.throws(() => run({ start: '2023-02-29', end: '2023-03-01' }))
})
