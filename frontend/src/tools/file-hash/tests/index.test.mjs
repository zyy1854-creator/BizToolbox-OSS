import test from 'node:test'
import assert from 'node:assert/strict'
import { run } from '../logic.mjs'
test('哈希', async () => {
  const file = new Blob(['abc'])
  assert.equal(await run({ file }), 'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad')
  assert.match(await run({ file: new Blob() }), /^e3b0c442/)
  assert.match(await run({ file, expected: '0'.repeat(64) }), /不一致/)
})
