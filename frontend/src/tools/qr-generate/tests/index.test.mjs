import test from 'node:test'
import assert from 'node:assert/strict'
import jsQR from 'jsqr'
import { matrix } from '../logic.mjs'
for (const text of ['企业工具箱', '0']) {
  test('独立回读 ' + text, () => {
    const rows = matrix(text),
      size = rows.length * 6
    const pixels = new Uint8ClampedArray(size * size * 4).fill(255)
    for (let y = 0; y < size; y++)
      for (let x = 0; x < size; x++) {
        const i = (y * size + x) * 4
        if (rows[Math.floor(y / 6)][Math.floor(x / 6)]) pixels.fill(0, i, i + 3)
      }
    assert.equal(jsQR(pixels, size, size)?.data, text)
  })
}
test('空输入和超容量', () => {
  assert.throws(() => matrix(''))
  assert.throws(() => matrix('字'.repeat(1000)), /容量/)
})
