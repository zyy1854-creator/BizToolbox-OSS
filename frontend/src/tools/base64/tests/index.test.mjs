import test from 'node:test'
import assert from 'node:assert/strict'
import { run } from '../logic.mjs'
test('base64 往返', () => {
  for (const [text, encoded] of [
    ['中文', '5Lit5paH'],
    ['😀', '8J+YgA=='],
  ]) {
    assert.equal(run({ text }), encoded)
    assert.equal(run({ text: encoded, mode: '解码' }), text)
  }
  assert.throws(() => run({ text: '%E4%ZZ', mode: '解码' }))
})
