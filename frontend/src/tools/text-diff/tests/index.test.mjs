import test from 'node:test'
import assert from 'node:assert/strict'
import { run } from '../logic.mjs'
import { checked } from '../../../shared/limits.mjs'
test('超长输入', () => assert.throws(() => checked({ text: '中'.repeat(10001) }, 10000)))
test('行差异', () => {
  assert.equal(run({ text: 'A\nB', other: 'A\nC' }), '  A\n- B\n+ C')
  assert.equal(run({ text: '', other: 'A' }), '+ A')
  assert.throws(() => run({ text: '\n'.repeat(3000), other: '\n'.repeat(3000) }))
  assert.equal(run({ text: 'A\rB', other: 'A\nB' }), '  A\n  B')
})
