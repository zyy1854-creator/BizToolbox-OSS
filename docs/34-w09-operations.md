# BizToolbox-OSS v1.0.0-rc.2 安装与运维手册

适用于 Linux amd64。[v1.0.0-rc.2 预发布版](https://github.com/zyy1854-creator/BizToolbox-OSS/releases/tag/v1.0.0-rc.2)已在 WSL2 环境验证。独立主机、真实企业登录及真人试用仍待验收，生产容量请在目标环境评估。

**[下载全量离线包（707.8 MB）](https://github.com/zyy1854-creator/BizToolbox-OSS/releases/download/v1.0.0-rc.2/biztoolbox-oss-v1.0.0-rc.2-linux-amd64.tar.gz)** · [SHA256SUMS](https://github.com/zyy1854-creator/BizToolbox-OSS/releases/download/v1.0.0-rc.2/SHA256SUMS) · [对应源码与许可](https://github.com/zyy1854-creator/BizToolbox-OSS/releases/download/v1.0.0-rc.2/SOURCES.md)

| 目标 | 入口 |
|---|---|
| 没有历史数据，需要 Office 和 OCR | [RC.2 离线首装](#离线首装) |
| 没有历史数据，从源码联网构建 | [源码首装](#源码首装) |
| 已有实例，需要例行维护 | [运行检查](#运行检查)与[停写备份](#停写备份) |
| 有备份，需要空机恢复或演练升级 | 跳过首装，直接看[空机恢复](#空机恢复) |
| 卸载、迁移失败或版本有问题 | [回退和卸载](#回退和卸载) |

## 安装前检查

使用专用目录和独立的本地 Docker 引擎。准备 Python 3.12、Docker Engine、Compose v2、GNU tar、sha256sum 和 curl。以下示例在 Bash 中运行。每段命令失败后先排查原因，勿继续下一段。

~~~sh
set -eu
umask 077
if env | grep -Eq '^(BIZ_|COMPOSE_)'; then
  echo '请另开无业务和 Compose 环境变量的终端' >&2
  exit 1
fi
case "${DOCKER_HOST:-$(docker context inspect --format '{{.Endpoints.docker.Host}}')}" in
  unix://*) ;;
  *) echo '需要本机专用 Docker 套接字' >&2; exit 1 ;;
esac
test -z "${DOCKER_CONTEXT:-}" || test -z "${DOCKER_HOST:-}"
python3 --version
docker context show
docker info --format '{{.OSType}}/{{.Architecture}} {{.DockerRootDir}}'
docker compose version
docker compose ls -a
df -h .
df -h "$(docker info --format '{{.DockerRootDir}}')"
~~~

确认是目标主机、Linux x86_64 或 amd64。核对套接字和数据目录，显式 DOCKER_HOST 会改变目标，仅看上下文名称不足以确认。远程上下文、代理到其他引擎的套接字或同名项目均立即停下。首次验收使用空引擎，Docker 数据分区至少预留 images.tar 的三倍，另计解压目录、数据库、临时转换、长期附件和备份。避免在已配置其他实例的 shell 中运行，继承的 BIZ_* 或 Compose 环境变量可能覆盖目录配置。

## 离线首装

1. 在联网机器上下载上方的全量离线包。安装只需这一个文件。转交离线发行材料时请带齐[全部 8 个附件](../THIRD_PARTY_NOTICES.md)，在同一目录用 `sha256sum -c SHA256SUMS` 校验其余 7 个文件。
2. 将原名安装包复制到目标机独立、可写的空目录，在该目录执行下列命令。确认项目名 `bizoss-rc2` 未被占用。
3. 从可信发布页独立核对两份 SHA-256。第一份用于解压前校验压缩包，`manifest` 用于校验包内的 `checksums.json`。自建包和备份有各自的摘要。

~~~sh
set -eu
umask 077
archive=biztoolbox-oss-v1.0.0-rc.2-linux-amd64.tar.gz
manifest=83c873f836e4d80dc3d9965c08cae8b0253f2dc9659d6b3aa41e9beb8b616c26
echo "3b70d7adae509738930742d38fe34739987653b773e1466c034f996c85c68045  $archive" | sha256sum -c -
test ! -e biztoolbox-oss
tar -xzf "$archive"
cd biztoolbox-oss
project=bizoss-rc2
date -u '+install-start %FT%TZ'
python3 -B scripts/ops.py install -p "$project" "$PWD" --sha256 "$manifest"
date -u '+services-ready %FT%TZ'
~~~

脚本检查清单及镜像、生成 .env、启动数据库、执行迁移并检查服务。记录安装目录、项目名、版本和输出的回环地址。离线包内已启用 Office 和 OCR。企业登录、外部官网跳转等联网功能在离线模式下不可用。不要将无法打开第三方登录当作本地服务故障。

## 源码首装

准备 Git，从空目录检出 RC.2 标签。首次构建需要联网访问 GitHub、镜像仓库、PyPI 和 npm。已有同版本的干净检出时，直接在仓库根目录从设置项目名开始。

~~~sh
set -eu
umask 077
git clone --branch v1.0.0-rc.2 --depth 1 https://github.com/zyy1854-creator/BizToolbox-OSS.git
cd BizToolbox-OSS
project=bizoss-source-first
python3 scripts/ops.py install -p "$project"
~~~

自动首装会清除继承的 BIZ_* 和 COMPOSE_* 变量，源码版默认不含 Office 与 OCR。需要双引擎时，在源码首装成功后把 `BIZ_WITH_OFFICE=1` 与 `BIZ_WITH_OCR=1` 分别写入项目 .env，保留原有配置。确认没有运行中的转换，再重建 Worker。RC.2 全量离线包已启用双引擎，请跳过此步。

~~~sh
: "${project:?请先设置原项目名}"
docker compose -p "$project" config --quiet
docker compose -p "$project" up -d --build --wait worker
~~~

## 初始化和试用验收

1. 在本机按安装命令输出的原地址访问。仅 Web 绑定 127.0.0.1。需要远程访问时，先由部署方落实受控入口和 HTTPS，再核对 BIZ_ORIGIN、网关及回调域。不要直接发布 PostgreSQL 或 API 端口。
2. 用本地编辑器私下读取 .env 的 BIZ_SETUP_KEY，在初始化页填写组织名称、自选管理员登录名和至少 10 位的密码。点击「创建并进入工作台」，记录自动登录后工作台首次可用时间。退出后再用本地账号登录。首次成功后初始化入口失效。保留至少一名能用本地密码登录且不处于强制改密状态的管理员。
3. 创建两个普通测试账号。用账号 A 转换合成图片并下载，用 B 验证无法读取 A 的结果。删除后检查原链接失效。双引擎版再用合成 Word 和扫描 PDF 各试一次，检查内容，不能只看任务状态。
4. 记录开始与结束时间、版本摘要、操作系统、引擎版本、人工干预及失败原因。外部组织试用时再登记两周后的持续使用情况。不得附上真实附件、完整环境文件、令牌或数据库转储。

首次验收分别记下材料校验、导入镜像、服务就绪和浏览器登录耗时。十分钟目标从环境和镜像就绪起算，到管理员在浏览器首次登录成功为止。自动安装将导入和启动合在一起，无法分开计时时可从 install 开始计较宽的总用时，超时再拆分复核。不要把健康检查时间当成登录时间。

## 配置与数据保留

### 部署检查

以下为 RC.2 的部署检查项。离线实例使用随包镜像，启动时无需联网构建。

- API 默认上限为 2 CPU、1024 MiB、128 个进程或线程，维护服务为 1 CPU、512 MiB、64 个进程或线程。两者移除全部 Linux capabilities，Worker 由容器 init 回收退出的后代进程。部署后验证登录并发和文件吞吐，再结合机器余量调整。
- 本地账号第五次连续失败后暂停一分钟，后续失败按 2、4、8、15 分钟递增，暂停期间不续期。登录成功或管理员重置密码清除计数。暂停结束后超过 15 分钟再失败，从首次计数。账号不存在、已停用、凭据错误及暂停登录均返回相同的 401。网关仍可因整体流量返回 429。
- Web 容器仅接收 HTTP。需要 HTTPS 时，在实际终止 TLS 的网关配置 HSTS 并验证浏览器收到响应头。在该网关按已核实的客户端地址限速，清除客户端传入的转发地址。若前置代理聚合连接，容器内按对端地址的限速桶可能由多人共享。不要把未验证的转发头直接用作分桶依据。
- 需要 Office 或 OCR 的请求在能力心跳缺失时返回 503，服务在线但缺少对应引擎时返回 409。升级前排空队列，尤其避免关闭仍有任务等待的引擎。各 Worker 使用相同镜像与功能开关。

维护前备份 .env 并限制文件权限。沿用原项目名，修改配置后先运行下节的 config 检查，再用 up 重新创建受影响的容器。数据库密码变更需要同步数据库实际角色密码，直接替换配置会导致连接失败。

| 范围 | 操作与保留规则 |
|---|---|
| 访问入口 | BIZ_PORT 为主机本地端口。BIZ_ORIGIN 使用用户浏览器实际访问的协议、主机与端口，省略路径和结尾斜线。先验证本地管理员可用，再调整入口 |
| 企业登录 | 仅联网部署。按[钉钉、飞书、企业微信配置表](21-w05-identity.md)分别登记回调域和工作台地址。只给 API 提供本组织的应用凭据，逐家开启，先绑定再扫码，验证停用与撤权。失败时关闭相应开关并保留本地入口。真实客户端待验 |
| 临时任务 | 任务文件在 jobdata。默认在任务结束后保留 30 分钟，以结束时平台设置为准。到期撤权后由 maintenance 清理，共享输入须等其他引用结束。已下载的副本由持有人管理 |
| 长期附件 | 软件中心与工具分享共用 librarydata，BIZ_LIBRARY_MB 默认 20480 MiB。未绑定上传 15 分钟到期。已绑定附件在替换、下架或关闭模块后仍占空间，需与数据库一起备份 |
| 备份和审计 | 单独登记负责人、访问范围、保留期限和到期处置记录。任务文件过期不会自动清除业务记录、备份或导出的日志 |

## 运行检查

下面所有日常操作均在该实例目录中执行。新终端需先将 project 设置为安装时记录的名称。检查项目名与目录吻合，只对该项目操作。新终端先重做安装前检查。在原安装目录用 `docker compose ls -a` 核对配置文件绝对路径与项目名。若已 down，查安装记录和保留卷。禁止执行 source .env 或把完整的 compose config 输出贴到工单。

~~~sh
: "${project:?请先设置原项目名}"
docker compose -p "$project" config --quiet
docker compose -p "$project" ps -a
origin=$(sed -n 's/^BIZ_ORIGIN=//p' .env)
curl --noproxy '*' --max-time 10 -fsS "$origin/api/health"
curl --noproxy '*' --max-time 10 -fsS "$origin/api/bootstrap"
~~~

health 的 api、database、worker、maintenance 应全部为 ok。migrate 正常退出码为 0，其余五个服务应运行。首次初始化后 bootstrap 的 initialized 应为 true，RC.2 离线包的 offline 也应为 true。使用自定义域名时须从可访问该域名的位置检查。例行停启保留卷。

~~~sh
docker compose -p "$project" stop
~~~

**启动或恢复服务**时单独执行下段，等候服务就绪后重复上面的健康检查。若刚恢复数据库，只执行启动段。迁移失败先保持隔离，勿反复重试。

~~~sh
: "${project:?请先设置原项目名}"
docker compose -p "$project" up -d --no-build --pull never --wait
~~~

| 症状 | 排查和处理 |
|---|---|
| 首装报已有 .env、标签、网络或卷 | 停止首装，核对已有项目。已有数据走恢复或升级，禁止删除旧资源来绕过检查 |
| 清单或载荷摘要不符 | 停止导入，重新取得可信包和独立摘要。不要用损坏目录重新生成摘要 |
| 数据库未就绪或迁移非零退出 | 查看本项目 postgres、migrate 的最近日志和磁盘。检查 scripts/init-role.sql 可读性，保留原 .env，不重置卷 |
| 页面可打开，转换一直排队 | 检查 worker、maintenance 心跳及队列，核对内存、临时卷余量和引擎是否已装入镜像。不要重复提交同一批文件 |
| 临时文件或长期附件空间不足 | 暂停新增写入，核对 jobdata、librarydata、数据库分区和配额，优先扩容。不要手删绑定附件或覆盖数据库 |
| 登录提示来源不符 | 比对访问协议、域名、端口与 BIZ_ORIGIN。企业接入另查[身份配置](21-w05-identity.md)，真实租户联调另验 |

~~~sh
docker compose -p "$project" logs --tail 100 postgres migrate api worker maintenance web
docker system df
~~~

只在本地查看日志，提供给他人前先脱敏。不要执行全局清理。每天检查四项健康、异常任务、磁盘趋势和最近一次有效备份，升级前做一次独立恢复。

## 停写备份

先关闭外部入口并等候在途请求结束。确认当前项目的 PostgreSQL 正常，其他服务可停机。选择位于实例目录外、尚不存在的备份目录。

~~~sh
set -eu
umask 077
: "${project:?请先设置原项目名}"
backup="$PWD/../snapshot-$(date -u +%Y%m%dT%H%M%SZ)"
docker compose -p "$project" stop web api worker maintenance
docker compose -p "$project" ps -a
python3 scripts/ops.py backup -p "$project" "$backup"
~~~

记录程序打印的 checksums.json 摘要，独立保管。备份包含 database.dump、library.bin 和 checksums.json。另行安全保管原版本、镜像标识、配置与密钥。数据库与已绑定长期附件必须来自同一停写窗口。临时文件、会话和未绑定上传不在恢复范围。失败目录不可用于恢复。

例行备份成功后，执行运行检查中的启动命令并复核健康，再开放入口。演练时把备份路径和独立保管的摘要填入 BACKUP_DIR、BACKUP_SHA256。备份失败时保持入口关闭，查明空间、权限或数据库错误，更换空目录重试，确认原站状态后再决定恢复服务。升级或切换期间保持旧站停写。

## 空机恢复

在目标端使用独立目录、全新项目名和与备份兼容的可信包。下例使用与[离线首装](#离线首装)相同的 RC.2 全量包，支持 005_links 和 006_library。不要运行 install、初始化管理员或提前启动全栈。先从可信渠道取得 BACKUP_SHA256，并把 BACKUP_DIR 设置为绝对路径。重新执行安装前检查，核实同名项目和卷均不存在。在传输包目录重新执行以下命令。import 校验载荷、载入镜像并设置初始化 SQL 权限，不可跳过。configure 生成新的回环地址与密码，无需手工复制旧 .env。

~~~sh
set -eu
umask 077
: "${BACKUP_DIR:?请设置备份目录}" "${BACKUP_SHA256:?请提供独立保存的备份清单摘要}"
archive=biztoolbox-oss-v1.0.0-rc.2-linux-amd64.tar.gz
echo "3b70d7adae509738930742d38fe34739987653b773e1466c034f996c85c68045  $archive" | sha256sum -c -
mkdir rc2-recovery
tar -xzf "$archive" -C rc2-recovery
cd rc2-recovery/biztoolbox-oss
project=bizoss-rc2-recovery
python3 -B scripts/ops.py import -p "$project" "$PWD" --sha256 83c873f836e4d80dc3d9965c08cae8b0253f2dc9659d6b3aa41e9beb8b616c26
python3 scripts/configure.py
docker compose -p "$project" config --quiet
python3 scripts/ops.py restore -p "$project" "$BACKUP_DIR" --sha256 "$BACKUP_SHA256"
~~~

恢复成功时只启动了 PostgreSQL。核对恢复版本及配置，保留目标数据库新密码。核对新端口与访问来源，按需逐项恢复部署设置。执行运行检查中的启动命令后核验四项健康及 initialized，再用原本地管理员登录，核对模块。若出现初始化页，立即停下并检查项目名和恢复日志。旧会话失效，未完成的任务会取消，历史结果到期。复查长期附件摘要、审核状态、停用账号、跨账号隔离和新转换。失败时隔离该目标，在另一个新项目中重新恢复。

## 回退和卸载

- **升级**按跨版本冷升级用新项目与新卷演练，只允许一侧接收写入。保留旧镜像、配置和卷直至新站通过验收。
- **回退**先停新入口。没有新增业务写入时，核对旧站会话及任务后切回原版本和原卷。发生过新写入时先冻结双方、备份并对账。不要对已升级的数据库直接降级。
- **卸载服务并保留数据**先完成备份与恢复验证，关闭入口，核对目标项目及卷归属后运行 `docker compose -p "$project" down`。默认保留三个项目卷，保留 .env 和原版本便于重启。彻底销毁数据需另行确认保留期限和授权，不使用全局清理或批量删卷命令。
