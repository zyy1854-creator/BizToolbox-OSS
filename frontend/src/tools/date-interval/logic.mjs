function day(s) {
  const d = new Date(s + 'T00:00:00Z')
  if (
    !/^\d{4}-\d\d-\d\d$/.test(s) ||
    s.startsWith('0000') ||
    !Number.isFinite(+d) ||
    d.toISOString().slice(0, 10) !== s
  )
    throw Error('请输入有效公历日期 YYYY-MM-DD')
  return +d
}
export function run({ start, end }) {
  return (day(end) - day(start)) / 86400000 + ' 天'
}
