// Validate with the browser, then format the original tokens. Parsing numbers
// into JS Numbers and stringifying them would change large IDs and decimals.
export function formatJSON(text, pretty = true) {
  if (!text.trim()) throw Error('请先输入 JSON')
  if (text.length > 1000000) throw Error('内容过长，请控制在 100 万个字符以内')
  try {
    JSON.parse(text)
  } catch {
    throw Error('JSON 格式有误，请检查引号、逗号和括号')
  }
  const parts = [],
    root = { children: [] },
    stack = [root]
  let last = '',
    length = 0,
    nodes = 0
  for (const [value] of text.matchAll(/"(?:[^"\\]|\\.)*"|[^\s{}\[\],:"]+|[{}\[\],:]/g)) {
    const closes = value === '}' || value === ']'
    const opens = value === '{' || value === '['
    const parent = stack.at(-1)
    const afterOpen = last === '[' || last === '{'
    if (closes) stack.pop()
    let prefix = ''
    if (pretty) {
      if (last === ':') prefix = ' '
      else if (closes ? !afterOpen : afterOpen || last === ',') prefix = '\n' + '  '.repeat(stack.length - 1)
    }
    length += prefix.length + value.length
    if (length > 4000000 || stack.length > 100) throw Error('结构过深或结果过大，请分段处理')
    parts.push(prefix, value)
    if (!closes && value !== ':' && value !== ',') {
      if (parent.kind === '{' && last !== ':') parent.key = value
      else {
        const item = { label: parent.key, kind: value }
        if (++nodes <= 2000) parent.children?.push(item)
        if (opens) {
          item.children = []
          stack.push(item)
        }
      }
    }
    last = value
  }
  return { result: parts.join(''), tree: nodes <= 2000 ? root.children[0] : null }
}
