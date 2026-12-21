import { readFileSync, readdirSync, lstatSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import Ajv from 'ajv'

export const root = fileURLToPath(new URL('../src/tools/', import.meta.url))
const schema = JSON.parse(readFileSync(new URL('./tool.schema.json', import.meta.url)))
const validate = new Ajv({ allErrors: true }).compile(schema)

export function check(data) {
  if (!validate(data))
    throw new Error(
      validate.errors
        .map((e) => e.instancePath + ' ' + e.message + ' ' + JSON.stringify(e.params))
        .join(', '),
    )
  return data
}

export function discover(dir = root) {
  const names = readdirSync(dir).sort()
  const seen = new Set()
  const tools = names.map((name) => {
    try {
      const base = join(dir, name)
      if (!lstatSync(base).isDirectory()) throw Error('只允许独立工具目录')
      for (const file of ['index.vue', 'manifest.json', 'README.md', 'tests/index.test.mjs']) {
        if (!lstatSync(join(base, file)).isFile()) throw Error(file + ' 必须是普通文件')
      }
      const tool = check(JSON.parse(readFileSync(join(base, 'manifest.json'), 'utf8')))
      if (seen.has(tool.id)) throw Error('重复 ID ' + tool.id)
      seen.add(tool.id)
      return tool
    } catch (e) {
      throw Error(name + ' 工具校验失败 ' + e.message)
    }
  })
  tools.forEach((t, i) => {
    if (t.id !== names[i]) throw Error(names[i] + ' 目录名与 ID 不匹配 ' + t.id)
  })
  return tools
}

export function catalogPlugin() {
  return {
    name: 'biz-public-tools',
    resolveId(id) {
      if (id === 'virtual:tools') return '\0virtual:tools'
    },
    load(id) {
      if (id !== '\0virtual:tools') return
      const tools = discover()
      const entries = tools.map((t) => "'" + t.id + "':()=>import('/src/tools/" + t.id + "/index.vue')")
      return (
        'export const manifests=' +
        JSON.stringify(tools) +
        ';export const loaders={' +
        entries.join(',') +
        '}'
      )
    },
    buildStart() {
      discover()
    },
  }
}
