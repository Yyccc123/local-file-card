from __future__ import annotations

import ctypes
from ctypes import wintypes
import datetime
import os
from pathlib import Path
import struct
import subprocess
import time
from typing import Any
from urllib.parse import unquote, urlparse

from mcp import types
from mcp.server.fastmcp import FastMCP

APP_URI = "ui://local-file-card/card.html"
PLUGIN_ROOT = Path(__file__).resolve().parent
CARD_HTML_PATH = Path(os.environ.get("LOCAL_FILE_CARD_HTML", str(PLUGIN_ROOT / "ui" / "card.html")))

mcp = FastMCP("local-file-card")

# ---- Win32 Clipboard & Shell helpers (64-bit safe) ----

CF_UNICODETEXT = 13
CF_HDROP = 15
GMEM_MOVEABLE = 0x0002
GMEM_ZEROINIT = 0x0040
GHND = GMEM_MOVEABLE | GMEM_ZEROINIT
DROPEFFECT_COPY = 1

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_shell32 = ctypes.WinDLL("shell32", use_last_error=True)
_ole32 = ctypes.WinDLL("ole32", use_last_error=True)

_kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
_kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
_kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
_kernel32.GlobalLock.restype = ctypes.c_void_p
_kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
_kernel32.GlobalUnlock.restype = wintypes.BOOL
_kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]
_kernel32.GlobalFree.restype = wintypes.HGLOBAL

_user32.OpenClipboard.argtypes = [wintypes.HWND]
_user32.OpenClipboard.restype = wintypes.BOOL
_user32.EmptyClipboard.argtypes = []
_user32.EmptyClipboard.restype = wintypes.BOOL
_user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
_user32.SetClipboardData.restype = wintypes.HANDLE
_user32.CloseClipboard.argtypes = []
_user32.CloseClipboard.restype = wintypes.BOOL
_user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
_user32.RegisterClipboardFormatW.restype = wintypes.UINT

_ole32.CoInitialize.argtypes = [ctypes.c_void_p]
_ole32.CoInitialize.restype = ctypes.c_long
_ole32.CoUninitialize.argtypes = []
_ole32.CoUninitialize.restype = None

_shell32.ILCreateFromPathW.argtypes = [wintypes.LPCWSTR]
_shell32.ILCreateFromPathW.restype = ctypes.c_void_p
_shell32.ILFree.argtypes = [ctypes.c_void_p]
_shell32.ILFree.restype = None
_shell32.SHOpenFolderAndSelectItems.argtypes = [
    ctypes.c_void_p,
    wintypes.UINT,
    ctypes.c_void_p,
    wintypes.DWORD,
]
_shell32.SHOpenFolderAndSelectItems.restype = ctypes.c_long

SW_SHOW = 5
SW_RESTORE = 9
ASFW_ANY = 0xFFFFFFFF
HWND_TOPMOST = ctypes.c_void_p(-1)
HWND_NOTOPMOST = ctypes.c_void_p(-2)
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_SHOWWINDOW = 0x0040
VK_MENU = 0x12
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002

_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

_kernel32.GetCurrentThreadId.argtypes = []
_kernel32.GetCurrentThreadId.restype = wintypes.DWORD

_user32.EnumWindows.argtypes = [_WNDENUMPROC, wintypes.LPARAM]
_user32.EnumWindows.restype = wintypes.BOOL
_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.IsWindowVisible.restype = wintypes.BOOL
_user32.IsIconic.argtypes = [wintypes.HWND]
_user32.IsIconic.restype = wintypes.BOOL
_user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetClassNameW.restype = ctypes.c_int
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowTextW.restype = ctypes.c_int
_user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
_user32.GetWindowTextLengthW.restype = ctypes.c_int
_user32.GetForegroundWindow.argtypes = []
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD
_user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
_user32.AttachThreadInput.restype = wintypes.BOOL
_user32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
_user32.AllowSetForegroundWindow.restype = wintypes.BOOL
_user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.ShowWindow.restype = wintypes.BOOL
_user32.BringWindowToTop.argtypes = [wintypes.HWND]
_user32.BringWindowToTop.restype = wintypes.BOOL
_user32.SetForegroundWindow.argtypes = [wintypes.HWND]
_user32.SetForegroundWindow.restype = wintypes.BOOL
_user32.SetWindowPos.argtypes = [
    wintypes.HWND,
    wintypes.HWND,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]
_user32.SetWindowPos.restype = wintypes.BOOL
_user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
_user32.keybd_event.restype = None


def _alloc_global_bytes(data: bytes) -> int:
    hmem = _kernel32.GlobalAlloc(GHND, len(data))
    if not hmem:
        raise OSError(ctypes.get_last_error(), "GlobalAlloc failed")
    ptr = _kernel32.GlobalLock(hmem)
    if not ptr:
        _kernel32.GlobalFree(hmem)
        raise OSError(ctypes.get_last_error(), "GlobalLock failed")
    try:
        ctypes.memmove(ptr, data, len(data))
    finally:
        _kernel32.GlobalUnlock(hmem)
    return hmem


def _open_clipboard_retry() -> None:
    for _ in range(15):
        if _user32.OpenClipboard(None):
            return
        time.sleep(0.025)
    raise OSError(ctypes.get_last_error(), "Could not open Windows clipboard")


def _clipboard_set_files(paths: list[str]) -> None:
    # DROPFILES struct: DWORD pFiles; POINT pt (LONG x, LONG y); BOOL fNC; BOOL fWide;
    header = struct.pack("<Iiiii", 20, 0, 0, 0, 1)
    body = ("\0".join(paths) + "\0\0").encode("utf-16le")
    hdrop = _alloc_global_bytes(header + body)

    cf_drop_effect = _user32.RegisterClipboardFormatW("Preferred DropEffect")
    heffect = _alloc_global_bytes(struct.pack("<I", DROPEFFECT_COPY)) if cf_drop_effect else None

    _open_clipboard_retry()
    hdrop_owned_by_os = False
    heffect_owned_by_os = False
    try:
        if not _user32.EmptyClipboard():
            raise OSError(ctypes.get_last_error(), "EmptyClipboard failed")
        if not _user32.SetClipboardData(CF_HDROP, hdrop):
            raise OSError(ctypes.get_last_error(), "SetClipboardData(CF_HDROP) failed")
        hdrop_owned_by_os = True
        if cf_drop_effect and heffect:
            if _user32.SetClipboardData(cf_drop_effect, heffect):
                heffect_owned_by_os = True
    finally:
        _user32.CloseClipboard()
        if not hdrop_owned_by_os:
            _kernel32.GlobalFree(hdrop)
        if heffect and not heffect_owned_by_os:
            _kernel32.GlobalFree(heffect)


def _clipboard_set_text(text: str) -> None:
    data = (text + "\0").encode("utf-16le")
    hmem = _alloc_global_bytes(data)
    _open_clipboard_retry()
    owned = False
    try:
        if not _user32.EmptyClipboard():
            raise OSError(ctypes.get_last_error(), "EmptyClipboard failed")
        if not _user32.SetClipboardData(CF_UNICODETEXT, hmem):
            raise OSError(ctypes.get_last_error(), "SetClipboardData(CF_UNICODETEXT) failed")
        owned = True
    finally:
        _user32.CloseClipboard()
        if not owned:
            _kernel32.GlobalFree(hmem)


def _list_explorer_windows() -> list[tuple[int, str]]:
    """Return visible File Explorer (CabinetWClass) windows in top-to-bottom Z-order."""
    results: list[tuple[int, str]] = []
    class_buf = ctypes.create_unicode_buffer(64)

    @_WNDENUMPROC
    def _cb(hwnd: int, _lparam: int) -> bool:
        if not _user32.IsWindowVisible(hwnd):
            return True
        if _user32.GetClassNameW(hwnd, class_buf, 64) and class_buf.value == "CabinetWClass":
            length = _user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                title_buf = ctypes.create_unicode_buffer(length + 1)
                _user32.GetWindowTextW(hwnd, title_buf, length + 1)
                title = title_buf.value
            else:
                title = ""
            results.append((hwnd, title))
        return True

    _user32.EnumWindows(_cb, 0)
    return results


def _force_foreground_window(hwnd: int) -> bool:
    """Reliably restore and bring a window to the foreground from a background process."""
    if not hwnd:
        return False

    if _user32.IsIconic(hwnd):
        _user32.ShowWindow(hwnd, SW_RESTORE)
    else:
        _user32.ShowWindow(hwnd, SW_SHOW)

    if _user32.GetForegroundWindow() == hwnd:
        return True

    _user32.AllowSetForegroundWindow(ASFW_ANY)

    fg_hwnd = _user32.GetForegroundWindow()
    fg_tid = _user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
    target_tid = _user32.GetWindowThreadProcessId(hwnd, None)
    cur_tid = _kernel32.GetCurrentThreadId()

    attached_fg = bool(fg_tid and fg_tid != cur_tid and _user32.AttachThreadInput(cur_tid, fg_tid, True))
    attached_target = bool(
        target_tid
        and target_tid != cur_tid
        and target_tid != fg_tid
        and _user32.AttachThreadInput(cur_tid, target_tid, True)
    )
    try:
        _user32.BringWindowToTop(hwnd)
        _user32.SetForegroundWindow(hwnd)
    finally:
        if attached_target:
            _user32.AttachThreadInput(cur_tid, target_tid, False)
        if attached_fg:
            _user32.AttachThreadInput(cur_tid, fg_tid, False)

    if _user32.GetForegroundWindow() == hwnd:
        return True

    # Fallback when Windows foreground lock still blocks SetForegroundWindow
    _user32.keybd_event(VK_MENU, 0, KEYEVENTF_EXTENDEDKEY, 0)
    try:
        _user32.BringWindowToTop(hwnd)
        _user32.SetForegroundWindow(hwnd)
    finally:
        _user32.keybd_event(VK_MENU, 0, KEYEVENTF_EXTENDEDKEY | KEYEVENTF_KEYUP, 0)

    if _user32.GetForegroundWindow() != hwnd:
        flags = SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW
        _user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, flags)
        _user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, flags)
        _user32.SetForegroundWindow(hwnd)

    return _user32.GetForegroundWindow() == hwnd


def _activate_explorer_for_folder(
    folder_path: str,
    before_map: dict[int, str],
    timeout: float = 0.8,
) -> None:
    p = Path(folder_path)
    folder_name = p.name.lower()
    drive_token = f"({p.drive.lower()})" if not folder_name and p.drive else ""

    def _title_matches(title: str) -> bool:
        t = title.lower()
        if folder_name:
            return folder_name in t
        if drive_token:
            return drive_token in t
        return False

    deadline = time.monotonic() + timeout
    target_hwnd: int | None = None
    last_windows: list[tuple[int, str]] = []

    while True:
        windows = _list_explorer_windows()
        last_windows = windows
        # Priority 1: newly created Explorer window
        for hwnd, _title in windows:
            if hwnd not in before_map:
                target_hwnd = hwnd
                break
        # Priority 2: existing Explorer window whose title changed (e.g. new tab / navigation, incl. localized folders)
        if target_hwnd is None:
            for hwnd, title in windows:
                if title != before_map.get(hwnd):
                    target_hwnd = hwnd
                    break
        # Priority 3: existing Explorer window already showing the target folder
        if target_hwnd is None:
            for hwnd, title in windows:
                if _title_matches(title):
                    target_hwnd = hwnd
                    break
        if target_hwnd is not None or time.monotonic() >= deadline:
            break
        time.sleep(0.05)

    if target_hwnd is None and last_windows:
        target_hwnd = last_windows[0][0]
    if target_hwnd:
        _force_foreground_window(target_hwnd)


def _reveal_in_explorer_win(abs_path: str) -> None:
    before_map = dict(_list_explorer_windows())
    p = Path(abs_path)
    parent_dir = str(p.parent) if p.parent != p else abs_path

    # Prefer SHOpenFolderAndSelectItems (reuses existing Explorer window & avoids quoting bugs)
    hr_init = _ole32.CoInitialize(None)
    pidl = None
    opened = False
    try:
        pidl = _shell32.ILCreateFromPathW(abs_path)
        if pidl:
            hr = _shell32.SHOpenFolderAndSelectItems(pidl, 0, None, 0)
            if hr == 0:
                opened = True
    finally:
        if pidl:
            _shell32.ILFree(pidl)
        if hr_init in (0, 1):
            _ole32.CoUninitialize()

    if not opened:
        # Fallback: explorer.exe /select,"<path>"
        subprocess.Popen(f'explorer.exe /select,"{abs_path}"')

    _activate_explorer_for_folder(parent_dir, before_map)


def _normalize_path(raw: str) -> str:
    s = raw.strip().strip('"').strip("'")
    if s.lower().startswith("file://"):
        parsed = urlparse(s)
        p = unquote(parsed.path)
        if len(p) >= 3 and p[0] == "/" and p[2] == ":":
            p = p[1:]
        s = p
    return os.path.abspath(os.path.normpath(s))


def _format_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    for unit in ("KB", "MB", "GB", "TB"):
        num_bytes /= 1024.0  # type: ignore[assignment]
        if num_bytes < 1024.0 or unit == "TB":
            return f"{num_bytes:.1f} {unit}" if num_bytes < 100 else f"{num_bytes:.0f} {unit}"
    return f"{num_bytes:.1f} TB"


def _describe_path(raw: str) -> dict[str, Any]:
    abs_path = _normalize_path(raw)
    p = Path(abs_path)
    exists = p.exists()
    is_dir = p.is_dir() if exists else False
    name = p.name or abs_path
    parent = str(p.parent) if p.parent != p else ""
    ext = "folder" if is_dir else p.suffix.lower().lstrip(".")

    size_bytes: int | None = None
    size_text = "文件不存在"
    mtime = ""
    if exists:
        try:
            st = p.stat()
            mtime = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
            if is_dir:
                try:
                    count = sum(1 for _ in p.iterdir())
                    size_text = f"文件夹 · {count} 项"
                except OSError:
                    size_text = "文件夹"
            else:
                size_bytes = st.st_size
                size_text = _format_size(st.st_size)
        except OSError:
            size_text = "文件夹" if is_dir else ""

    try:
        file_uri = p.as_uri()
    except ValueError:
        file_uri = ""

    return {
        "path": abs_path,
        "fileUri": file_uri,
        "name": name,
        "dir": parent,
        "ext": ext,
        "isDir": is_dir,
        "exists": exists,
        "sizeBytes": size_bytes,
        "sizeText": size_text,
        "mtime": mtime,
    }


# ---- MCP Resource & Tools ----

INLINE_META = {"ui": {"resourceUri": APP_URI}}
APP_ONLY_META = {"ui": {"visibility": ["app"]}}
SAFE_READ_ANNOTATIONS = types.ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)


@mcp.resource(
    APP_URI,
    name="Local File Card",
    description="Interactive inline card for local Windows files and folders.",
    mime_type="text/html;profile=mcp-app",
    meta={"ui": {"prefersBorder": False}},
)
def get_card_html() -> str:
    return CARD_HTML_PATH.read_text(encoding="utf-8")


@mcp.tool(
    name="show_files",
    title="显示本地文件卡片",
    description=(
        "在对话中内嵌显示一个或多个本地文件/文件夹的交互式卡片：点击「打开」用系统默认应用打开，"
        "点击下拉箭头可在 Windows 资源管理器中定位打开，右键可直接复制文件本体（CF_HDROP，支持直接 Ctrl+V 粘贴到微信/文件夹）。"
    ),
    annotations=SAFE_READ_ANNOTATIONS,
    meta=INLINE_META,
)
def show_files(paths: list[str], title: str = "") -> types.CallToolResult:
    items = [_describe_path(p) for p in paths if isinstance(p, str) and p.strip()]
    lines = []
    if title:
        lines.append(title)
    for it in items:
        status = it["sizeText"] if it["exists"] else "不存在"
        lines.append(f"- {it['name']} ({status}): {it['path']}")
    plain = "\n".join(lines) if lines else "未提供文件路径。"
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=plain)],
        structuredContent={"title": title, "files": items},
    )


@mcp.tool(
    name="open_default",
    title="用默认应用打开",
    description="使用 Windows 默认应用打开指定文件或文件夹。",
    annotations=SAFE_READ_ANNOTATIONS,
    meta=APP_ONLY_META,
)
def open_default(path: str) -> types.CallToolResult:
    abs_path = _normalize_path(path)
    if not os.path.exists(abs_path):
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"找不到路径：{abs_path}")],
            structuredContent={"ok": False, "error": f"找不到路径：{abs_path}"},
            isError=True,
        )
    try:
        is_dir = os.path.isdir(abs_path)
        before_map = dict(_list_explorer_windows()) if is_dir else {}
        os.startfile(abs_path)
        if is_dir:
            _activate_explorer_for_folder(abs_path, before_map)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"已用默认应用打开：{abs_path}")],
            structuredContent={"ok": True, "path": abs_path},
        )
    except OSError as exc:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"打开失败：{exc}")],
            structuredContent={"ok": False, "error": str(exc)},
            isError=True,
        )


@mcp.tool(
    name="reveal_in_explorer",
    title="在文件夹中打开",
    description="在 Windows 文件资源管理器中打开并定位选中该文件或文件夹。",
    annotations=SAFE_READ_ANNOTATIONS,
    meta=APP_ONLY_META,
)
def reveal_in_explorer(path: str) -> types.CallToolResult:
    abs_path = _normalize_path(path)
    if not os.path.exists(abs_path):
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"找不到路径：{abs_path}")],
            structuredContent={"ok": False, "error": f"找不到路径：{abs_path}"},
            isError=True,
        )
    try:
        _reveal_in_explorer_win(abs_path)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"已在文件夹中定位：{abs_path}")],
            structuredContent={"ok": True, "path": abs_path},
        )
    except OSError as exc:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"定位失败：{exc}")],
            structuredContent={"ok": False, "error": str(exc)},
            isError=True,
        )


@mcp.tool(
    name="copy_file",
    title="复制文件本体",
    description="将指定文件本体写入 Windows 剪贴板（CF_HDROP），可直接 Ctrl+V 粘贴到微信、资源管理器等应用。",
    annotations=SAFE_READ_ANNOTATIONS,
    meta=APP_ONLY_META,
)
def copy_file(path: str) -> types.CallToolResult:
    abs_path = _normalize_path(path)
    if not os.path.exists(abs_path):
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"找不到路径：{abs_path}")],
            structuredContent={"ok": False, "error": f"找不到路径：{abs_path}"},
            isError=True,
        )
    try:
        _clipboard_set_files([abs_path])
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"已复制文件本体：{abs_path}")],
            structuredContent={"ok": True, "paths": [abs_path]},
        )
    except OSError as exc:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"复制文件失败：{exc}")],
            structuredContent={"ok": False, "error": str(exc)},
            isError=True,
        )


@mcp.tool(
    name="copy_files",
    title="批量复制文件本体",
    description="将多个文件本体一并写入 Windows 剪贴板（CF_HDROP），可直接 Ctrl+V 批量粘贴发送。",
    annotations=SAFE_READ_ANNOTATIONS,
    meta=APP_ONLY_META,
)
def copy_files(paths: list[str]) -> types.CallToolResult:
    valid = []
    missing = []
    for raw in paths:
        abs_path = _normalize_path(raw)
        if os.path.exists(abs_path):
            valid.append(abs_path)
        else:
            missing.append(abs_path)
    if not valid:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text="没有可复制的有效文件。")],
            structuredContent={"ok": False, "error": "没有可复制的有效文件"},
            isError=True,
        )
    try:
        _clipboard_set_files(valid)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"已复制 {len(valid)} 个文件本体")],
            structuredContent={"ok": True, "paths": valid, "missing": missing},
        )
    except OSError as exc:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"复制文件失败：{exc}")],
            structuredContent={"ok": False, "error": str(exc)},
            isError=True,
        )


@mcp.tool(
    name="copy_path",
    title="复制绝对路径",
    description="将文件的 Windows 绝对路径文本写入剪贴板。",
    annotations=SAFE_READ_ANNOTATIONS,
    meta=APP_ONLY_META,
)
def copy_path(path: str) -> types.CallToolResult:
    abs_path = _normalize_path(path)
    try:
        _clipboard_set_text(abs_path)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"已复制路径：{abs_path}")],
            structuredContent={"ok": True, "path": abs_path},
        )
    except OSError as exc:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"复制路径失败：{exc}")],
            structuredContent={"ok": False, "error": str(exc)},
            isError=True,
        )


if __name__ == "__main__":
    mcp.run(transport="stdio")
