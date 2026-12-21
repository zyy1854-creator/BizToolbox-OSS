export function run({ text }) {
  return (
    '字符数（含空白） ' +
    Array.from(text).length +
    '\n不计空白 ' +
    Array.from(text.replace(/\s/g, '')).length +
    '\n行数 ' +
    text.split('\n').length
  )
}
