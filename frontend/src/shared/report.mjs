export const metrics = ['uses', 'succeeded', 'failed', 'cancelled', 'queued', 'running']
export function totals(rows) {
  return Object.fromEntries(metrics.map((key) => [key, rows.reduce((sum, row) => sum + row[key], 0)]))
}
export function rate({ succeeded, failed }) {
  const n = succeeded + failed
  return n ? ((100 * succeeded) / n).toFixed(1) + '%' : '—'
}
const actions = {
  setup: '完成初始化',
  'account.create': '创建账号',
  'account.active': '更改账号状态',
  'account.admin': '更改管理员权限',
  'account.password': '重置密码',
  'password.change': '修改密码',
  'identity.login': '企业登录',
  'identity.bind': '绑定身份',
  'identity.unlink': '解除绑定',
  'identity.reactivate': '重新激活账号',
  'identity.register': '企业注册',
  'sharing.submit': '提交分享',
  'sharing.published': '通过审核',
  'sharing.rejected': '驳回分享',
  'sharing.removed': '下架分享',
  'software.publish': '发布软件版本',
  'software.disable': '停用软件版本',
  'category.create': '创建分类',
  'category.rename': '重命名分类',
  'category.delete': '删除分类',
  'link.create': '新增外链',
  'link.update': '修改外链',
  'link.delete': '删除外链',
  tool: '修改工具设置',
  settings: '修改平台设置',
}
export function actionName(action) {
  const [group, operation, detail] = action.split('.')
  if (group === 'account' && detail) {
    if (operation === 'admin') return detail === 'on' ? '授予管理员权限' : '撤销管理员权限'
    if (operation === 'active') return detail === 'on' ? '启用账号' : '停用账号'
  }
  return actions[group + '.' + operation] || actions[group] || '管理操作'
}
