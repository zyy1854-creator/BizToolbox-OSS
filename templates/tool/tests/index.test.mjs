import test from 'node:test'
import assert from 'node:assert/strict'
import { transform } from '../logic.mjs'
test('去除两端空白', () => assert.equal(transform(' 示例 '), '示例'))
