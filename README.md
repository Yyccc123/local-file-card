# 本地文件卡片（Local File Card）

一款支持 **Windows 与 macOS** 的 Antigravity **MCP App** 插件：在对话中直接内嵌交互式本地文件 / 文件夹卡片，支持一键默认打开、资源管理器 / Finder 前台定位以及直接复制文件本体（`Ctrl+V` / `Cmd+V` 粘贴到微信、企业微信或文件夹）。

![Local File Card 交互示意图](assets/preview.png)

## 核心功能

- **对话内嵌文件卡片**：直观展示文件类型图标、文件名、文件大小 / 文件夹项数与所在目录路径。
- **一键默认打开（内置安全拦截）**：点击 **「打开」** 用系统默认应用打开文件；打开文件夹时自动将资源管理器 / Finder 切换至前台。
- **在文件夹中打开（自动切到前台）**：
  - **Windows**：通过 `SHOpenFolderAndSelectItems` 打开所在目录并选中目标文件，同时强制将资源管理器窗口拉到前台显示（彻底解决只在任务栏橙色闪烁的问题，兼容 Windows 11 多标签页及「桌面 / 下载 / 文档」等本地化目录）。
  - **macOS**：通过 `open -R -- <path>` 在 Finder 中定位并选中文件，同时激活 Finder 窗口至前台。
- **直接复制文件本体**：
  - **Windows**：写入 `CF_HDROP` + `Preferred DropEffect` 剪贴板，支持直接 `Ctrl+V` 粘贴到微信、企业微信或文件夹。
  - **macOS**：通过 `osascript -l JavaScript` 调用原生 `AppKit.NSPasteboard` 写入 `NSURL` 对象（支持单文件与批量文件复制、无需额外安装 `pyobjc`），直接 `Cmd+V` 粘贴到微信或 Finder。
- **复制绝对路径**：一键复制完整本地路径文本（Windows 剪贴板 / macOS `pbcopy`）。

## 安全机制

面向本地桌面环境，插件在服务端内置了多层安全防护：

1. **禁止 UNC / 网络共享路径与非本地协议**：严格拦截 `\\server\share`、`//server/share`、`\\?\UNC\...`、远程 `file://host/...` 以及 `http://`、`ms-msdt:` 等 URI，防止 Windows SMB NTLMv2 凭据泄露。
2. **高危可执行文件拦截**：`open_default` 默认禁止直接执行 `.exe`、`.bat`、`.cmd`、`.ps1`、`.vbs`、`.msi`、`.lnk`、`.url`、`.sh`、`.command`、`.app`、`.pkg`、`.dmg` 等可执行/脚本/安装包文件（并解析符号链接 `realpath` 防止绕过）；这类文件仍可通过「在文件夹中打开」安全定位查看。如需显式放行，可设置环境变量 `LOCAL_FILE_CARD_ALLOW_EXECUTABLES=1`。
3. **零命令注入**：所有系统调用均使用参数列表与 `--` 分隔符，绝不将文件路径拼接到 Shell 或 AppleScript 字符串中。
4. **可选目录白名单沙箱**：可通过环境变量 `LOCAL_FILE_CARD_ALLOWED_ROOTS`（Windows 用 `;` 分隔，macOS 用 `:` 分隔）限定插件仅允许访问指定根目录下的文件。
5. **批量数量上限**：单次卡片展示或批量复制上限 100 项，防止异常大列表导致资源耗尽。

## 运行环境

- **Windows 10 / 11** 或 **macOS 12+**
- Python 3.10+
- Python `mcp` 依赖包（`pip install -r requirements.txt`）

## 安装与启用

### Windows

```powershell
pip install -r requirements.txt
git clone https://github.com/Yyccc123/local-file-card.git "$env:USERPROFILE\.gemini\config\plugins\local-file-card"
```

### macOS

```bash
python3 -m pip install -r requirements.txt
git clone https://github.com/Yyccc123/local-file-card.git "$HOME/.gemini/config/plugins/local-file-card"
```

> **macOS 启动命令提示**：若系统默认只有 `python3` 而没有 `python` 命令，请将 `mcp_config.json` 中的 `"command": "python"` 修改为 `"command": "python3"`（或填写完整 `python3` 路径）。

完成后在 Antigravity 的 Plugins Manager 中重新加载或重启 Antigravity，确认 **本地文件卡片（`local-file-card`）** 已启用即可。

## 目录结构

| 文件 / 目录 | 说明 |
| --- | --- |
| `plugin.json` | Antigravity 插件清单与快捷提示词 |
| `mcp_config.json` | MCP Server 启动配置 |
| `server.py` | FastMCP stdio 服务端、Windows/macOS 跨平台实现与安全防护 |
| `ui/card.html` | 打包好的 MCP App 内嵌卡片前端 UI |
| `rules/AGENTS.md` | Agent 交付规则 |
| `tests/test_server.py` | 跨平台单元测试与安全用例 |
| `.github/workflows/ci.yml` | Windows + macOS 双平台定时 CI 与安全检查 |
| `assets/logo.svg` / `assets/preview.png` | 插件图标与交互效果示意图 |

## 版本维护与兼容性

- 仓库已启用 **GitHub Actions 双平台 CI**（`windows-latest` + `macos-latest`），每次提交及每周定时自动验证 Python `mcp` 依赖与安全测试用例。
- 随 Antigravity 版本及 MCP App 规范迭代持续同步更新。

## 更新日志

### v1.2.0
- 新增 **macOS 完整兼容**：支持 `open` 默认打开、Finder 前台定位（`open -R` + `Finder activate`）、原生 `NSPasteboard` 单/多文件本体复制以及 `pbcopy` 路径复制。
- 全面**安全加固**：拦截 UNC 网络路径与非本地 URI、禁止直接执行高危脚本/可执行文件（防符号链接绕过）、消除命令行拼接风险、支持 `LOCAL_FILE_CARD_ALLOWED_ROOTS` 目录白名单。
- 新增 `tests/test_server.py` 单元测试与 Windows/macOS 双平台 GitHub Actions CI。

### v1.1.0
- 修复 Windows 下点击 **「在文件夹中打开」** 或打开文件夹时资源管理器停留在后台、仅任务栏闪烁的问题，现自动切至前台。
- `mcp_config.json` 改为通用 `python` 启动命令，移除硬编码路径与示例敏感信息，补充中文 `README.md` 与示意图。

### v1.0.0
- 初始版本，支持 `show_files` 卡片渲染、默认打开、资源管理器定位、单文件/批量文件本体复制与路径复制。
