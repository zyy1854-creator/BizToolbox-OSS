import test from 'node:test'
import assert from 'node:assert/strict'
import { run } from '../logic.mjs'
test('url-codec 往返', () => {
  for (const [text, encoded] of [
    ['a b/中', 'a%20b%2F%E4%B8%AD'],
    ['+', '%2B'],
  ]) {
    assert.equal(run({ text }), encoded)
    assert.equal(run({ text: encoded, mode: '解码' }), text)
  }
  assert.throws(() => run({ text: '%E4%ZZ', mode: '解码' }))
})
