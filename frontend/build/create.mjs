import { cpSync, mkdirSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { check, root } from './catalog.mjs'

const [id, name] = process.argv.slice(2)
const data = check({
  id,
  name,
  version: '1.0.0',
  apiVersion: 1,
  type: 'tool',
  processing: 'browser',
  category: '文本与编码',
  description: '在浏览器内处理文本',
})
const dest = join(root, id)
mkdirSync(dest)
cpSync(fileURLToPath(new URL('../../templates/tool/', import.meta.url)), dest, {
  recursive: true,
  errorOnExist: true,
  force: false,
})
writeFileSync(join(dest, 'manifest.json'), JSON.stringify(data, null, 2) + '\n', { flag: 'wx' })
console.log('已创建 ' + id + '，重启前端与 API 后访问 /tools/' + id)
