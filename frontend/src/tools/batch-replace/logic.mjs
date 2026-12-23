export function run({ text, rules }) {
  const rows = rules.split(/\r\n?|\n/).filter((row) => row.trim() !== '')
  if (!rows.length) throw Error('请至少填写一条替换规则')
  if (rows.length > 100) throw Error('最多 100 条规则')
  for (const row of rows) {
    const i = row.indexOf('=>')
    if (i <= 0) throw Error('请填写查找内容并用 => 分隔')
    const target = row.slice(i + 2),
      parts = text.split(row.slice(0, i))
    if ((parts.length - 1) * target.length + text.length - (parts.length - 1) * i > 200000)
      throw Error('替换结果过长')
    text = parts.join(target)
  }
  return text
}
