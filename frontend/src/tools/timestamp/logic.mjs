export function run({ text, mode, unit }) {
  const scale = unit === '毫秒' ? 1 : 1000
  if (mode === '日期转时间戳') {
    const normalized = /^\d{4}-\d\d-\d\d[ T]\d\d:\d\d$/.test(text) ? text + ':00' : text
    const iso = normalized.replace(' ', 'T') + (text.includes('.') ? 'Z' : '.000Z')
    const d = new Date(iso)
    if (!Number.isFinite(+d) || d.toISOString() !== iso) throw Error('请检查 UTC 日期时间格式')
    return String(+d / scale)
  }
  const d = new Date(Number(text) * scale)
  if (!(scale === 1 ? /^-?\d+$/ : /^-?\d+(\.\d{1,3})?$/).test(text) || !Number.isFinite(+d))
    throw Error('时间戳格式错误或超出范围')
  return d.toISOString().replace('T', ' ').replace('Z', ' UTC')
}
