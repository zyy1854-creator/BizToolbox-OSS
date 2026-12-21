import { test } from 'node:test'
import assert from 'node:assert/strict'
import { reorder, validate } from '../logic.mjs'
const red = { name: 'red.png', type: 'image/png', size: 1024 }
test('按显示顺序提交', () => {
  const rows = [red, { ...red, name: 'blue.png' }]
  reorder(rows, 1, 0)
  assert.equal(rows[0].name, 'blue.png')
  assert.equal(validate(rows, 1), 2048)
})
test('恰好达到单图和批次上限', () => {
  assert.equal(validate([{ ...red, size: 1048576 }], 1), 1048576)
  assert.equal(validate(Array(30).fill(red), 1), 30720)
})
test('拒绝类型不符、超限和空输入', () => {
  for (const list of [
    [],
    [{ ...red, type: 'image/jpeg' }],
    [{ ...red, size: 0 }],
    Array(31).fill(red),
    [{ ...red, size: 1048577 }],
  ])
    assert.throws(() => validate(list, 1))
  assert.throws(() => validate(Array(5).fill({ ...red, size: 50 * 1048576 }), 50), /200/)
})
