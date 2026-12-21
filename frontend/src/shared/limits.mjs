export function checked(values, limit = 100000) {
  for (const value of Object.values(values)) {
    if (typeof value === 'string' && (value.length > limit * 2 || Array.from(value).length > limit))
      throw Error('每项输入最多 ' + limit + ' 个字符')
  }
  if (values.text === '' && !Object.hasOwn(values, 'other')) throw Error('请填写输入文本')
}
