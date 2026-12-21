export function run({ pattern, text, ignore, multi }) {
  if (!pattern) throw Error('请填写表达式')
  let re
  try {
    re = new RegExp(pattern, 'gu' + (ignore ? 'i' : '') + (multi ? 'm' : ''))
  } catch {
    throw Error('表达式错误，请检查语法')
  }
  const rows = []
  let size = 0
  for (const match of text.matchAll(re)) {
    if ((size += match[0].length) > 200000 || rows.length >= 10000) throw Error('匹配过多，请缩小范围')
    rows.push(match.index + ' · ' + (match[0] || '（空匹配）'))
  }
  return rows.join('\n') || '没有匹配项'
}
