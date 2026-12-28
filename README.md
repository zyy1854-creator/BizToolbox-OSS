# BizToolbox-OSS · 企业工具箱

[![集成测试](https://github.com/zyy1854-creator/BizToolbox-OSS/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/zyy1854-creator/BizToolbox-OSS/actions/workflows/ci.yml) · [v1.0.0-rc.2 预发布](https://github.com/zyy1854-creator/BizToolbox-OSS/releases/tag/v1.0.0-rc.2) · [Apache-2.0](LICENSE)

在自己的服务器上部署一个团队共用的工具箱。**19 个工具在浏览器内运行，11 个工具交给内网服务器处理。** 员工从同一个页面搜索工具、提交文件、下载结果，管理员可以管理账号、工具权限和审计记录。

**[下载全量离线包（Linux amd64，707.8 MB）](https://github.com/zyy1854-creator/BizToolbox-OSS/releases/download/v1.0.0-rc.2/biztoolbox-oss-v1.0.0-rc.2-linux-amd64.tar.gz)** · [离线部署](#离线部署) · [源码安装](#快速安装) · [安装与运维](docs/34-w09-operations.md) · [参与开发](CONTRIBUTING.md)

## 文件在哪里处理？

| 使用场景 | 常用功能 | 数据去向 |
| --- | --- | --- |
| 浏览器工具 | 格式化 JSON、整理文本、计算哈希、生成二维码、调整图片 | 在当前浏览器处理，离开页面前请保存结果 |
| 内网转换 | 合并或拆分 PDF、PDF 与 Word 互转、Excel 处理、图片转 PDF | 文件上传到自建服务器，在「我的任务」查看进度、取消或下载。结果默认在任务结束 30 分钟后过期 |
| 团队共享 | 软件中心、工具分享 | 默认关闭。启用后由管理员审核，长期附件单独备份 |

## 快速安装

适用于**联网构建、全新部署**。准备 Linux amd64、Git、Python 3.12、Docker Engine 和 Compose v2。已有数据请先阅读[备份与恢复说明](docs/34-w09-operations.md#停写备份)。

```bash
git clone --branch v1.0.0-rc.2 --depth 1 https://github.com/zyy1854-creator/BizToolbox-OSS.git
cd BizToolbox-OSS
python3 scripts/ops.py install -p bizoss-source-first
```

1. 在部署机打开命令输出的本地地址。
2. 从项目目录的 `.env` 读取 `BIZ_SETUP_KEY`，创建第一个管理员。请勿分享或提交这个文件。
3. 打开「服务状态」，确认 API、数据库、Worker 和维护服务均正常，再配置团队访问入口。

**需要 Word 转 PDF 或 OCR？** 源码安装默认关闭这两个引擎。按[源码首装说明](docs/34-w09-operations.md#源码首装)启用后重建 Worker。

## 离线部署

**[下载 v1.0.0-rc.2 全量离线安装包](https://github.com/zyy1854-creator/BizToolbox-OSS/releases/download/v1.0.0-rc.2/biztoolbox-oss-v1.0.0-rc.2-linux-amd64.tar.gz)** · [SHA256SUMS](https://github.com/zyy1854-creator/BizToolbox-OSS/releases/download/v1.0.0-rc.2/SHA256SUMS) · [对应源码与许可](https://github.com/zyy1854-creator/BizToolbox-OSS/releases/download/v1.0.0-rc.2/SOURCES.md)

安装只需下载上面的 `.tar.gz` 文件。包内已包含应用和数据库镜像，Office 与 OCR 已启用，目标机无需联网构建。离线模式仅支持本地账号。

### 1. 准备目标机

使用 Linux amd64，预装 Python 3.12、Docker Engine、Compose v2、GNU tar、sha256sum 和 curl。将安装包复制到独立、可写的空目录。以下步骤用于**全新部署**，请确认项目名 `bizoss-rc2` 未被占用。已有实例请先[备份数据](docs/34-w09-operations.md#停写备份)，不要覆盖原目录。

### 2. 校验并安装

在安装包所在目录用 Bash 执行以下命令。第一处摘要校验压缩包，最后一处校验包内清单。两个摘要仅适用于 RC.2 官方全量包。已有备份请按[空机恢复](docs/34-w09-operations.md#空机恢复)操作，跳过首装。

```bash
(
  set -eu
  package=biztoolbox-oss-v1.0.0-rc.2-linux-amd64.tar.gz
  printf '%s  %s\n' 3b70d7adae509738930742d38fe34739987653b773e1466c034f996c85c68045 "$package" | sha256sum -c -
  tar -xzf "$package"
  cd biztoolbox-oss
  python3 -B scripts/ops.py install -p bizoss-rc2 "$PWD" --sha256 83c873f836e4d80dc3d9965c08cae8b0253f2dc9659d6b3aa41e9beb8b616c26
)
```

### 3. 初始化并检查服务

在部署机打开安装命令输出的本地地址，从 `biztoolbox-oss/.env` 读取 `BIZ_SETUP_KEY`，创建首位管理员。进入「服务状态」，确认 API、数据库、Worker 和维护服务均正常。请妥善保管 `.env`。

如需转交离线包，请一并提供[发布页](https://github.com/zyy1854-creator/BizToolbox-OSS/releases/tag/v1.0.0-rc.2)的全部 8 个附件。需要[钉钉、飞书或企业微信登录](docs/21-w05-identity.md)时，请选择[联网源码安装](#快速安装)。

## 试用前须知

当前版本供试用评估。已在项目专用 WSL2 环境验证离线首装和 34 项转换检查。独立 Linux 主机、真实企业租户登录及真人试用仍待验收。处理扫描件、金额或复杂排版时，请人工核对转换结果。

<details>
<summary>查看历史稳定性测试和已知限制</summary>

R7 在 12 个逻辑 CPU 的 WSL2 环境连续测试 23 小时，客户端与服务端共享物理机。5 个账号合计每秒 0.5 次普通请求、每 72 秒一次转换。41,400 次普通请求零错误，345 个四分钟窗口中最大的 P95 为 10.53 毫秒。805 次图片、230 次 Word、115 次 OCR 转换通过校验。

R8.1 另做了 23 项转换和短时混合测试。二维码下载等待超时和 100 MiB 上传读取中断各出现过一次，复跑通过，原因待查。请在目标主机按[性能测试说明](tests/performance/README.md)评估容量。历史结果不代表当前版本的生产吞吐量。

</details>

## 文档与支持

- [文件转换与任务管理](docs/22-w06-tools.md) · [运行检查](docs/34-w09-operations.md#运行检查) · [恢复与回退](docs/34-w09-operations.md#空机恢复)
- [贡献指南](CONTRIBUTING.md) · [持续集成](.github/workflows/ci.yml) · [私密报告安全问题](SECURITY.md)

公共核心采用 [Apache License 2.0](LICENSE)。企业定制开发、部署和技术支持可另行提供。第三方组件遵循各自的许可，详见[第三方声明](THIRD_PARTY_NOTICES.md)。

Copyright 2026 BizToolbox Contributors · [NOTICE](NOTICE)
