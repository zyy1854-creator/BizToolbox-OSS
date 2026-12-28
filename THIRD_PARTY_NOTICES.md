# 第三方组件与声明索引

这份索引面向 BizToolbox OSS 的源码接收者和离线包复核人员。公共核心采用 [Apache License 2.0](LICENSE)，第三方组件分别沿用自身条款。下列文件路径以标明的目录或归档根目录为准。

## 源码目录

- 后端的直接与传递依赖见 backend/requirements*.txt，Linux 构建输入另见 backend/worker-linux-amd64.csv。保留 backend/notices/README.md 和 backend/notices/xlwt-1.3.0/licenses.rst。xlwt 中包括不同来源的代码，不能只看 PyPI 许可字段。
- 前端依赖见 frontend/package-lock.json。保留 frontend/build/mit-permission.txt 与声明生成逻辑。构建后交付 dist/third-party-licenses.txt，确保部署后可以访问 /third-party-licenses.txt。各构建平台的 npm 缓存另行审核。
- 公共核心的署名见 [NOTICE](NOTICE)。docs/release/Apache-2.0.txt 与根目录 LICENSE 内容一致。docs/release/public-files.txt 记录生成源码副本时的输入，原始首页模板在本仓库中对应 README.md。

## v1.0.0-rc.2 离线发行材料

[预发布页](https://github.com/zyy1854-creator/BizToolbox-OSS/releases/tag/v1.0.0-rc.2)列出 8 个附件。安装只需[全量离线包](https://github.com/zyy1854-creator/BizToolbox-OSS/releases/download/v1.0.0-rc.2/biztoolbox-oss-v1.0.0-rc.2-linux-amd64.tar.gz)。离线转交请同时携带下列 7 个文件，按 [SOURCES.md](https://github.com/zyy1854-creator/BizToolbox-OSS/releases/download/v1.0.0-rc.2/SOURCES.md) 查找对应版本。

- `SHA256SUMS` 和 `SOURCES.md` 提供校验值及源码索引。在完整下载目录执行 `sha256sum -c SHA256SUMS`。
- `runtime-sources.tar` 和 `system-sources.tar` 提供第三方源码及打包材料。
- `rebuild.tar` 包含应用源码、安装与重建脚本，`review.tar` 包含来源核对记录和变更步骤。
- [notices.tar](https://github.com/zyy1854-creator/BizToolbox-OSS/releases/download/v1.0.0-rc.2/notices.tar) 包含下表所列声明与索引。根目录 ACKNOWLEDGMENTS.txt 汇总明确致谢，SHA256.json 列出其他成员的摘要。不得以此归档代替安装包、完整对应源码、补丁或重建说明。

| 需要查阅的内容 | 归档内位置 |
|---|---|
| 安装文件 | 按服务、包名与版本筛选 indexes/installed.csv，按 archived_file 打开原文。maintenance 和 migrate 共用 API 镜像 |
| 系统和字体 | indexes/distribution/system.csv 与 indexes/system-coverage.csv。按源包名和完整版本定位，再按 archive 和 directory 字段查找源码卷与目录。字体查 fonts-dejavu-core、fonts-wqy-zenhei 和 fonts-opensymbol |
| Python 和内置依赖 | indexes/python.csv 的 declared_only 仅为元数据。正文按安装索引查找。CPython 见 python/LICENSE.txt。pip 内置版本见 python/pip/_vendor/vendor.txt，单独补入的原文在 pip-vendor/ |
| PDF 和表格 | 查 pypdf、pdfplumber、pdfminer.six、pypdfium2、openpyxl、xlrd、xlwt。保留 PDFium、PDFium 二进制包及其各依赖的独立声明 |
| LibreOffice | office/LICENSE.html、office/NOTICE 和各 Debian 包版权文件。程序、字体和附带资源分别核对 |
| OCR | ocr/ 下为代码许可、模型归属说明、Apache 文本及登记表。实际三个权重的来源和摘要见 indexes/models.json。ONNX Runtime 的 LICENSE 和 ThirdPartyNotices.txt 按安装索引查阅 |
| wheel 内共享库 | indexes/native.csv 关联原包与候选来源。native-notices/ 和 supplement-notices/ 保存供比对的上游文本，其中可能包含备选许可。不得据此推断选定的许可分支。OpenSSL 和原始 SSLeay 正文见 supplement-notices/openssl-1.1.1w.tar.gz-LICENSE |
| 网页 | web/third-party-licenses.txt 与实际网页提供的声明一致 |
| 变更 | 删除了 ONNX Runtime 三个示例模型，保留了三个 OCR 权重。修订了网页署名，致谢标题不再携带发行轮次。离线包移除钉钉 SDK，FFmpeg、GEOS 和 libquadmath 共 9 处替换见 changes.json |

## 交付约束

任何发行版本都应按实际镜像和网页重新生成索引，并复核适用的署名、变更说明、对应源码、构建材料和替换方式。离线接收者应能在没有外网的情况下查看随附文件。源代码包、安装包、镜像和构建缓存分别记录许可结论。
