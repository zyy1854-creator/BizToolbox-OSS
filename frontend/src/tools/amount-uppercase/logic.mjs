const digits = '零壹贰叁肆伍陆柒捌玖'
function integer(n) {
  let out = '',
    zero = false
  const groups = String(n).padStart(12, '0').match(/..../g)
  for (const [g, group] of groups.entries()) {
    for (let i = 0; i < 4; i++) {
      const v = Number(group[i])
      if (!v) {
        zero = !!out
        continue
      }
      out += (zero ? '零' : '') + digits[v] + ['仟', '佰', '拾', ''][i]
      zero = false
    }
    if (Number(group)) out += ['亿', '万', ''][g]
  }
  return out || '零'
}
export function run({ text }) {
  if (!/^-?\d{1,12}(\.\d+)?$/.test(text)) throw Error('请输入绝对值小于一万亿的十进制金额')
  const [whole, frac = ''] = text.replace('-', '').split('.')
  const cents = (BigInt(whole + frac.padEnd(3, '0').slice(0, 3)) + 5n) / 10n
  if (cents >= 100000000000000n) throw Error('舍入后金额超出范围')
  const j = Number((cents / 10n) % 10n),
    f = Number(cents % 10n)
  return (
    (text.startsWith('-') && cents ? '负' : '') +
    integer(cents / 100n) +
    '元' +
    (j ? digits[j] + '角' : f && cents >= 100n ? '零' : '') +
    (f ? digits[f] + '分' : j ? '' : '整')
  )
}
