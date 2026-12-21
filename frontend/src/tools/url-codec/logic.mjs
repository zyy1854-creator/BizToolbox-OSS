export function run({ text, mode }) {
  try {
    return mode === '解码' ? decodeURIComponent(text) : encodeURIComponent(text)
  } catch {
    throw Error('URI 组件无效，请检查百分号和编码')
  }
}
