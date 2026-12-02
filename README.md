# 本地文件卡片（Local File Card）

一款运行在 Windows 上的 Antigravity **MCP App** 插件：在对话中直接内嵌交互式本地文件 / 文件夹卡片，支持一键默认打开、资源管理器前台定位以及直接复制文件本体（`Ctrl+V` 粘贴到微信/企业微信/文件夹）。

![Local File Card 交互示意图](assets/preview.png)

## 核心功能

- **对话内嵌文件卡片**：直观展示文件类型图标、文件名、文件大小 / 文件夹项数与所在目录路径。
- **一键默认打开**：点击 **「打开」** 用系统默认应用打开文件；点击文件夹卡片的「打开」时，自动打开目录并将资源管理器切换至前台。
- **在文件夹中打开（自动切到前台）**：点击右侧下拉箭头 **「▾」→「在文件夹中打开」**，通过 `SHOpenFolderAndSelectItems` 打开所在目录并精准选中目标文件，同时强制将资源管理器窗口拉到前台显示（彻底解决 Windows 下只在任务栏橙色闪烁、不切换界面的问题，兼容 Windows 11 多标签页与「桌面 / 下载 / 文档」等本地化目录）。
- **直接复制文件本体（`CF_HDROP`）**：右键卡片或点击多文件顶栏 **「复制全部文件」**，直接把文件本体写入 Windows 剪贴板，支持直接 `Ctrl+V` 粘贴发送到微信、企业微信、钉钉或粘贴到任意文件夹。
- **复制绝对路径**：在下拉或右键菜单中一键复制完整 Windows 路径文本。

## 运行环境

- Windows 10 / 11
- Python 3.10+（已加入系统 `PATH`，终端可直接运行 `python`）
- Python `mcp` 依赖包（`pip install -r requirements.txt`）

## 安装与启用

1. 安装 Python 依赖：
   ```powershell
   pip install -r requirements.txt
   ```
2. 克隆本仓库到 Antigravity 插件目录：
   ```powershell
   git clone https://github.com/Yyccc123/local-file-card.git "$env:USERPROFILE\.gemini\config\plugins\local-file-card"
   ```
3. 在 Antigravity 的 Plugins Manager 中重新加载或重启 Antigravity，确认 **本地文件卡片（`local-file-card`）** 已启用即可。

> 如果本机 `python` 不在系统 `PATH` 中，可将 `mcp_config.json` 中的 `"command": "python"` 修改为你的 `python.exe` 绝对路径。

## 目录结构

| 文件 / 目录 | 说明 |
| --- | --- |
| `plugin.json` | Antigravity 插件清单与快捷提示词 |
| `mcp_config.json` | MCP Server 启动配置 |
| `server.py` | FastMCP stdio 服务端、Win32 `CF_HDROP` 剪贴板与资源管理器前台激活逻辑 |
| `ui/card.html` | 打包好的 MCP App 内嵌卡片前端 UI |
| `rules/AGENTS.md` | Agent 交付规则（Windows 上交付本地文件时优先调用卡片） |
| `assets/logo.svg` | 插件图标 |
| `assets/preview.png` | 卡片交互效果示意图 |

## 更新日志

### v1.1.0
- 修复点击 **「在文件夹中打开」** 或打开文件夹时资源管理器停留在后台、仅任务栏闪烁的问题，现会自动恢复并切换至前台。
- 将 `mcp_config.json` 改为通用 `python` 启动命令，移除本机硬编码路径与示例敏感信息。
- 补充中文 `README.md` 与交互示意图。

### v1.0.0
- 初始版本，支持 `show_files` 卡片渲染、默认打开、资源管理器定位、单文件/批量 `CF_HDROP` 复制与路径复制。
