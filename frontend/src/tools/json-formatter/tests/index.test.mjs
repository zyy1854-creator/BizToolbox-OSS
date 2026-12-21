import test from 'node:test'
import assert from 'node:assert/strict'
import { formatJSON } from '../logic.mjs'
test('保留中文、精度和转义', () => {
  const value = '{"名":"甲","n":1,"id":9007199254740993,"x":[true,"a, \\"b",{}]}'
  const { result, tree } = formatJSON(value)
  assert.equal(
    result,
    JSON.stringify(JSON.parse(value), null, 2).replace('9007199254740992', '9007199254740993'),
  )
  assert.equal(formatJSON(result, false).result, value)
  assert.equal(tree.children[2].kind, '9007199254740993')
})
test('空数组和边界', () => {
  assert.equal(formatJSON(' [ ] ', false).result, '[]')
  assert.throws(() => formatJSON('['.repeat(105) + ']'.repeat(105)))
})
test('错误输入', () => {
  for (const v of ['', '{"a":}']) assert.throws(() => formatJSON(v))
})
