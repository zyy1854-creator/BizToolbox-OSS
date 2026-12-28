# 企业登录接入

本节适用于[联网源码部署](34-w09-operations.md#源码首装)。RC.2 全量离线包仅支持本地账号，不包含钉钉 SDK。真实租户与客户端待验。

## 管理员首次接入

1. 安装后先创建本地管理员，保留一名能用本地密码正常登录的管理员。测试账号和正式账号分开。先在测试组织限制应用可见范围。
2. 用独立 HTTPS 域名代理同一个 Web 入口，确保手机、桌面和回调均能访问。将站点完整源写入私有 .env 中的 BIZ_ORIGIN，不带尾斜线或路径，非标准端口需要写明。保留原有密码、端口和初始化密钥。本地 HTTP 回环试用只开放本地登录。
3. 选一家平台，在控制台配置下表路径。回调必须精确匹配站点源和路径，外部代理保留原始 Origin 和查询参数，不记录查询串、Cookie、请求体或平台响应。关闭回调页缓存。按平台要求核验域名归属、授权回调域、应用可信域名和出口 IP。
4. 只在 API 部署环境设置相应的组织、应用和密钥值。Compose 从 .env 注入 API，Worker、维护和 Web 均无需这些凭据。部署目录和 Docker 管理权限应限于运维。不要在工单中粘贴 .env、完整 Compose 展开结果或含授权码的链接。
5. 使用原来的 Compose 项目名更新服务。进入「平台设置 → 登录方式」，打开对应开关、保存并核对入口状态。状态仅检查 HTTPS、开关和配置字段，真实凭据及权限在授权时验证。以无痕窗口试用，确保本地管理员仍可登录。
6. 先关闭自动建号。让已有成员本地登录、修改初始密码，在「身份绑定」关联本人企业账号，然后退出并试用扫码。因未绑定被拒绝的成员可先由管理员创建本地账号。确需开放自动注册时再启用全局开关，所有已启用平台的新成员仅获得普通权限。

| 平台 | 组织变量 | 应用变量 | 密钥变量 |
|---|---|---|---|
| 钉钉内部应用 | BIZ_DINGTALK_TENANT 填 CorpId | BIZ_DINGTALK_APP 填 Client ID 或 AppKey | BIZ_DINGTALK_SECRET |
| 飞书自建应用 | BIZ_FEISHU_TENANT 填 tenant_key | BIZ_FEISHU_APP 填 App ID | BIZ_FEISHU_SECRET |
| 企业微信自建应用 | BIZ_WECOM_TENANT 填 CorpID | BIZ_WECOM_APP 填数字 AgentId | BIZ_WECOM_SECRET 填该应用 Secret |

| 平台 | 工作台首页 | 浏览器回调 |
|---|---|---|
| 钉钉 | /workbench/dingtalk | /api/auth/dingtalk/callback |
| 飞书 | /workbench/feishu | /api/auth/feishu/callback |
| 企业微信 | /workbench/wecom | /api/auth/wecom/callback |

例如站点源为 https://toolbox.example.invalid 时，钉钉回调为 https://toolbox.example.invalid/api/auth/dingtalk/callback。示例域名不可用于生产。工作台入口发起前清除启动路径，取消和失败都不会自动反复跳转。已登录用户进入工作台保持当前账号。普通工具深链登录后恢复合法原路径。

在原部署目录执行。将 `project` 设为安装时的 Compose 项目名，可用 `docker compose ls -a` 核对。

~~~sh
: "${project:?请先设置原项目名}"
docker compose -p "$project" config --quiet
docker compose -p "$project" up -d --build
docker compose -p "$project" ps -a
~~~

### 授权和排障

| 平台 | 授权链路与所需能力 | 实测时优先排查 |
|---|---|---|
| 钉钉 | [网页登录](https://open.dingtalk.com/document/development/tutorial-obtaining-user-personal-information)取个人 unionId，以内部应用令牌[换取组织 userid](https://open.dingtalk.com/document/development/query-a-user-by-the-union-id)。内置端通过 [requestAuthCode](https://open.dingtalk.com/tools/explorer/jsapi?id=11723) 取一次性码，由服务端[换取成员身份](https://open.dingtalk.com/document/development/obtain-the-userid-of-a-user-by-using-the-log-free)。两路都查询在职成员详情、复核 userid 与 unionid | 配套的企业、应用与密钥，登录授权、通讯录映射和成员详情权限。应用凭据决定通讯录范围，平台返回组织时还要与配置一致。旧客户端可改用网页授权。旧 openId 不能直接导入为 userid |
| 飞书 | [网页授权](https://open.feishu.cn/document/common-capabilities/sso/api/obtain-oauth-code)兼顾外部和内置端，使用 PKCE S256。在服务端通过 [v3 令牌接口](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/authentication-management/access-token/get-user-access-token-v3)换取令牌，调用[获取用户信息](https://open.feishu.cn/document/uAjLw4CM/ukTMukTMukTM/reference/authen-v1/user_info/get)，严格匹配 tenant_key 并使用应用内 open_id | 检查网页应用能力、安全重定向地址、组织标识和发布范围。不申请手机号、邮箱或离线刷新权限。客户端是否免确认由平台决定 |
| 企微 | 外部使用[自建应用登录链接](https://developer.work.weixin.qq.com/document/path/98152)，内置使用[网页授权](https://developer.work.weixin.qq.com/document/path/91022)的 snsapi_base。核对[应用详情](https://developer.work.weixin.qq.com/document/path/90227)，[获取授权身份](https://developer.work.weixin.qq.com/document/path/91023)后再[读取成员](https://developer.work.weixin.qq.com/document/path/90196)确认可见性与状态 | 确认应用已启用并拥有指定成员查看权限。只有访客 OpenId、关联企业前缀、错误 AgentId、不可见和非正常成员均不能建号 |

按需放行浏览器登录域 login.dingtalk.com、accounts.feishu.cn、login.work.weixin.qq.com、open.weixin.qq.com 及平台要求的资源。API 仅向代码中指定的 api.dingtalk.com、oapi.dingtalk.com、accounts.feishu.cn、open.feishu.cn、qyapi.weixin.qq.com 发起 HTTPS 请求。平台接口超时、返回异常或权限不足时不签发会话。离线部署请关闭相应入口，本地登录与工具继续使用。

## 身份规则与接口

- [迁移 004](../backend/alembic/versions/004_identity.py)将平台、组织、应用和外部主体组成唯一键。同一用户在同一作用域只绑定一次，可同时关联三家。不同组织、应用、重名用户互不覆盖。自动账号使用随机内部登录名和空密码摘要，无法使用本地密码登录。需要本地恢复时管理员可设临时密码，必须完成改密。
- [授权入口](../backend/app/modules/enterprise.py)使用 GET /api/auth/providers 和 POST /api/auth/{provider}/start。请求中 intent 为 login 或 bind，channel 为 browser 或 workbench，return_to 只接收工作台、工具与已知站内路径。组织和主体由[服务端适配器](../backend/app/core/providers.py)核验。浏览器回调只接收该平台的 state 和授权码，钉钉客户端单独 POST /api/auth/dingtalk/complete。
- 5 分钟有效的一次性 state 绑定当前浏览器、会话、平台、组织、应用、入口类型与意图。数据库只存 state 和浏览器随机值的摘要。每个浏览器同一平台保留最新一次授权 Cookie。先原子消费，再调用外部服务，不在网络等待时占用数据库事务。写入前再次检查开关和绑定会话。参照 [OAuth 安全实践](https://www.rfc-editor.org/rfc/rfc9700.html)。
- 授权成功签发 12 小时本地会话，生产 Cookie 使用 Secure、HttpOnly、SameSite=Lax。用户授权码和平台用户令牌不落库，应用令牌只在 API 进程内短时缓存。GET /api/auth/identities 只返回当前可用平台名和已绑定平台名。绑定与 DELETE /api/auth/identities/{provider} 要求登录未超过 10 分钟、同源与 CSRF 校验。解绑前保留至少一种可用登录方式，成功后撤销全部设备会话。
- 停用、密码重置和角色变化沿用本地撤销流程。关闭某平台阻断新授权。需要立即撤销某成员现存会话时请停用其本地账号。仅企业身份的管理员不计入本地管理员恢复保障。切换企业或应用前，先安排本地恢复路径并复核已有绑定。
- 旧钉钉自动激活默认关闭。仅在迁移确有需要时设置 BIZ_DINGTALK_REACTIVATE，逐人写入 CorpId:ClientID:userid，多个条目用英文逗号分隔。只有已绑定、非管理员且匹配完整条目的停用账号能在钉钉登录时恢复。清空后重建 API 容器。普通停用策略应保持该变量为空。
- 审计动作包括 identity.register、identity.bind、identity.unlink、identity.login 和 identity.reactivate，带平台后缀，记录内部账号与时刻。管理员变更沿用 account 和 settings 审计。绑定冲突不覆盖已有账号，请核实双方归属后从原账号解除。无法访问原账号时先走管理员恢复。
