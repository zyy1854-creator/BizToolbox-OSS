# 14 · 首发工具验收矩阵

任务清单 · 产品需求 · [生成器](../research/w00/fixtures.py) · 2026-12-18

每行对应一个工具，三列用例分别记为工具 ID 加 N、B、F。共 30 个 ID、90 个用例，15 个沿用旧 ID，另 15 个新增。表内为预期结果。[W06 验证记录](22-w06-tools.md)列出已执行的用例与环境。browser 表示原始数据仅在浏览器处理，server 表示内网任务。所有工具另跑清空、复制或下载、空输入、键盘、窄屏和三态主题检查。浏览器工具用标记串检查网络、URL、日志和本地存储。服务端工具复测取消、重试、越权、刷新与清理。

## 测试约定

- 输入中的 \n 表示换行，∅ 表示空值。时间固定 UTC。日期间隔按结束日减开始日，不含首日。金额暂定十进制四舍五入至分，绝对值小于一万亿，超出时拒绝。字数按 Unicode 码点统计，包含空白。以上作为首轮测试口径。
- 限制仅注入测试环境，便于用小文件复现。文本最多 10000 个码点，文件最多 1048576 字节，图片最多 1000000 像素，PDF 最多 10 页，工作簿每张表最多 100 条数据行，表头另计。限制按单份输入检查。生产配额由 W04 确定。
- 二维码、差异比较和浏览器图像编解码使用能力名，具体前端实现进入 W02/W06 再锁定。Python 生成器的依赖仅用于制样。表中带扩展名的文件均由脚本生成。加密 PDF 的测试口令为 w00-test，仅供合成样本使用。
- 表格中“拒绝”包含可理解的原因提示、无有效结果下载、界面可恢复。依赖缺失需要明确提示，禁止转发到外部服务。

| ID | 工具 | 来源 | 位置 | 依赖或能力 | 正常 N | 边界 B | 失败 F |
|---|---|---|---|---|---|---|---|
| password-generator | 密码生成 | 迁移 | browser | Web Crypto | 默认生成 12 位，历史不落盘 | 8 位和 64 位均符合所选字符集 | 取消全部字符集，拒绝生成 |
| json-formatter | JSON 格式化 | 迁移 | browser | JSON、树形预览 | {"名":"甲","n":1} 格式化后解析等价 | [] 压缩仍为 [] | {"a":} 报错并清除旧结果 |
| base64 | Base64 | 迁移 | browser | UTF-8、Base64 | 中文 编码为 5Lit5paH | 😀 编码为 8J+YgA== 并正确回解 | 解码 %%% 时拒绝 |
| url-codec | URL 编解码 | 迁移 | browser | URI 组件编解码 | a b/中 编码为 a%20b%2F%E4%B8%AD | 加号编码为 %2B，可往返 | 解码 %E4%ZZ 拒绝 |
| timestamp | 时间戳 | 迁移 | browser | Date | 1704067200 秒与 1704067200000 毫秒均为 2024-01-01 零时 | 0 秒为 1970-01-01 零时 | 输入 abc 报格式错误 |
| regex | 正则测试 | 迁移 | browser | Web Worker | 表达式 [0-9]+ 全局匹配 a12b3 得 12、3 | ^ 全局匹配 abc 仅一次且可中止 | 单独左括号提示表达式错误 |
| text-dedup | 文本去重 | 新增 | browser | 逐行有序集合 | 甲\n乙\n甲 得 甲\n乙 | 甲\n\n\n乙 保留一个空行 | long.txt 超限拒绝 |
| character-count | 字数统计 | 新增 | browser | Unicode 码点 | 中 A 共 3 个码点 | 😀 共 1 个码点 | long.txt 超限拒绝 |
| text-diff | 文本对比 | 新增 | browser | 行差异算法 | A\nB 对比 A\nC 标出删除 B、新增 C | ∅ 对比 A 仅新增一行 | 一侧使用 long.txt 超限拒绝 |
| batch-replace | 批量文本替换 | 新增 | browser | 顺序字面替换 | 甲乙甲，先甲换 A 再乙换 B 得 ABA | A 换为空串，AA 得空串 | 空查找条件拒绝 |
| uuid-generator | UUID 生成 | 新增 | browser | Web Crypto | 生成一个 UUID v4，校验版本及变体位 | 批量 2 个，格式正确且不同 | 数量 0 拒绝 |
| file-hash | 文件哈希校验 | 新增 | browser | Web Crypto SHA-256 | abc.bin 摘要与清单一致 | empty.bin 摘要以 e3b0c442 开头 | 期望摘要填 64 个 0，实际不一致须明确提示 |
| amount-uppercase | 金额大写 | 新增 | browser | 十进制字符串 | 123.45 得 壹佰贰拾叁元肆角伍分 | 0 得 零元整，-1.995 得 负贰元整 | 1000000000000 超范围拒绝 |
| date-interval | 日期间隔 | 新增 | browser | 公历日期 | 2024-02-28 到 2024-03-01 为 2 天 | 2023-12-31 到 2024-01-01 为 1 天，同日为 0 | 2023-02-29 无效 |
| qr-generate | 二维码生成 | 新增 | browser | 本地二维码编码 | 编码 企业工具箱，解析后逐字一致 | 单字符 0 编码后完整回读 | long.txt 超容量提示 |
| qr-decode | 二维码解析 | 新增 | browser | 本地二维码识别 | qr-text.png 得 企业工具箱 | qr-link.png 显示目标，确认前不发起访问 | red.png 无二维码时提示 |
| image-compress | 图片压缩 | 新增 | browser | 图像编码 | photo.jpg 质量调低后可打开且尺寸不变 | alpha.png 选择保透明输出，透明角仍透明 | broken.png 拒绝 |
| image-resize | 图片尺寸调整 | 新增 | browser | Canvas | red.png 等比宽 160 后为 160×90 | oriented.jpg 读方向后为竖图 180×320 | pixels.png 超像素限制拒绝 |
| image-convert | 图片格式转换 | 新增 | browser | Canvas | red.png 转 JPEG，实际类型与后缀一致 | alpha.png 转 JPEG 选择白底，透明角变白 | broken.png 拒绝 |
| pdf-to-word | PDF 转 Word | 迁移 | server | pdfplumber、PDFium、python-docx、可选 OCR | chinese.pdf 得可编辑中文合同 | mixed.pdf 开 OCR 后保留页眉和扫描编号 20261217 | locked.pdf 未提供密码拒绝 |
| word-to-pdf | Word 转 PDF | 迁移 | server | LibreOffice、中文字体 | contract.docx 得可读中文与金额 123.45 | pages.docx 显式分页，导出两页 | broken.docx 拒绝 |
| image-to-pdf | 图片转 PDF | 迁移 | server | Pillow、pypdf | red.png 和 blue.png 拖动成蓝红，输出两页同序 | oriented.jpg 单图导出竖页、方向正确 | 混入 broken.png 拒绝整次任务 |
| pdf-split | PDF 拆分 | 迁移 | server | pypdf | pages.pdf 按第 1 页及 2 至 3 页拆为两份 | pages.pdf 单取末页，内容为 P3 | 第 4 页超界拒绝 |
| pdf-merge | PDF 合并 | 迁移 | server | pypdf | pages.pdf 后接 chinese.pdf，输出 4 页 | chinese.pdf 两次输入，保留重复页 | 混入 broken.pdf 拒绝 |
| pdf-compress | PDF 压缩 | 迁移 | server | pypdf、候选 qpdf | streams.pdf 压缩后变小，原文和页数不变 | tiny.pdf 无收益时提示并保留原文件 | broken.pdf 拒绝 |
| pdf-to-image | PDF 转图片 | 新增 | server | PDFium | pages.pdf 输出 P1 到 P3 三张图片 | scan.pdf 仅一张图，编号清晰 | over-pages.pdf 超页数拒绝 |
| pdf-rotate | PDF 旋转 | 新增 | server | pypdf | pages.pdf 仅第 2 页顺时针 90° | 同一页连续转四次后方向复原 | 输入 45° 拒绝 |
| excel-merge | Excel 合并 | 迁移 | server | openpyxl | a.xlsx 和 b.xlsx 同表头合并得 4 条，保留一次表头 | multi.xlsx 合并两张明细表，顺序为 A1、A2、B1、B2 | broken.xlsx 拒绝 |
| excel-split | Excel 拆分 | 迁移 | server | openpyxl | multi.xlsx 按表拆分，两份各 2 条 | merged.xlsx 按表拆分保留 A1:B1 合并格 | over-rows.xlsx 超行数拒绝 |
| excel-convert | Excel 格式转换 | 迁移 | server | xlrd、xlwt、openpyxl | legacy.xls 转 XLSX 保留中文、数字 123.45 | multi.xlsx 转 XLS 后仍有两张表及原顺序 | broken.xlsx 拒绝 |

额外共用样本：oversize.bin 比测试文件上限多 1 字节，上传接口应拒绝并清理。limit.txt 恰好 10000 个码点，文本工具应接受。上述用例用于回归和验收，不替代安全、并发和跨客户端试验。
