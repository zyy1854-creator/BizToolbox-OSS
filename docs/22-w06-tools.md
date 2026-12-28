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

Word 转 PDF 需要 LibreOffice，扫描件识别需要 RapidOCR。[RC.2 全量离线包](34-w09-operations.md#离线首装)已预装并启用两项能力，跳过下面的构建步骤。

[联网源码部署](34-w09-operations.md#源码首装)默认关闭两项能力。按需修改原部署目录的 `.env`，确认没有运行中的转换，将 `project` 设为安装时的 Compose 项目名后重建 Worker。

~~~dotenv
BIZ_WITH_OFFICE=1
BIZ_WITH_OCR=1
~~~

~~~sh
: "${project:?请先设置原项目名}"
docker compose -p "$project" config --quiet
docker compose -p "$project" up -d --build --wait worker
~~~

Office 构建安装 Writer、fontconfig 和文泉驿正黑，运行时按任务隔离用户配置。OCR 使用 [Linux 依赖锁](../backend/requirements-ocr.txt)，校验三份权重 SHA-256，推理线程数为 1。默认只有一个转换槽，多槽时同一时刻只允许一个 Office 或 OCR 任务。2 核 4 GiB 建议保留 OCR 关闭。独立重型工作机吞吐留待复测。

Worker 启动时检查命令或模块是否存在，能力随心跳上报。工具页在组件缺失或没有有效心跳时禁用 Word 转 PDF 提交或 OCR 选项。安装后重新打开工具页。任务执行还会校验字体及权重，失败时明确提示。没有在线转换后备服务。

已有实例升级前排空任务，按[停写备份](34-w09-operations.md#停写备份)保存数据库与长期附件，再在独立项目中[演练恢复和回退](34-w09-operations.md#空机恢复)。RC.2 支持恢复 `005_links` 和 `006_library` 的兼容备份。更早版本请先验证迁移路径，勿直接降级线上数据库。
