import test from 'node:test'
import assert from 'node:assert/strict'
import { dimensions, checkPixels } from '../../../shared/pictures.mjs'
test('image-compress 尺寸与像素校验', () => {
  assert.deepEqual(dimensions(320, 180, 160), [160, 90])
  assert.deepEqual(dimensions(180, 320, 0), [180, 320])
  assert.throws(() => checkPixels(1001, 1000, 1000000))
  assert.throws(() => dimensions(1, 1, -1))
})
