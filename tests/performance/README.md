# W04 低配复现

结果和限制 · [统计输入](../../docs/w04/)

## 只重算已有结果

在仓库根目录使用 Python 3.12。report.py 只用标准库。若要运行离线检查或客户端，先在专用虚拟环境中安装[后端开发锁文件](../../backend/requirements-dev.txt)。CI 只做静态检查、校验统计结果与探针逻辑，不启动负载。

~~~sh
python tests/performance/report.py docs/w04
python -m pip install --only-binary=:all: -r backend/requirements-dev.txt
python -m unittest discover -s tests/performance
~~~

每个名称对应客户端 CSV 和同名 -host.csv，jobs.csv 按 sample 关联。公开记录删除原始 UUID 并对关联键顺序编号。统计结果含样本量、成功请求耗时、错误数、等待、执行、CPU、内存、应用连接和 OOM。请求失败、转换异常、校验失败、重试、输出数量异常、清理缺失或 OOM 会使报告进程非零退出。分位数和容量门槛需按样本量及运行条件另行评审。

## 重跑真实请求

只在空白测试检出和独立 Docker 环境运行。下列 Bash 示例为同主机复现，需可管理专属 cgroup，父级已委派 CPU、内存和 PID 控制器。使用固定项目名 bizoss-w04，启动前确认不存在同名项目、容器、卷、网络和资源组。环境未准备好就停止，勿覆盖其他实例。以下命令在同一个终端执行。

~~~sh
set -eu
python3 scripts/configure.py
export BIZ_ORIGIN="$(sed -n 's/^BIZ_ORIGIN=//p' .env)"
export BIZ_SETUP_KEY="$(sed -n 's/^BIZ_SETUP_KEY=//p' .env)"
export LAB_PASSWORD="$(openssl rand -hex 20)"
export LAB_API=1 LAB_SLOTS=1
lab_compose() { docker compose -p bizoss-w04 -f compose.yaml -f tests/performance/compose.yaml "$@"; }
lab_compose build
group=/sys/fs/cgroup/bizoss-w04
sudo mkdir "$group"
echo '200000 100000' | sudo tee "$group/cpu.max"
echo 4294967296 | sudo tee "$group/memory.max"
echo 0 | sudo tee "$group/memory.swap.max"
lab_compose up -d --wait
out=$(mktemp -d)
python tests/performance/load.py "$out/warm.csv" --init --waves 1
unset BIZ_SETUP_KEY
~~~

初始化会创建 1 个管理员和 4 个普通测试账号，初始口令仅保留在临时环境。客户端仅接收 127.0.0.1 回环 HTTP 地址，不使用系统代理。独立机可通过同端口加密隧道接入专用回环目标，需另计转发成本。采样端使用本地 Docker CLI 和容器内 psql，不开放数据库端口。

~~~sh
run_pilot() {
    name=$1
    shift
    python3 tests/performance/observe.py "$out/$name-host.csv" &
    observer=$!
    sleep 1
    kill -0 "$observer"
    status=0
    python tests/performance/load.py "$out/$name.csv" "$@" || status=$?
    touch "$out/$name-host.stop"
    wait "$observer"
    return "$status"
}
run_pilot base --waves 20
run_pilot a1 --rate 0.5
run_pilot a2 --rate 1
run_pilot a4 --rate 2
export LAB_API=2
lab_compose up -d --wait
run_pilot api2 --waves 20
export LAB_SLOTS=2
lab_compose up -d --wait
run_pilot two --waves 20
export LAB_SLOTS=1
lab_compose up -d --wait
~~~

每组使用新文件名。默认 2 QPS，纯接口默认 20 秒，转换按波次结束。主机观察器最长运行 600 秒。发现异常或达到保护线即停止增加负载。要测 mixed，先按下节制样，再在运行 run_pilot mixed --waves 20 的客户端启动时同步启动一次 50 页 worker 限制下的 OCR，并等待两边完成。只统计两边各自的计时窗口。

~~~sh
python3 tests/performance/observe.py jobs > "$out/jobs.csv"
python3 tests/performance/report.py "$out"
cat "$group/memory.peak" "$group/memory.events"
~~~

保留输出目录，公开前去除关联 UUID。确认仅含本次合成数据后，用 lab_compose down -v 停止并清除本次临时卷，sudo rmdir "$group" 回收空组，销毁临时凭据。切勿在共用业务环境运行清理命令。

## Office 与 OCR

[研究脚本](../../research/w04/heavy.py)及[28 项实验依赖](../../research/w04/requirements.txt)单独安装，禁止打入应用镜像。W00 已有权重核查，Linux 实验轮子的许可材料和二进制分发仍按 W08 复核。使用 Linux Python 3.12，非 root 账号创建临时目录。按 W00 生成仅含“合同编号 20261217”的 scan.pdf。此次输入 SHA-256 为 f817569aa3ea6980ca0880d055a39355f694f613d63f38fc69f59e3d57fddf58。字体变化会影响字形、文件大小和识别结果。

准备带中文字体、语言数据的 LibreOffice Writer，默认使用 /usr/bin/soffice。若使用本地解包的版本，可在本次临时目录 office.env 中导出 LAB_OFFICE 与运行库路径。该文件是受信任的本机 Bash 配置，仅在降权后读取。不要使用外来脚本或真实文件。

~~~sh
work=$(mktemp -d)
python3 -m pip install --only-binary=:all: --target "$work/libs" -r research/w04/requirements.txt
PYTHONPATH="$work/libs" python3 research/w04/heavy.py "$work" prepare --scan "$SCAN_PDF"
for pages in 1 10 50; do
    sudo bash research/w04/isolated.sh "$work" office "$pages"
    sudo bash research/w04/isolated.sh "$work" ocr "$pages"
    sudo bash research/w04/isolated.sh "$work" ocr "$pages" worker
done
~~~

SCAN_PDF 指向上述单页输入。保持主机测试组在线。包装脚本仅在专属 Linux 实验环境运行，创建限额子组与断网命名空间后切换到工作目录所有者。每次输出类别、页数、输入输出字节、秒数及子组内核峰值、CPU 微秒和 OOM 次数。页数、字段或 OCR 行不一致即报错。重跑 Office 时另建空目录。

## W08 稳定性试验

本轮验证结果 · 验收线 · [合成样本记录](../../docs/w08/soak/)

在空白实验实例使用，须与生产分离。负载端需要前述开发依赖，采集端只依赖 Python 3.12 标准库、本机 Linux cgroup v2、Docker CLI 和读取项目容器、数据目录的权限。以下命令均从源码根目录执行。正式试验使用独立负载机，保持两端时间同步，记录转发开销和硬件配置。数据只写入新路径，重跑时更换路径。

### 服务端

按 安装步骤 创建专属项目，保留尚未初始化的状态。先启动采集，再发起负载。默认每 15 秒采样一次，示例总时长比预热与稳态合计多 10 分钟。观察端以只读事务查队列、连接、重复执行与文件清理情况。主机 CPU 和内存包含并行程序的消耗。

~~~sh
mkdir -p .local
export BIZ_E2E_TEST=disposable
python3 tests/performance/monitor.py biz-oss-new .local/g-host.jsonl --seconds 87300 --interval 15
~~~

### 负载端

目标仅允许回环地址，独立机使用同端口的实验隧道。通过受控环境注入 BIZ_ORIGIN、BIZ_SETUP_KEY 和 LAB_PASSWORD。前两项来自测试实例环境文件，最后一项使用独立生成的测试口令。不要复制数据库口令。首次使用 --init 会初始化管理员和四名员工。已有同一组测试账号时省略 --init，保留 LAB_PASSWORD，清除 BIZ_SETUP_KEY。

~~~sh
mkdir -p .local
export BIZ_E2E_TEST=disposable
python3 tests/performance/soak.py .local/g-client --init --warmup 300 --seconds 86400 \
  --rate 0.5 --job-interval 720 --window 60 --renew 28800
~~~

普通请求轮询工具目录、详情、个人资料和任务列表。转换任务使用固定种子的两张合成图片，交替提交不同页序，校验结果后删除文件并确认下载返回 410。--rate 的单位为每秒请求数，其余时间参数为秒。负载参数适用于 5 名活跃用户的普通转换试验，重型任务需另测。客户端在途任务限制为 16，记录拒绝及漏发。重登串行更新各自会话，单独统计耗时。

临时中止客户端可创建 .local/g-client/STOP，采集端使用 .local/g-host.stop。提前中止、采样缺失或项目容器集合变化时不能认定测试完成。结束后将 g-host.jsonl 放到分析端，按实际采样间隔执行下列命令。

~~~sh
python3 tests/performance/soak_report.py .local/g-client .local/g-host.jsonl --interval 15
~~~

查看 alerts、under_24h、jobs_under_100 和 windows_under_100_requests。报告使用最慢窗口 P95，不能当成整轮 P95。采样覆盖不足、资源异常和窗口异常会导致非零退出。仍需检查队列和内存随时间变化、清理间隔、存储余量以及其他测试场景，不能只按退出码形成容量建议。

### 短测与离线复算

同一组账号已初始化后，可将服务端参数改为 --seconds 128 --interval 5，先启动采集，再于 10 秒内执行下列短测。第二条命令只复算仓库里的历史样本。

~~~sh
python3 tests/performance/soak.py .local/g-smoke --warmup 10 --seconds 90 \
  --rate 2 --job-interval 10 --window 15 --renew 30
python3 tests/performance/soak_report.py docs/w08/soak docs/w08/soak/host.jsonl --interval 5
~~~

## W08 场景短测

使用第五轮内部包及部署步骤，确保 Office、OCR 已预置。只对可丢弃的新实例运行，不接触生产账号、共享库或真实身份平台。按上文准备 Python 3.12 和开发锁文件，在[制样环境](../../docs/22-w06-tools.md)执行 `python research/w00/fixtures.py "$CJK_TTF" .local/samples`。目录须包含 contract.docx、mixed.pdf 和 scan.pdf。

在仓库根目录运行。先用受控环境注入测试实例的 BIZ_ORIGIN、BIZ_SETUP_KEY 和独立随机 LAB_PASSWORD。独立客户端仅使用同端口回环隧道，实例不对公网开放。首次初始化生成 w04_0 至 w04_4 五个账号，已有同组账号时跳过第一条 Python 命令。各次执行均使用新输出路径。

~~~sh
set -eu
umask 077
export BIZ_E2E_TEST=disposable
python tests/performance/scenarios.py .local/samples .local/init.json --init --cases B C F
unset BIZ_SETUP_KEY
python tests/performance/scenarios.py .local/samples .local/scenarios.json \
  --seconds 12 --interval 2 --rate 1
python tests/performance/sizes.py .local/samples .local/sizes.jsonl
~~~

- `--cases A B C D E F` 默认全选。A 在基础速率的 1、2、4 倍各运行指定秒数，B 单次并发 5 人。D 每组 10 个任务，`--repeat` 控制每组重复次数，`--interval` 指定间隔秒数，`--rate` 是并发普通 API 每秒请求数，可选 0.5、1、2。各转换耗时从提交算到观察到终态，含排队及轮询。
- E 最多运行 60 秒，临时启用软件库并在结束时恢复开关。合成分类和发布文件会保留到测试实例回收。F 客户端执行取消竞争，完成先于取消时仍核验结果。sizes.py 要求上传上限为默认 50 MiB，含 100 MiB 合成文件和 50 万行工作簿。预期拒绝会写入任务记录，与 G 使用独立时间段或实例。
- 负载完全停止后，在部署主机注入同一 LAB_PASSWORD 和 BIZ_E2E_TEST，使用上文验收步骤的 kit、project、out 变量。下列故障演练会依次停启指定实例的 Worker、API 和 PostgreSQL，检查重连、会话、重复提交、结果一致性和隔离。禁止使用 Python 优化模式。脚本中断后先核对服务状态，恢复后再做验收。

~~~sh
python3 tests/deployment/faults.py "$kit" "$project" > "$out/faults.json"
python3 tests/deployment/acceptance.py after "$kit" "$project" > "$out/complete.json"
unset LAB_PASSWORD BIZ_E2E_TEST
~~~

完成后在客户端清除测试凭据。保留报告和脱敏的采集记录。按容量计划另做独立重复压测。本组短测仅用于复现功能和故障行为。

磁盘故障需另建限额 tmpfs 实例，参照第六轮演练步骤。测试项目名必须以 -disk 结尾。

## W08 双引擎长测

使用第七轮离线包，在专用实验部署和独立负载机上同步时钟。准备全新数据库和工作卷，避免历史失败、重试及未回收文件污染本轮峰值。长测与故障注入、边界拒绝、备份等试验分开。主机端要求本地 Linux Docker、cgroup v2 和 Python 3.12。客户端按上文安装开发依赖、生成合成样本，配置同端口的回环隧道及三个实验环境变量。任何一端的输出都要使用新路径。

### 先启动主机采样

以下命令假设在可信源码根目录，`kit` 指向已安装的工作副本，`project` 为其项目名。记录机器、网络、CPU 型号和磁盘条件。先执行安装后检查，再采样 87,300 秒。等待第一条记录后，建议在两分钟内启动客户端，给结束后的队列和文件清理留出时间。

~~~sh
set -eu
umask 077
export BIZ_E2E_TEST=disposable
mkdir -p .local
python3 tests/deployment/acceptance.py after "$kit" "$project" > .local/host-before.json
python3 tests/performance/monitor.py "$project" .local/host.jsonl --seconds 87300 --interval 15
python3 tests/deployment/acceptance.py after "$kit" "$project" > .local/host-after.json
~~~

### 再启动客户端

使用 5 个合成账号。普通 API 为 0.5 次/秒，每 240 秒一个窗口，每 8 小时重新登录。使用 `--mixed-samples` 时，图片转 PDF、Word 转 PDF、带 OCR 的 PDF 转 Word 按 7/2/1 循环，校验文件内容、跨账号拒绝及删除后 410。首次运行用 `--init` 创建账号。已有这组账号时去掉该参数，不再注入初始化密钥。测试口令须通过受控环境提供，禁止把环境文件或命令行密钥放入报告。

~~~sh
set -eu
umask 077
export BIZ_E2E_TEST=disposable
python3 tests/performance/soak.py .local/g-day --init --mixed-samples .local/samples \
  --warmup 300 --seconds 86400 --window 240 --rate 0.5 --job-interval 72 --renew 28800
unset BIZ_SETUP_KEY LAB_PASSWORD
~~~

| 24 小时方案 | 文件间隔 | 普通 API | 图片 / Office / OCR | 用途 |
|---|---|---|---|---|
| 五人基线 | 720 秒 | 43,200 | 84 / 24 / 12 | 贴近容量计划每人每小时一次文件任务的假设。样本不足，另补基准 |
| 提高文件频率 | 72 秒 | 43,200 | 840 / 240 / 120 | 用 10 倍文件频率补足各类样本。不能直接折算为五人正常使用的容量 |

使用 `.local/g-day/STOP` 和主机端 `.local/host.stop` 可提前终止。中断后保留已有窗口，下一次使用全新目录完整重跑。运行期间定时检查剩余空间、队列、内存、清理滞后和异常窗口，避免宿主机休眠。实际验收需另评估独立主机条件及业务负载的代表性。

### 报告与复算

把仅含聚合指标的主机采样复制到分析端的 `.local/host.jsonl`，核对主机前后两份记录中的清单摘要和镜像 ID。对补足样本的 24 小时方案使用严格检查。未达到时长、API 窗口或任一转换类型不足 100 个样本、混合比例不符、登录续期不足、采样断档、未排空或其他告警都会导致非零退出。基线试验去掉 `--require-24h`，单独标注样本不足。

~~~sh
python3 tests/performance/soak_report.py .local/g-day .local/host.jsonl \
  --interval 15 --require-24h > .local/g-day/summary.json
~~~

运行中可用 `python3 tests/performance/progress.py .local/g-day .local/host.jsonl --interval 15` 查看完整窗口、各类转换数量和监控告警。工具忽略正在写入的末行，检查主机断档和客户端停滞。复算已存档的阶段性记录时加 `--archived` 关闭新鲜度检查。进度快照不能代替严格报告。参见第八轮运行记录。

第七轮只做短测。下列命令可复算该轮记录。添加严格参数应返回非零退出码。

~~~sh
python3 tests/performance/soak_report.py docs/w08/candidate/soak \
  docs/w08/candidate/soak/host.jsonl --interval 5
~~~
