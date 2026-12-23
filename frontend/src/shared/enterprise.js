export const platforms = { dingtalk: '钉钉', feishu: '飞书', wecom: '企业微信' }

const messages = {
  bound: '企业身份已绑定',
  disabled: '该登录方式已停用或配置发生变化，请选择其他方式',
  conflict: '该身份已关联账号，或当前账号已绑定同一平台。请核对后解绑或联系管理员',
  inactive: '账号已停用，请联系管理员',
  cancelled: '授权已取消，可重新发起',
  expired: '授权已失效或浏览器会话已变化，请重新发起',
  unlinked: '此身份尚未绑定。请先用已有账号登录，在「身份绑定」中关联，或联系管理员',
  password: '请先使用本地账号登录并修改临时密码',
  denied: '无法确认组织成员或应用权限，请联系管理员核对可见范围',
  unavailable: '授权服务暂不可用，请稍后再试或使用本地账号',
  invalid: '平台未返回有效身份，请重新登录或联系管理员',
}
export function takeNotice() {
  const key = new URLSearchParams(location.search).get('identity')
  if (!Object.hasOwn(messages, key)) return ''
  history.replaceState({}, '', location.pathname)
  return messages[key]
}
export function workbenchEntry() {
  return /^\/workbench\/(dingtalk|wecom|feishu)$/.exec(location.pathname)?.[1]
}

async function dingCode({ corpId, clientId }) {
  if (import.meta.env?.BIZ_LOCAL_AUTH_ONLY) throw new Error('离线模式仅支持本地账号')
  const { requestAuthCode$ } = await import('dingtalk-jsapi/api/union/requestAuthCode.js')
  let timer
  try {
    const { code } = await Promise.race([
      requestAuthCode$({ corpId, clientId }),
      new Promise((_, reject) => {
        timer = setTimeout(reject, 15000)
      }),
    ])
    return code
  } finally {
    clearTimeout(timer)
  }
}
export async function authorize(site, provider, intent = 'login', forceBrowser = false) {
  const inside = { dingtalk: /DingTalk/i, feishu: /Lark|Feishu/i, wecom: /wxwork/i }[provider].test(
    navigator.userAgent,
  )
  const channel = inside && !forceBrowser ? 'workbench' : 'browser'
  const return_to = workbenchEntry() ? '/' : location.pathname
  const grant = await site.api('/auth/' + provider + '/start', 'POST', { intent, channel, return_to })
  if (grant.url) {
    location.assign(grant.url)
    return
  }
  let code
  try {
    code = await dingCode(grant)
    if (!code) throw new Error()
  } catch {
    throw new Error('钉钉授权取消、超时或版本不支持，可改用网页授权')
  }
  const result = await site.api('/auth/dingtalk/complete', 'POST', { state: grant.state, code })
  location.replace(result.redirect)
}
