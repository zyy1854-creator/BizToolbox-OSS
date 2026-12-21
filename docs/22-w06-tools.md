# 转换工具使用说明

## 上传与任务契约

参见 [处理器注册表](../backend/app/core/conversions.py)、[任务接口](../backend/app/modules/jobs.py) 和 [Worker](../backend/app/worker.py)。

1. 每个文件一次 `POST /api/files`，原始字节流，带会话、来源、CSRF、Content-Length、对应 Content-Type、`X-File-Ext` 和 `X-Processor`。省略处理器时沿用图片转 PDF。校验扩展名、类型、文件头，解析放在受限子进程内。原文件名仅在浏览器展示。
2. `POST /api/jobs` 传 `processor`、UUID v4 的 `request_id`、有序的 `files` 编号和可选 `params`。同一请求不得更换工具、参数或文件顺序。相同文件内容可重复上传，每个位置用独立文件 ID。重试保留参数与顺序。
3. “我的任务”可查看进度、取消、重试、下载和提前删除。结果用 `GET /api/jobs/{id}/result`，服务端分配文件名与类型。过期返回 410。默认单文件 50 MiB，整批 200 MiB，输出最多 128 MiB，墙钟超时 120 秒。大文件还受临时空间、内存和 CPU 限制。

| 工具 ID | 输入与参数 | 结果 |
|---|---|---|
| image-to-pdf | 1～30 份 PNG、JPEG，按列表顺序 | PDF |
| pdf-merge | 2～30 份 PDF，合计最多 100 页 | PDF |
| pdf-split | `pages` 从 1 起，如 `3` 或 `1,2-3` | 单组 PDF，多组按顺序放入 ZIP |
| pdf-compress | 无额外参数，压缩内容流 | PDF，未缩小时返回原字节并提示 |
| pdf-rotate | `pages` 留空选全部，`angle` 为 90、180 或 270 | 顺时针旋转的 PDF |
| pdf-to-image | 150 DPI，每页最多 2400 万像素 | 按页编号的 PNG 打包 ZIP |
| pdf-to-word | 最多 50 页，`ocr` 默认 false，开启后最多 10 页 | DOCX，保留文字、表格与插图 |
| word-to-pdf | 单份 DOCX，需安装 Writer 与中文字体 | PDF，最多 100 页 |
| excel-merge | 1～30 份 XLSX，`sheets` 为 all 或 first | 同表头按序汇总到 XLSX，表头保留一次 |
| excel-split | 一份 XLSX | 按工作表顺序打包 XLSX，保留合并区域 |
| excel-convert | XLS 或 XLSX，自动切换格式 | XLSX 或 XLS，保留表序 |

PDF 默认最多 100 页，拒绝加密文件。扫描件未启用 OCR 时保留图片。文字、表格和双栏使用 W00 版面试验的规则重建，复杂排版、分页、字形与识别内容需复核。转换后签名状态可能变化。

Excel 面向数据值。每个工作簿最多 50 张表，每张最多 5 万条数据行加表头、256 列、50 万个矩形区域内的单元格，合并结果同样受限。样式、图表和公式计算不保留。XLSX 公式须预先粘贴为值，XLS 读取缓存值。OOXML 解压总量最多 100 MiB，限制外部关系、宏、嵌入对象与 Word 动态域。请先用副本验证。

## 可选引擎与升级

默认两个构建开关均为 0。Word 转 PDF 需要 LibreOffice，扫描件识别需要 RapidOCR。按需在本项目的 `.env` 写入以下开关，再重建 Worker。仅在准备镜像时下载依赖，内网部署可先在构建机准备镜像。

~~~dotenv
BIZ_WITH_OFFICE=1
BIZ_WITH_OCR=1
~~~

~~~sh
docker compose -p biztoolbox-oss up -d --build worker
~~~

Office 构建安装 Writer、fontconfig 和文泉驿正黑，运行时按任务隔离用户配置。OCR 使用 [Linux 依赖锁](../backend/requirements-ocr.txt)，校验 三份权重 SHA-256，推理线程数为 1。默认只有一个转换槽，多槽时同一时刻只允许一个 Office 或 OCR 任务。2 核 4 GiB 建议保留 OCR 关闭。独立重型工作机吞吐留待复测。

Worker 启动时检查命令或模块是否存在，能力随心跳上报。工具页在组件缺失或没有有效心跳时禁用 Word 转 PDF 提交或 OCR 选项。安装后重新打开工具页。任务执行还会校验字体及权重，失败时明确提示。没有在线转换后备服务。

从 W05 升级前备份数据库和文件卷，排空旧任务，同步重建 Web、API、Worker 和维护进程。Compose 迁移服务执行 `alembic upgrade head`，新增 `005_links` 外链表，继续使用 W03 的任务参数列。回退前先排空新任务并导出需保留的外链，在备份副本上验证 `alembic downgrade 004_identity`，该操作会删除外链表。旧版无法处理新类型任务，恢复旧镜像时优先使用升级前的配套备份。
