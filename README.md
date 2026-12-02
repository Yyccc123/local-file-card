# 本地文件卡片（Local File Card）

一款支持 **Windows 与 macOS** 的跨客户端 **MCP App** 插件：在对话中直接内嵌交互式本地文件 / 文件夹卡片，支持一键默认打开（内置安全拦截）、资源管理器 / Finder 前台定位，以及直接复制文件本体（`Ctrl+V` / `Cmd+V` 粘贴到微信、企业微信或文件夹）。

![Local File Card 交互示意图](assets/preview.png)

## 客户端支持矩阵

本插件基于标准 **MCP + MCP Apps（`text/html;profile=mcp-app`）** 协议实现，一套代码可同时接入主流 AI 桌面端与编程客户端：

| 客户端 | 接入方式 | 内嵌交互卡片（MCP Apps） | 说明 |
| --- | --- | :---: | --- |
| **Antigravity** | 原生插件（`plugin.json` + `mcp_config.json`） | 支持 | 开箱即用，含自动交付规则 `rules/AGENTS.md` |
| **Claude Code** | 原生插件（`.claude-plugin/plugin.json` + `.mcp.json`） | GUI / 桌面端支持（CLI 为文本降级） | 可直接作为 Claude Code Plugin 加载 |
| **Claude Desktop** | `claude_desktop_config.json` | 支持 | 原生渲染交互式文件卡片 |
| **Cursor** | `.cursor/mcp.json` / `~/.cursor/mcp.json` | 支持 | 开发者与极客主力 IDE，原生渲染卡片 |
| **VS Code / GitHub Copilot** | `.vscode/mcp.json` | 支持 | 原生支持 MCP Apps 卡片渲染 |
| **OpenAI Codex（CLI / App）** | `~/.codex/config.toml` 或 `codex mcp add` | 支持（CLI 为文本降级） | 原生 `stdio` MCP 接入 |
| **Cherry Studio / Trae / Cline / Roo Code** | 标准 `mcpServers` JSON 导入 | 取决于客户端 MCP Apps 支持度 | 国内受众最广 / 极客向 MCP 客户端，标准 JSON 一键导入 |
| **ChatGPT（网页版 / App）** | 仅支持远程 HTTPS MCP | 暂不适用本地 `stdio` | 本地文件卡片需操作本机文件系统与剪贴板，OpenAI 生态请使用 **Codex** |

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

## 安装与各客户端配置

### 1. 安装依赖并克隆仓库

**Windows（PowerShell）**：
```powershell
git clone https://github.com/Yyccc123/local-file-card.git "$env:USERPROFILE\.gemini\config\plugins\local-file-card"
pip install -r "$env:USERPROFILE\.gemini\config\plugins\local-file-card\requirements.txt"
```

**macOS（Terminal）**：
```bash
git clone https://github.com/Yyccc123/local-file-card.git "$HOME/.gemini/config/plugins/local-file-card"
python3 -m pip install -r "$HOME/.gemini/config/plugins/local-file-card/requirements.txt"
```

> **macOS 提示**：若本机仅有 `python3` 而无 `python` 命令，请将对应配置中的 `"command": "python"` 改为 `"python3"`。

### 2. 各客户端快速接入

- **Antigravity**：克隆到 `~/.gemini/config/plugins/local-file-card` 后，在 Plugins Manager 中启用/重载即可。
- **Claude Code（原生插件）**：仓库根目录已内置 `.claude-plugin/plugin.json` 与 `.mcp.json`，直接将该目录作为 Claude Code 插件加载，或运行：
  ```bash
  claude mcp add local-file-card -- python -X utf8 /ABS/PATH/TO/local-file-card/server.py
  ```
- **Claude Desktop**：参考 [configs/claude_desktop_config.json](configs/claude_desktop_config.json) 合并到你的 `claude_desktop_config.json`。
- **OpenAI Codex（CLI / App）**：参考 [configs/codex_config.toml](configs/codex_config.toml) 加入 `~/.codex/config.toml`，或运行：
  ```bash
  codex mcp add local-file-card -- python -X utf8 /ABS/PATH/TO/local-file-card/server.py
  ```
- **Cursor**：参考 [configs/cursor_mcp.json](configs/cursor_mcp.json) 合并到 `~/.cursor/mcp.json`。
- **VS Code / GitHub Copilot**：参考 [configs/vscode_mcp.json](configs/vscode_mcp.json) 合并到工作区 `.vscode/mcp.json`。
- **Cherry Studio / Trae / Cline / Roo Code**：直接复制 [configs/cursor_mcp.json](configs/cursor_mcp.json) 中的标准 `mcpServers` JSON 导入，将 `/ABS/PATH/TO/local-file-card/server.py` 替换为本机实际路径即可。

## 目录结构

| 文件 / 目录 | 说明 |
| --- | --- |
| `plugin.json` / `mcp_config.json` | Antigravity 原生插件清单与启动配置 |
| `.claude-plugin/plugin.json` / `.mcp.json` | Claude Code 原生插件清单与启动配置 |
| `configs/` | Claude Desktop、Codex、Cursor、VS Code、Cherry Studio 等客户端配置模板 |
| `server.py` | FastMCP stdio 服务端、Windows/macOS 跨平台实现与安全防护 |
| `ui/card.html` | 打包好的 MCP App 内嵌卡片前端 UI |
| `rules/AGENTS.md` | Agent 交付规则 |
| `tests/test_server.py` | 跨平台单元测试与安全用例 |
| `.github/workflows/ci.yml` | Windows + macOS 双平台定时 CI 与安全检查 |
| `assets/logo.svg` / `assets/preview.png` | 插件图标与交互效果示意图 |

## 版本维护与兼容性

- 仓库已启用 **GitHub Actions 双平台 CI**（`windows-latest` + `macos-latest`），每次提交及每周定时自动验证 Python `mcp` 依赖、多客户端配置格式与安全测试用例。
- 随 Antigravity、Claude Code、Codex 及 MCP Apps 规范演进持续同步维护。

## 更新日志

### v1.3.1
- 修复 Windows 下复制到微信后 **右键「粘贴」变成纯文本 `[文件：xxx]`**（而 `Ctrl+V` 正常）的剪贴板格式兼容问题：改用 Windows 原生 Shell `SHCreateDataObject` + `OleSetClipboard` + `OleFlushClipboard`，完整写入与资源管理器 `Ctrl+C` 一致的 `DataObject`、`Shell IDList Array`、`CF_HDROP`、`FileNameW` 等全套格式（同时保留 `CF_HDROP` 回退）。

### v1.3.0
- 新增 **Claude Code 原生插件支持**（`.claude-plugin/plugin.json` + `.mcp.json`）。
- 新增 **OpenAI Codex**、**Claude Desktop**、**Cursor**、**VS Code / GitHub Copilot** 以及 **Cherry Studio / Trae / Cline** 等多客户端配置模板（`configs/`）与完整支持矩阵文档。
- 扩展单元测试覆盖全部插件清单与配置模板校验。

### v1.2.0
- 新增 **macOS 完整兼容**：支持 `open` 默认打开、Finder 前台定位（`open -R` + `Finder activate`）、原生 `NSPasteboard` 单/多文件本体复制以及 `pbcopy` 路径复制。
- 全面**安全加固**：拦截 UNC 网络路径与非本地 URI、禁止直接执行高危脚本/可执行文件（防符号链接绕过）、消除命令行拼接风险、支持 `LOCAL_FILE_CARD_ALLOWED_ROOTS` 目录白名单。
- 新增 `tests/test_server.py` 单元测试与 Windows/macOS 双平台 GitHub Actions CI。

### v1.1.0
- 修复 Windows 下点击 **「在文件夹中打开」** 或打开文件夹时资源管理器停留在后台、仅任务栏闪烁的问题，现自动切至前台。
- `mcp_config.json` 改为通用 `python` 启动命令，移除硬编码路径与示例敏感信息，补充中文 `README.md` 与示意图。

### v1.0.0
- 初始版本，支持 `show_files` 卡片渲染、默认打开、资源管理器定位、单文件/批量文件本体复制与路径复制。
