# 参与 BizToolbox 公共核心

欢迎提出可复现的问题、修正文档、改进已有功能或贡献独立工具。公共核心采用 [Apache License 2.0](LICENSE)。请确认有权按该协议贡献所提交的代码，并为新增的第三方依赖提供来源与许可说明。企业扩展、客户部署资料和内部迁移脚本留在私有环境。

## 从哪里开始

- **报告缺陷**。给出系统、浏览器或客户端版本、复现步骤、预期与实际结果。尽量使用能公开的最小合成样本。排除浏览器缓存、用户权限、功能开关和离线模式差异。
- **[反馈安全问题](SECURITY.md)**。不要在公开 Issue 或 PR 贴复现细节、真实文件、Cookie、企业标识、环境变量或访问令牌。优先使用仓库已启用的私密漏洞报告入口。若入口未开放，请先向维护者索取私密渠道，公开沟通只说明需要安全联系。正式联系渠道仍待发布前确认。
- **计划改动**。参考任务清单和项目结构。先写清用户要解决的问题、验收步骤和范围。涉及默认隐私行为、许可、数据库变更或新后台能力时，先讨论方案。

## 贡献第一个浏览器工具

使用独立检出目录和 Node.js 22.12+。在仓库根目录执行，保留 npm 锁文件。

~~~sh
git switch -c codex/trim-example
cd frontend
npm ci --ignore-scripts
npm run create:tool -- trim-example "去除首尾空白"
npm test
npm run build
cd ..
~~~

生成器创建 [工具目录](frontend/src/tools/)下的 trim-example。ID 只能包含小写英文字母、数字和分隔用的单个短横线，最长 64 个字符。名称和 ID 是两项参数。目录已经存在时不要覆盖，改用另一个唯一 ID。

| 文件 | 修改要点 |
|---|---|
| manifest.json | id 与目录名相同。保留 apiVersion、type、processing，补充分类、名称、描述、语义版本。字段以[清单定义](frontend/build/tool.schema.json)为准 |
| logic.mjs | 放置独立于界面的纯函数，示例调用 trim()。为输入上限和异常情况定义行为 |
| index.vue | 提供可聚焦的输入、执行、复制和清空操作。错误信息不包含用户原文 |
| tests/index.test.mjs | 使用 node:test 与严格断言，覆盖正常、边界和失败路径 |
| README.md | 解释用途、输入输出示例、限制、数据是否出设备和所用依赖 |

工具由构建程序发现。不要手改全局路由、在运行时下载插件，或把用户内容写入统计、日志、本地存储或外部请求。新增依赖必须说明必要性、来源、版本、许可证及随附声明，并同步锁文件和离线验证。依赖原生库或模型时，分别核对代码、模型、资源与编译产物。

### 验收示例

示例模板仅带一个正常用例。下面两个用例可追加到生成的 tests/index.test.mjs，沿用其中的 test、assert 和 transform 导入。

~~~js
test('空白文本返回空串', () => assert.equal(transform('  \n\t'), ''))
test('拒绝空值', () => assert.throws(() => transform(null), TypeError))
~~~

重新执行 npm test 和 npm run build。生成器只负责搭建骨架。检查输入“  甲  乙  ”输出“甲  乙”，内部空格不丢失。用合成输入验证键盘、窄屏、三态主题、清空和复制。查看浏览器网络面板，确认没有发送输入内容。

新工具的前端组件和后端目录均需重建。在独立测试环境按[源码首装](docs/34-w09-operations.md#源码首装)启动，完成初始化后访问实例地址下的 `/tools/trim-example`，检查首页检索与直达。离线安装包使用固定镜像，不会自动加载工作区里的新工具。工具提交只包含所需目录和必要的依赖、文档变更，排除构建目录及本机配置。

## 修改后端或部署工具

使用 Python 3.12 和独立虚拟环境。以下命令在仓库根目录执行，适用于 Linux。

~~~sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install --only-binary=:all: -r backend/requirements-dev.txt
python -m pip check
(
  cd backend
  ruff check app alembic tests ../scripts ../tests/performance ../tests/deployment ../research/w08 ../tests/conversion
  ruff format --check app alembic tests ../scripts ../tests/performance ../tests/deployment ../research/w08 ../tests/conversion
)
python -m unittest discover -s tests/deployment
python -m unittest discover -s tests/performance
~~~

- 修改接口或数据库时，按 [CI 中的 PostgreSQL 流程](.github/workflows/ci.yml)创建独立的临时测试数据库，运行 Alembic 和 pytest。数据库地址必须指向可丢弃实例。不要把迁移回退用例连到业务数据库。
- 修改权限、登录或文件流程时，验证管理员、普通用户、另一账号、停用账号和未登录状态。模拟授权与真实平台验收分别记录。
- 修改转换工具时，补充合成样本、超时和取消、异常退出、清理及跨账号隔离测试。无本地能力时给出明确提示，不能自动上传到第三方。性能测试工具的单元测试不会证明业务容量。
- 修改运维流程时，使用独立的 Compose 项目名和新卷。不得依赖全局清理命令，也不得通过修改其他实例的密钥或数据使测试通过。

## 提交前自查

1. 用 git status、git diff 和 git diff --check 核对改动范围。只提交有权贡献的文件。不要提交 .env、私有代码、客户数据、备份、镜像、依赖缓存或生成产物。
2. 提交说明可用 `feat(tools): 增加去除首尾空白工具`。PR 关联任务或问题，写清行为变化、复现步骤、执行过的命令及结果、未验证环境和回退方法。
3. 界面变更附脱敏截图。依赖变化列出直接与传递依赖的许可核查，数据库变更附迁移和恢复说明。对暂时无法实测的项目写明条件，不勾选通过。
4. 对照开发规范和工具教程完成复查。合并、对外发布、镜像推送和生产切换分别处理。
