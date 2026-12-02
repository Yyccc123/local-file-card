# Local File Card (`local-file-card`)

An interactive **MCP App** plugin for Antigravity on Windows that renders inline local file & folder cards directly inside the chat conversation.

## Features

- **Inline Interactive File Cards**: Displays file icon, name, size / item count, and directory path directly in chat.
- **One-Click Default Open**: Click **「打开」** to open files with the Windows default application, or open folders directly in File Explorer (automatically brought to the foreground).
- **Reveal in Explorer (Foreground Focus)**: Click the dropdown arrow **「▾」 →「在文件夹中打开」** to open the parent folder, select the target file via `SHOpenFolderAndSelectItems`, and **automatically switch File Explorer to the foreground** (solving the Windows background taskbar-flash issue).
- **Direct File Clipboard Copy (`CF_HDROP`)**: Right-click any card — or click **「复制全部文件」** for multi-file cards — to copy the actual file objects to the Windows clipboard, ready to `Ctrl+V` paste directly into WeChat, WeCom, Slack, or File Explorer.
- **Copy Absolute Path**: Quickly copy the full Windows path text from the card menu.

## Requirements

- Windows 10 / 11
- Python 3.10+ (available in `PATH` as `python`)
- `mcp` Python package (`pip install -r requirements.txt`)

## Installation (Antigravity Plugin)

1. Install the Python dependency:
   ```powershell
   pip install -r requirements.txt
   ```
2. Copy or clone this repository into your Antigravity plugins directory:
   ```powershell
   git clone https://github.com/Yyccc123/local-file-card.git "$env:USERPROFILE\.gemini\config\plugins\local-file-card"
   ```
3. Reload / restart Antigravity and ensure the **本地文件卡片 (`local-file-card`)** plugin is enabled.

> If `python` is not in your system `PATH`, update `"command"` in `mcp_config.json` to your full `python.exe` path.

## Structure

- `plugin.json` — Antigravity plugin manifest
- `mcp_config.json` — MCP server launch configuration
- `server.py` — FastMCP stdio server & Win32 clipboard / Explorer foreground activation helpers
- `ui/card.html` — Bundled MCP App inline card UI
- `rules/AGENTS.md` — Agent delivery rule for preferring file cards on Windows
- `assets/logo.svg` — Plugin icon

## Changelog

### v1.1.0
- Fixed File Explorer staying in the background / flashing in the taskbar when clicking **「在文件夹中打开」** or opening a folder; Explorer is now restored and switched directly to the foreground.
- Switched `mcp_config.json` to use `python` from `PATH` for portability.

### v1.0.0
- Initial release with `show_files`, default open, Explorer reveal, `CF_HDROP` single/batch file copy, and path copy.
