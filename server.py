from __future__ import annotations

import datetime
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import threading
import time
from typing import Any
from urllib.parse import unquote, urlparse

from mcp import types

try:
    from mcp.server.mcpserver import MCPServer as _MCPServer
except ImportError:
    from mcp.server.fastmcp import FastMCP as _MCPServer

APP_URI = "ui://local-file-card/card.html"
PLUGIN_ROOT = Path(__file__).resolve().parent
CARD_HTML_PATH = Path(os.environ.get("LOCAL_FILE_CARD_HTML", str(PLUGIN_ROOT / "ui" / "card.html")))

IS_WINDOWS = sys.platform == "win32"
IS_MACOS = sys.platform == "darwin"

MAX_BATCH_FILES = 100

# Dangerous executable/script extensions blocked from direct execution via open_default
# unless LOCAL_FILE_CARD_ALLOW_EXECUTABLES=1 is explicitly set.
_BLOCKED_OPEN_EXTS: frozenset[str] = frozenset(
    {
        # Windows executables, scripts, installers & shortcuts
        ".exe",
        ".com",
        ".bat",
        ".cmd",
        ".ps1",
        ".psm1",
        ".psd1",
        ".vbs",
        ".vbe",
        ".js",
        ".jse",
        ".wsf",
        ".wsh",
        ".msi",
        ".msp",
        ".mst",
        ".scr",
        ".pif",
        ".hta",
        ".cpl",
        ".reg",
        ".inf",
        ".lnk",
        ".url",
        ".jar",
        # macOS / POSIX executables, scripts & packages
        ".sh",
        ".bash",
        ".zsh",
        ".command",
        ".tool",
        ".app",
        ".pkg",
        ".mpkg",
        ".dmg",
        ".workflow",
        ".scpt",
        ".scptd",
        ".applescript",
        ".action",
        ".terminal",
    }
)

_URI_SCHEME_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*):")

mcp = _MCPServer("local-file-card")


class SecurityError(ValueError):
    """Raised when a requested path or action violates local-file-card security policy."""


# ---- Security & Path Validation ----


def _get_allowed_roots() -> list[Path]:
    raw = os.environ.get("LOCAL_FILE_CARD_ALLOWED_ROOTS", "").strip()
    if not raw:
        return []
    sep = ";" if IS_WINDOWS else ":"
    roots: list[Path] = []
    for part in raw.split(sep):
        part = part.strip().strip('"').strip("'")
        if part:
            roots.append(Path(os.path.realpath(os.path.abspath(part))))
    return roots


def _is_unc_or_network_path(path_str: str) -> bool:
    s = path_str.strip()
    if s.startswith("\\\\") or s.startswith("//"):
        return True
    upper = s.upper()
    if upper.startswith("\\\\?\\UNC\\") or upper.startswith("//?/UNC/"):
        return True
    return False


def _normalize_path(raw: str) -> str:
    if not isinstance(raw, str):
        raise SecurityError("路径必须为字符串。")
    s = raw.strip().strip('"').strip("'")
    if not s:
        raise SecurityError("路径不能为空。")
    if any(ord(ch) < 32 for ch in s):
        raise SecurityError("路径包含非法控制字符。")

    # Check URI schemes (allow only file:// or Windows drive letters like C:\)
    scheme_match = _URI_SCHEME_RE.match(s)
    if scheme_match:
        scheme = scheme_match.group(1).lower()
        is_win_drive = len(scheme) == 1 and (len(s) == 2 or s[2] in ("\\", "/"))
        if scheme == "file":
            parsed = urlparse(s)
            if parsed.netloc and parsed.netloc.lower() not in ("", "localhost"):
                raise SecurityError("出于安全原因，禁止访问远程主机 file:// 路径。")
            p = unquote(parsed.path)
            if len(p) >= 3 and p[0] == "/" and p[2] == ":":
                p = p[1:]
            s = p
        elif not is_win_drive:
            raise SecurityError(f"出于安全原因，不支持的 URI 协议：{scheme}:")

    if _is_unc_or_network_path(s):
        raise SecurityError("出于安全原因，禁止访问 UNC / 网络共享路径。")

    abs_path = os.path.abspath(os.path.normpath(os.path.expanduser(s)))
    if _is_unc_or_network_path(abs_path):
        raise SecurityError("出于安全原因，禁止访问 UNC / 网络共享路径。")

    allowed_roots = _get_allowed_roots()
    if allowed_roots:
        real_target = Path(os.path.realpath(abs_path))
        if not any(real_target == r or r in real_target.parents for r in allowed_roots):
            raise SecurityError("路径不在允许访问的根目录范围内（LOCAL_FILE_CARD_ALLOWED_ROOTS）。")

    return abs_path


def _check_safe_to_open(abs_path: str) -> None:
    real_path = os.path.realpath(abs_path)
    if _is_unc_or_network_path(real_path):
        raise SecurityError("目标符号链接指向网络共享路径，已阻止打开。")

    if os.environ.get("LOCAL_FILE_CARD_ALLOW_EXECUTABLES", "").strip() == "1":
        return

    # Check both the requested path and resolved realpath (blocks symlink-to-exe & macOS .app bundles)
    for candidate in (abs_path, real_path):
        ext = Path(candidate).suffix.lower()
        if ext in _BLOCKED_OPEN_EXTS:
            raise SecurityError(
                f"出于安全原因，禁止直接执行可执行/脚本类文件（{ext}）。请改用「在文件夹中打开」查看。"
            )


# ---- Windows Platform Implementation (64-bit safe Win32) ----

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    CF_UNICODETEXT = 13
    CF_HDROP = 15
    GMEM_MOVEABLE = 0x0002
    GMEM_ZEROINIT = 0x0040
    GHND = GMEM_MOVEABLE | GMEM_ZEROINIT
    DROPEFFECT_COPY = 1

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
    _kernel32.GetCurrentThreadId.argtypes = []
    _kernel32.GetCurrentThreadId.restype = wintypes.DWORD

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

    _ole32.CoInitialize.argtypes = [ctypes.c_void_p]
    _ole32.CoInitialize.restype = ctypes.c_long
    _ole32.CoUninitialize.argtypes = []
    _ole32.CoUninitialize.restype = None
    _ole32.OleInitialize.argtypes = [ctypes.c_void_p]
    _ole32.OleInitialize.restype = ctypes.c_long
    _ole32.OleUninitialize.argtypes = []
    _ole32.OleUninitialize.restype = None
    _ole32.OleSetClipboard.argtypes = [ctypes.c_void_p]
    _ole32.OleSetClipboard.restype = ctypes.c_long
    _ole32.OleFlushClipboard.argtypes = []
    _ole32.OleFlushClipboard.restype = ctypes.c_long

    class _GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class _FORMATETC(ctypes.Structure):
        _fields_ = [
            ("cfFormat", wintypes.WORD),
            ("ptd", ctypes.c_void_p),
            ("dwAspect", wintypes.DWORD),
            ("lindex", wintypes.LONG),
            ("tymed", wintypes.DWORD),
        ]

    class _STGMEDIUM(ctypes.Structure):
        _fields_ = [
            ("tymed", wintypes.DWORD),
            ("hGlobal", ctypes.c_void_p),
            ("pUnkForRelease", ctypes.c_void_p),
        ]

    DVASPECT_CONTENT = 1
    TYMED_HGLOBAL = 1
    DROPEFFECT_LINK = 4

    _IID_IDataObject = _GUID(
        0x0000010E,
        0x0000,
        0x0000,
        (ctypes.c_ubyte * 8)(0xC0, 0, 0, 0, 0, 0, 0, 0x46),
    )

    _shell32.ILCreateFromPathW.argtypes = [wintypes.LPCWSTR]
    _shell32.ILCreateFromPathW.restype = ctypes.c_void_p
    _shell32.ILFree.argtypes = [ctypes.c_void_p]
    _shell32.ILFree.restype = None
    _shell32.ILFindLastID.argtypes = [ctypes.c_void_p]
    _shell32.ILFindLastID.restype = ctypes.c_void_p
    _shell32.SHCreateDataObject.argtypes = [
        ctypes.c_void_p,
        wintypes.UINT,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_void_p,
        ctypes.POINTER(_GUID),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    _shell32.SHCreateDataObject.restype = ctypes.c_long
    _shell32.SHOpenFolderAndSelectItems.argtypes = [
        ctypes.c_void_p,
        wintypes.UINT,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    _shell32.SHOpenFolderAndSelectItems.restype = ctypes.c_long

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

    def _clipboard_set_files_win_ole_sta(paths: list[str]) -> bool:
        """Execute Shell IDataObject clipboard copy on a clean STA thread."""
        hr_init = _ole32.OleInitialize(None)
        if hr_init not in (0, 1):
            return False

        parent_pidl = None
        item_pidls: list[int] = []
        pdata = ctypes.c_void_p()
        try:
            for p in paths:
                pidl = _shell32.ILCreateFromPathW(p)
                if not pidl:
                    return False
                item_pidls.append(pidl)

            parents = {str(Path(p).parent) for p in paths}
            if len(parents) == 1:
                parent_str = next(iter(parents))
                parent_pidl = _shell32.ILCreateFromPathW(parent_str)
                if not parent_pidl:
                    return False
                child_ptrs = [_shell32.ILFindLastID(pidl) for pidl in item_pidls]
                arr = (ctypes.c_void_p * len(child_ptrs))(*child_ptrs)
                hr = _shell32.SHCreateDataObject(
                    parent_pidl,
                    len(child_ptrs),
                    arr,
                    None,
                    ctypes.byref(_IID_IDataObject),
                    ctypes.byref(pdata),
                )
            else:
                # Multiple folders: use empty Desktop PIDL as root with absolute item PIDLs
                desktop_pidl = (ctypes.c_ubyte * 2)(0, 0)
                arr = (ctypes.c_void_p * len(item_pidls))(*item_pidls)
                hr = _shell32.SHCreateDataObject(
                    ctypes.byref(desktop_pidl),
                    len(item_pidls),
                    arr,
                    None,
                    ctypes.byref(_IID_IDataObject),
                    ctypes.byref(pdata),
                )

            if hr != 0 or not pdata.value:
                return False

            # Attach Preferred DropEffect (DROPEFFECT_COPY | DROPEFFECT_LINK, matching Explorer Ctrl+C)
            # so right-click Paste menus in WeChat, Explorer, and Qt/OLE apps recognize a valid copy.
            cf_drop_effect = _user32.RegisterClipboardFormatW("Preferred DropEffect")
            if cf_drop_effect:
                vtable = ctypes.cast(
                    ctypes.cast(pdata, ctypes.POINTER(ctypes.c_void_p))[0],
                    ctypes.POINTER(ctypes.c_void_p),
                )
                set_data_fn = ctypes.WINFUNCTYPE(
                    ctypes.c_long,
                    ctypes.c_void_p,
                    ctypes.POINTER(_FORMATETC),
                    ctypes.POINTER(_STGMEDIUM),
                    wintypes.BOOL,
                )(vtable[7])
                heffect = _alloc_global_bytes(struct.pack("<I", DROPEFFECT_COPY | DROPEFFECT_LINK))
                fetc = _FORMATETC(cf_drop_effect, None, DVASPECT_CONTENT, -1, TYMED_HGLOBAL)
                stg = _STGMEDIUM(TYMED_HGLOBAL, heffect, None)
                hr_sd = set_data_fn(pdata, ctypes.byref(fetc), ctypes.byref(stg), True)
                if hr_sd != 0:
                    _kernel32.GlobalFree(heffect)

            for _ in range(10):
                hr_set = _ole32.OleSetClipboard(pdata)
                if hr_set == 0:
                    break
                time.sleep(0.025)
            else:
                return False

            for _ in range(10):
                hr_flush = _ole32.OleFlushClipboard()
                if hr_flush == 0:
                    return True
                time.sleep(0.025)
            return False
        finally:
            if pdata.value:
                vtable = ctypes.cast(
                    ctypes.cast(pdata, ctypes.POINTER(ctypes.c_void_p))[0],
                    ctypes.POINTER(ctypes.c_void_p),
                )
                release_fn = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(vtable[2])
                release_fn(pdata)
            for pidl in item_pidls:
                _shell32.ILFree(pidl)
            if parent_pidl:
                _shell32.ILFree(parent_pidl)
            _ole32.OleUninitialize()

    def _clipboard_set_files_win_ole(paths: list[str]) -> bool:
        """Copy files via native Shell IDataObject (identical to Explorer Ctrl+C).

        Runs on a dedicated fresh STA thread so OleInitialize never fails with
        RPC_E_CHANGED_MODE when invoked from MTA/anyio worker threads. Populates
        DataObject, Shell IDList Array, Preferred DropEffect, CF_HDROP, FileNameW,
        FileName, etc., ensuring both Ctrl+V and right-click Paste work everywhere.
        """
        result = [False]

        def _worker() -> None:
            try:
                result[0] = _clipboard_set_files_win_ole_sta(paths)
            except Exception:
                result[0] = False

        t = threading.Thread(target=_worker, daemon=True)
        t.start()
        t.join(timeout=5.0)
        return result[0]

    def _clipboard_set_files_win_hdrop(paths: list[str]) -> None:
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

    def _clipboard_set_files_win(paths: list[str]) -> None:
        if _clipboard_set_files_win_ole(paths):
            return
        _clipboard_set_files_win_hdrop(paths)

    def _clipboard_set_text_win(text: str) -> None:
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
            for hwnd, _title in windows:
                if hwnd not in before_map:
                    target_hwnd = hwnd
                    break
            if target_hwnd is None:
                for hwnd, title in windows:
                    if title != before_map.get(hwnd):
                        target_hwnd = hwnd
                        break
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
            subprocess.Popen(["explorer.exe", f"/select,{abs_path}"])

        _activate_explorer_for_folder(parent_dir, before_map)

    def _open_default_win(abs_path: str) -> None:
        is_dir = os.path.isdir(abs_path)
        before_map = dict(_list_explorer_windows()) if is_dir else {}
        os.startfile(abs_path)
        if is_dir:
            _activate_explorer_for_folder(abs_path, before_map)


# ---- macOS Platform Implementation (Finder + AppKit NSPasteboard) ----

_MACOS_COPY_FILES_JXA = """
ObjC.import('AppKit');
function run(argv) {
  var pb = $.NSPasteboard.generalPasteboard;
  pb.clearContents();
  var urls = $.NSMutableArray.alloc.init;
  for (var i = 0; i < argv.length; i++) {
    urls.addObject($.NSURL.fileURLWithPath(argv[i]));
  }
  if (!pb.writeObjects(urls)) {
    throw new Error('NSPasteboard writeObjects failed');
  }
}
""".strip()


def _open_default_macos(abs_path: str) -> None:
    subprocess.run(["open", "--", abs_path], check=True)


def _reveal_in_finder_macos(abs_path: str) -> None:
    subprocess.run(["open", "-R", "--", abs_path], check=True)
    # Ensure Finder is brought to the foreground cleanly (no path interpolation)
    subprocess.run(
        ["osascript", "-e", 'tell application "Finder" to activate'],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _clipboard_set_files_macos(paths: list[str]) -> None:
    subprocess.run(
        ["osascript", "-l", "JavaScript", "-e", _MACOS_COPY_FILES_JXA, "--", *paths],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )


def _clipboard_set_text_macos(text: str) -> None:
    subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True)


# ---- Cross-Platform Dispatchers ----


def _open_default_os(abs_path: str) -> None:
    if IS_WINDOWS:
        _open_default_win(abs_path)
    elif IS_MACOS:
        _open_default_macos(abs_path)
    else:
        raise OSError(f"暂不支持当前操作系统：{sys.platform}")


def _reveal_in_file_manager_os(abs_path: str) -> None:
    if IS_WINDOWS:
        _reveal_in_explorer_win(abs_path)
    elif IS_MACOS:
        _reveal_in_finder_macos(abs_path)
    else:
        raise OSError(f"暂不支持当前操作系统：{sys.platform}")


def _clipboard_set_files(paths: list[str]) -> None:
    if IS_WINDOWS:
        _clipboard_set_files_win(paths)
    elif IS_MACOS:
        _clipboard_set_files_macos(paths)
    else:
        raise OSError(f"暂不支持当前操作系统：{sys.platform}")


def _clipboard_set_text(text: str) -> None:
    if IS_WINDOWS:
        _clipboard_set_text_win(text)
    elif IS_MACOS:
        _clipboard_set_text_macos(text)
    else:
        raise OSError(f"暂不支持当前操作系统：{sys.platform}")


# ---- Formatting & File Metadata ----


def _format_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    val = float(num_bytes)
    for unit in ("KB", "MB", "GB", "TB"):
        val /= 1024.0
        if val < 1024.0 or unit == "TB":
            return f"{val:.1f} {unit}" if val < 100 else f"{val:.0f} {unit}"
    return f"{val:.1f} TB"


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
    description="Interactive inline card for local Windows and macOS files and folders.",
    mime_type="text/html;profile=mcp-app",
    meta={"ui": {"prefersBorder": False}},
)
def get_card_html() -> str:
    return CARD_HTML_PATH.read_text(encoding="utf-8")


@mcp.tool(
    name="show_files",
    title="显示本地文件卡片",
    description=(
        "在对话中内嵌显示一个或多个本地文件/文件夹的交互式卡片（支持 Windows 与 macOS）。"
        "只要回复中交付、推荐、汇总或顺带提及任何需要用户打开查看的本地文件（尤其是 HTML 看板/总览、PDF、Office、图片、压缩包或目录入口，无论新建还是已有），"
        "都必须调用此工具呈现卡片，避免用户点击 file:/// 链接时在编辑器里误开 HTML 源码。"
        "点击「打开」用系统默认应用打开，点击下拉箭头可在资源管理器 / Finder 中定位并切到前台，"
        "右键可直接复制文件本体（Windows CF_HDROP / macOS NSPasteboard，支持直接 Ctrl+V / Cmd+V 粘贴到微信或文件夹）。"
    ),
    annotations=SAFE_READ_ANNOTATIONS,
    meta=INLINE_META,
)
def show_files(paths: list[str], title: str = "") -> types.CallToolResult:
    raw_items = [p for p in paths if isinstance(p, str) and p.strip()]
    if len(raw_items) > MAX_BATCH_FILES:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"单次最多显示 {MAX_BATCH_FILES} 个文件。")],
            structuredContent={"ok": False, "error": f"单次最多显示 {MAX_BATCH_FILES} 个文件"},
            isError=True,
        )

    items: list[dict[str, Any]] = []
    rejected: list[str] = []
    for p in raw_items:
        try:
            items.append(_describe_path(p))
        except SecurityError as exc:
            rejected.append(str(exc))

    if not items and rejected:
        msg = "；".join(dict.fromkeys(rejected))
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=msg)],
            structuredContent={"ok": False, "error": msg},
            isError=True,
        )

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
    description="使用系统默认应用打开指定文件或文件夹（自动拦截高危可执行脚本）。",
    annotations=SAFE_READ_ANNOTATIONS,
    meta=APP_ONLY_META,
)
def open_default(path: str) -> types.CallToolResult:
    try:
        abs_path = _normalize_path(path)
    except SecurityError as exc:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=str(exc))],
            structuredContent={"ok": False, "error": str(exc)},
            isError=True,
        )
    if not os.path.exists(abs_path):
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"找不到路径：{abs_path}")],
            structuredContent={"ok": False, "error": f"找不到路径：{abs_path}"},
            isError=True,
        )
    try:
        _check_safe_to_open(abs_path)
        _open_default_os(abs_path)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"已用默认应用打开：{abs_path}")],
            structuredContent={"ok": True, "path": abs_path},
        )
    except (SecurityError, OSError, subprocess.SubprocessError) as exc:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"打开失败：{exc}")],
            structuredContent={"ok": False, "error": str(exc)},
            isError=True,
        )


@mcp.tool(
    name="reveal_in_explorer",
    title="在文件夹中打开",
    description="在 Windows 文件资源管理器或 macOS Finder 中打开、选中该文件并切换至前台。",
    annotations=SAFE_READ_ANNOTATIONS,
    meta=APP_ONLY_META,
)
def reveal_in_explorer(path: str) -> types.CallToolResult:
    try:
        abs_path = _normalize_path(path)
    except SecurityError as exc:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=str(exc))],
            structuredContent={"ok": False, "error": str(exc)},
            isError=True,
        )
    if not os.path.exists(abs_path):
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"找不到路径：{abs_path}")],
            structuredContent={"ok": False, "error": f"找不到路径：{abs_path}"},
            isError=True,
        )
    try:
        _reveal_in_file_manager_os(abs_path)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"已在文件夹中定位：{abs_path}")],
            structuredContent={"ok": True, "path": abs_path},
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"定位失败：{exc}")],
            structuredContent={"ok": False, "error": str(exc)},
            isError=True,
        )


@mcp.tool(
    name="copy_file",
    title="复制文件本体",
    description="将指定文件本体写入系统剪贴板（Windows CF_HDROP / macOS NSPasteboard），可直接粘贴到微信、文件夹等应用。",
    annotations=SAFE_READ_ANNOTATIONS,
    meta=APP_ONLY_META,
)
def copy_file(path: str) -> types.CallToolResult:
    try:
        abs_path = _normalize_path(path)
    except SecurityError as exc:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=str(exc))],
            structuredContent={"ok": False, "error": str(exc)},
            isError=True,
        )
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
    except (OSError, subprocess.SubprocessError) as exc:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"复制文件失败：{exc}")],
            structuredContent={"ok": False, "error": str(exc)},
            isError=True,
        )


@mcp.tool(
    name="copy_files",
    title="批量复制文件本体",
    description="将多个文件本体一并写入系统剪贴板，可直接批量粘贴发送。",
    annotations=SAFE_READ_ANNOTATIONS,
    meta=APP_ONLY_META,
)
def copy_files(paths: list[str]) -> types.CallToolResult:
    if len(paths) > MAX_BATCH_FILES:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"单次最多复制 {MAX_BATCH_FILES} 个文件。")],
            structuredContent={"ok": False, "error": f"单次最多复制 {MAX_BATCH_FILES} 个文件"},
            isError=True,
        )
    valid = []
    missing = []
    for raw in paths:
        try:
            abs_path = _normalize_path(raw)
        except SecurityError:
            continue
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
    except (OSError, subprocess.SubprocessError) as exc:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"复制文件失败：{exc}")],
            structuredContent={"ok": False, "error": str(exc)},
            isError=True,
        )


@mcp.tool(
    name="copy_path",
    title="复制绝对路径",
    description="将文件的绝对路径文本写入系统剪贴板。",
    annotations=SAFE_READ_ANNOTATIONS,
    meta=APP_ONLY_META,
)
def copy_path(path: str) -> types.CallToolResult:
    try:
        abs_path = _normalize_path(path)
    except SecurityError as exc:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=str(exc))],
            structuredContent={"ok": False, "error": str(exc)},
            isError=True,
        )
    try:
        _clipboard_set_text(abs_path)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"已复制路径：{abs_path}")],
            structuredContent={"ok": True, "path": abs_path},
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=f"复制路径失败：{exc}")],
            structuredContent={"ok": False, "error": str(exc)},
            isError=True,
        )


if __name__ == "__main__":
    mcp.run(transport="stdio")
