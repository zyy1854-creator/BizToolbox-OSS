import test from 'node:test'
import assert from 'node:assert/strict'
import { validateFiles } from '../../../shared/uploads.mjs'
const opts = { types: ['xls', 'xlsx'], min: 1, max: 1 }
test('excel-convert 文件选择与上限', () => {
  const files = Array.from({ length: opts.min }, () => ({ name: 'x.' + opts.types[0], size: 1 }))
  assert.equal(validateFiles(files, 1, opts), opts.min)
  files[0].size = 1048576
  assert.equal(validateFiles(files, 1, opts), 1048576 + opts.min - 1)
  files[0].size++
  assert.throws(() => validateFiles(files, 1, opts))
  files[0] = { name: 'x.exe', size: 1 }
  assert.throws(() => validateFiles(files, 1, opts))
})
