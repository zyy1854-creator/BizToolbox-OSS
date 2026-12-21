import { encode } from 'uqr'
export function matrix(input) {
  if (!input.trim()) throw Error('请先输入文字或链接')
  if (input.length <= 2400 && new TextEncoder().encode(input).length <= 2300) {
    try {
      return encode(input, { ecc: 'M', border: 4 }).data
    } catch {}
  }
  throw Error('内容超出容量，请缩短至 2,300 个 UTF-8 字节以内')
}
