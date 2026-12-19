# -*- coding: utf-8 -*-
"""
Chronicle Notes - Notepad minimalis dengan Tab File + Sub-Tab (100% offline)
Dirancang untuk Windows, Python 3.8+, tanpa library eksternal (hanya tkinter bawaan Python).

Ringkasan fitur:
- Tab File .txt di baris atas, Sub-Tab di dalam file (format ---SUB: Nama---)
- Pin Tab Startup, Pin Sub-Tab, Sesi Terakhir, File Terbaru, Drag-and-Drop file .txt
- Split View 2 Sub-Tab dengan divider yang bisa digeser
- Stabilo, checklist, list, judul #, outline, quick stats, cari lintas tab
- Cadangan versi otomatis di folder tersembunyi + Pulihkan Versi Sebelumnya
- Auto-Save opsional, auto-recovery draft, 3 tema (Gelap / Terang / Obsidian)
Kompatibel mundur dengan file lama berpenanda ===TAB: Nama===.
"""

import ctypes
import datetime
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import tkinter as tk
import uuid
from dataclasses import dataclass, field
from tkinter import filedialog, font as tkfont, messagebox, ttk
from typing import Callable, Dict, List, Optional, Tuple


APP_TITLE = "Chronicle Notes"
APP_VERSION = "1.0.0"
UI_FONT = "Segoe UI"
SETTINGS_PATH = os.path.join(os.path.expanduser("~"), ".chroniclenotes_settings.json")
SPLIT_DIVIDER_W = 6        # lebar area grip divider split view (px)
SPLIT_MIN_PANE_W = 160     # lebar minimum tiap panel saat split view (px)
HIGHLIGHTS_PATH = os.path.join(os.path.expanduser("~"), ".chroniclenotes_highlights.json")
RECOVERY_DIR = os.path.join(os.path.expanduser("~"), ".chroniclenotes_recovery")
RECOVERY_FILE = os.path.join(RECOVERY_DIR, "recovery.json")
BACKUP_DIR = os.path.join(os.path.expanduser("~"), ".chroniclenotes_backups")
MAX_BACKUP_VERSIONS = 10          # jumlah versi cadangan per file
BACKUP_MIN_INTERVAL_S = 180       # jeda minimal antar cadangan (detik), supaya auto-save tidak memenuhi daftar
BACKUP_SHRINK_RATIO = 0.8         # file menyusut >20% => selalu cadangkan dulu
BACKUP_SHRINK_MIN_CHARS = 200
HL_ANCHOR_TEXT_MAX = 120          # panjang teks stabilo yang dicatat sebagai jangkar
HL_ANCHOR_CTX = 24                # panjang konteks sebelum/sesudah stabilo
_ID_MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
_BACKUP_SEEN: set = set()         # file yang sudah dicadangkan sejak aplikasi dibuka

DRAG_THRESHOLD_PX = 5
RECOVERY_DEBOUNCE_MS = 3500
HIGHLIGHT_SAVE_DEBOUNCE_MS = 350
AUTO_SAVE_INTERVAL_MS = 25000
MAX_RECENT_FILES = 10
RESTORE_TAB_OPTIONS: List[Tuple[str, int]] = [
    ("Nonaktif", 0),
    ("Hanya Tab Aktif Terakhir", 1),
    ("Maks. 3 Tab", 3),
    ("Maks. 5 Tab", 5),
    ("Maks. 10 Tab", 10),
]

_WIN_ICON_CACHE: Dict[str, Tuple[int, int]] = {}
_WIN_PHOTO_CACHE: List[tk.PhotoImage] = []


def resource_path(rel_path: str) -> str:
    """Resolusi jalur aset agar aman saat dijalankan sebagai .py maupun PyInstaller (.exe)."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel_path)


def find_icon_path(ico_name: str = "app_icon.ico") -> Optional[str]:
    """Cari file ikon di bundle _MEIPASS, folder script, sebelah .exe, maupun CWD."""
    candidates = [
        resource_path(ico_name),
        os.path.join(os.path.dirname(os.path.abspath(sys.executable)), ico_name),
        os.path.join(os.getcwd(), ico_name),
    ]
    seen = set()
    for p in candidates:
        norm = os.path.normcase(os.path.abspath(p))
        if norm in seen:
            continue
        seen.add(norm)
        if os.path.isfile(p):
            return p
    return None


def _get_win32_icons(ico_name: str = "app_icon.ico") -> Tuple[int, int]:
    """Ambil handle (HICON besar, HICON kecil) dari .ico atau resource embedded di .exe."""
    if ico_name in _WIN_ICON_CACHE:
        return _WIN_ICON_CACHE[ico_name]
    if sys.platform != "win32":
        return (0, 0)

    from ctypes import wintypes

    user32 = ctypes.windll.user32
    shell32 = ctypes.windll.shell32

    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE,
        wintypes.LPCWSTR,
        wintypes.UINT,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.LoadImageW.restype = wintypes.HANDLE
    shell32.ExtractIconExW.argtypes = [
        wintypes.LPCWSTR,
        ctypes.c_int,
        ctypes.POINTER(wintypes.HICON),
        ctypes.POINTER(wintypes.HICON),
        wintypes.UINT,
    ]
    shell32.ExtractIconExW.restype = wintypes.UINT

    IMAGE_ICON = 1
    LR_LOADFROMFILE = 0x0010
    LR_DEFAULTSIZE = 0x0040
    SM_CXICON, SM_CYICON = 11, 12
    SM_CXSMICON, SM_CYSMICON = 49, 50

    cx_big = user32.GetSystemMetrics(SM_CXICON) or 32
    cy_big = user32.GetSystemMetrics(SM_CYICON) or 32
    cx_sm = user32.GetSystemMetrics(SM_CXSMICON) or 16
    cy_sm = user32.GetSystemMetrics(SM_CYSMICON) or 16

    h_big = 0
    h_small = 0

    ico_path = find_icon_path(ico_name)
    if ico_path:
        h_big = user32.LoadImageW(None, ico_path, IMAGE_ICON, cx_big, cy_big, LR_LOADFROMFILE) or 0
        h_small = user32.LoadImageW(None, ico_path, IMAGE_ICON, cx_sm, cy_sm, LR_LOADFROMFILE) or 0
        if not h_big:
            h_big = user32.LoadImageW(
                None, ico_path, IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE
            ) or 0
        if not h_small:
            h_small = h_big

    if (not h_big or not h_small) and getattr(sys, "frozen", False):
        large_arr = (wintypes.HICON * 1)()
        small_arr = (wintypes.HICON * 1)()
        try:
            count = shell32.ExtractIconExW(sys.executable, 0, large_arr, small_arr, 1)
            if count > 0:
                if not h_big:
                    h_big = int(large_arr[0] or small_arr[0] or 0)
                if not h_small:
                    h_small = int(small_arr[0] or large_arr[0] or 0)
        except Exception:
            pass

    if h_big or h_small:
        _WIN_ICON_CACHE[ico_name] = (int(h_big), int(h_small))
    return (int(h_big), int(h_small))


def _apply_win32_wm_seticon(win: tk.Misc, ico_name: str = "app_icon.ico") -> None:
    """Set WM_SETICON (title bar, taskbar, Alt+Tab) ke HWND root Tk secara 64-bit safe."""
    if sys.platform != "win32":
        return
    try:
        if not win.winfo_exists():
            return
    except tk.TclError:
        return

    h_big, h_small = _get_win32_icons(ico_name)
    if not h_big and not h_small:
        return

    try:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetParent.argtypes = [wintypes.HWND]
        user32.GetParent.restype = wintypes.HWND
        user32.SendMessageW.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM,
        ]
        user32.SendMessageW.restype = ctypes.c_ssize_t

        GA_ROOT = 2
        WM_SETICON = 0x0080
        ICON_SMALL = 0
        ICON_BIG = 1
        ICON_SMALL2 = 2
        GCLP_HICON = -14
        GCLP_HICONSM = -34

        win.update_idletasks()
        child_hwnd = win.winfo_id()
        root_hwnd = user32.GetAncestor(child_hwnd, GA_ROOT) or user32.GetParent(child_hwnd) or child_hwnd
        targets = {int(root_hwnd)}
        parent_hwnd = user32.GetParent(child_hwnd)
        if parent_hwnd:
            targets.add(int(parent_hwnd))

        for h in targets:
            if h_small:
                user32.SendMessageW(h, WM_SETICON, ICON_SMALL, h_small)
                user32.SendMessageW(h, WM_SETICON, ICON_SMALL2, h_small)
            if h_big:
                user32.SendMessageW(h, WM_SETICON, ICON_BIG, h_big)

        set_cls = getattr(user32, "SetClassLongPtrW", None) or getattr(user32, "SetClassLongW", None)
        if set_cls is not None:
            is_64 = ctypes.sizeof(ctypes.c_void_p) == 8
            set_cls.argtypes = [
                wintypes.HWND,
                ctypes.c_int,
                ctypes.c_void_p if is_64 else ctypes.c_long,
            ]
            set_cls.restype = ctypes.c_void_p if is_64 else ctypes.c_ulong
            if h_big:
                set_cls(root_hwnd, GCLP_HICON, h_big)
            if h_small:
                set_cls(root_hwnd, GCLP_HICONSM, h_small)
    except Exception:
        pass


def apply_window_icon(win: tk.Misc, ico_name: str = "app_icon.ico") -> None:
    """Pasang ikon jendela, title bar, & taskbar (multi-DPI + fallback resource .exe & .png)."""
    ico_path = find_icon_path(ico_name)
    if ico_path:
        try:
            if isinstance(win, tk.Tk):
                win.iconbitmap(default=ico_path)
            else:
                win.iconbitmap(ico_path)
        except tk.TclError:
            try:
                win.iconbitmap(ico_path)
            except tk.TclError:
                pass
    else:
        stem = os.path.splitext(ico_name)[0]
        png_path = find_icon_path(f"{stem}.png")
        if png_path:
            try:
                photo = tk.PhotoImage(master=win, file=png_path)
                _WIN_PHOTO_CACHE.append(photo)
                win.iconphoto(isinstance(win, tk.Tk), photo)
            except tk.TclError:
                pass

    if sys.platform == "win32":
        _apply_win32_wm_seticon(win, ico_name)
        for delay in (80, 260):
            try:
                win.after(delay, lambda w=win, n=ico_name: _apply_win32_wm_seticon(w, n))
            except tk.TclError:
                pass


class _Win32DropTarget:
    """Drag-and-drop file dari Windows Explorer pakai ctypes murni (64-bit safe)."""

    def __init__(self, win: tk.Tk, on_drop: Callable[[List[str]], None]) -> None:
        self._win = win
        self._on_drop = on_drop
        self._hwnd: Optional[int] = None
        self._orig_wndproc = None
        self._new_wndproc_ref = None
        self._installed = False
        if sys.platform == "win32":
            self.install()

    def install(self) -> None:
        if sys.platform != "win32" or self._installed:
            return
        try:
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            shell32 = ctypes.windll.shell32

            is_64 = ctypes.sizeof(ctypes.c_void_p) == 8
            lresult_t = ctypes.c_int64 if is_64 else ctypes.c_long
            wndproc_type = ctypes.WINFUNCTYPE(
                lresult_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
            )

            user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
            user32.GetAncestor.restype = wintypes.HWND
            user32.GetParent.argtypes = [wintypes.HWND]
            user32.GetParent.restype = wintypes.HWND
            user32.CallWindowProcW.argtypes = [
                ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
            ]
            user32.CallWindowProcW.restype = lresult_t

            set_wnd = getattr(user32, "SetWindowLongPtrW", None) or user32.SetWindowLongW
            set_wnd.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
            set_wnd.restype = ctypes.c_void_p

            shell32.DragAcceptFiles.argtypes = [wintypes.HWND, wintypes.BOOL]
            shell32.DragAcceptFiles.restype = None
            shell32.DragQueryFileW.argtypes = [
                wintypes.HANDLE, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT
            ]
            shell32.DragQueryFileW.restype = wintypes.UINT
            shell32.DragFinish.argtypes = [wintypes.HANDLE]
            shell32.DragFinish.restype = None

            self._win.update_idletasks()
            child_hwnd = self._win.winfo_id()
            hwnd = (
                user32.GetAncestor(child_hwnd, 2)
                or user32.GetParent(child_hwnd)
                or child_hwnd
            )
            if not hwnd:
                return

            # Biar drag-drop tetap jalan walau .exe dibuka sebagai Admin
            change_filter = getattr(user32, "ChangeWindowMessageFilterEx", None)
            if change_filter is not None:
                try:
                    change_filter.argtypes = [
                        wintypes.HWND, wintypes.UINT, wintypes.DWORD, ctypes.c_void_p
                    ]
                    change_filter.restype = wintypes.BOOL
                    for msg_id in (0x0233, 0x004A, 0x0049):
                        change_filter(hwnd, msg_id, 1, None)
                except Exception:
                    pass

            def _wndproc(h, msg, wparam, lparam):
                if msg == 0x0233:  # WM_DROPFILES
                    hdrop = ctypes.c_void_p(wparam)
                    dropped: List[str] = []
                    try:
                        count = shell32.DragQueryFileW(hdrop, 0xFFFFFFFF, None, 0)
                        for i in range(count):
                            length = shell32.DragQueryFileW(hdrop, i, None, 0)
                            if length > 0:
                                buf = ctypes.create_unicode_buffer(length + 1)
                                shell32.DragQueryFileW(hdrop, i, buf, length + 1)
                                if buf.value:
                                    dropped.append(buf.value)
                    except Exception:
                        pass
                    finally:
                        try:
                            shell32.DragFinish(hdrop)
                        except Exception:
                            pass
                    if dropped:
                        try:
                            self._win.after(0, lambda ps=dropped: self._on_drop(ps))
                        except tk.TclError:
                            pass
                    return 0
                return user32.CallWindowProcW(
                    self._orig_wndproc, h, msg, wparam, lparam
                )

            cb = wndproc_type(_wndproc)
            cb_ptr = ctypes.cast(cb, ctypes.c_void_p).value
            orig = set_wnd(hwnd, -4, cb_ptr)  # GWLP_WNDPROC
            if not orig:
                return

            self._hwnd = int(hwnd)
            self._orig_wndproc = orig
            self._new_wndproc_ref = cb
            shell32.DragAcceptFiles(hwnd, True)
            self._installed = True
        except Exception:
            pass

    def uninstall(self) -> None:
        if sys.platform != "win32" or not self._installed:
            return
        try:
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            shell32 = ctypes.windll.shell32
            set_wnd = getattr(user32, "SetWindowLongPtrW", None) or user32.SetWindowLongW
            set_wnd.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
            set_wnd.restype = ctypes.c_void_p
            shell32.DragAcceptFiles.argtypes = [wintypes.HWND, wintypes.BOOL]
            shell32.DragAcceptFiles.restype = None

            if self._hwnd:
                shell32.DragAcceptFiles(self._hwnd, False)
                if self._orig_wndproc:
                    set_wnd(self._hwnd, -4, self._orig_wndproc)
        except Exception:
            pass
        finally:
            self._installed = False
            self._hwnd = None
            self._orig_wndproc = None
            self._new_wndproc_ref = None


TAB_RE = re.compile(r"^===TAB:\s*(.*?)\s*===$")
SUB_RE = re.compile(r"^---SUB:\s*(.*?)\s*---$")
UNTITLED_RE = re.compile(r"^Baru (\d+)\.txt$", re.IGNORECASE)
SCENE_SEPARATOR = "~~~~~~~~~~~~~~~~~~~~"

DEFAULT_FONT_STYLE = "Regular"
DEFAULT_FONT_SIZE = 11
FONT_STYLES: Dict[str, Tuple[str, str]] = {
    "Regular": ("normal", "roman"),
    "Italic": ("normal", "italic"),
    "Bold": ("bold", "roman"),
    "Bold Italic": ("bold", "italic"),
}
FONT_SIZES: List[str] = [
    "8", "9", "10", "11", "12", "14", "16", "18",
    "20", "22", "24", "26", "28", "36", "48", "72",
]

INVALID_WIN_CHARS = set('<>:"/\\|?*')
RESERVED_WIN_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}

THEMES: Dict[str, Dict[str, str]] = {
    "dark": {
        "chrome_bg": "#1B1B1B",
        "toolbar_bg": "#2B2B2B",
        "sub_bar_bg": "#232323",
        "editor_bg": "#202020",
        "editor_fg": "#EAEAEA",
        "text_fg": "#EAEAEA",
        "muted_fg": "#9B9B9B",
        "disabled_fg": "#66666A",
        "border": "#38383C",
        "accent": "#4CC2FF",
        "accent_fg": "#0B1926",
        "tab_hover": "#252525",
        "tab_active_bg": "#2B2B2B",
        "tab_active_fg": "#FFFFFF",
        "sub_active_bg": "#2A2A2A",
        "sub_active_fg": "#FFFFFF",
        "sub_hover": "#2C2C2C",
        "btn_hover": "#383838",
        "btn_bg": "#333333",
        "entry_bg": "#1F1F1F",
        "entry_fg": "#F0F0F0",
        "select_bg": "#264F78",
        "select_fg": "#FFFFFF",
        "search_hit_bg": "#7A6200",
        "search_hit_fg": "#FFFFFF",
        "close_hover_bg": "#C42B1C",
        "close_hover_fg": "#FFFFFF",
        "scroll_thumb": "#4E4E52",
        "scroll_thumb_hover": "#74747A",
        "status_bg": "#1E1E1E",
        "status_fg": "#B8B8B8",
        "menu_bg": "#2B2B2D",
        "menu_fg": "#F0F0F0",
        "menu_active_bg": "#3B3B40",
        "menu_active_fg": "#FFFFFF",
        "menu_border": "#444448",
        "sep_fg": "#3E3E42",
        "insert_fg": "#FFFFFF",
        "match_highlight_bg": "#4B3F13",
        "match_highlight_fg": "#FFE899",
        "card_bg": "#2B2B2D",
        "card_border": "#3C3C40",
        "pill_bg": "#353538",
        "pill_hover": "#3E3E42",
        "pill_border": "#4C4C52",
        "highlight_bg": "#5C4B00",
        "highlight_fg": "#FFF3B0",
    },
    "light": {
        "chrome_bg": "#E8EAED",
        "toolbar_bg": "#F7F8FA",
        "sub_bar_bg": "#F0F2F5",
        "editor_bg": "#FFFFFF",
        "editor_fg": "#1E1E1E",
        "text_fg": "#1F2328",
        "muted_fg": "#656D76",
        "disabled_fg": "#A0A6AE",
        "border": "#DCE0E5",
        "accent": "#0067C0",
        "accent_fg": "#FFFFFF",
        "tab_hover": "#DFE2E6",
        "tab_active_bg": "#F7F8FA",
        "tab_active_fg": "#111111",
        "sub_active_bg": "#FFFFFF",
        "sub_active_fg": "#0052A3",
        "sub_hover": "#E6E9ED",
        "btn_hover": "#E8ECEF",
        "btn_bg": "#FFFFFF",
        "entry_bg": "#FFFFFF",
        "entry_fg": "#1F2328",
        "select_bg": "#ADD6FF",
        "select_fg": "#000000",
        "search_hit_bg": "#FFE066",
        "search_hit_fg": "#000000",
        "close_hover_bg": "#E81123",
        "close_hover_fg": "#FFFFFF",
        "scroll_thumb": "#C2C8D0",
        "scroll_thumb_hover": "#8C959F",
        "status_bg": "#F0F2F5",
        "status_fg": "#4A525A",
        "menu_bg": "#FFFFFF",
        "menu_fg": "#1F2328",
        "menu_active_bg": "#EAECEF",
        "menu_active_fg": "#111111",
        "menu_border": "#CFD5DC",
        "sep_fg": "#D0D7DE",
        "insert_fg": "#000000",
        "match_highlight_bg": "#FFF3BF",
        "match_highlight_fg": "#5C4300",
        "card_bg": "#FFFFFF",
        "card_border": "#D8DDE3",
        "pill_bg": "#F5F6F8",
        "pill_hover": "#EBEEF2",
        "pill_border": "#C9D0D8",
        "highlight_bg": "#FFF3A3",
        "highlight_fg": "#222222",
    },
    "obsidian": {
        "chrome_bg": "#0F0F13",
        "toolbar_bg": "#16161D",
        "sub_bar_bg": "#121218",
        "editor_bg": "#0E0E12",
        "editor_fg": "#E6E4EE",
        "text_fg": "#E6E4EE",
        "muted_fg": "#8E8A9E",
        "disabled_fg": "#555261",
        "border": "#262530",
        "accent": "#9D7CD8",
        "accent_fg": "#100E17",
        "tab_hover": "#1D1C26",
        "tab_active_bg": "#16161D",
        "tab_active_fg": "#FFFFFF",
        "sub_active_bg": "#1B1A24",
        "sub_active_fg": "#E2D5F8",
        "sub_hover": "#1D1C26",
        "btn_hover": "#23212E",
        "btn_bg": "#1C1B24",
        "entry_bg": "#121218",
        "entry_fg": "#F0EEF7",
        "select_bg": "#3D325A",
        "select_fg": "#FFFFFF",
        "search_hit_bg": "#5A4500",
        "search_hit_fg": "#FFF3B0",
        "close_hover_bg": "#C42B1C",
        "close_hover_fg": "#FFFFFF",
        "scroll_thumb": "#363445",
        "scroll_thumb_hover": "#5B5673",
        "status_bg": "#121218",
        "status_fg": "#9A96AB",
        "menu_bg": "#1A1922",
        "menu_fg": "#ECEAF4",
        "menu_active_bg": "#2B2838",
        "menu_active_fg": "#FFFFFF",
        "menu_border": "#333042",
        "sep_fg": "#2B2938",
        "insert_fg": "#C099FF",
        "match_highlight_bg": "#352B4D",
        "match_highlight_fg": "#E6D9FF",
        "card_bg": "#181720",
        "card_border": "#2D2B3A",
        "pill_bg": "#201F2B",
        "pill_hover": "#2A2838",
        "pill_border": "#3B384C",
        "highlight_bg": "#4C3B00",
        "highlight_fg": "#FFF2B2",
    },
}


# ---------------------------------------------------------------------------
# Pengaturan Persisten, Model Data, Validasi, & Parser .txt Murni
# ---------------------------------------------------------------------------

def parse_font_size(raw: str) -> Optional[int]:
    s = str(raw).strip()
    if not s.isdigit():
        return None
    val = int(s)
    return val if 8 <= val <= 72 else None


def _atomic_write_json(path: str, payload: Dict[str, object]) -> None:
    """Tulis file JSON secara atomik (.tmp -> replace) agar aman dari mati lampu."""
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_path = path + ".tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def _read_json_dict(path: str) -> Dict[str, object]:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def norm_path_key(filepath: str) -> str:
    return os.path.normcase(os.path.abspath(filepath))


def load_settings() -> Dict[str, object]:
    return _read_json_dict(SETTINGS_PATH)


def save_settings(payload: Dict[str, object]) -> None:
    _atomic_write_json(SETTINGS_PATH, payload)


def load_font_settings() -> Dict[str, object]:
    return load_settings()


def save_font_settings(
    family: str,
    style: str,
    size: int,
    theme: str = "dark",
    pinned_tabs: Optional[List[str]] = None,
    auto_save_files: Optional[bool] = None,
    restore_session: Optional[bool] = None,
    max_restore_tabs: Optional[int] = None,
    last_session: Optional[List[Dict[str, object]]] = None,
    recent_files: Optional[List[str]] = None,
    smart_pair: Optional[bool] = None,
) -> None:
    payload = load_settings()
    payload["font_family"] = family
    payload["font_style"] = style if style in FONT_STYLES else DEFAULT_FONT_STYLE
    payload["font_size"] = max(8, min(72, int(size)))
    payload["theme"] = theme if theme in THEMES else "dark"
    if pinned_tabs is not None:
        payload["pinned_tabs"] = list(pinned_tabs)
    if auto_save_files is not None:
        payload["auto_save_files"] = bool(auto_save_files)
    if restore_session is not None:
        payload["restore_session"] = bool(restore_session)
    if max_restore_tabs is not None:
        payload["max_restore_tabs"] = max(0, min(10, int(max_restore_tabs)))
    if last_session is not None:
        payload["last_session"] = list(last_session)
    if recent_files is not None:
        payload["recent_files"] = list(recent_files)
    if smart_pair is not None:
        payload["smart_pair"] = bool(smart_pair)
    save_settings(payload)


def merge_highlight_ranges(
    ranges: List[Tuple[int, int]], max_len: Optional[int] = None
) -> List[Tuple[int, int]]:
    """Clamp, urutkan, dan gabungkan rentang karakter stabilo yang tumpang tindih."""
    cleaned: List[Tuple[int, int]] = []
    for item in ranges:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            continue
        try:
            s = int(item[0])
            e = int(item[1])
        except (TypeError, ValueError):
            continue
        if s < 0:
            s = 0
        if max_len is not None:
            s = min(s, max_len)
            e = min(e, max_len)
        if e > s:
            cleaned.append((s, e))
    if not cleaned:
        return []
    cleaned.sort()
    merged: List[Tuple[int, int]] = [cleaned[0]]
    for s, e in cleaned[1:]:
        ls, le = merged[-1]
        if s <= le:
            merged[-1] = (ls, max(le, e))
        else:
            merged.append((s, e))
    return merged


def load_highlights_store() -> Dict[str, object]:
    data = _read_json_dict(HIGHLIGHTS_PATH)
    files = data.get("files")
    if not isinstance(files, dict):
        return {"version": 1, "files": {}}
    return {"version": 1, "files": files}


def save_highlights_store(store: Dict[str, object]) -> None:
    files = store.get("files")
    if not isinstance(files, dict):
        files = {}
    if not files:
        if os.path.exists(HIGHLIGHTS_PATH):
            try:
                os.remove(HIGHLIGHTS_PATH)
            except OSError:
                pass
        return
    _atomic_write_json(HIGHLIGHTS_PATH, {"version": 1, "files": files})


def _build_hl_anchors(content: str, ranges: List[Tuple[int, int]]) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    for st, en in ranges:
        out.append(
            {
                "t": content[st:en][:HL_ANCHOR_TEXT_MAX],
                "b": content[max(0, st - HL_ANCHOR_CTX):st],
                "a": content[en:en + HL_ANCHOR_CTX],
            }
        )
    return out


def _reanchor_ranges(content: str, raw_ranges: object, anchors: object) -> List[Tuple[int, int]]:
    """
    Pasang stabilo ke teks. Kalau teks di posisi lama masih sama, dipakai apa adanya.
    Kalau file diedit di luar aplikasi sehingga posisinya bergeser, stabilo dicari lagi
    lewat potongan teks + konteksnya (yang terdekat dari posisi lama). Yang tidak ketemu dibuang.
    """
    if not isinstance(raw_ranges, list):
        return []
    n = len(content)
    if not isinstance(anchors, list) or len(anchors) != len(raw_ranges):
        return merge_highlight_ranges(raw_ranges, n)
    result: List[Tuple[int, int]] = []
    for item, anc in zip(raw_ranges, anchors):
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            continue
        try:
            st, en = int(item[0]), int(item[1])
        except (TypeError, ValueError):
            continue
        if en <= st:
            continue
        t = anc.get("t") if isinstance(anc, dict) else None
        if not isinstance(t, str) or not t:
            result.append((st, en))
            continue
        if st >= 0 and en <= n and content[st:st + len(t)] == t:
            result.append((st, en))
            continue
        before = anc.get("b", "") if isinstance(anc.get("b", ""), str) else ""
        after = anc.get("a", "") if isinstance(anc.get("a", ""), str) else ""
        length = en - st
        best: Optional[Tuple[int, int]] = None
        best_key: Optional[Tuple[int, int]] = None
        pos = content.find(t)
        guard = 0
        while pos != -1 and guard < 800:
            score = 0
            if before and content[max(0, pos - len(before)):pos] == before:
                score += 1
            if after and content[pos + length:pos + length + len(after)] == after:
                score += 1
            key = (-score, abs(pos - st))
            if best_key is None or key < best_key:
                best_key = key
                best = (pos, min(pos + length, n))
            pos = content.find(t, pos + 1)
            guard += 1
        if best is not None and best[1] > best[0]:
            result.append(best)
    return merge_highlight_ranges(result, n)


def apply_highlight_entry_to_subs(subs: List["SubTab"], entry: Dict[str, object]) -> None:
    saved_subs = entry.get("subs")
    if not isinstance(saved_subs, list):
        return

    def ranges_for(sub: "SubTab", item: Dict[str, object]) -> List[Tuple[int, int]]:
        return _reanchor_ranges(sub.content, item.get("ranges", []), item.get("anchors"))

    used = set()
    for idx, sub in enumerate(subs):
        if idx < len(saved_subs) and isinstance(saved_subs[idx], dict):
            item = saved_subs[idx]
            if item.get("name") == sub.name:
                sub.highlights = ranges_for(sub, item)
                used.add(idx)

    for sub in subs:
        if sub.highlights:
            continue
        for s_idx, item in enumerate(saved_subs):
            if s_idx in used or not isinstance(item, dict):
                continue
            if item.get("name") == sub.name:
                sub.highlights = ranges_for(sub, item)
                used.add(s_idx)
                break


def _subs_content_hash(subs: List["SubTab"]) -> str:
    return hashlib.sha1(serialize_subs(subs).encode("utf-8", "replace")).hexdigest()


def apply_saved_highlights_to_subs(subs: List["SubTab"], filepath: str) -> None:
    """Pasangkan stabilo dari file JSON di folder user ke daftar Sub-Tab (tanpa menyentuh .txt)."""
    store = load_highlights_store()
    files = store["files"]
    if not isinstance(files, dict):
        return
    entry = files.get(norm_path_key(filepath))
    if not isinstance(entry, dict):
        # File dipindah / di-rename di luar aplikasi: cari lewat sidik jari isi file.
        digest = _subs_content_hash(subs)
        found = [
            v for v in files.values()
            if isinstance(v, dict) and v.get("content_hash") == digest
        ]
        if not found:
            return
        found.sort(key=lambda v: str(v.get("updated_at", "")), reverse=True)
        entry = found[0]
    apply_highlight_entry_to_subs(subs, entry)


def build_highlight_entry(filepath: str, subs: List["SubTab"]) -> Optional[Dict[str, object]]:
    serialized_subs = []
    has_any = False
    for sub in subs:
        merged = merge_highlight_ranges(sub.highlights, len(sub.content))
        sub.highlights = merged
        if merged:
            has_any = True
        serialized_subs.append(
            {
                "name": sub.name,
                "ranges": [[a, b] for a, b in merged],
                "anchors": _build_hl_anchors(sub.content, merged),
            }
        )
    if not has_any:
        return None
    return {
        "display_path": os.path.abspath(filepath),
        "updated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "content_hash": _subs_content_hash(subs),
        "subs": serialized_subs,
    }


def save_doc_highlights(filepath: str, subs: List["SubTab"]) -> None:
    store = load_highlights_store()
    files = store["files"]
    if not isinstance(files, dict):
        files = {}
        store["files"] = files
    key = norm_path_key(filepath)
    entry = build_highlight_entry(filepath, subs)
    if entry is not None:
        files[key] = entry
    else:
        files.pop(key, None)
    save_highlights_store(store)


def rename_doc_highlights(old_path: str, new_path: str) -> None:
    store = load_highlights_store()
    files = store["files"]
    if not isinstance(files, dict):
        return
    old_key = norm_path_key(old_path)
    new_key = norm_path_key(new_path)
    if old_key not in files:
        return
    entry = files.pop(old_key)
    if isinstance(entry, dict):
        entry["display_path"] = os.path.abspath(new_path)
        entry["updated_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    files[new_key] = entry
    save_highlights_store(store)


def load_recovery_payload() -> Dict[str, object]:
    data = _read_json_dict(RECOVERY_FILE)
    drafts = data.get("drafts")
    if not isinstance(drafts, list):
        return {}
    return data


def clear_recovery_file() -> None:
    if os.path.exists(RECOVERY_FILE):
        try:
            os.remove(RECOVERY_FILE)
        except OSError:
            pass


def save_recovery_payload(docs: List["Document"]) -> bool:
    """Simpan draft recovery ke ~/.chroniclenotes_recovery/recovery.json; hapus jika sudah bersih semua."""
    now_str = datetime.datetime.now().isoformat(timespec="seconds")
    drafts = []
    for doc in docs:
        has_content_or_hl = any((s.content != "" or bool(s.highlights)) for s in doc.subs)
        should_keep = doc.dirty or (doc.filepath is None and has_content_or_hl)
        if not should_keep:
            continue
        drafts.append(
            {
                "doc_id": doc.doc_id,
                "filepath": os.path.abspath(doc.filepath) if doc.filepath else None,
                "untitled_name": doc.untitled_name,
                "active_sub": doc.active_sub,
                "source_encoding": doc.source_encoding,
                "saved_at": now_str,
                "subs": [
                    {
                        "name": s.name,
                        "content": s.content,
                        "highlights": [
                            [a, b]
                            for a, b in merge_highlight_ranges(s.highlights, len(s.content))
                        ],
                    }
                    for s in doc.subs
                ],
            }
        )
    if not drafts:
        clear_recovery_file()
        return False
    _atomic_write_json(
        RECOVERY_FILE,
        {"version": 1, "saved_at": now_str, "drafts": drafts},
    )
    return True


@dataclass
class SubTab:
    name: str
    content: str = ""
    highlights: List[Tuple[int, int]] = field(default_factory=list)
    pinned: bool = False
    pre_pin_idx: Optional[int] = None


@dataclass
class Document:
    filepath: Optional[str] = None
    untitled_name: str = "Baru 1.txt"
    subs: List[SubTab] = field(default_factory=lambda: [SubTab("Catatan", "")])
    active_sub: int = 0
    dirty: bool = False
    source_encoding: str = "utf-8"
    doc_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    last_active_ts: float = field(default_factory=time.time)
    pre_pin_idx: Optional[int] = None

    @property
    def display_name(self) -> str:
        return os.path.basename(self.filepath) if self.filepath else self.untitled_name


def validate_sub_name(name: str) -> Tuple[bool, str]:
    cleaned = name.strip()
    if not cleaned:
        return False, "Nama tidak boleh kosong."
    if "===" in cleaned or "---" in cleaned:
        return False, "Nama tidak boleh mengandung '===' atau '---'."
    return True, cleaned


def validate_filename(name: str) -> Tuple[bool, str]:
    cleaned = name.strip()
    if not cleaned:
        return False, "Nama file tidak boleh kosong."
    if any((c in INVALID_WIN_CHARS or ord(c) < 32) for c in cleaned):
        return False, 'Nama file tidak boleh mengandung <>:"/\\|?*.'
    if cleaned in (".", "..") or cleaned.endswith("."):
        return False, "Nama file tidak valid."
    stem, ext = os.path.splitext(cleaned)
    if not ext:
        cleaned = f"{cleaned}.txt"
        stem = os.path.splitext(cleaned)[0]
    if not stem.strip() or stem.strip().endswith("."):
        return False, "Nama file tidak valid."
    if stem.strip().upper() in RESERVED_WIN_NAMES:
        return False, "Nama ini dipakai sistem Windows."
    return True, cleaned


def sanitize_marker_name(name: str) -> str:
    cleaned = name.replace("===", "=").replace("---", "-").strip()
    return cleaned or "Catatan"


def make_unique_copy_name(base_name: str, existing: List[str]) -> str:
    candidate = f"{base_name} (Salinan)"
    if candidate not in existing:
        return candidate
    n = 2
    while f"{base_name} (Salinan {n})" in existing:
        n += 1
    return f"{base_name} (Salinan {n})"


def format_number_id(num: int) -> str:
    return f"{num:,}".replace(",", ".")


def shorten_text(text: str, max_len: int) -> str:
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."


def parse_txt_content(raw_text: str) -> List[SubTab]:
    """
    Memecah isi file .txt murni menjadi daftar Sub-Tab.
    - Format native: ---SUB: Nama Sub-Tab---
    - Kompatibel mundur: file lama dengan ===TAB: Nama=== otomatis dipecah tanpa hilang data.
    - File .txt polos biasa dibuka sebagai 1 sub-tab 'Catatan'.
    """
    if not raw_text:
        return [SubTab("Catatan", "")]

    lines = raw_text.splitlines()
    groups: List[Tuple[str, List[SubTab]]] = []
    cur_tab_name: Optional[str] = None
    cur_subs: List[SubTab] = []
    cur_sub: Optional[SubTab] = None
    buf: List[str] = []
    has_tab_marker = False
    has_sub_marker = False

    def flush_sub() -> None:
        nonlocal buf, cur_tab_name, cur_subs, cur_sub
        if cur_sub is not None:
            cur_sub.content = "\n".join(buf)
        elif buf and any(line != "" for line in buf):
            sub_name = "Pengantar" if not cur_subs else "Umum"
            cur_subs.append(SubTab(sub_name, "\n".join(buf)))
        buf = []

    def flush_group() -> None:
        nonlocal cur_tab_name, cur_subs, cur_sub
        flush_sub()
        if cur_tab_name is not None:
            if not cur_subs:
                cur_subs.append(SubTab("Catatan", ""))
            groups.append((cur_tab_name, cur_subs))
        elif cur_subs:
            groups.append(("Utama", cur_subs))
        cur_tab_name = None
        cur_subs = []
        cur_sub = None

    for line in lines:
        m_tab = TAB_RE.match(line)
        if m_tab:
            has_tab_marker = True
            flush_group()
            cur_tab_name = sanitize_marker_name(m_tab.group(1))
            cur_subs = []
            cur_sub = None
            continue

        m_sub = SUB_RE.match(line)
        if m_sub:
            has_sub_marker = True
            flush_sub()
            sub_name = sanitize_marker_name(m_sub.group(1))
            cur_sub = SubTab(sub_name, "")
            cur_subs.append(cur_sub)
            continue

        buf.append(line)

    if not has_tab_marker and not has_sub_marker:
        normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
        return [SubTab("Catatan", normalized)]

    flush_group()
    if not groups:
        return [SubTab("Catatan", "")]

    if not has_tab_marker:
        return groups[0][1] or [SubTab("Catatan", "")]

    if len(groups) == 1:
        t_name, subs = groups[0]
        if t_name.lower() in ("utama", "umum"):
            return subs or [SubTab("Catatan", "")]
        if len(subs) == 1 and subs[0].name.lower() == "catatan":
            return [SubTab(sanitize_marker_name(t_name), subs[0].content)]
        return [SubTab(sanitize_marker_name(f"{t_name} - {s.name}"), s.content) for s in subs]

    flattened: List[SubTab] = []
    for t_name, subs in groups:
        for s in subs:
            if len(subs) == 1 and s.name.lower() == "catatan":
                label = sanitize_marker_name(t_name)
            else:
                label = sanitize_marker_name(f"{t_name} - {s.name}")
            flattened.append(SubTab(label, s.content))
    return flattened or [SubTab("Catatan", "")]


def serialize_subs(subs: List[SubTab]) -> str:
    """Menggabungkan seluruh Sub-Tab ke 1 string .txt murni (UTF-8)."""
    return "".join(f"---SUB: {sub.name}---\n{sub.content}\n" for sub in subs)


def read_txt_with_fallback(filepath: str) -> Tuple[str, str]:
    """Membaca .txt dengan UTF-8 lalu fallback cp1252."""
    try:
        with open(filepath, "r", encoding="utf-8-sig") as f:
            return f.read(), "utf-8"
    except UnicodeDecodeError:
        with open(filepath, "r", encoding="cp1252", errors="replace") as f:
            return f.read(), "cp1252"


def backup_dir_for(filepath: str) -> str:
    key = norm_path_key(filepath)
    digest = hashlib.sha1(key.encode("utf-8", "replace")).hexdigest()[:10]
    stem = re.sub(r"[^\w\-]+", "_", os.path.splitext(os.path.basename(filepath))[0])[:40] or "file"
    return os.path.join(BACKUP_DIR, f"{stem}_{digest}")


def list_backup_versions(filepath: str) -> List[Dict[str, object]]:
    """Daftar versi cadangan sebuah file, terbaru di atas."""
    folder = backup_dir_for(filepath)
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    out: List[Dict[str, object]] = []
    for name in names:
        if not name.endswith(".txt"):
            continue
        full = os.path.join(folder, name)
        try:
            st = os.stat(full)
        except OSError:
            continue
        out.append({"path": full, "name": name, "size": st.st_size, "created": st.st_mtime})
    out.sort(key=lambda v: str(v["name"]), reverse=True)
    return out


def backup_version_time(version: Dict[str, object]) -> datetime.datetime:
    """Waktu versi itu terakhir ditulis (diambil dari nama file cadangan)."""
    try:
        return datetime.datetime.strptime(str(version["name"])[:15], "%Y%m%d-%H%M%S")
    except ValueError:
        return datetime.datetime.fromtimestamp(float(version.get("created", 0.0)))


def format_backup_time(dt: datetime.datetime) -> str:
    return f"{dt.day} {_ID_MONTHS[dt.month - 1]} {dt.year}, {dt.strftime('%H:%M:%S')}"


def _backup_hl_path(txt_path: str) -> str:
    return txt_path[:-4] + ".hl.json"


def load_backup_highlights(txt_path: str) -> Optional[Dict[str, object]]:
    data = _read_json_dict(_backup_hl_path(txt_path))
    return data or None


def _prune_backups(filepath: str) -> None:
    for v in list_backup_versions(filepath)[MAX_BACKUP_VERSIONS:]:
        for victim in (str(v["path"]), _backup_hl_path(str(v["path"]))):
            try:
                os.remove(victim)
            except OSError:
                pass


def _write_backup_version(
    filepath: str, data: bytes, ver_ts: float, hl_entry: Optional[Dict[str, object]]
) -> Optional[str]:
    folder = backup_dir_for(filepath)
    os.makedirs(folder, exist_ok=True)
    stamp = datetime.datetime.fromtimestamp(ver_ts).strftime("%Y%m%d-%H%M%S")
    target = os.path.join(folder, f"{stamp}.txt")
    n = 2
    while os.path.exists(target):
        target = os.path.join(folder, f"{stamp}_{n}.txt")
        n += 1
    with open(target, "wb") as f:
        f.write(data)
    if hl_entry:
        _atomic_write_json(_backup_hl_path(target), hl_entry)
    _prune_backups(filepath)
    return target


def _latest_backup_bytes(filepath: str) -> Tuple[Optional[bytes], Optional[float]]:
    versions = list_backup_versions(filepath)
    if not versions:
        return None, None
    try:
        with open(str(versions[0]["path"]), "rb") as f:
            return f.read(), float(versions[0]["created"])
    except OSError:
        return None, None


def snapshot_before_overwrite(filepath: str, new_content: Optional[str] = None) -> Optional[str]:
    """
    Salin isi file lama ke folder cadangan tersembunyi (~/.chroniclenotes_backups)
    sebelum ditimpa. Tidak ada file .bak di folder tulisan kamu.
    Cadangan dibuat jika: pertama kali file disimpan sejak aplikasi dibuka, atau file
    menyusut banyak (mis. tidak sengaja menghapus bab), atau cadangan terakhir sudah > 3 menit.
    """
    if not os.path.isfile(filepath):
        return None
    key = norm_path_key(filepath)
    first_time = key not in _BACKUP_SEEN
    _BACKUP_SEEN.add(key)
    with open(filepath, "rb") as f:
        old_bytes = f.read()
    if not old_bytes.strip():
        return None
    last_bytes, last_created = _latest_backup_bytes(filepath)
    if last_bytes is not None and last_bytes == old_bytes:
        return None
    shrink = False
    if new_content is not None:
        old_len = len(old_bytes.decode("utf-8", errors="ignore"))
        shrink = old_len >= BACKUP_SHRINK_MIN_CHARS and len(new_content) < old_len * BACKUP_SHRINK_RATIO
    recent = last_created is not None and (time.time() - last_created) < BACKUP_MIN_INTERVAL_S
    if not (first_time or shrink or not recent):
        return None
    try:
        ver_ts = os.path.getmtime(filepath)
    except OSError:
        ver_ts = time.time()
    hl_entry = None
    files = load_highlights_store().get("files")
    if isinstance(files, dict) and isinstance(files.get(key), dict):
        hl_entry = files[key]
    return _write_backup_version(filepath, old_bytes, ver_ts, hl_entry)


def snapshot_subs_now(filepath: str, subs: List[SubTab]) -> Optional[str]:
    """Cadangkan kondisi Sub-Tab yang sedang di memori (dipakai sebelum memulihkan versi lama)."""
    data = serialize_subs(subs).encode("utf-8")
    last_bytes, _created = _latest_backup_bytes(filepath)
    if last_bytes == data:
        return None
    return _write_backup_version(filepath, data, time.time(), build_highlight_entry(filepath, subs))


def save_txt_with_backup(filepath: str, content: str) -> None:
    """Simpan atomik (.tmp -> replace) sebagai UTF-8. Versi lama dicadangkan ke folder tersembunyi."""
    try:
        snapshot_before_overwrite(filepath, content)
    except Exception:
        pass  # cadangan itu best-effort; jangan sampai menggagalkan penyimpanan
    tmp_path = filepath + ".tmp"
    try:
        with open(tmp_path, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, filepath)
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise

# ---------------------------------------------------------------------------
# Komponen UI Tajam & Minimalis (Tooltip, FlatPopupMenu, PillDropdown, dll.)
# ---------------------------------------------------------------------------

def _monitor_work_area(x: int, y: int, widget: Optional[tk.Misc] = None) -> Tuple[int, int, int, int]:
    """Area kerja (tanpa taskbar) monitor yang memuat titik (x, y): (kiri, atas, kanan, bawah)."""
    if sys.platform.startswith("win"):
        try:
            from ctypes import wintypes

            class _MONITORINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wintypes.DWORD),
                    ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD),
                ]

            user32 = ctypes.windll.user32
            user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
            user32.MonitorFromPoint.restype = ctypes.c_void_p
            user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_MONITORINFO)]
            hmon = user32.MonitorFromPoint(wintypes.POINT(int(x), int(y)), 2)  # 2 = terdekat
            info = _MONITORINFO()
            info.cbSize = ctypes.sizeof(_MONITORINFO)
            if hmon and user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
                r = info.rcWork
                return int(r.left), int(r.top), int(r.right), int(r.bottom)
        except Exception:
            pass
    try:
        w = widget if widget is not None else tk._default_root  # type: ignore[attr-defined]
        vx, vy = w.winfo_vrootx(), w.winfo_vrooty()
        vw, vh = w.winfo_vrootwidth(), w.winfo_vrootheight()
        if vw <= 1 or vh <= 1:
            vw, vh = w.winfo_screenwidth(), w.winfo_screenheight()
        return vx, vy, vx + vw, vy + vh
    except Exception:
        return 0, 0, 1920, 1080


class Tooltip:
    """Tooltip ringan berbasis Toplevel. Otomatis menggeser posisinya supaya tidak terpotong tepi layar."""

    def __init__(self, widget: tk.Widget, text: str, delay_ms: int = 450) -> None:
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self._after_id: Optional[str] = None
        self._tip_win: Optional[tk.Toplevel] = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _schedule(self, _event=None) -> None:
        self._cancel()
        self._after_id = self.widget.after(self.delay_ms, self._show)

    def _cancel(self) -> None:
        if self._after_id is not None:
            try:
                self.widget.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    def _show(self) -> None:
        if self._tip_win is not None or not self.text:
            return
        try:
            wx = self.widget.winfo_rootx()
            wy = self.widget.winfo_rooty()
            wh = self.widget.winfo_height()
        except tk.TclError:
            return
        tw = tk.Toplevel(self.widget)
        tw.withdraw()  # ukur ukuran dulu baru ditampilkan, supaya tidak berkedip di posisi salah
        tw.wm_overrideredirect(True)
        tw.wm_attributes("-topmost", True)
        tk.Label(
            tw,
            text=self.text,
            bg="#1F1F1F",
            fg="#F2F2F2",
            relief="solid",
            bd=1,
            padx=6,
            pady=2,
            font=(UI_FONT, 8),
            justify="left",
            wraplength=460,
        ).pack()
        self._tip_win = tw
        try:
            tw.update_idletasks()
            w = tw.winfo_reqwidth()
            h = tw.winfo_reqheight()
            left, top, right, bottom = _monitor_work_area(wx, wy, self.widget)
            margin = 4
            x = wx + 6
            y = wy + wh + 4
            if x + w > right - margin:
                x = right - w - margin
            if x < left + margin:
                x = left + margin
            if y + h > bottom - margin:
                y = wy - h - 4  # tidak muat di bawah -> tampilkan di atas widget
            if y < top + margin:
                y = top + margin
            tw.wm_geometry(f"+{int(x)}+{int(y)}")
            tw.deiconify()
        except tk.TclError:
            self._hide()

    def _hide(self, _event=None) -> None:
        self._cancel()
        if self._tip_win is not None:
            try:
                self._tip_win.destroy()
            except tk.TclError:
                pass
            self._tip_win = None


class FlatPopupMenu(tk.Toplevel):
    """Menu popup datar custom berbasis Toplevel dengan dukungan submenu bertingkat."""

    _active_root: Optional["FlatPopupMenu"] = None
    _global_hooked: bool = False

    def __init__(
        self,
        parent: tk.Widget,
        items: List[Optional[Dict[str, object]]],
        theme: Dict[str, str],
        x: int,
        y: int,
        on_close: Optional[Callable[[], None]] = None,
        _parent_menu: Optional["FlatPopupMenu"] = None,
    ) -> None:
        super().__init__(parent)
        self._parent = parent
        self._theme = theme
        self._on_close = on_close
        self._parent_menu = _parent_menu
        self._submenu_win: Optional["FlatPopupMenu"] = None
        self._submenu_row: Optional[tk.Widget] = None
        self._submenu_after_id: Optional[str] = None
        self._closed = False
        self._opened_at = time.monotonic()

        if _parent_menu is None:
            if FlatPopupMenu._active_root is not None and FlatPopupMenu._active_root is not self:
                FlatPopupMenu._active_root.close()
            FlatPopupMenu._active_root = self
            self._ensure_global_hook(parent)

        self.wm_overrideredirect(True)
        self.wm_attributes("-topmost", True)
        self.configure(bg=theme["menu_border"])

        inner = tk.Frame(self, bg=theme["menu_bg"], padx=4, pady=4, bd=0, highlightthickness=0)
        inner.pack(fill="both", expand=True, padx=1, pady=1)

        has_marker = any(it is not None and bool(it.get("marker", "")) for it in items)
        has_shortcut = any(it is not None and bool(it.get("shortcut", "")) for it in items)
        has_submenu = any(
            it is not None and isinstance(it.get("submenu"), list) and bool(it.get("submenu"))
            for it in items
        )

        for entry in items:
            if entry is None:
                tk.Frame(
                    inner, height=1, bg=theme["sep_fg"], bd=0, highlightthickness=0
                ).pack(fill="x", padx=6, pady=4)
                continue

            label_text = str(entry.get("label", ""))
            shortcut_text = str(entry.get("shortcut", ""))
            marker_text = str(entry.get("marker", ""))
            enabled = bool(entry.get("enabled", True))
            cmd = entry.get("command")
            sub_items = entry.get("submenu")
            is_sub_row = isinstance(sub_items, list) and len(sub_items) > 0

            row = tk.Frame(inner, bg=theme["menu_bg"], bd=0, highlightthickness=0)
            row.pack(fill="x", pady=1)
            row.grid_columnconfigure(1, weight=1)

            fg = theme["menu_fg"] if enabled else theme["disabled_fg"]
            sc_fg = theme["muted_fg"] if enabled else theme["disabled_fg"]
            widgets: List[tk.Widget] = [row]

            if has_marker:
                m_lbl = tk.Label(
                    row,
                    text=marker_text,
                    bg=theme["menu_bg"],
                    fg=theme["accent"] if enabled else theme["disabled_fg"],
                    font=(UI_FONT, 9),
                    width=2,
                    anchor="center",
                    padx=2,
                    pady=4,
                    cursor="hand2" if enabled else "arrow",
                )
                m_lbl.grid(row=0, column=0, sticky="w")
                widgets.append(m_lbl)

            t_lbl = tk.Label(
                row,
                text=label_text,
                bg=theme["menu_bg"],
                fg=fg,
                font=(UI_FONT, 9),
                anchor="w",
                padx=8 if not has_marker else 4,
                pady=4,
                cursor="hand2" if enabled else "arrow",
            )
            t_lbl.grid(row=0, column=1, sticky="ew")
            widgets.append(t_lbl)

            s_lbl: Optional[tk.Label] = None
            if has_shortcut:
                s_lbl = tk.Label(
                    row,
                    text=shortcut_text,
                    bg=theme["menu_bg"],
                    fg=sc_fg,
                    font=(UI_FONT, 8),
                    anchor="e",
                    padx=8 if not has_submenu else 4,
                    pady=4,
                    cursor="hand2" if enabled else "arrow",
                )
                s_lbl.grid(row=0, column=2, sticky="e", padx=(16, 0))
                widgets.append(s_lbl)

            arr_lbl: Optional[tk.Label] = None
            if has_submenu:
                arr_lbl = tk.Label(
                    row,
                    text="▸" if is_sub_row else "",
                    bg=theme["menu_bg"],
                    fg=sc_fg,
                    font=(UI_FONT, 8),
                    width=2,
                    anchor="center",
                    padx=2,
                    pady=4,
                    cursor="hand2" if (enabled and is_sub_row) else "arrow",
                )
                arr_lbl.grid(row=0, column=3, sticky="e")
                widgets.append(arr_lbl)

            if enabled and (callable(cmd) or is_sub_row):
                def on_enter(
                    _e,
                    ws=widgets,
                    tl=t_lbl,
                    sl=s_lbl,
                    al=arr_lbl,
                    r=row,
                    si=sub_items if is_sub_row else None,
                ) -> None:
                    h_bg = self._theme["menu_active_bg"]
                    h_fg = self._theme["menu_active_fg"]
                    for w in ws:
                        w.configure(bg=h_bg)
                    tl.configure(fg=h_fg)
                    if sl is not None:
                        sl.configure(fg=h_fg)
                    if al is not None:
                        al.configure(fg=h_fg)
                    self._cancel_submenu_timer()
                    if si is not None:
                        self._submenu_after_id = self.after(
                            110, lambda rr=r, items_sub=si: self._open_submenu(rr, items_sub)
                        )
                    else:
                        self._close_submenu()

                def on_leave(_e, ws=widgets, tl=t_lbl, sl=s_lbl, al=arr_lbl) -> None:
                    n_bg = self._theme["menu_bg"]
                    n_fg = self._theme["menu_fg"]
                    n_sc = self._theme["muted_fg"]
                    for w in ws:
                        w.configure(bg=n_bg)
                    tl.configure(fg=n_fg)
                    if sl is not None:
                        sl.configure(fg=n_sc)
                    if al is not None:
                        al.configure(fg=n_sc)

                if is_sub_row:
                    def on_click(_e, r=row, si=sub_items) -> None:
                        self._cancel_submenu_timer()
                        self._open_submenu(r, si)
                else:
                    def on_click(_e, c=cmd) -> None:
                        self._invoke(c)

                for w in widgets:
                    w.bind("<Enter>", on_enter)
                    w.bind("<Leave>", on_leave)
                    w.bind("<Button-1>", on_click)
            else:
                def on_disabled_enter(_e) -> None:
                    self._cancel_submenu_timer()
                    self._close_submenu()

                for w in widgets:
                    w.bind("<Enter>", on_disabled_enter)

        self.update_idletasks()
        req_w = self.winfo_reqwidth()
        req_h = self.winfo_reqheight()
        scr_w = self.winfo_screenwidth()
        scr_h = self.winfo_screenheight()
        if _parent_menu is not None and x + req_w > scr_w - 4:
            x = max(2, _parent_menu.winfo_rootx() - req_w - 2)
        px = min(max(2, x), max(2, scr_w - req_w - 4))
        py = min(max(2, y), max(2, scr_h - req_h - 40))
        self.wm_geometry(f"+{px}+{py}")

        self.bind("<Escape>", lambda _e: self._on_escape())
        self.bind("<FocusOut>", lambda _e: self._schedule_focus_check())
        self.protocol("WM_DELETE_WINDOW", self.close)

        if _parent_menu is None:
            try:
                self.focus_set()
            except tk.TclError:
                pass

    @classmethod
    def _ensure_global_hook(cls, widget: tk.Widget) -> None:
        if cls._global_hooked:
            return
        cls._global_hooked = True
        top = widget.winfo_toplevel()
        top.bind_all("<Button-1>", cls._dispatch_global_click, add="+")
        top.bind_all("<Button-3>", cls._dispatch_global_click, add="+")

    @classmethod
    def _dispatch_global_click(cls, event: tk.Event) -> None:
        root_menu = cls._active_root
        if root_menu is None or root_menu._closed:
            return
        if time.monotonic() - root_menu._opened_at < 0.12:
            return
        cur: Optional[FlatPopupMenu] = root_menu
        while cur is not None and not cur._closed:
            try:
                rx, ry = cur.winfo_rootx(), cur.winfo_rooty()
                rw, rh = cur.winfo_width(), cur.winfo_height()
                if rx <= event.x_root <= rx + rw and ry <= event.y_root <= ry + rh:
                    return
            except tk.TclError:
                break
            cur = cur._submenu_win
        root_menu.close()

    def _cancel_submenu_timer(self) -> None:
        if self._submenu_after_id is not None:
            try:
                self.after_cancel(self._submenu_after_id)
            except tk.TclError:
                pass
            self._submenu_after_id = None

    def _close_submenu(self) -> None:
        self._submenu_row = None
        if self._submenu_win is not None:
            sub = self._submenu_win
            self._submenu_win = None
            sub.close()

    def _open_submenu(
        self, row: tk.Widget, sub_items: List[Optional[Dict[str, object]]]
    ) -> None:
        if self._closed or not row.winfo_exists():
            return
        if (
            self._submenu_row is row
            and self._submenu_win is not None
            and not self._submenu_win._closed
        ):
            return
        self._close_submenu()
        self._submenu_row = row
        sx = row.winfo_rootx() + row.winfo_width() + 2
        sy = row.winfo_rooty() - 4
        self._submenu_win = FlatPopupMenu(
            self._parent,
            sub_items,
            self._theme,
            sx,
            sy,
            _parent_menu=self,
        )

    def _get_root_menu(self) -> "FlatPopupMenu":
        cur = self
        while cur._parent_menu is not None:
            cur = cur._parent_menu
        return cur

    def _on_escape(self) -> None:
        if self._submenu_win is not None:
            self._close_submenu()
        else:
            self._get_root_menu().close()

    def _schedule_focus_check(self) -> None:
        if self._closed:
            return
        try:
            self.after(90, self._check_focus_out)
        except tk.TclError:
            pass

    def _check_focus_out(self) -> None:
        if self._closed:
            return
        root_menu = self._get_root_menu()
        try:
            if root_menu.focus_displayof() is None:
                root_menu.close()
        except tk.TclError:
            root_menu.close()

    def _invoke(self, cmd: Callable[[], None]) -> None:
        root_menu = self._get_root_menu()
        owner = root_menu._parent
        root_menu.close()
        try:
            owner.after(10, cmd)
        except tk.TclError:
            cmd()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._cancel_submenu_timer()
        self._close_submenu()
        if self._parent_menu is not None and self._parent_menu._submenu_win is self:
            self._parent_menu._submenu_win = None
        if FlatPopupMenu._active_root is self:
            FlatPopupMenu._active_root = None
        try:
            self.destroy()
        except tk.TclError:
            pass
        if self._on_close is not None:
            self._on_close()


class PillDropdown(tk.Frame):
    """
    Dropdown flat tajam bergaya Windows 11 Notepad (kotak ber-border + chevron).
    Mendukung mode editable/searchable (Family), numeric (Size), & readonly (Style).
    """

    def __init__(
        self,
        parent: tk.Widget,
        values: List[str],
        theme: Dict[str, str],
        width: int = 220,
        height: int = 34,
        editable: bool = False,
        searchable: bool = False,
        numeric_mode: bool = False,
        max_visible: int = 9,
        initial: str = "",
        on_change: Optional[Callable[[str], None]] = None,
        on_before_open: Optional[Callable[["PillDropdown"], None]] = None,
    ) -> None:
        super().__init__(parent, width=width, height=height, bd=0, highlightthickness=0)
        self.pack_propagate(False)

        self._values = list(values)
        self._theme = theme
        self._editable = editable
        self._searchable = searchable
        self._numeric_mode = numeric_mode
        self._max_visible = max_visible
        self._on_change = on_change
        self._on_before_open = on_before_open
        self._hovered = False
        self._focused = False
        self._popup: Optional[tk.Toplevel] = None
        self._listbox: Optional[tk.Listbox] = None
        self._filtered_items: List[str] = list(values)
        self._current_value = initial
        self._setting_text = False

        self.inner = tk.Frame(self, bd=0, highlightthickness=0, padx=10, pady=0)
        self.inner.pack(fill="both", expand=True, padx=1, pady=1)

        self.arrow = tk.Canvas(
            self.inner, width=16, height=16, bd=0, highlightthickness=0, cursor="hand2"
        )
        self.arrow.pack(side="right", padx=(6, 0))

        self.var = tk.StringVar(value=initial)
        if editable:
            self.entry: Optional[tk.Entry] = tk.Entry(
                self.inner,
                textvariable=self.var,
                bd=0,
                highlightthickness=0,
                relief="flat",
                font=(UI_FONT, 9),
            )
            self.entry.pack(side="left", fill="both", expand=True)
            self.val_lbl: Optional[tk.Label] = None
            self.entry.bind("<FocusIn>", self._on_focus_in)
            self.entry.bind("<FocusOut>", self._on_focus_out)
            self.entry.bind("<KeyRelease>", self._on_key_release)
            self.entry.bind("<Down>", self._on_arrow_down)
            self.entry.bind("<Up>", self._on_arrow_up)
            self.entry.bind("<Return>", self._on_return)
        else:
            self.entry = None
            self.val_lbl = tk.Label(
                self.inner,
                textvariable=self.var,
                anchor="w",
                font=(UI_FONT, 9),
                cursor="hand2",
            )
            self.val_lbl.pack(side="left", fill="both", expand=True)
            self.val_lbl.bind("<Button-1>", lambda _e: self.toggle_popup())
            self.val_lbl.bind("<Enter>", self._on_enter)
            self.val_lbl.bind("<Leave>", self._on_leave)

        self.inner.bind("<Button-1>", self._on_inner_click)
        self.arrow.bind("<Button-1>", lambda _e: self.toggle_popup())
        for w in (self, self.inner, self.arrow):
            w.bind("<Enter>", self._on_enter)
            w.bind("<Leave>", self._on_leave)
        if self.entry is not None:
            self.entry.bind("<Enter>", self._on_enter)
            self.entry.bind("<Leave>", self._on_leave)

        self.bind("<Destroy>", lambda _e: self.close_popup())
        self.apply_theme(theme)

    @property
    def is_open(self) -> bool:
        return self._popup is not None and self._popup.winfo_exists()

    def get(self) -> str:
        return self.var.get().strip()

    def set(self, value: str) -> None:
        self._setting_text = True
        try:
            self._current_value = value
            self.var.set(value)
        finally:
            self._setting_text = False

    def _on_inner_click(self, _event: tk.Event) -> None:
        if self.entry is not None:
            self.entry.focus_set()
        else:
            self.toggle_popup()

    def _on_enter(self, _event=None) -> None:
        self._hovered = True
        self._update_surface()

    def _on_leave(self, _event=None) -> None:
        self._hovered = False
        self._update_surface()

    def _on_focus_in(self, _event=None) -> None:
        self._focused = True
        self._update_surface()
        if self.entry is not None:
            self.entry.after_idle(self._select_all_entry)

    def _select_all_entry(self) -> None:
        if self.entry is not None and self.entry.winfo_exists():
            try:
                if self.entry.focus_get() is self.entry:
                    self.entry.selection_range(0, "end")
                    self.entry.icursor("end")
            except tk.TclError:
                pass

    def _on_focus_out(self, _event=None) -> None:
        self._focused = False
        self._update_surface()
        if self._numeric_mode and not self.is_open:
            raw = self.get()
            if parse_font_size(raw) is None:
                self.set(self._current_value)

    def _on_key_release(self, event: tk.Event) -> None:
        if self._setting_text:
            return
        if event.keysym in (
            "Up", "Down", "Left", "Right", "Return", "Escape", "Tab",
            "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R",
            "Home", "End", "Prior", "Next",
        ):
            return
        raw = self.get()
        if self._searchable:
            q = raw.lower()
            filtered = [v for v in self._values if q in v.lower()]
            if filtered:
                self.open_popup(items=filtered, steal_focus=False)
            else:
                self.close_popup()
            for v in self._values:
                if v.lower() == q:
                    self._current_value = v
                    if self._on_change:
                        self._on_change(v)
                    break
        elif self._numeric_mode:
            parsed = parse_font_size(raw)
            if parsed is not None:
                self._current_value = str(parsed)
                if self._on_change:
                    self._on_change(str(parsed))

    def _on_arrow_down(self, _event=None) -> str:
        if not self.is_open:
            self.open_popup(items=self._values, steal_focus=False)
            return "break"
        self._move_listbox_selection(1)
        return "break"

    def _on_arrow_up(self, _event=None) -> str:
        if self.is_open:
            self._move_listbox_selection(-1)
        return "break"

    def _on_return(self, _event=None) -> Optional[str]:
        if self.is_open and self._listbox is not None:
            sel = self._listbox.curselection()
            if sel and 0 <= sel[0] < len(self._filtered_items):
                self._choose_item(self._filtered_items[sel[0]])
                return "break"
        raw = self.get()
        if self._searchable:
            for v in self._values:
                if v.lower() == raw.lower():
                    self._choose_item(v)
                    return "break"
        elif self._numeric_mode:
            parsed = parse_font_size(raw)
            if parsed is not None:
                self._choose_item(str(parsed))
                return "break"
        return None

    def _move_listbox_selection(self, delta: int) -> None:
        lb = self._listbox
        if lb is None or not self._filtered_items:
            return
        sel = lb.curselection()
        cur = sel[0] if sel else (-1 if delta > 0 else len(self._filtered_items))
        nxt = max(0, min(len(self._filtered_items) - 1, cur + delta))
        lb.selection_clear(0, "end")
        lb.selection_set(nxt)
        lb.activate(nxt)
        lb.see(nxt)

    def _update_surface(self) -> None:
        t = self._theme
        bg = t["pill_hover"] if (self._hovered and not self._focused and not self.is_open) else t["pill_bg"]
        border = t["accent"] if (self._focused or self.is_open) else t["pill_border"]
        self.configure(bg=border)
        self.inner.configure(bg=bg)
        self.arrow.configure(bg=bg)
        self.arrow.delete("all")
        self.arrow.create_line(4, 6, 8, 10, 12, 6, fill=t["text_fg"], width=1)
        if self.entry is not None:
            self.entry.configure(
                bg=bg,
                fg=t["text_fg"],
                insertbackground=t["insert_fg"],
                selectbackground=t["accent"],
                selectforeground=t["accent_fg"],
            )
        elif self.val_lbl is not None:
            self.val_lbl.configure(bg=bg, fg=t["text_fg"])

    def apply_theme(self, theme: Dict[str, str]) -> None:
        self._theme = theme
        self._update_surface()
        if self.is_open and self._popup is not None and self._listbox is not None:
            self._popup.configure(bg=theme["menu_border"])
            self._listbox.configure(
                bg=theme["menu_bg"],
                fg=theme["menu_fg"],
                selectbackground=theme["accent"],
                selectforeground=theme["accent_fg"],
            )

    def toggle_popup(self) -> None:
        if self.is_open:
            self.close_popup()
        else:
            if self.entry is not None:
                self.entry.focus_set()
            self.open_popup(items=self._values, steal_focus=(self.entry is None))

    def open_popup(
        self, items: Optional[List[str]] = None, steal_focus: bool = False
    ) -> None:
        if self._on_before_open is not None:
            self._on_before_open(self)

        display_items = list(self._values if items is None else items)
        if not display_items:
            self.close_popup()
            return

        self._filtered_items = display_items
        t = self._theme

        if self.is_open and self._listbox is not None and self._popup is not None:
            lb = self._listbox
            lb.delete(0, "end")
            for item in display_items:
                lb.insert("end", item)
            lb.configure(height=min(len(display_items), self._max_visible))
            self._highlight_current_in_listbox()
            self._position_popup()
            return

        top = self.winfo_toplevel()
        popup = tk.Toplevel(top)
        popup.wm_overrideredirect(True)
        popup.wm_attributes("-topmost", True)
        popup.configure(bg=t["menu_border"])

        wrap = tk.Frame(popup, bg=t["menu_bg"], bd=0, highlightthickness=0)
        wrap.pack(fill="both", expand=True, padx=1, pady=1)

        vis_rows = min(len(display_items), self._max_visible)
        lb = tk.Listbox(
            wrap,
            height=vis_rows,
            bd=0,
            highlightthickness=0,
            relief="flat",
            activestyle="none",
            exportselection=False,
            bg=t["menu_bg"],
            fg=t["menu_fg"],
            selectbackground=t["accent"],
            selectforeground=t["accent_fg"],
            font=(UI_FONT, 9),
            cursor="hand2",
        )
        for item in display_items:
            lb.insert("end", item)

        if len(display_items) > self._max_visible:
            vsb = ttk.Scrollbar(
                wrap, orient="vertical", command=lb.yview, style="Thin.Vertical.TScrollbar"
            )
            lb.configure(yscrollcommand=vsb.set)
            vsb.pack(side="right", fill="y")
        lb.pack(side="left", fill="both", expand=True, padx=(4, 0), pady=4)

        lb.bind("<Motion>", self._on_lb_motion)
        lb.bind("<Button-1>", self._on_lb_click)
        lb.bind("<Return>", lambda _e: self._on_return())
        lb.bind("<Escape>", lambda _e: self.close_popup())

        self._popup = popup
        self._listbox = lb
        self._highlight_current_in_listbox()
        self._position_popup()
        self._update_surface()

        if steal_focus:
            try:
                lb.focus_set()
            except tk.TclError:
                pass

    def _highlight_current_in_listbox(self) -> None:
        lb = self._listbox
        if lb is None:
            return
        cur = self._current_value.lower()
        target_idx = None
        for idx, item in enumerate(self._filtered_items):
            if item.lower() == cur:
                target_idx = idx
                break
        lb.selection_clear(0, "end")
        if target_idx is not None:
            lb.selection_set(target_idx)
            lb.activate(target_idx)
            lb.see(target_idx)

    def _position_popup(self) -> None:
        popup = self._popup
        if popup is None or not popup.winfo_exists():
            return
        self.update_idletasks()
        popup.update_idletasks()
        w = max(self.winfo_width(), 120)
        h = popup.winfo_reqheight()
        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.winfo_height() + 3
        scr_h = self.winfo_screenheight()
        if y + h > scr_h - 44:
            y = max(4, self.winfo_rooty() - h - 3)
        popup.wm_geometry(f"{w}x{h}+{x}+{y}")

    def _on_lb_motion(self, event: tk.Event) -> None:
        lb = self._listbox
        if lb is None or not self._filtered_items:
            return
        idx = lb.nearest(event.y)
        bbox = lb.bbox(idx)
        if bbox and bbox[1] <= event.y <= bbox[1] + bbox[3]:
            lb.selection_clear(0, "end")
            lb.selection_set(idx)
            lb.activate(idx)

    def _on_lb_click(self, event: tk.Event) -> str:
        lb = self._listbox
        if lb is None or not self._filtered_items:
            return "break"
        idx = lb.nearest(event.y)
        bbox = lb.bbox(idx)
        if bbox and bbox[1] <= event.y <= bbox[1] + bbox[3]:
            self._choose_item(self._filtered_items[idx])
        return "break"

    def _choose_item(self, value: str) -> None:
        self.set(value)
        self.close_popup()
        if self.entry is not None:
            try:
                self.entry.focus_set()
                self.entry.selection_range(0, "end")
            except tk.TclError:
                pass
        if self._on_change is not None:
            self._on_change(value)

    def close_popup(self) -> None:
        popup = self._popup
        self._popup = None
        self._listbox = None
        if popup is not None:
            try:
                popup.destroy()
            except tk.TclError:
                pass
        if self.winfo_exists():
            self._update_surface()


class IconButton(tk.Canvas):
    """Tombol ikon garis tipis 28x28 tanpa file gambar eksternal."""

    def __init__(
        self,
        parent: tk.Widget,
        icon_name: str,
        command: Callable[[], None],
        tooltip_text: str = "",
        size: int = 28,
    ) -> None:
        super().__init__(
            parent,
            width=size,
            height=size,
            bd=0,
            highlightthickness=0,
            cursor="hand2",
        )
        self.icon_name = icon_name
        self.command = command
        self.size = size
        self._hovered = False
        self._active = False
        self._badge_dot = False
        self._bg = "#2B2B2B"
        self._hover_bg = "#383838"
        self._fg = "#EAEAEA"
        self._accent = "#4CC2FF"

        self.tooltip = Tooltip(self, tooltip_text) if tooltip_text else None
        # add="+" wajib: kalau tidak, bind ini menimpa bind Tooltip di atas (tooltip tidak pernah muncul)
        self.bind("<Enter>", self._on_enter, add="+")
        self.bind("<Leave>", self._on_leave, add="+")
        self.bind("<Button-1>", lambda _e: self.command())
        self._redraw()

    def set_icon(self, icon_name: str) -> None:
        self.icon_name = icon_name
        self._redraw()

    def set_active(self, active: bool) -> None:
        self._active = active
        self._redraw()

    def set_badge_dot(self, visible: bool) -> None:
        self._badge_dot = visible
        self._redraw()

    def apply_colors(self, bg: str, hover_bg: str, fg: str, accent: str) -> None:
        self._bg = bg
        self._hover_bg = hover_bg
        self._fg = fg
        self._accent = accent
        self._redraw()

    def _on_enter(self, _event=None) -> None:
        self._hovered = True
        self._redraw()

    def _on_leave(self, _event=None) -> None:
        self._hovered = False
        self._redraw()

    def _redraw(self) -> None:
        cur_bg = self._hover_bg if self._hovered else self._bg
        self.configure(bg=cur_bg)
        self.delete("all")
        fg = self._accent if self._active else self._fg
        name = self.icon_name

        if name == "clock":
            self.create_oval(7, 7, 21, 21, outline=fg, width=1)
            self.create_line(14, 14, 14, 10, fill=fg, width=1)
            self.create_line(14, 14, 18, 15, fill=fg, width=1)
        elif name == "wave":
            self.create_line(
                5, 14, 8, 11, 11, 17, 14, 11, 17, 17, 20, 11, 23, 14,
                fill=fg, width=1, smooth=True,
            )
        elif name == "search":
            self.create_oval(7, 7, 16, 16, outline=fg, width=1)
            self.create_line(15, 15, 21, 21, fill=fg, width=2)
        elif name == "save":
            self.create_polygon(
                7, 7, 17, 7, 21, 11, 21, 21, 7, 21,
                outline=fg, fill="", width=1,
            )
            self.create_rectangle(10, 7, 16, 11, outline=fg, width=1)
            self.create_rectangle(10, 15, 18, 21, outline=fg, width=1)
            if self._badge_dot:
                self.create_oval(19, 3, 25, 9, fill=self._accent, outline="")
        elif name == "moon":
            self.create_oval(8, 8, 20, 20, fill=fg, outline="")
            self.create_oval(12, 6, 22, 16, fill=cur_bg, outline="")
        elif name == "sun":
            self.create_oval(10, 10, 18, 18, outline=fg, width=1)
            for deg in range(0, 360, 45):
                rad = math.radians(deg)
                x1 = 14 + round(6 * math.cos(rad))
                y1 = 14 + round(6 * math.sin(rad))
                x2 = 14 + round(8 * math.cos(rad))
                y2 = 14 + round(8 * math.sin(rad))
                self.create_line(x1, y1, x2, y2, fill=fg, width=1)
        elif name == "pin":
            self.create_line(10, 7, 18, 7, fill=fg, width=2)
            self.create_line(11, 7, 11, 13, fill=fg, width=1)
            self.create_line(17, 7, 17, 13, fill=fg, width=1)
            self.create_line(8, 13, 20, 13, fill=fg, width=2)
            self.create_line(14, 13, 14, 21, fill=fg, width=1)


class ThinHScroll(tk.Canvas):
    """Scrollbar horizontal super tipis (5px), otomatis muncul hanya saat penuh."""

    def __init__(self, parent: tk.Widget, target: tk.Canvas, height: int = 5) -> None:
        super().__init__(parent, height=height, bd=0, highlightthickness=0)
        self.target = target
        self._first = 0.0
        self._last = 1.0
        self._dragging = False
        self._drag_start_x = 0
        self._drag_start_first = 0.0
        self._hovered = False
        self._visible = False
        self._trough = "#232323"
        self._thumb = "#4E4E52"
        self._thumb_hover = "#74747A"

        self.bind("<Configure>", lambda _e: self._redraw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)

    def apply_colors(self, trough: str, thumb: str, thumb_hover: str) -> None:
        self._trough = trough
        self._thumb = thumb
        self._thumb_hover = thumb_hover
        self.configure(bg=trough)
        self._redraw()

    def set(self, first: str, last: str) -> None:
        try:
            f = max(0.0, min(1.0, float(first)))
            la = max(0.0, min(1.0, float(last)))
        except ValueError:
            return
        self._first = f
        self._last = la

        should_show = (la - f) < 0.999
        if should_show and not self._visible:
            self._visible = True
            self.pack(side="top", fill="x")
        elif not should_show and self._visible:
            self._visible = False
            self.pack_forget()
            return

        if self._visible:
            self._redraw()

    def _redraw(self) -> None:
        if not self._visible:
            return
        w = self.winfo_width()
        h = self.winfo_height()
        if w <= 2:
            self.after(20, self._redraw)
            return
        self.delete("all")
        x0 = self._first * w
        x1 = self._last * w
        if x1 - x0 < 24:
            center = (x0 + x1) / 2.0
            x0 = max(0.0, min(w - 24, center - 12))
            x1 = x0 + 24
        color = self._thumb_hover if (self._hovered or self._dragging) else self._thumb
        self.create_rectangle(x0, 0, x1, h, fill=color, outline="")

    def _on_enter(self, _e=None) -> None:
        self._hovered = True
        self._redraw()

    def _on_leave(self, _e=None) -> None:
        self._hovered = False
        self._redraw()

    def _on_press(self, event: tk.Event) -> None:
        w = max(self.winfo_width(), 1)
        x0 = self._first * w
        x1 = self._last * w
        if x0 <= event.x <= x1:
            self._dragging = True
            self._drag_start_x = event.x
            self._drag_start_first = self._first
        else:
            span = self._last - self._first
            target_pos = max(0.0, min(1.0 - span, (event.x / w) - (span / 2.0)))
            self.target.xview_moveto(target_pos)

    def _on_drag(self, event: tk.Event) -> None:
        if not self._dragging:
            return
        w = max(self.winfo_width(), 1)
        delta = (event.x - self._drag_start_x) / w
        span = self._last - self._first
        target_pos = max(0.0, min(1.0 - span, self._drag_start_first + delta))
        self.target.xview_moveto(target_pos)

    def _on_release(self, _e=None) -> None:
        self._dragging = False
        self._redraw()


class ThinVScroll(tk.Canvas):
    """Scrollbar vertikal ramping tanpa panah ala Notepad Windows 11."""

    def __init__(self, parent: tk.Widget, target: tk.Text, width: int = 8) -> None:
        super().__init__(parent, width=width, bd=0, highlightthickness=0)
        self.target = target
        self._first = 0.0
        self._last = 1.0
        self._dragging = False
        self._drag_start_y = 0
        self._drag_start_first = 0.0
        self._hovered = False
        self._trough = "#202020"
        self._thumb = "#4E4E52"
        self._thumb_hover = "#74747A"

        self.bind("<Configure>", lambda _e: self._redraw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)

    def apply_colors(self, trough: str, thumb: str, thumb_hover: str) -> None:
        self._trough = trough
        self._thumb = thumb
        self._thumb_hover = thumb_hover
        self.configure(bg=trough)
        self._redraw()

    def set(self, first: str, last: str) -> None:
        try:
            self._first = max(0.0, min(1.0, float(first)))
            self._last = max(0.0, min(1.0, float(last)))
        except ValueError:
            return
        self._redraw()

    def _redraw(self) -> None:
        w = self.winfo_width()
        h = self.winfo_height()
        if h <= 2:
            return
        self.delete("all")
        if (self._last - self._first) >= 0.999:
            return
        y0 = self._first * h
        y1 = self._last * h
        if y1 - y0 < 28:
            center = (y0 + y1) / 2.0
            y0 = max(0.0, min(h - 28, center - 14))
            y1 = y0 + 28
        pad = 1 if w >= 6 else 0
        color = self._thumb_hover if (self._hovered or self._dragging) else self._thumb
        self.create_rectangle(pad, y0, w - pad, y1, fill=color, outline="")

    def _on_enter(self, _e=None) -> None:
        self._hovered = True
        self._redraw()

    def _on_leave(self, _e=None) -> None:
        self._hovered = False
        self._redraw()

    def _on_press(self, event: tk.Event) -> None:
        h = max(self.winfo_height(), 1)
        y0 = self._first * h
        y1 = self._last * h
        if y0 <= event.y <= y1:
            self._dragging = True
            self._drag_start_y = event.y
            self._drag_start_first = self._first
        else:
            span = self._last - self._first
            target_pos = max(0.0, min(1.0 - span, (event.y / h) - (span / 2.0)))
            self.target.yview_moveto(target_pos)

    def _on_drag(self, event: tk.Event) -> None:
        if not self._dragging:
            return
        h = max(self.winfo_height(), 1)
        delta = (event.y - self._drag_start_y) / h
        span = self._last - self._first
        target_pos = max(0.0, min(1.0 - span, self._drag_start_first + delta))
        self.target.yview_moveto(target_pos)

    def _on_release(self, _e=None) -> None:
        self._dragging = False
        self._redraw()


class ScrollableStrip(tk.Frame):
    """Baris tab minimalis memanjang ke samping."""

    def __init__(self, parent: tk.Widget, min_height: int = 30) -> None:
        super().__init__(parent, bd=0, highlightthickness=0)
        self._min_height = min_height

        self.canvas = tk.Canvas(
            self, height=min_height, bd=0, highlightthickness=0, takefocus=0
        )
        self.canvas.pack(side="top", fill="x")

        self.bottom_border = tk.Frame(self, height=1, bd=0, highlightthickness=0)
        self.bottom_border.pack(side="bottom", fill="x")

        self.hbar = ThinHScroll(self, self.canvas, height=5)
        self.canvas.configure(xscrollcommand=self.hbar.set)

        self.inner = tk.Frame(self.canvas, bd=0, highlightthickness=0)
        self.canvas.create_window((0, 0), window=self.inner, anchor="nw")

        self.canvas.bind("<Configure>", lambda _e: self.refresh_scrollregion())
        self.inner.bind("<Configure>", lambda _e: self.refresh_scrollregion())

        self.bind_scroll_events(self.canvas)
        self.bind_scroll_events(self.inner)

    def bind_scroll_events(self, widget: tk.Widget) -> None:
        widget.bind("<MouseWheel>", self._on_wheel, add="+")
        widget.bind("<Shift-MouseWheel>", self._on_wheel, add="+")
        widget.bind("<Button-4>", lambda _e: self.scroll_by_units(-2), add="+")
        widget.bind("<Button-5>", lambda _e: self.scroll_by_units(2), add="+")

    def _on_wheel(self, event: tk.Event) -> str:
        if event.delta != 0:
            step = -2 if event.delta > 0 else 2
            self.scroll_by_units(step)
        return "break"

    def scroll_by_units(self, units: int) -> None:
        self.refresh_scrollregion()
        self.canvas.xview_scroll(units, "units")

    def clear_items(self) -> None:
        for child in self.inner.winfo_children():
            child.destroy()

    def refresh_scrollregion(self) -> None:
        self.inner.update_idletasks()
        req_w = self.inner.winfo_reqwidth()
        req_h = max(self.inner.winfo_reqheight(), self._min_height)
        vis_w = max(self.canvas.winfo_width(), 1)
        scroll_w = max(req_w, vis_w)
        self.canvas.configure(height=req_h, scrollregion=(0, 0, scroll_w, req_h))

    def ensure_visible(self, widget: Optional[tk.Widget]) -> None:
        if widget is None:
            return
        try:
            self.inner.update_idletasks()
            self.canvas.update_idletasks()
            total_w = self.inner.winfo_reqwidth()
            view_w = self.canvas.winfo_width()
            if total_w <= view_w or view_w <= 1:
                self.canvas.xview_moveto(0.0)
                return
            wx = widget.winfo_x()
            ww = widget.winfo_width()
            lf, rf = self.canvas.xview()
            vis_left = lf * total_w
            vis_right = rf * total_w
            if wx < vis_left:
                self.canvas.xview_moveto(max(0.0, (wx - 8) / total_w))
            elif wx + ww > vis_right:
                self.canvas.xview_moveto(min(1.0, (wx + ww - view_w + 8) / total_w))
        except tk.TclError:
            pass

    def apply_colors(
        self, bg: str, border: str, thumb: str, thumb_hover: str, show_border: bool = True
    ) -> None:
        self.configure(bg=bg)
        self.canvas.configure(bg=bg)
        self.inner.configure(bg=bg)
        self.bottom_border.configure(bg=border if show_border else bg)
        self.hbar.apply_colors(bg, thumb, thumb_hover)


# ---------------------------------------------------------------------------
# Dialog Input Nama, Cari & Ganti, Cari Lintas Tab, & Text Formatting (Font)
# ---------------------------------------------------------------------------

class NameInputDialog(tk.Toplevel):
    """Dialog input nama Sub-Tab atau Tab File dengan validasi fleksibel."""

    def __init__(
        self,
        parent: tk.Widget,
        title: str,
        prompt: str,
        theme: Dict[str, str],
        initial: str = "",
        validator: Optional[Callable[[str], Tuple[bool, str]]] = None,
        extra_check: Optional[Callable[[str], Optional[str]]] = None,
        select_stem_only: bool = False,
    ) -> None:
        super().__init__(parent)
        self.title(title)
        self.resizable(False, False)
        apply_window_icon(self)
        self.transient(parent)
        self.grab_set()
        self.result: Optional[str] = None
        self._validator = validator if validator is not None else validate_sub_name
        self._extra_check = extra_check

        self.configure(bg=theme["toolbar_bg"])
        body = tk.Frame(self, bg=theme["toolbar_bg"], padx=14, pady=12)
        body.pack(fill="both", expand=True)

        tk.Label(
            body,
            text=prompt,
            bg=theme["toolbar_bg"],
            fg=theme["text_fg"],
            anchor="w",
            font=(UI_FONT, 9),
        ).pack(fill="x", pady=(0, 6))

        self.var = tk.StringVar(value=initial)
        self.entry = tk.Entry(
            body,
            textvariable=self.var,
            width=36,
            bg=theme["entry_bg"],
            fg=theme["entry_fg"],
            insertbackground=theme["insert_fg"],
            relief="solid",
            bd=1,
            font=(UI_FONT, 9),
        )
        self.entry.pack(fill="x")

        if select_stem_only and initial:
            stem, _ext = os.path.splitext(initial)
            end_sel = len(stem) if stem else len(initial)
            self.entry.selection_range(0, end_sel)
            self.entry.icursor(end_sel)
        else:
            self.entry.selection_range(0, "end")

        self.err_lbl = tk.Label(
            body,
            text="",
            bg=theme["toolbar_bg"],
            fg="#F26D6D",
            anchor="w",
            font=(UI_FONT, 8),
        )
        self.err_lbl.pack(fill="x", pady=(4, 8))

        btn_row = tk.Frame(body, bg=theme["toolbar_bg"])
        btn_row.pack(fill="x")

        tk.Button(
            btn_row,
            text="Simpan",
            width=10,
            bg=theme["accent"],
            fg=theme["accent_fg"],
            activebackground=theme["accent"],
            relief="flat",
            font=(UI_FONT, 9),
            padx=6,
            pady=3,
            command=self._on_ok,
        ).pack(side="right", padx=(6, 0))

        tk.Button(
            btn_row,
            text="Batal",
            width=10,
            bg=theme["btn_bg"],
            fg=theme["text_fg"],
            activebackground=theme["btn_hover"],
            activeforeground=theme["text_fg"],
            relief="flat",
            font=(UI_FONT, 9),
            padx=6,
            pady=3,
            command=self._on_cancel,
        ).pack(side="right")

        self.bind("<Return>", lambda _e: self._on_ok())
        self.bind("<Escape>", lambda _e: self._on_cancel())
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)

        self.update_idletasks()
        px = parent.winfo_rootx() + (parent.winfo_width() - self.winfo_reqwidth()) // 2
        py = parent.winfo_rooty() + (parent.winfo_height() - self.winfo_reqheight()) // 3
        self.geometry(f"+{max(0, px)}+{max(0, py)}")
        self.entry.focus_set()

    def _on_ok(self) -> None:
        ok, res = self._validator(self.var.get())
        if not ok:
            self.err_lbl.config(text=res)
            self.entry.focus_set()
            return
        if self._extra_check is not None:
            err = self._extra_check(res)
            if err:
                self.err_lbl.config(text=err)
                self.entry.focus_set()
                return
        self.result = res
        self.destroy()

    def _on_cancel(self) -> None:
        self.result = None
        self.destroy()


class FindReplaceDialog(tk.Toplevel):
    """Cari & Ganti teks (Ctrl+H / Ctrl+F) di sub-tab yang aktif."""

    def __init__(self, app: "NotepadTabApp") -> None:
        super().__init__(app.root)
        self.app = app
        self.title("Cari & Ganti")
        self.resizable(False, False)
        apply_window_icon(self)
        self.transient(app.root)

        self.find_var = tk.StringVar()
        self.replace_var = tk.StringVar()
        self.case_var = tk.BooleanVar(value=False)

        self.container = tk.Frame(self, padx=12, pady=10)
        self.container.pack(fill="both", expand=True)

        self.lbl_find = tk.Label(self.container, text="Cari:", font=(UI_FONT, 9))
        self.lbl_find.grid(row=0, column=0, sticky="w", pady=3)
        self.entry_find = tk.Entry(
            self.container, textvariable=self.find_var, width=32, bd=1, relief="solid", font=(UI_FONT, 9)
        )
        self.entry_find.grid(row=0, column=1, sticky="ew", padx=(8, 0), pady=3)

        self.lbl_rep = tk.Label(self.container, text="Ganti dengan:", font=(UI_FONT, 9))
        self.lbl_rep.grid(row=1, column=0, sticky="w", pady=3)
        self.entry_rep = tk.Entry(
            self.container, textvariable=self.replace_var, width=32, bd=1, relief="solid", font=(UI_FONT, 9)
        )
        self.entry_rep.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=3)

        self.chk_case = tk.Checkbutton(
            self.container, text="Cocokkan huruf besar/kecil", variable=self.case_var, font=(UI_FONT, 8)
        )
        self.chk_case.grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 6))

        self.btn_frame = tk.Frame(self.container)
        self.btn_frame.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(2, 4))

        self.btn_next = tk.Button(
            self.btn_frame, text="Cari Berikutnya", command=self.find_next, relief="flat", font=(UI_FONT, 9), padx=8, pady=3
        )
        self.btn_next.pack(side="left", padx=(0, 4))
        self.btn_rep = tk.Button(
            self.btn_frame, text="Ganti", command=self.replace_one, relief="flat", font=(UI_FONT, 9), padx=8, pady=3
        )
        self.btn_rep.pack(side="left", padx=4)
        self.btn_rep_all = tk.Button(
            self.btn_frame, text="Ganti Semua", command=self.replace_all, relief="flat", font=(UI_FONT, 9), padx=8, pady=3
        )
        self.btn_rep_all.pack(side="left", padx=4)
        self.btn_close = tk.Button(
            self.btn_frame, text="Tutup", command=self.close, relief="flat", font=(UI_FONT, 9), padx=8, pady=3
        )
        self.btn_close.pack(side="left", padx=(4, 0))

        self.info_lbl = tk.Label(self.container, text="", anchor="w", font=(UI_FONT, 8))
        self.info_lbl.grid(row=4, column=0, columnspan=2, sticky="w", pady=(4, 0))

        self.entry_find.bind("<Return>", lambda _e: self.find_next())
        self.entry_rep.bind("<Return>", lambda _e: self.replace_one())
        self.bind("<Escape>", lambda _e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)

        self.apply_theme(app.theme)
        self.entry_find.focus_set()

    def apply_theme(self, t: Dict[str, str]) -> None:
        self.configure(bg=t["toolbar_bg"])
        self.container.configure(bg=t["toolbar_bg"])
        self.btn_frame.configure(bg=t["toolbar_bg"])
        for lbl in (self.lbl_find, self.lbl_rep):
            lbl.configure(bg=t["toolbar_bg"], fg=t["text_fg"])
        self.info_lbl.configure(bg=t["toolbar_bg"], fg=t["muted_fg"])
        for ent in (self.entry_find, self.entry_rep):
            ent.configure(bg=t["entry_bg"], fg=t["entry_fg"], insertbackground=t["insert_fg"])
        self.chk_case.configure(
            bg=t["toolbar_bg"],
            fg=t["text_fg"],
            selectcolor=t["entry_bg"],
            activebackground=t["toolbar_bg"],
            activeforeground=t["text_fg"],
        )
        for btn in (self.btn_next, self.btn_rep, self.btn_rep_all, self.btn_close):
            btn.configure(
                bg=t["btn_bg"],
                fg=t["text_fg"],
                activebackground=t["btn_hover"],
                activeforeground=t["text_fg"],
            )

    def _clear_tags(self) -> None:
        self.app.editor.tag_remove("search_hit", "1.0", "end")

    def find_next(self) -> bool:
        if not self.app.docs:
            self.info_lbl.config(text="Belum ada tab file yang terbuka.")
            return False
        query = self.find_var.get()
        if not query:
            self.info_lbl.config(text="Masukkan kata yang mau dicari.")
            return False
        ed = self.app.editor
        self._clear_tags()

        start_idx = ed.index("insert")
        if ed.tag_ranges("sel"):
            sel_text = ed.get("sel.first", "sel.last")
            same = sel_text == query if self.case_var.get() else sel_text.lower() == query.lower()
            if same:
                start_idx = ed.index("sel.last")

        count_var = tk.IntVar()
        pos = ed.search(query, start_idx, stopindex="end", nocase=not self.case_var.get(), exact=True, count=count_var)
        wrapped = False
        if not pos:
            pos = ed.search(query, "1.0", stopindex="end", nocase=not self.case_var.get(), exact=True, count=count_var)
            wrapped = True

        if not pos:
            self.info_lbl.config(text=f"'{query}' nggak ketemu di sub-tab ini.")
            return False

        end_pos = f"{pos}+{count_var.get()}c"
        ed.tag_remove("sel", "1.0", "end")
        ed.tag_add("sel", pos, end_pos)
        ed.tag_add("search_hit", pos, end_pos)
        ed.mark_set("insert", end_pos)
        ed.see(pos)
        self.info_lbl.config(text=f"Ketemu di {pos}{' (ulang dari atas)' if wrapped else ''}.")
        return True

    def replace_one(self) -> None:
        if not self.app.docs:
            return
        query = self.find_var.get()
        if not query:
            self.info_lbl.config(text="Masukkan kata yang mau dicari.")
            return
        ed = self.app.editor
        repl = self.replace_var.get()
        if ed.tag_ranges("sel"):
            sel_text = ed.get("sel.first", "sel.last")
            same = sel_text == query if self.case_var.get() else sel_text.lower() == query.lower()
            if same:
                ed.edit_separator()
                s = ed.index("sel.first")
                ed.delete("sel.first", "sel.last")
                ed.insert(s, repl)
                ed.mark_set("insert", f"{s}+{len(repl)}c")
                self.app._sync_editor_to_model()
                self.app._mark_dirty()
                self.find_next()
                return
        self.find_next()

    def replace_all(self) -> None:
        if not self.app.docs:
            return
        query = self.find_var.get()
        if not query:
            self.info_lbl.config(text="Masukkan kata yang mau dicari.")
            return
        repl = self.replace_var.get()
        ed = self.app.editor
        self._clear_tags()

        count = 0
        pos = "1.0"
        count_var = tk.IntVar()
        ed.edit_separator()
        while True:
            pos = ed.search(query, pos, stopindex="end", nocase=not self.case_var.get(), exact=True, count=count_var)
            if not pos:
                break
            end_pos = f"{pos}+{count_var.get()}c"
            ed.delete(pos, end_pos)
            ed.insert(pos, repl)
            pos = f"{pos}+{max(len(repl), 1)}c"
            count += 1

        if count > 0:
            self.app._sync_editor_to_model()
            self.app._mark_dirty()
            self.info_lbl.config(text=f"Berhasil mengganti {count} bagian.")
        else:
            self.info_lbl.config(text=f"'{query}' nggak ketemu.")

    def close(self) -> None:
        self._clear_tags()
        self.app.find_dialog = None
        self.destroy()


class GlobalSearchDialog(tk.Toplevel):
    """Pencarian lintas semua Sub-Tab (dan opsional semua file tab terbuka)."""

    def __init__(self, app: "NotepadTabApp") -> None:
        super().__init__(app.root)
        self.app = app
        self.title("Cari Lintas Tab (Ctrl+Shift+F)")
        self.geometry("640x410")
        apply_window_icon(self)
        self.minsize(440, 280)
        self.transient(app.root)

        self.query_var = tk.StringVar()
        self.case_var = tk.BooleanVar(value=False)
        self.all_files_var = tk.BooleanVar(value=False)
        self._results: List[Tuple[Document, int, int, int, int]] = []

        self.top = tk.Frame(self, padx=10, pady=8)
        self.top.pack(fill="x")

        self.lbl_q = tk.Label(self.top, text="Cari:", font=(UI_FONT, 9))
        self.lbl_q.pack(side="left")

        self.entry_q = tk.Entry(self.top, textvariable=self.query_var, bd=1, relief="solid", font=(UI_FONT, 9))
        self.entry_q.pack(side="left", fill="x", expand=True, padx=6)

        self.btn_search = tk.Button(
            self.top, text="Cari", command=self.run_search, relief="flat", font=(UI_FONT, 9), padx=12, pady=2
        )
        self.btn_search.pack(side="left")

        self.opts = tk.Frame(self, padx=10, pady=0)
        self.opts.pack(fill="x")

        self.chk_case = tk.Checkbutton(self.opts, text="Case sensitive", variable=self.case_var, font=(UI_FONT, 8))
        self.chk_case.pack(side="left", padx=(0, 12))

        self.chk_all = tk.Checkbutton(
            self.opts,
            text="Cari di semua file tab yang terbuka",
            variable=self.all_files_var,
            font=(UI_FONT, 8),
        )
        self.chk_all.pack(side="left")

        self.info_lbl = tk.Label(
            self,
            text="Ketik kata, nama tokoh, atau tanggal lalu tekan Enter.",
            anchor="w",
            padx=10,
            pady=4,
            font=(UI_FONT, 8),
        )
        self.info_lbl.pack(fill="x")

        self.mid = tk.Frame(self, padx=10, pady=4)
        self.mid.pack(fill="both", expand=True)

        cols = ("lokasi", "baris", "cuplikan")
        self.tree = ttk.Treeview(self.mid, columns=cols, show="headings", style="App.Treeview")
        self.tree.heading("lokasi", text="File › Sub-Tab")
        self.tree.heading("baris", text="Baris")
        self.tree.heading("cuplikan", text="Cuplikan Teks")
        self.tree.column("lokasi", width=190, anchor="w")
        self.tree.column("baris", width=52, anchor="center", stretch=False)
        self.tree.column("cuplikan", width=355, anchor="w")

        vsb = ttk.Scrollbar(self.mid, orient="vertical", command=self.tree.yview, style="Thin.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        self.entry_q.bind("<Return>", lambda _e: self.run_search())
        self.tree.bind("<Double-1>", lambda _e: self._jump_selected())
        self.tree.bind("<Return>", lambda _e: self._jump_selected())
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self._jump_selected(keep_focus=True))
        self.bind("<Escape>", lambda _e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)

        self.apply_theme(app.theme)
        self.entry_q.focus_set()

    def apply_theme(self, t: Dict[str, str]) -> None:
        self.configure(bg=t["toolbar_bg"])
        self.top.configure(bg=t["toolbar_bg"])
        self.opts.configure(bg=t["toolbar_bg"])
        self.mid.configure(bg=t["toolbar_bg"])
        self.lbl_q.configure(bg=t["toolbar_bg"], fg=t["text_fg"])
        self.info_lbl.configure(bg=t["toolbar_bg"], fg=t["muted_fg"])
        self.entry_q.configure(bg=t["entry_bg"], fg=t["entry_fg"], insertbackground=t["insert_fg"])
        for chk in (self.chk_case, self.chk_all):
            chk.configure(
                bg=t["toolbar_bg"],
                fg=t["text_fg"],
                selectcolor=t["entry_bg"],
                activebackground=t["toolbar_bg"],
                activeforeground=t["text_fg"],
            )
        self.btn_search.configure(bg=t["accent"], fg=t["accent_fg"], activebackground=t["accent"])

    def run_search(self) -> None:
        if not self.app.docs:
            self.info_lbl.config(text="Belum ada tab file yang terbuka.")
            return
        query = self.query_var.get()
        if not query:
            self.info_lbl.config(text="Masukkan kata kunci dulu.")
            return
        self.app._sync_editor_to_model()
        docs_to_scan = list(self.app.docs) if self.all_files_var.get() else [self.app.current_doc]
        self.tree.delete(*self.tree.get_children())
        self._results.clear()

        flags = 0 if self.case_var.get() else re.IGNORECASE
        pattern = re.compile(re.escape(query), flags)
        matched_subs = set()

        for doc in docs_to_scan:
            for s_idx, sub in enumerate(doc.subs):
                for line_idx, line in enumerate(sub.content.splitlines(), start=1):
                    for m in pattern.finditer(line):
                        matched_subs.add((id(doc), s_idx))
                        snippet = line.strip()
                        if len(snippet) > 110:
                            start = max(0, m.start() - 30)
                            snippet = ("..." if start > 0 else "") + line[start : m.end() + 60].strip()
                        loc = f"{doc.display_name} › {sub.name}"
                        self.tree.insert("", "end", values=(loc, line_idx, snippet))
                        self._results.append((doc, s_idx, line_idx, m.start(), m.end()))
                        if len(self._results) >= 1000:
                            self.info_lbl.config(text=f"1.000 hasil pertama ({len(matched_subs)} sub-tab).")
                            return

        total = len(self._results)
        if total == 0:
            scope = "semua file terbuka" if self.all_files_var.get() else self.app.current_doc.display_name
            self.info_lbl.config(text=f"'{query}' nggak ketemu di {scope}.")
        else:
            self.info_lbl.config(
                text=f"Ketemu {format_number_id(total)} cocok di {len(matched_subs)} sub-tab. Klik hasil buat lompat."
            )

    def _jump_selected(self, keep_focus: bool = False) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        idx = self.tree.index(sel[0])
        if 0 <= idx < len(self._results):
            doc_obj, s_idx, line_no, col_start, col_end = self._results[idx]
            if not self.app.jump_to_location(doc_obj, s_idx, line_no, col_start, col_end):
                self.info_lbl.config(text="Tab file itu udah ditutup.")
                return
            if not keep_focus:
                self.app.editor.focus_set()

    def close(self) -> None:
        self.app.editor.tag_remove("search_hit", "1.0", "end")
        self.app.global_search_dialog = None
        self.destroy()


class FontDialog(tk.Toplevel):
    """
    Panel Text Formatting (Font) ala Notepad Windows 11:
    - Header collapsible: Aa Font
    - Family (dropdown dengan filter pencarian langsung)
    - Style (Regular / Italic / Bold / Bold Italic)
    - Size (dropdown 8..72 + bisa diketik manual)
    - Live Preview + live apply ke editor, dengan Simpan / Batal / Reset Default
    """

    def __init__(self, app: "NotepadTabApp") -> None:
        super().__init__(app.root)
        self.withdraw()  # Sembunyikan selama inisialisasi agar tidak kedip-kedip
        self.app = app
        self.title("Text Formatting")
        self.resizable(False, False)
        apply_window_icon(self)
        self.transient(app.root)

        self._all_fonts = app.get_system_fonts()
        self._font_lookup = {f.lower(): f for f in self._all_fonts}

        self._orig_state = (app.font_family, app.font_style, app.font_size)
        self._cur_family = app.font_family
        self._cur_style = app.font_style
        self._cur_size = app.font_size
        self._expanded = True
        self._last_pos: Optional[Tuple[int, int]] = None
        self._is_updating = False
        self._font_debounce_id: Optional[str] = None

        w, s = FONT_STYLES.get(self._cur_style, ("normal", "roman"))
        self.preview_font = tkfont.Font(
            root=self, family=self._cur_family, size=min(self._cur_size, 28), weight=w, slant=s
        )

        self.outer = tk.Frame(self, padx=18, pady=16, bd=0, highlightthickness=0)
        self.outer.pack(fill="both", expand=True)

        self.lbl_title = tk.Label(
            self.outer, text="Text Formatting", anchor="w", font=(UI_FONT, 13, "bold")
        )
        self.lbl_title.pack(fill="x", pady=(0, 12))

        self.card_border = tk.Frame(self.outer, width=540, bd=0, highlightthickness=0)
        self.card_border.pack(fill="x")

        self.card = tk.Frame(self.card_border, bd=0, highlightthickness=0)
        self.card.pack(fill="both", expand=True, padx=1, pady=1)

        self.card_header = tk.Frame(self.card, padx=16, pady=12, cursor="hand2")
        self.card_header.pack(fill="x")

        self.lbl_aa = tk.Label(
            self.card_header, text="Aa", font=(UI_FONT, 11), cursor="hand2"
        )
        self.lbl_aa.pack(side="left", padx=(0, 12))

        self.lbl_font_hdr = tk.Label(
            self.card_header, text="Font", font=(UI_FONT, 10), cursor="hand2"
        )
        self.lbl_font_hdr.pack(side="left")

        self.hdr_chevron = tk.Canvas(
            self.card_header, width=18, height=18, bd=0, highlightthickness=0, cursor="hand2"
        )
        self.hdr_chevron.pack(side="right")

        for hw in (self.card_header, self.lbl_aa, self.lbl_font_hdr, self.hdr_chevron):
            hw.bind("<Button-1>", lambda _e: self._toggle_expand())

        self.card_body = tk.Frame(self.card, bd=0, highlightthickness=0)
        self.card_body.pack(fill="x")

        self._dividers: List[tk.Frame] = []
        self._row_frames: List[tk.Frame] = []
        self._row_labels: List[tk.Label] = []

        self._add_divider()
        r_fam = self._add_row("Family")
        self.family_dd = PillDropdown(
            r_fam,
            values=self._all_fonts,
            theme=app.theme,
            width=230,
            height=34,
            editable=True,
            searchable=True,
            max_visible=10,
            initial=self._cur_family,
            on_change=self._on_family_change,
            on_before_open=self._close_other_dropdowns,
        )
        self.family_dd.pack(side="right")

        self._add_divider()
        r_sty = self._add_row("Style")
        self.style_dd = PillDropdown(
            r_sty,
            values=list(FONT_STYLES.keys()),
            theme=app.theme,
            width=230,
            height=34,
            editable=False,
            max_visible=4,
            initial=self._cur_style,
            on_change=self._on_style_change,
            on_before_open=self._close_other_dropdowns,
        )
        self.style_dd.pack(side="right")

        self._add_divider()
        r_sz = self._add_row("Size")
        self.size_dd = PillDropdown(
            r_sz,
            values=FONT_SIZES,
            theme=app.theme,
            width=230,
            height=34,
            editable=True,
            numeric_mode=True,
            max_visible=10,
            initial=str(self._cur_size),
            on_change=self._on_size_change,
            on_before_open=self._close_other_dropdowns,
        )
        self.size_dd.pack(side="right")

        self._add_divider()
        self.preview_frame = tk.Frame(self.card_body, width=538, height=78, bd=0, highlightthickness=0)
        self.preview_frame.pack(fill="x")
        self.preview_frame.pack_propagate(False)

        self.lbl_preview = tk.Label(
            self.preview_frame,
            text="Suara ombak laut menenangkan jiwaku.",
            font=self.preview_font,
            anchor="center",
        )
        self.lbl_preview.pack(expand=True, fill="both", padx=16, pady=(6, 0))

        self.lbl_preview_note = tk.Label(
            self.preview_frame, text="", font=(UI_FONT, 7), anchor="center"
        )
        self.lbl_preview_note.pack(side="bottom", pady=(0, 4))

        self.footer = tk.Frame(self.outer, pady=12, bd=0, highlightthickness=0)
        self.footer.pack(fill="x", pady=(4, 0))

        self.btn_reset = tk.Button(
            self.footer,
            text="Reset Default",
            command=self._reset_default,
            relief="flat",
            font=(UI_FONT, 9),
            padx=12,
            pady=5,
            cursor="hand2",
        )
        self.btn_reset.pack(side="left")

        self.btn_save = tk.Button(
            self.footer,
            text="Simpan",
            width=11,
            command=self._save_and_close,
            relief="flat",
            font=(UI_FONT, 9, "bold"),
            padx=8,
            pady=5,
            cursor="hand2",
        )
        self.btn_save.pack(side="right", padx=(8, 0))

        self.btn_cancel = tk.Button(
            self.footer,
            text="Batal",
            width=10,
            command=self._cancel_and_close,
            relief="flat",
            font=(UI_FONT, 9),
            padx=8,
            pady=5,
            cursor="hand2",
        )
        self.btn_cancel.pack(side="right")

        self._dropdowns = [self.family_dd, self.style_dd, self.size_dd]

        click_close_targets = [
            self.outer, self.lbl_title, self.card, self.card_header,
            self.preview_frame, self.lbl_preview, self.lbl_preview_note,
            self.footer, *self._row_frames, *self._row_labels, *self._dividers,
        ]
        for w in click_close_targets:
            w.bind("<Button-1>", lambda _e: self._close_other_dropdowns(None), add="+")

        self.bind("<Escape>", self._on_escape)
        self.bind("<Configure>", self._on_configure)
        self.bind("<FocusOut>", self._on_dialog_focus_out)
        self.protocol("WM_DELETE_WINDOW", self._cancel_and_close)

        self.apply_theme(app.theme)
        self._update_preview_and_editor()

        self.update_idletasks()
        px = app.root.winfo_rootx() + (app.root.winfo_width() - self.winfo_reqwidth()) // 2
        py = app.root.winfo_rooty() + (app.root.winfo_height() - self.winfo_reqheight()) // 3
        self.geometry(f"+{max(0, px)}+{max(0, py)}")
        self.update_idletasks()
        self.deiconify()  # Tampilkan sekali setelah posisi & isi siap (anti-kedip)
        self.lift()
        self._last_pos = (self.winfo_rootx(), self.winfo_rooty())
        self.family_dd.entry.focus_set() if self.family_dd.entry else self.focus_set()

    def _add_divider(self) -> None:
        div = tk.Frame(self.card_body, height=1, bd=0, highlightthickness=0)
        div.pack(fill="x")
        self._dividers.append(div)

    def _add_row(self, label_text: str) -> tk.Frame:
        row = tk.Frame(self.card_body, padx=22, pady=12, bd=0, highlightthickness=0)
        row.pack(fill="x")
        lbl = tk.Label(row, text=label_text, font=(UI_FONT, 9), anchor="w")
        lbl.pack(side="left")
        self._row_frames.append(row)
        self._row_labels.append(lbl)
        return row

    def _close_other_dropdowns(self, active: Optional[PillDropdown]) -> None:
        for dd in self._dropdowns:
            if dd is not active and dd.is_open:
                dd.close_popup()

    def _draw_hdr_chevron(self) -> None:
        t = self.app.theme
        self.hdr_chevron.configure(bg=t["card_bg"])
        self.hdr_chevron.delete("all")
        if self._expanded:
            self.hdr_chevron.create_line(4, 11, 9, 6, 14, 11, fill=t["text_fg"], width=1)
        else:
            self.hdr_chevron.create_line(4, 7, 9, 12, 14, 7, fill=t["text_fg"], width=1)

    def _toggle_expand(self) -> None:
        self._close_other_dropdowns(None)
        self._expanded = not self._expanded
        if self._expanded:
            self.card_body.pack(fill="x")
        else:
            self.card_body.pack_forget()
        self._draw_hdr_chevron()
        self.update_idletasks()
        self.geometry("")

    def _on_configure(self, event: tk.Event) -> None:
        if event.widget is not self or self._is_updating:
            return
        cur = (self.winfo_rootx(), self.winfo_rooty())
        if self._last_pos is not None and (
            abs(cur[0] - self._last_pos[0]) > 6 or abs(cur[1] - self._last_pos[1]) > 6
        ):
            self._close_other_dropdowns(None)
        self._last_pos = cur

    def _on_dialog_focus_out(self, _event=None) -> None:
        if self._is_updating:
            return
        try:
            self.after(220, self._check_focus_lost)
        except tk.TclError:
            pass

    def _check_focus_lost(self) -> None:
        if not self.winfo_exists():
            return
        try:
            focused = self.focus_displayof()
            if focused is None:
                return
            top = focused.winfo_toplevel()
            if top is self:
                return
            if any(dd.is_open and dd._popup is top for dd in self._dropdowns):
                return
            self._close_other_dropdowns(None)
        except tk.TclError:
            pass

    def _on_escape(self, _event=None) -> str:
        if any(dd.is_open for dd in self._dropdowns):
            self._close_other_dropdowns(None)
            return "break"
        self._cancel_and_close()
        return "break"

    def _on_family_change(self, val: str) -> None:
        canonical = self._font_lookup.get(val.lower())
        if canonical is None:
            return
        self._cur_family = canonical
        self._update_preview_and_editor()

    def _on_style_change(self, val: str) -> None:
        if val not in FONT_STYLES:
            return
        self._cur_style = val
        self._update_preview_and_editor()

    def _on_size_change(self, val: str) -> None:
        parsed = parse_font_size(val)
        if parsed is None:
            return
        self._cur_size = parsed
        self._update_preview_and_editor()

    def _schedule_apply_font(self) -> None:
        if self._font_debounce_id is not None:
            try:
                self.after_cancel(self._font_debounce_id)
            except tk.TclError:
                pass
        self._font_debounce_id = self.after(60, self._apply_font_now)

    def _apply_font_now(self) -> None:
        self._font_debounce_id = None
        if not self.winfo_exists():
            return
        self._is_updating = True
        try:
            self.app.set_editor_font(self._cur_family, self._cur_style, self._cur_size, save=False)
        finally:
            self._is_updating = False

    def _update_preview_and_editor(self) -> None:
        if self._is_updating:
            return
        self._is_updating = True
        try:
            weight, slant = FONT_STYLES.get(self._cur_style, ("normal", "roman"))
            preview_sz = min(self._cur_size, 28)
            try:
                self.preview_font.configure(
                    family=self._cur_family, size=preview_sz, weight=weight, slant=slant
                )
            except tk.TclError:
                pass
            if self._cur_size > 28:
                self.lbl_preview_note.config(text=f"Ukuran asli {self._cur_size} pt (pratinjau 28 pt)")
            else:
                self.lbl_preview_note.config(text="")
        finally:
            self._is_updating = False
        self._schedule_apply_font()

    def sync_from_app(self) -> None:
        self._cur_family = self.app.font_family
        self._cur_style = self.app.font_style
        self._cur_size = self.app.font_size
        self.family_dd.set(self._cur_family)
        self.style_dd.set(self._cur_style)
        self.size_dd.set(str(self._cur_size))
        self._update_preview_and_editor()

    def _reset_default(self) -> None:
        self._close_other_dropdowns(None)
        self._cur_family = self.app.default_font_family
        self._cur_style = DEFAULT_FONT_STYLE
        self._cur_size = DEFAULT_FONT_SIZE
        self.family_dd.set(self._cur_family)
        self.style_dd.set(self._cur_style)
        self.size_dd.set(str(self._cur_size))
        self._update_preview_and_editor()

    def _save_and_close(self) -> None:
        self._close_other_dropdowns(None)
        typed_fam = self._font_lookup.get(self.family_dd.get().lower())
        if typed_fam is not None:
            self._cur_family = typed_fam
        typed_sz = parse_font_size(self.size_dd.get())
        if typed_sz is not None:
            self._cur_size = typed_sz
        self.app.set_editor_font(self._cur_family, self._cur_style, self._cur_size, save=True)
        self.app.font_dialog = None
        self.destroy()

    def _cancel_and_close(self) -> None:
        self._close_other_dropdowns(None)
        self.app.set_editor_font(*self._orig_state, save=False)
        self.app.font_dialog = None
        self.destroy()

    def apply_theme(self, t: Dict[str, str]) -> None:
        self.configure(bg=t["editor_bg"])
        self.outer.configure(bg=t["editor_bg"])
        self.lbl_title.configure(bg=t["editor_bg"], fg=t["text_fg"])
        self.card_border.configure(bg=t["card_border"])
        self.card.configure(bg=t["card_bg"])
        self.card_header.configure(bg=t["card_bg"])
        self.lbl_aa.configure(bg=t["card_bg"], fg=t["text_fg"])
        self.lbl_font_hdr.configure(bg=t["card_bg"], fg=t["text_fg"])
        self.card_body.configure(bg=t["card_bg"])
        self._draw_hdr_chevron()

        for div in self._dividers:
            div.configure(bg=t["card_border"])
        for rf in self._row_frames:
            rf.configure(bg=t["card_bg"])
        for rl in self._row_labels:
            rl.configure(bg=t["card_bg"], fg=t["text_fg"])

        self.preview_frame.configure(bg=t["editor_bg"])
        self.lbl_preview.configure(bg=t["editor_bg"], fg=t["editor_fg"])
        self.lbl_preview_note.configure(bg=t["editor_bg"], fg=t["muted_fg"])

        self.footer.configure(bg=t["editor_bg"])
        self.btn_reset.configure(
            bg=t["btn_bg"],
            fg=t["text_fg"],
            activebackground=t["btn_hover"],
            activeforeground=t["text_fg"],
        )
        self.btn_cancel.configure(
            bg=t["btn_bg"],
            fg=t["text_fg"],
            activebackground=t["btn_hover"],
            activeforeground=t["text_fg"],
        )
        self.btn_save.configure(
            bg=t["accent"],
            fg=t["accent_fg"],
            activebackground=t["accent"],
            activeforeground=t["accent_fg"],
        )
        for dd in self._dropdowns:
            dd.apply_theme(t)


class PinnedTabsDialog(tk.Toplevel):
    """Kelola daftar tab pin startup tanpa batas jumlah."""

    def __init__(self, app: "NotepadTabApp") -> None:
        super().__init__(app.root)
        self.app = app
        self.title("Kelola Tab Pin Startup")
        self.geometry("620x380")
        self.minsize(440, 260)
        apply_window_icon(self)
        self.transient(app.root)

        self.outer = tk.Frame(self, padx=14, pady=12)
        self.outer.pack(fill="both", expand=True)

        self.lbl_title = tk.Label(
            self.outer,
            text="Tab Pin Startup (dibuka otomatis saat Chronicle Notes dibuka, tanpa batas jumlah)",
            anchor="w",
            font=(UI_FONT, 9, "bold"),
        )
        self.lbl_title.pack(fill="x", pady=(0, 8))

        self.mid = tk.Frame(self.outer)
        self.mid.pack(fill="both", expand=True)

        self.listbox = tk.Listbox(
            self.mid,
            bd=1,
            relief="solid",
            highlightthickness=0,
            activestyle="none",
            font=(UI_FONT, 9),
        )
        self.vsb = ttk.Scrollbar(
            self.mid, orient="vertical", command=self.listbox.yview, style="Thin.Vertical.TScrollbar"
        )
        self.listbox.configure(yscrollcommand=self.vsb.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        self.vsb.pack(side="right", fill="y")

        self.btn_row = tk.Frame(self.outer, pady=10)
        self.btn_row.pack(fill="x")

        self.btn_add = tk.Button(self.btn_row, text="Tambah File...", relief="flat", font=(UI_FONT, 9), padx=10, pady=4, command=self._add_file)
        self.btn_add.pack(side="left", padx=(0, 4))
        self.btn_open = tk.Button(self.btn_row, text="Buka", relief="flat", font=(UI_FONT, 9), padx=10, pady=4, command=self._open_selected)
        self.btn_open.pack(side="left", padx=4)
        self.btn_up = tk.Button(self.btn_row, text="Naik", relief="flat", font=(UI_FONT, 9), padx=10, pady=4, command=lambda: self._move(-1))
        self.btn_up.pack(side="left", padx=4)
        self.btn_down = tk.Button(self.btn_row, text="Turun", relief="flat", font=(UI_FONT, 9), padx=10, pady=4, command=lambda: self._move(1))
        self.btn_down.pack(side="left", padx=4)
        self.btn_del = tk.Button(self.btn_row, text="Hapus Pin", relief="flat", font=(UI_FONT, 9), padx=10, pady=4, command=self._remove_selected)
        self.btn_del.pack(side="left", padx=4)
        self.btn_close = tk.Button(self.btn_row, text="Tutup", relief="flat", font=(UI_FONT, 9), padx=12, pady=4, command=self.close)
        self.btn_close.pack(side="right")

        self.lbl_info = tk.Label(self.outer, text="", anchor="w", font=(UI_FONT, 8))
        self.lbl_info.pack(fill="x")

        self.listbox.bind("<Double-1>", lambda _e: self._open_selected())
        self.bind("<Escape>", lambda _e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)

        self.apply_theme(app.theme)
        self.refresh()

    def refresh(self) -> None:
        self.listbox.delete(0, "end")
        for p in self.app.pinned_paths:
            exists_mark = "" if os.path.exists(p) else "  [file nggak ditemukan]"
            self.listbox.insert("end", f"{p}{exists_mark}")
        self.lbl_info.config(text=f"Total pin aktif: {len(self.app.pinned_paths)} tab.")

    def _add_file(self) -> None:
        paths = filedialog.askopenfilenames(
            parent=self,
            title="Pilih File untuk Di-pin saat Startup",
            filetypes=[("File Teks (*.txt)", "*.txt"), ("Semua File (*.*)", "*.*")],
        )
        if not paths:
            return
        added = 0
        existing = {norm_path_key(p) for p in self.app.pinned_paths}
        for p in paths:
            ap = os.path.abspath(p)
            k = norm_path_key(ap)
            if k not in existing:
                self.app.pinned_paths.append(ap)
                existing.add(k)
                added += 1
        if added:
            self.app._persist_settings()
            self.app._rebuild_file_tabs()
            self.refresh()

    def _open_selected(self) -> None:
        sel = self.listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        if 0 <= idx < len(self.app.pinned_paths):
            path = self.app.pinned_paths[idx]
            if os.path.exists(path):
                self.app._open_filepath(path)
            else:
                self.lbl_info.config(text=f"File nggak ketemu: {path}")

    def _move(self, delta: int) -> None:
        sel = self.listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        new_idx = idx + delta
        if not (0 <= new_idx < len(self.app.pinned_paths)):
            return
        items = self.app.pinned_paths
        items[idx], items[new_idx] = items[new_idx], items[idx]
        self.app._persist_settings()
        self.refresh()
        self.listbox.selection_set(new_idx)
        self.listbox.activate(new_idx)
        self.listbox.see(new_idx)

    def _remove_selected(self) -> None:
        sel = self.listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        if 0 <= idx < len(self.app.pinned_paths):
            del self.app.pinned_paths[idx]
            self.app._persist_settings()
            self.app._rebuild_file_tabs()
            self.refresh()
            if self.app.pinned_paths:
                nxt = min(idx, len(self.app.pinned_paths) - 1)
                self.listbox.selection_set(nxt)

    def apply_theme(self, t: Dict[str, str]) -> None:
        self.configure(bg=t["toolbar_bg"])
        self.outer.configure(bg=t["toolbar_bg"])
        self.mid.configure(bg=t["toolbar_bg"])
        self.btn_row.configure(bg=t["toolbar_bg"])
        self.lbl_title.configure(bg=t["toolbar_bg"], fg=t["text_fg"])
        self.lbl_info.configure(bg=t["toolbar_bg"], fg=t["muted_fg"])
        self.listbox.configure(
            bg=t["entry_bg"],
            fg=t["entry_fg"],
            selectbackground=t["accent"],
            selectforeground=t["accent_fg"],
        )
        for btn in (self.btn_add, self.btn_open, self.btn_up, self.btn_down, self.btn_del):
            btn.configure(
                bg=t["btn_bg"],
                fg=t["text_fg"],
                activebackground=t["btn_hover"],
                activeforeground=t["text_fg"],
            )
        self.btn_close.configure(
            bg=t["accent"],
            fg=t["accent_fg"],
            activebackground=t["accent"],
            activeforeground=t["accent_fg"],
        )

    def close(self) -> None:
        self.app.pinned_dialog = None
        self.destroy()


class RestoreVersionDialog(tk.Toplevel):
    """Daftar versi cadangan sebuah file + pratinjau, lalu pulihkan versi yang dipilih."""

    def __init__(self, app: "NotepadTabApp", doc: Document) -> None:
        super().__init__(app.root)
        self.app = app
        self.doc = doc
        self.versions: List[Dict[str, object]] = []
        self.title("Pulihkan Versi Sebelumnya")
        self.geometry("820x460")
        self.minsize(580, 320)
        apply_window_icon(self)
        self.transient(app.root)

        self.outer = tk.Frame(self, padx=14, pady=12)
        self.outer.pack(fill="both", expand=True)

        self.lbl_title = tk.Label(
            self.outer,
            text=f"Versi cadangan: {doc.display_name}",
            anchor="w",
            font=(UI_FONT, 9, "bold"),
        )
        self.lbl_title.pack(fill="x", pady=(0, 8))

        self.btn_row = tk.Frame(self.outer, pady=10)
        self.btn_row.pack(fill="x", side="bottom")
        self.lbl_info = tk.Label(self.outer, text="", anchor="w", font=(UI_FONT, 8))
        self.lbl_info.pack(fill="x", side="bottom")

        self.mid = tk.Frame(self.outer)
        self.mid.pack(fill="both", expand=True)

        self.list_frame = tk.Frame(self.mid)
        self.list_frame.pack(side="left", fill="y", padx=(0, 10))
        self.listbox = tk.Listbox(
            self.list_frame,
            width=30,
            bd=1,
            relief="solid",
            highlightthickness=0,
            activestyle="none",
            exportselection=False,
            font=(UI_FONT, 9),
        )
        self.list_vsb = ttk.Scrollbar(
            self.list_frame, orient="vertical", command=self.listbox.yview, style="Thin.Vertical.TScrollbar"
        )
        self.listbox.configure(yscrollcommand=self.list_vsb.set)
        self.listbox.pack(side="left", fill="y")
        self.list_vsb.pack(side="right", fill="y")

        self.prev_frame = tk.Frame(self.mid)
        self.prev_frame.pack(side="left", fill="both", expand=True)
        self.preview = tk.Text(
            self.prev_frame,
            wrap="word",
            bd=1,
            relief="solid",
            highlightthickness=0,
            padx=8,
            pady=6,
            font=(UI_FONT, 9),
            state="disabled",
        )
        self.prev_vsb = ttk.Scrollbar(
            self.prev_frame, orient="vertical", command=self.preview.yview, style="Thin.Vertical.TScrollbar"
        )
        self.preview.configure(yscrollcommand=self.prev_vsb.set)
        self.preview.pack(side="left", fill="both", expand=True)
        self.prev_vsb.pack(side="right", fill="y")

        self.btn_restore = tk.Button(
            self.btn_row, text="Pulihkan Versi Ini", relief="flat", font=(UI_FONT, 9),
            padx=12, pady=4, command=self._restore_selected,
        )
        self.btn_restore.pack(side="left")
        self.btn_close = tk.Button(
            self.btn_row, text="Tutup", relief="flat", font=(UI_FONT, 9),
            padx=12, pady=4, command=self.close,
        )
        self.btn_close.pack(side="right")

        self.listbox.bind("<<ListboxSelect>>", lambda _e: self._show_preview())
        self.listbox.bind("<Double-1>", lambda _e: self._restore_selected())
        self.bind("<Escape>", lambda _e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)

        self.apply_theme(app.theme)
        self.refresh()

    def refresh(self) -> None:
        self.versions = list_backup_versions(self.doc.filepath) if self.doc.filepath else []
        self.listbox.delete(0, "end")
        for v in self.versions:
            self.listbox.insert(
                "end", f"{format_backup_time(backup_version_time(v))}  ·  {int(v['size']) // 1024 + 1} KB"
            )
        if self.versions:
            self.listbox.selection_set(0)
            self.listbox.activate(0)
            self.lbl_info.config(
                text=f"{len(self.versions)} versi tersimpan (maks. {MAX_BACKUP_VERSIONS}). "
                "Isi saat ini diamankan dulu sebelum dipulihkan."
            )
            self._show_preview()
        else:
            self._set_preview("")
            self.lbl_info.config(text="Belum ada cadangan. Cadangan dibuat otomatis tiap file disimpan.")

    def _set_preview(self, text: str) -> None:
        self.preview.configure(state="normal")
        self.preview.delete("1.0", "end")
        self.preview.insert("1.0", text)
        self.preview.configure(state="disabled")

    def _selected_version(self) -> Optional[Dict[str, object]]:
        sel = self.listbox.curselection()
        if not sel or not (0 <= sel[0] < len(self.versions)):
            return None
        return self.versions[sel[0]]

    def _show_preview(self) -> None:
        v = self._selected_version()
        if v is None:
            return
        try:
            raw, _enc = read_txt_with_fallback(str(v["path"]))
        except Exception as exc:
            self._set_preview(f"Tidak bisa membaca cadangan ini:\n{exc}")
            return
        limit = 30000
        shown = raw if len(raw) <= limit else raw[:limit] + "\n\n… (pratinjau dipotong, versi lengkap tetap dipulihkan utuh)"
        self._set_preview(shown)

    def _restore_selected(self) -> None:
        v = self._selected_version()
        if v is None:
            return
        when = format_backup_time(backup_version_time(v))
        if not messagebox.askyesno(
            "Pulihkan Versi",
            f"Ganti isi file '{self.doc.display_name}' dengan versi {when}?\n\n"
            "Isi saat ini disimpan dulu sebagai versi cadangan, jadi masih bisa dikembalikan.\n"
            "Hasil pemulihan baru tertulis ke file setelah kamu menyimpan (Ctrl+S).",
            parent=self,
        ):
            return
        if self.app.restore_backup_version(self.doc, str(v["path"])):
            self.close()

    def apply_theme(self, t: Dict[str, str]) -> None:
        for w in (self, self.outer, self.mid, self.list_frame, self.prev_frame, self.btn_row):
            w.configure(bg=t["toolbar_bg"])
        self.lbl_title.configure(bg=t["toolbar_bg"], fg=t["text_fg"])
        self.lbl_info.configure(bg=t["toolbar_bg"], fg=t["muted_fg"])
        self.listbox.configure(
            bg=t["entry_bg"], fg=t["entry_fg"],
            selectbackground=t["accent"], selectforeground=t["accent_fg"],
        )
        self.preview.configure(bg=t["entry_bg"], fg=t["entry_fg"], insertbackground=t["entry_fg"])
        self.btn_restore.configure(
            bg=t["accent"], fg=t["accent_fg"], activebackground=t["accent"], activeforeground=t["accent_fg"]
        )
        self.btn_close.configure(
            bg=t["btn_bg"], fg=t["text_fg"], activebackground=t["btn_hover"], activeforeground=t["text_fg"]
        )

    def close(self) -> None:
        self.app.restore_dialog = None
        self.destroy()


# ---------------------------------------------------------------------------
# Aplikasi Utama NotepadTab / Chronicle Notes
# ---------------------------------------------------------------------------

class NotepadTabApp:
    def __init__(
        self,
        root: tk.Tk,
        initial_files: Optional[List[str]] = None,
        is_secondary_window: bool = False,
    ) -> None:
        self.root = root
        self.root.geometry("980x620")
        self.root.minsize(420, 340)
        self._is_secondary_window = is_secondary_window

        self.theme_name = "dark"
        self.theme_var = tk.StringVar(value="dark")
        self.word_wrap_var = tk.BooleanVar(value=True)
        self.always_on_top_var = tk.BooleanVar(value=False)
        self.smart_pair_var = tk.BooleanVar(value=False)
        self.split_view_active: bool = False
        self.split_sub_idx: int = -1
        self._split_loading: bool = False
        self.split_frame: Optional[tk.Frame] = None
        self.split_editor: Optional[tk.Text] = None
        self.split_sub_label: Optional[tk.Label] = None
        self.split_header: Optional[tk.Frame] = None
        self.split_divider: Optional[tk.Frame] = None
        self.split_divider_line: Optional[tk.Frame] = None
        self.split_vsb: Optional[ThinVScroll] = None
        self.split_ratio: float = 0.5
        self._split_dragging: bool = False
        try:
            _sr = float(load_settings().get("split_ratio", 0.5))
            if 0.05 <= _sr <= 0.95:
                self.split_ratio = _sr
        except (TypeError, ValueError):
            pass
        self.tab_search_var = tk.StringVar(value="")
        self.pinned_paths: List[str] = []
        self.auto_save_files: bool = False
        self.restore_session: bool = False
        self.max_restore_tabs: int = 5
        self.last_session: List[Dict[str, object]] = []
        self.recent_files: List[str] = []
        self._font_save_after_id: Optional[str] = None
        self._drop_target: Optional[_Win32DropTarget] = None

        self._system_fonts: Optional[List[str]] = None
        self.default_font_family = self._pick_default_font()
        self.font_family = self.default_font_family
        self.font_style = DEFAULT_FONT_STYLE
        self.font_size = DEFAULT_FONT_SIZE
        self._load_saved_font()

        w, s = FONT_STYLES.get(self.font_style, ("normal", "roman"))
        self.editor_font = tkfont.Font(
            root=self.root,
            family=self.font_family,
            size=self.font_size,
            weight=w,
            slant=s,
        )

        self.docs: List[Document] = []
        self.active_doc_idx = 0
        self._loading_editor = False
        self._search_bar_visible = False
        self._is_empty_view = False
        self._status_after_id: Optional[str] = None
        self._status_note_after_id: Optional[str] = None
        self._status_note_text: str = ""
        self._recovery_after_id: Optional[str] = None
        self._recovery_dirty: bool = False
        self._hl_save_after_id: Optional[str] = None
        self._maintenance_after_id: Optional[str] = None
        self._last_file_click: Tuple[int, float] = (-1, 0.0)
        self._last_sub_click: Tuple[int, float] = (-1, 0.0)
        self._file_tab_widgets: List[Tuple[int, tk.Frame, Dict[str, object]]] = []
        self._sub_tab_widgets: List[Tuple[int, tk.Frame, Dict[str, object]]] = []
        self._drag: Optional[Dict[str, object]] = None
        self._drag_ghost_win: Optional[tk.Toplevel] = None
        self._drag_indicator_win: Optional[tk.Toplevel] = None
        self._active_popup: Optional[FlatPopupMenu] = None

        self.find_dialog: Optional[FindReplaceDialog] = None
        self.global_search_dialog: Optional[GlobalSearchDialog] = None
        self.font_dialog: Optional[FontDialog] = None
        self.pinned_dialog: Optional[PinnedTabsDialog] = None
        self.restore_dialog: Optional[RestoreVersionDialog] = None

        self.style = ttk.Style(self.root)
        try:
            self.style.theme_use("clam")
        except tk.TclError:
            pass

        self._build_ui()
        self._bind_shortcuts()

        missing_pins = 0
        if not is_secondary_window and self.pinned_paths:
            for p in list(self.pinned_paths):
                if os.path.isfile(p):
                    self._open_filepath(
                        os.path.abspath(p), render_now=False, record_recent=False
                    )
                else:
                    missing_pins += 1

        if not is_secondary_window:
            self._restore_last_session()

        if initial_files:
            for p in initial_files:
                if os.path.isfile(p):
                    self._open_filepath(os.path.abspath(p), render_now=False)

        self._apply_theme()
        self._render_all()

        if not is_secondary_window:
            self._check_startup_recovery()
        if missing_pins > 0:
            self._show_status_note(f"{missing_pins} tab pin nggak ketemu di disk", duration_ms=5000)

        self._drop_target = _Win32DropTarget(self.root, self._handle_dropped_files)
        self._schedule_maintenance_tick()
        self.root.protocol("WM_DELETE_WINDOW", self.on_exit)
        if self.docs:
            self.editor.focus_set()

    @property
    def theme(self) -> Dict[str, str]:
        return THEMES[self.theme_name]

    @property
    def current_doc(self) -> Document:
        self.active_doc_idx = max(0, min(self.active_doc_idx, len(self.docs) - 1))
        return self.docs[self.active_doc_idx]

    @property
    def current_sub(self) -> SubTab:
        doc = self.current_doc
        doc.active_sub = max(0, min(doc.active_sub, len(doc.subs) - 1))
        return doc.subs[doc.active_sub]

    def _load_saved_font(self) -> None:
        saved = load_settings()
        lookup = {f.lower(): f for f in self.get_system_fonts()}
        raw_fam = saved.get("font_family")
        if isinstance(raw_fam, str) and raw_fam.lower() in lookup:
            self.font_family = lookup[raw_fam.lower()]
        raw_sty = saved.get("font_style")
        if isinstance(raw_sty, str) and raw_sty in FONT_STYLES:
            self.font_style = raw_sty
        raw_sz = saved.get("font_size")
        parsed_sz = parse_font_size(str(raw_sz)) if raw_sz is not None else None
        if parsed_sz is not None:
            self.font_size = parsed_sz
        raw_theme = saved.get("theme")
        if isinstance(raw_theme, str) and raw_theme in THEMES:
            self.theme_name = raw_theme
            self.theme_var.set(raw_theme)
        raw_pins = saved.get("pinned_tabs")
        if isinstance(raw_pins, list):
            seen = set()
            loaded_pins: List[str] = []
            for p in raw_pins:
                if isinstance(p, str) and p.strip():
                    ap = os.path.abspath(p.strip())
                    key = norm_path_key(ap)
                    if key not in seen:
                        seen.add(key)
                        loaded_pins.append(ap)
            self.pinned_paths = loaded_pins
        raw_auto = saved.get("auto_save_files")
        if isinstance(raw_auto, bool):
            self.auto_save_files = raw_auto
        raw_sp = saved.get("smart_pair")
        if isinstance(raw_sp, bool):
            self.smart_pair_var.set(raw_sp)

        raw_max_rt = saved.get("max_restore_tabs")
        if isinstance(raw_max_rt, int) and 0 <= raw_max_rt <= 10:
            self.max_restore_tabs = raw_max_rt
        raw_restore = saved.get("restore_session")
        if isinstance(raw_restore, bool):
            self.restore_session = raw_restore and self.max_restore_tabs > 0

        raw_session = saved.get("last_session")
        if isinstance(raw_session, list):
            seen_s = set()
            loaded_session: List[Dict[str, object]] = []
            for item in raw_session:
                if not isinstance(item, dict):
                    continue
                sp = item.get("path")
                if not isinstance(sp, str) or not sp.strip():
                    continue
                ap = os.path.abspath(sp.strip())
                key = norm_path_key(ap)
                if key in seen_s:
                    continue
                seen_s.add(key)
                raw_sub = item.get("active_sub", 0)
                sub_idx = int(raw_sub) if isinstance(raw_sub, int) and raw_sub >= 0 else 0
                loaded_session.append({"path": ap, "active_sub": sub_idx})
            self.last_session = loaded_session[:10]

        raw_recent = saved.get("recent_files")
        if isinstance(raw_recent, list):
            seen_r = set()
            loaded_recent: List[str] = []
            for rp in raw_recent:
                if isinstance(rp, str) and rp.strip():
                    ap = os.path.abspath(rp.strip())
                    key = norm_path_key(ap)
                    if key not in seen_r:
                        seen_r.add(key)
                        loaded_recent.append(ap)
            self.recent_files = loaded_recent[:MAX_RECENT_FILES]

    def _persist_settings(self) -> None:
        save_font_settings(
            self.font_family,
            self.font_style,
            self.font_size,
            self.theme_name,
            pinned_tabs=self.pinned_paths,
            auto_save_files=self.auto_save_files,
            restore_session=self.restore_session,
            max_restore_tabs=self.max_restore_tabs,
            last_session=self.last_session,
            recent_files=self.recent_files,
            smart_pair=self.smart_pair_var.get(),
        )

    def _next_untitled_name(self) -> str:
        used_nums = set()
        for d in self.docs:
            m = UNTITLED_RE.match(d.display_name)
            if m:
                used_nums.add(int(m.group(1)))
        n = 1
        while n in used_nums:
            n += 1
        return f"Baru {n}.txt"

    def _make_blank_doc(self) -> Document:
        return Document(filepath=None, untitled_name=self._next_untitled_name())

    def get_system_fonts(self) -> List[str]:
        if self._system_fonts is None:
            fams = sorted(
                {f for f in tkfont.families(self.root) if not f.startswith("@")},
                key=lambda s: s.lower(),
            )
            self._system_fonts = fams or ["TkFixedFont", "Courier New", "Arial"]
        return self._system_fonts

    def _pick_default_font(self) -> str:
        available = {f.lower(): f for f in tkfont.families(self.root)}
        for pref in ("segoe ui", "consolas", "courier new", "tahoma"):
            if pref in available:
                return available[pref]
        return "TkDefaultFont"

    # -----------------------------------------------------------------------
    # Helper Popup Menu Tajam
    # -----------------------------------------------------------------------

    def _close_active_popup(self) -> None:
        if self._active_popup is not None:
            popup = self._active_popup
            self._active_popup = None
            popup.close()

    def _open_popup(
        self, items: List[Optional[Dict[str, object]]], x: int, y: int
    ) -> None:
        self._close_active_popup()

        def cleared() -> None:
            self._active_popup = None

        self._active_popup = FlatPopupMenu(
            self.root, items, self.theme, x, y, on_close=cleared
        )

    # -----------------------------------------------------------------------
    # Desain Antarmuka Minimalis
    # -----------------------------------------------------------------------

    def _build_ui(self) -> None:
        # 1. TAB FILE .txt (paling atas)
        self.file_tab_row = ScrollableStrip(self.root, min_height=34)
        self.file_tab_row.pack(fill="x", side="top")

        # 2. TOOLS BAR
        self.toolbar = tk.Frame(self.root, height=36, bd=0, highlightthickness=0)
        self.toolbar.pack(fill="x", side="top")
        self.toolbar.pack_propagate(False)

        self._tb_menu_btns: List[tk.Label] = []
        self._tb_text_btns: List[tk.Label] = []
        self._tb_seps: List[tk.Frame] = []
        self._tb_icons: List[IconButton] = []

        self.left_tb = tk.Frame(self.toolbar, bd=0, highlightthickness=0)
        self.left_tb.pack(side="left", fill="y", padx=(6, 0))
        self._build_menu_buttons()

        self.right_tb = tk.Frame(self.toolbar, bd=0, highlightthickness=0)
        self.right_tb.pack(side="right", fill="y", padx=(0, 6))

        self.icon_pin = IconButton(
            self.right_tb, "pin", self._toggle_always_on_top_click, "Selalu di atas / Always on Top (Ctrl+Alt+P)"
        )
        self.icon_pin.pack(side="right", padx=1, pady=4)
        self._tb_icons.append(self.icon_pin)

        self.icon_theme = IconButton(
            self.right_tb, "sun", self._toggle_theme_click, "Ganti tema: Gelap → Terang → Obsidian (Ctrl+Alt+T)"
        )
        self.icon_theme.pack(side="right", padx=1, pady=4)
        self._tb_icons.append(self.icon_theme)

        self.icon_save = IconButton(
            self.right_tb, "save", lambda: self.save_document(), "Simpan .txt (Ctrl+S)"
        )
        self.icon_save.pack(side="right", padx=1, pady=4)
        self._tb_icons.append(self.icon_save)

        self.icon_search = IconButton(
            self.right_tb, "search", self.toggle_tab_search_bar, "Cari / filter tab & sub-tab (Ctrl+K)"
        )
        self.icon_search.pack(side="right", padx=1, pady=4)
        self._tb_icons.append(self.icon_search)

        self.center_tb = tk.Frame(self.toolbar, bd=0, highlightthickness=0)
        self.center_tb.pack(side="left", expand=True)

        self.btn_font = self._add_flat_tb_btn(
            "Aa", self.open_font_dialog, "Font / Text Formatting (Ctrl+Alt+F)"
        )
        sep_f = tk.Frame(self.center_tb, width=1, height=16, bd=0, highlightthickness=0)
        sep_f.pack(side="left", padx=4)
        self._tb_seps.append(sep_f)

        self.btn_highlight = self._add_flat_tb_btn(
            "🖍", self.toggle_highlight_selection, "Stabilo/Highlight seleksi (Ctrl+Alt+H) — visual-only di editor"
        )
        self.btn_clear_hl = self._add_flat_tb_btn(
            "✕", self.clear_highlight_selection, "Hapus Highlight pada seleksi / semua (Ctrl+Alt+X)"
        )
        self.btn_checklist = self._add_flat_tb_btn(
            "☐", self.toggle_checklist, "Toggle Checklist [ ] / [x] baris aktif (Ctrl+Alt+C)"
        )
        self.btn_outline = self._add_flat_tb_btn(
            "#", self.open_outline_popup, "Outline # / lompat ke heading (Ctrl+Alt+O)"
        )
        self.btn_stats = self._add_flat_tb_btn(
            "Σ", self.show_quick_stats, "Quick Stats / kata & karakter (Ctrl+Alt+I)"
        )
        self.btn_heading = self._add_flat_tb_btn("H1", self.insert_heading, "Toggle # Judul baris aktif (Ctrl+Alt+J)", bold=True)
        self.btn_list = self._add_flat_tb_btn(
            "•", self.insert_bullet_list, "Toggle • List (Ctrl+Shift+L)", bold=True, fsize=11
        )
        self.btn_num_list = self._add_flat_tb_btn(
            "1.", self.insert_numbered_list, "Toggle 1. List (Ctrl+Shift+O)", bold=True
        )

        self.icon_date = IconButton(
            self.center_tb, "clock", self.insert_datetime, "Sisip Tanggal & Waktu sekarang (F5)"
        )
        self.icon_date.pack(side="left", padx=2, pady=4)
        self._tb_icons.append(self.icon_date)

        self.icon_wave = IconButton(
            self.center_tb, "wave", self.insert_scene_separator, "Sisip garis pemisah (Ctrl+Alt+G)"
        )
        self.icon_wave.pack(side="left", padx=2, pady=4)
        self._tb_icons.append(self.icon_wave)

        sep = tk.Frame(self.center_tb, width=1, height=16, bd=0, highlightthickness=0)
        sep.pack(side="left", padx=6)
        self._tb_seps.append(sep)

        self.btn_move_left = self._add_flat_tb_btn(
            "←", lambda: self._switch_sub_relative(-1), "Pindah ke Sub-Tab kiri (Alt+←)"
        )
        self.btn_move_right = self._add_flat_tb_btn(
            "→", lambda: self._switch_sub_relative(1), "Pindah ke Sub-Tab kanan (Alt+→)"
        )
        self.btn_split = self._add_flat_tb_btn(
            "◫", self.toggle_split_view, "Split View 2 Sub-Tab berdampingan (Ctrl+Alt+S)"
        )

        self.toolbar_border = tk.Frame(self.root, height=1, bd=0, highlightthickness=0)
        self.toolbar_border.pack(fill="x", side="top")

        # 3. BAR CARI TAB (muncul saat Ctrl+K / ikon cari)
        self.tab_search_bar = tk.Frame(self.root, height=30, bd=0, highlightthickness=0, padx=10, pady=4)
        self.lbl_st = tk.Label(self.tab_search_bar, text="Cari tab:", font=(UI_FONT, 8))
        self.lbl_st.pack(side="left", padx=(0, 6))
        self.entry_search_tab = tk.Entry(
            self.tab_search_bar,
            textvariable=self.tab_search_var,
            width=26,
            bd=1,
            relief="solid",
            font=(UI_FONT, 9),
        )
        self.entry_search_tab.pack(side="left")
        self.lbl_st_hint = tk.Label(
            self.tab_search_bar,
            text="Enter: lompat  •  Esc: tutup  •  Ctrl+Shift+F: cari isi teks",
            font=(UI_FONT, 8),
        )
        self.lbl_st_hint.pack(side="left", padx=(10, 0))
        self.btn_close_st = tk.Label(
            self.tab_search_bar, text="×", font=(UI_FONT, 10, "bold"), padx=6, cursor="hand2"
        )
        self.btn_close_st.pack(side="right")
        self.btn_close_st.bind("<Button-1>", lambda _e: self.hide_tab_search_bar())
        self.entry_search_tab.bind("<Return>", lambda _e: self._jump_first_matching_tab())
        self.entry_search_tab.bind("<Escape>", lambda _e: self.hide_tab_search_bar())
        self.tab_search_var.trace_add("write", lambda *_a: self._on_tab_search_changed())

        # 4. SUB-TAB (ramping tanpa tulisan "SUB")
        self.sub_tab_row = ScrollableStrip(self.root, min_height=29)
        self.sub_tab_row.pack(fill="x", side="top")

        # 5. AREA KETIK (plus tampilan kosong saat semua tab ditutup)
        self.editor_frame = tk.Frame(self.root, bd=0, highlightthickness=0)
        self.editor_frame.pack(fill="both", expand=True, side="top")
        self.editor_frame.bind("<Configure>", self._on_editor_frame_configure, add="+")

        self.empty_frame = tk.Frame(self.editor_frame, bd=0, highlightthickness=0)
        self.empty_inner = tk.Frame(self.empty_frame, bd=0, highlightthickness=0)
        self.empty_inner.place(relx=0.5, rely=0.45, anchor="center")

        self.lbl_empty_title = tk.Label(
            self.empty_inner, text="Belum ada tab terbuka", font=(UI_FONT, 12, "bold")
        )
        self.lbl_empty_title.pack(pady=(0, 6))
        self.lbl_empty_sub = tk.Label(
            self.empty_inner,
            text="Klik + atau tekan Ctrl+N untuk tab baru, atau Ctrl+O untuk membuka file .txt",
            font=(UI_FONT, 9),
            wraplength=340,
            justify="center",
        )
        self.lbl_empty_sub.pack()

        self.empty_btn_row = tk.Frame(self.empty_inner, bd=0, highlightthickness=0)
        self.empty_btn_row.pack(pady=(16, 0))

        self._empty_btn_new = self._make_empty_action_btn(
            self.empty_btn_row,
            "File baru",
            self.new_document,
            "Buat tab file baru (Ctrl+N)",
        )
        self._empty_btn_new[0].pack(side="left", padx=(0, 10))

        self._empty_btn_open = self._make_empty_action_btn(
            self.empty_btn_row,
            "Buka",
            self.open_document_dialog,
            "Buka file .txt dari komputer (Ctrl+O)",
        )
        self._empty_btn_open[0].pack(side="left")

        self.editor_hsb = ttk.Scrollbar(
            self.editor_frame, orient="horizontal", style="Thin.Horizontal.TScrollbar"
        )
        self.editor = tk.Text(
            self.editor_frame,
            wrap=tk.WORD,
            undo=True,
            autoseparators=True,
            maxundo=200,
            bd=0,
            highlightthickness=0,
            padx=16,
            pady=12,
            insertwidth=2,
            font=self.editor_font,
            xscrollcommand=self.editor_hsb.set,
        )
        self.editor_vsb = ThinVScroll(self.editor_frame, self.editor, width=8)
        self.editor.configure(yscrollcommand=self.editor_vsb.set)
        self.editor_hsb.configure(command=self.editor.xview)

        self.editor_vsb.pack(side="right", fill="y")
        self.editor.pack(side="left", fill="both", expand=True)

        self.editor.bind("<<Modified>>", self._on_editor_modified)
        self.editor.bind("<KeyRelease>", lambda _e: self._update_cursor_status())
        self.editor.bind("<ButtonRelease-1>", lambda _e: self._update_cursor_status())
        self.editor.bind("<FocusIn>", lambda _e: self._update_cursor_status())
        self.editor.bind("<Button-3>", self._show_editor_context_menu)
        self.editor.bind("<Control-a>", self._select_all)
        self.editor.bind("<Control-A>", self._select_all)
        self.editor.bind("<Control-z>", self._on_ctrl_z)
        self.editor.bind("<Control-Z>", self._on_ctrl_z)
        self.editor.bind("<Control-y>", self._redo)
        self.editor.bind("<Control-Y>", self._redo)
        self.editor.bind("<Control-MouseWheel>", self._on_editor_ctrl_wheel)
        self.editor.bind("<Control-Button-4>", self._on_editor_ctrl_wheel)
        self.editor.bind("<Control-Button-5>", self._on_editor_ctrl_wheel)
        self.editor.bind("<KeyPress>", self._on_editor_smart_pair, add="+")

        # 6. STATUS BAR tipis
        self.status_border = tk.Frame(self.root, height=1, bd=0, highlightthickness=0)
        self.status_border.pack(fill="x", side="top")

        self.status_bar = tk.Frame(self.root, height=24, bd=0, highlightthickness=0, padx=10)
        self.status_bar.pack(fill="x", side="top")
        self.status_bar.pack_propagate(False)

        self.lbl_status_pos = tk.Label(self.status_bar, text="Ln 1, Col 1", font=(UI_FONT, 8))
        self.lbl_status_pos.pack(side="left", padx=(0, 10))

        self.lbl_status_sep1 = tk.Label(self.status_bar, text="|", font=(UI_FONT, 8))
        self.lbl_status_sep1.pack(side="left", padx=(0, 10))

        self.lbl_status_stats = tk.Label(self.status_bar, text="0 kar · 0 kata", font=(UI_FONT, 8))
        self.lbl_status_stats.pack(side="left", padx=(0, 10))

        self.lbl_status_sep2 = tk.Label(self.status_bar, text="|", font=(UI_FONT, 8))
        self.lbl_status_sep2.pack(side="left", padx=(0, 10))

        self.lbl_status_loc = tk.Label(self.status_bar, text="", font=(UI_FONT, 8), anchor="w")
        self.lbl_status_loc.pack(side="left", fill="x", expand=True)

        self.lbl_status_note = tk.Label(self.status_bar, text="", font=(UI_FONT, 8), anchor="e")
        self.lbl_status_note.pack(side="right", padx=(0, 10))

        self.lbl_status_enc = tk.Label(self.status_bar, text="UTF-8 .txt", font=(UI_FONT, 8))
        self.lbl_status_enc.pack(side="right")

        self.lbl_status_sep3 = tk.Label(self.status_bar, text="|", font=(UI_FONT, 8))
        self.lbl_status_sep3.pack(side="right", padx=10)

        self.lbl_status_file = tk.Label(self.status_bar, text="Baru 1.txt", font=(UI_FONT, 8))
        self.lbl_status_file.pack(side="right")

    def _make_empty_action_btn(
        self,
        parent: tk.Widget,
        text: str,
        command: Callable[[], None],
        tooltip_text: str,
    ) -> Tuple[tk.Frame, tk.Label]:
        border = tk.Frame(parent, bd=0, highlightthickness=0)
        lbl = tk.Label(
            border,
            text=text,
            font=(UI_FONT, 9),
            padx=18,
            pady=7,
            cursor="hand2",
        )
        lbl.pack(padx=1, pady=1)

        def on_enter(_e=None) -> None:
            th = self.theme
            border.configure(bg=th["accent"])
            lbl.configure(bg=th["pill_hover"], fg=th["text_fg"])

        def on_leave(_e=None) -> None:
            th = self.theme
            border.configure(bg=th["pill_border"])
            lbl.configure(bg=th["pill_bg"], fg=th["text_fg"])

        lbl.bind("<Enter>", on_enter)
        lbl.bind("<Leave>", on_leave)
        lbl.bind("<Button-1>", lambda _e: command())
        Tooltip(lbl, tooltip_text)
        return border, lbl

    def _build_menu_buttons(self) -> None:
        self.mb_file = self._make_menu_label("File", self._show_file_menu)
        self.mb_edit = self._make_menu_label("Edit", self._show_edit_menu)
        self.mb_view = self._make_menu_label("View", self._show_view_menu)

    def _make_menu_label(self, text: str, opener: Callable[[tk.Label], None]) -> tk.Label:
        lbl = tk.Label(
            self.left_tb,
            text=text,
            padx=9,
            pady=4,
            font=(UI_FONT, 9),
            cursor="hand2",
        )
        lbl.pack(side="left", pady=4)
        lbl.bind("<Button-1>", lambda _e, w=lbl: opener(w))
        lbl.bind("<Enter>", lambda _e, w=lbl: w.configure(bg=self.theme["btn_hover"]))
        lbl.bind("<Leave>", lambda _e, w=lbl: w.configure(bg=self.theme["toolbar_bg"]))
        self._tb_menu_btns.append(lbl)
        return lbl

    def _show_file_menu(self, anchor: tk.Label) -> None:
        has_doc = bool(self.docs)
        is_pinned = has_doc and self._is_doc_pinned(self.current_doc)
        items: List[Optional[Dict[str, object]]] = [
            {"label": "Tab File Baru", "shortcut": "Ctrl+N", "command": self.new_document},
            {"label": "Buka .txt...", "shortcut": "Ctrl+O", "command": self.open_document_dialog},
            {"label": "File Terbaru", "submenu": self._build_recent_files_submenu()},
            {"label": "Jendela Baru", "command": self.open_new_window},
            None,
            {"label": "Sub-Tab Baru", "shortcut": "Ctrl+T", "enabled": has_doc, "command": self.add_sub_tab},
            {"label": "Rename Tab File", "shortcut": "F2", "enabled": has_doc, "command": lambda: self.rename_document(self.active_doc_idx)},
            {
                "label": "Lepas Pin Tab Startup" if is_pinned else "Pin Tab untuk Startup",
                "marker": "✓" if is_pinned else "",
                "enabled": has_doc,
                "command": lambda: self.toggle_pin_document(self.active_doc_idx),
            },
            {
                "label": f"Kelola Tab Pin Startup ({len(self.pinned_paths)})...",
                "command": self.open_pinned_tabs_dialog,
            },
            None,
            {"label": "Simpan", "shortcut": "Ctrl+S", "enabled": has_doc, "command": lambda: self.save_document(False)},
            {"label": "Simpan Sebagai...", "shortcut": "Ctrl+Shift+S", "enabled": has_doc, "command": lambda: self.save_document(True)},
            {"label": "Pulihkan Versi Sebelumnya...", "enabled": has_doc, "command": self.open_restore_dialog},
            {
                "label": "Auto-Save File Asli (.txt)",
                "marker": "✓" if self.auto_save_files else "",
                "command": self._toggle_auto_save_files,
            },
            None,
            {"label": "Tutup Tab File", "shortcut": "Ctrl+W", "enabled": has_doc, "command": lambda: self.close_document(self.active_doc_idx)},
            {"label": "Keluar", "shortcut": "Ctrl+Q", "command": self.on_exit},
        ]
        self._open_popup(items, anchor.winfo_rootx(), anchor.winfo_rooty() + anchor.winfo_height() + 2)

    def _show_edit_menu(self, anchor: tk.Label) -> None:
        has_doc = bool(self.docs)
        items: List[Optional[Dict[str, object]]] = [
            {"label": "Undo", "shortcut": "Ctrl+Z", "enabled": has_doc, "command": self._undo},
            {"label": "Redo", "shortcut": "Ctrl+Y", "enabled": has_doc, "command": self._redo},
            None,
            {"label": "Cut", "shortcut": "Ctrl+X", "enabled": has_doc, "command": lambda: self.editor.event_generate("<<Cut>>")},
            {"label": "Copy", "shortcut": "Ctrl+C", "enabled": has_doc, "command": lambda: self.editor.event_generate("<<Copy>>")},
            {"label": "Paste", "shortcut": "Ctrl+V", "enabled": has_doc, "command": lambda: self.editor.event_generate("<<Paste>>")},
            {"label": "Select All", "shortcut": "Ctrl+A", "enabled": has_doc, "command": self._select_all},
            None,
            {
                "label": "Pencarian",
                "submenu": [
                    {"label": "Cari & Ganti...", "shortcut": "Ctrl+H", "enabled": has_doc, "command": self.open_find_replace},
                    {"label": "Cari Lintas Tab...", "shortcut": "Ctrl+Shift+F", "enabled": has_doc, "command": self.open_global_search},
                    {"label": "Cari / Filter Tab", "shortcut": "Ctrl+K", "enabled": has_doc, "command": self.toggle_tab_search_bar},
                ],
            },
            {
                "label": "Sub-Tab Aktif",
                "submenu": [
                    {"label": "Rename Sub-Tab Aktif", "enabled": has_doc, "command": lambda: self.rename_sub_tab(self.current_doc.active_sub) if self.docs else None},
                    {"label": "Duplikat Sub-Tab Aktif", "enabled": has_doc, "command": lambda: self.duplicate_sub_tab(self.current_doc.active_sub) if self.docs else None},
                    {"label": "Hapus Sub-Tab Aktif", "enabled": has_doc, "command": lambda: self.delete_sub_tab(self.current_doc.active_sub) if self.docs else None},
                ],
            },
            None,
            {
                "label": "Format & List",
                "submenu": [
                    {"label": "Toggle • List", "shortcut": "Ctrl+Shift+L", "enabled": has_doc, "command": self.insert_bullet_list},
                    {"label": "Toggle 1. List", "shortcut": "Ctrl+Shift+O", "enabled": has_doc, "command": self.insert_numbered_list},
                    {"label": "Toggle Checklist", "shortcut": "Ctrl+Alt+C", "enabled": has_doc, "command": self.toggle_checklist},
                    {"label": "Toggle # Judul", "shortcut": "Ctrl+Alt+J", "enabled": has_doc, "command": self.insert_heading},
                    {"label": "Stabilo / Highlight", "shortcut": "Ctrl+Alt+H", "enabled": has_doc, "command": self.toggle_highlight_selection},
                    {"label": "Hapus Highlight", "shortcut": "Ctrl+Alt+X", "enabled": has_doc, "command": self.clear_highlight_selection},
                ],
            },
            {
                "label": "Sisipkan",
                "submenu": [
                    {"label": "Sisip Tanggal/Waktu", "shortcut": "F5", "enabled": has_doc, "command": self.insert_datetime},
                    {"label": "Sisip Garis Pemisah", "shortcut": "Ctrl+Alt+G", "enabled": has_doc, "command": self.insert_scene_separator},
                ],
            },
            {
                "label": "Alat & Info",
                "submenu": [
                    {"label": "Outline #", "shortcut": "Ctrl+Alt+O", "enabled": has_doc, "command": self.open_outline_popup},
                    {"label": "Quick Stats", "shortcut": "Ctrl+Alt+I", "enabled": has_doc, "command": self.show_quick_stats},
                ],
            },
        ]
        self._open_popup(items, anchor.winfo_rootx(), anchor.winfo_rooty() + anchor.winfo_height() + 2)

    def _show_view_menu(self, anchor: tk.Label) -> None:
        items: List[Optional[Dict[str, object]]] = [
            {
                "label": "Mode Gelap",
                "marker": "●" if self.theme_name == "dark" else "",
                "command": lambda: self._set_theme("dark"),
            },
            {
                "label": "Mode Terang",
                "marker": "●" if self.theme_name == "light" else "",
                "command": lambda: self._set_theme("light"),
            },
            {
                "label": "Mode Obsidian",
                "marker": "●" if self.theme_name == "obsidian" else "",
                "command": lambda: self._set_theme("obsidian"),
            },
            {
                "label": "Ganti Tema (berputar)",
                "shortcut": "Ctrl+Alt+T",
                "command": self._toggle_theme_click,
            },
            None,
            {
                "label": "Auto Word Wrap",
                "marker": "✓" if self.word_wrap_var.get() else "",
                "command": self._toggle_word_wrap_menu,
            },
            {
                "label": "Selalu di Atas",
                "shortcut": "Ctrl+Alt+P",
                "marker": "✓" if self.always_on_top_var.get() else "",
                "command": self._toggle_always_on_top_click,
            },
            {
                "label": "Smart Pair / Auto-Close ( ) [ ] " "",
                "marker": "✓" if self.smart_pair_var.get() else "",
                "command": self._toggle_smart_pair,
            },
            {
                "label": "Split View 2 Sub-Tab",
                "shortcut": "Ctrl+Alt+S",
                "marker": "✓" if self.split_view_active else "",
                "enabled": bool(self.docs),
                "command": self.toggle_split_view,
            },
            {"label": "Sesi Terakhir", "submenu": self._build_session_submenu()},
            None,
            {"label": "Font (Text Formatting)...", "shortcut": "Ctrl+Alt+F", "command": self.open_font_dialog},
            {"label": "Perbesar Font", "shortcut": "Ctrl+=", "command": lambda: self.adjust_font_size(1)},
            {"label": "Perkecil Font", "shortcut": "Ctrl+-", "command": lambda: self.adjust_font_size(-1)},
            {
                "label": f"Reset Font Default ({DEFAULT_FONT_SIZE} pt)",
                "command": lambda: self.set_editor_font(
                    self.default_font_family, DEFAULT_FONT_STYLE, DEFAULT_FONT_SIZE, save=True
                ),
            },
        ]
        self._open_popup(items, anchor.winfo_rootx(), anchor.winfo_rooty() + anchor.winfo_height() + 2)

    def _add_flat_tb_btn(
        self,
        text: str,
        command: Callable[[], None],
        tooltip: str,
        bold: bool = False,
        fsize: int = 9,
    ) -> tk.Label:
        weight = "bold" if bold else "normal"
        lbl = tk.Label(
            self.center_tb,
            text=text,
            padx=7,
            pady=3,
            font=(UI_FONT, fsize, weight),
            cursor="hand2",
        )
        lbl.pack(side="left", padx=2, pady=4)
        lbl.bind("<Button-1>", lambda _e: command())
        lbl.bind("<Enter>", lambda _e, w=lbl: w.configure(bg=self.theme["btn_hover"]))
        lbl.bind("<Leave>", lambda _e, w=lbl: w.configure(bg=self.theme["toolbar_bg"]))
        Tooltip(lbl, tooltip)
        self._tb_text_btns.append(lbl)
        return lbl

    # -----------------------------------------------------------------------
    # Tema Gelap / Terang / Obsidian
    # -----------------------------------------------------------------------

    def _set_theme(self, name: str) -> None:
        if name not in THEMES:
            return
        self.theme_name = name
        self.theme_var.set(name)
        self._persist_settings()
        self._apply_theme()

    def _toggle_theme_click(self) -> None:
        order = ["dark", "light", "obsidian"]
        nxt = order[(order.index(self.theme_name) + 1) % len(order)]
        self._set_theme(nxt)

    def _refresh_theme_tooltip(self) -> None:
        icon = getattr(self, "icon_theme", None)
        tip = getattr(icon, "tooltip", None)
        if tip is None:
            return
        names = {"dark": "Gelap", "light": "Terang", "obsidian": "Obsidian"}
        order = ["dark", "light", "obsidian"]
        cur = self.theme_name if self.theme_name in order else "dark"
        nxt = order[(order.index(cur) + 1) % len(order)]
        tip.text = f"Ganti tema: {names[cur]} → {names[nxt]}  (Ctrl+Alt+T)"

    def _apply_theme(self) -> None:
        self._refresh_theme_tooltip()
        t = self.theme
        self.root.configure(bg=t["chrome_bg"])

        self.style.configure(
            "Thin.Horizontal.TScrollbar",
            troughcolor=t["editor_bg"],
            background=t["scroll_thumb"],
            bordercolor=t["editor_bg"],
            arrowcolor=t["muted_fg"],
            darkcolor=t["scroll_thumb"],
            lightcolor=t["scroll_thumb"],
            gripcount=0,
            arrowsize=0,
            width=7,
        )
        self.style.configure(
            "Thin.Vertical.TScrollbar",
            troughcolor=t["toolbar_bg"],
            background=t["scroll_thumb"],
            bordercolor=t["toolbar_bg"],
            arrowcolor=t["muted_fg"],
            darkcolor=t["scroll_thumb"],
            lightcolor=t["scroll_thumb"],
            gripcount=0,
            arrowsize=0,
            width=8,
        )
        self.style.configure(
            "App.Treeview",
            background=t["editor_bg"],
            foreground=t["editor_fg"],
            fieldbackground=t["editor_bg"],
            borderwidth=0,
            rowheight=23,
        )
        self.style.map(
            "App.Treeview",
            background=[("selected", t["accent"])],
            foreground=[("selected", t["accent_fg"])],
        )
        self.style.configure(
            "App.Treeview.Heading",
            background=t["toolbar_bg"],
            foreground=t["text_fg"],
            relief="flat",
        )

        self.file_tab_row.apply_colors(
            t["chrome_bg"], t["border"], t["scroll_thumb"], t["scroll_thumb_hover"], show_border=False
        )

        self.toolbar.configure(bg=t["toolbar_bg"])
        self.left_tb.configure(bg=t["toolbar_bg"])
        self.center_tb.configure(bg=t["toolbar_bg"])
        self.right_tb.configure(bg=t["toolbar_bg"])
        self.toolbar_border.configure(bg=t["border"])

        for lbl in self._tb_menu_btns:
            lbl.configure(bg=t["toolbar_bg"], fg=t["text_fg"])
        for lbl in self._tb_text_btns:
            lbl.configure(bg=t["toolbar_bg"], fg=t["text_fg"])
        for sep in self._tb_seps:
            sep.configure(bg=t["sep_fg"])
        for ic in self._tb_icons:
            ic.apply_colors(t["toolbar_bg"], t["btn_hover"], t["text_fg"], t["accent"])
        self.icon_theme.set_icon("sun" if self.theme_name == "dark" else "moon")
        self.icon_pin.set_active(self.always_on_top_var.get())
        self.icon_search.set_active(self._search_bar_visible)
        self.icon_save.set_badge_dot(bool(self.docs) and self.current_doc.dirty)

        self.tab_search_bar.configure(bg=t["sub_bar_bg"])
        self.lbl_st.configure(bg=t["sub_bar_bg"], fg=t["text_fg"])
        self.lbl_st_hint.configure(bg=t["sub_bar_bg"], fg=t["muted_fg"])
        self.btn_close_st.configure(bg=t["sub_bar_bg"], fg=t["muted_fg"])
        self.entry_search_tab.configure(
            bg=t["entry_bg"], fg=t["entry_fg"], insertbackground=t["insert_fg"]
        )

        self.sub_tab_row.apply_colors(
            t["sub_bar_bg"], t["border"], t["scroll_thumb"], t["scroll_thumb_hover"], show_border=True
        )

        self.editor_frame.configure(bg=t["editor_bg"])
        self.empty_frame.configure(bg=t["editor_bg"])
        self.empty_inner.configure(bg=t["editor_bg"])
        self.lbl_empty_title.configure(bg=t["editor_bg"], fg=t["text_fg"])
        self.lbl_empty_sub.configure(bg=t["editor_bg"], fg=t["muted_fg"])
        self.empty_btn_row.configure(bg=t["editor_bg"])
        for b_frame, b_lbl in (self._empty_btn_new, self._empty_btn_open):
            b_frame.configure(bg=t["pill_border"])
            b_lbl.configure(bg=t["pill_bg"], fg=t["text_fg"])
        self.editor.configure(
            bg=t["editor_bg"],
            fg=t["editor_fg"],
            insertbackground=t["insert_fg"],
            selectbackground=t["select_bg"],
            selectforeground=t["select_fg"],
        )
        self.editor.tag_configure(
            "user_hl",
            background=t.get("highlight_bg", "#4C3B00"),
            foreground=t.get("highlight_fg", "#FFF2B2"),
        )
        self.editor.tag_configure(
            "search_hit", background=t["search_hit_bg"], foreground=t["search_hit_fg"]
        )
        try:
            self.editor.tag_raise("sel")
            self.editor.tag_raise("search_hit")
        except tk.TclError:
            pass
        self.editor_vsb.apply_colors(t["editor_bg"], t["scroll_thumb"], t["scroll_thumb_hover"])

        self.status_border.configure(bg=t["border"])
        self.status_bar.configure(bg=t["status_bg"])
        for lbl in (
            self.lbl_status_pos,
            self.lbl_status_stats,
            self.lbl_status_loc,
            self.lbl_status_enc,
            self.lbl_status_file,
        ):
            lbl.configure(bg=t["status_bg"], fg=t["status_fg"])
        self.lbl_status_note.configure(bg=t["status_bg"], fg=t["accent"])
        for sep_lbl in (self.lbl_status_sep1, self.lbl_status_sep2, self.lbl_status_sep3):
            sep_lbl.configure(bg=t["status_bg"], fg=t["sep_fg"])

        self._rebuild_file_tabs()
        if self.docs:
            self._rebuild_sub_tabs()

        if self.split_view_active:
            if self.split_divider is not None and self.split_divider.winfo_exists():
                self.split_divider.configure(bg=t["editor_bg"])
            if self.split_divider_line is not None and self.split_divider_line.winfo_exists():
                self.split_divider_line.configure(bg=t["border"])
            if self.split_frame is not None and self.split_frame.winfo_exists():
                self.split_frame.configure(bg=t["editor_bg"])
            if self.split_header is not None and self.split_header.winfo_exists():
                self.split_header.configure(bg=t["sub_bar_bg"])
                for child in self.split_header.winfo_children():
                    if isinstance(child, tk.Label):
                        fg_c = t["text_fg"] if child is self.split_sub_label else t["muted_fg"]
                        child.configure(bg=t["sub_bar_bg"], fg=fg_c)
            if self.split_editor is not None and self.split_editor.winfo_exists():
                self.split_editor.configure(
                    bg=t["editor_bg"],
                    fg=t["editor_fg"],
                    insertbackground=t["insert_fg"],
                    selectbackground=t["select_bg"],
                    selectforeground=t["select_fg"],
                )
            if self.split_vsb is not None and self.split_vsb.winfo_exists():
                self.split_vsb.apply_colors(t["editor_bg"], t["scroll_thumb"], t["scroll_thumb_hover"])

        for dlg in (
            self.find_dialog,
            self.global_search_dialog,
            self.font_dialog,
            self.pinned_dialog,
            self.restore_dialog,
        ):
            if dlg is not None and dlg.winfo_exists():
                dlg.apply_theme(t)

    # -----------------------------------------------------------------------
    # Pintasan Keyboard, Zoom Scroll, & Navigasi Cepat
    # -----------------------------------------------------------------------

    def _bind_shortcuts(self) -> None:
        self.root.bind("<Control-n>", self._wrap_key(self.new_document))
        self.root.bind("<Control-N>", self._wrap_key(self.new_document))
        self.root.bind("<Control-o>", self._on_ctrl_o)
        self.root.bind("<Control-O>", self._on_ctrl_o)
        self.root.bind("<Control-s>", self._on_ctrl_s)
        self.root.bind("<Control-S>", self._on_ctrl_s)
        self.root.bind("<Control-w>", self._wrap_key(lambda: self.close_document(self.active_doc_idx)))
        self.root.bind("<Control-W>", self._wrap_key(lambda: self.close_document(self.active_doc_idx)))
        self.root.bind("<Control-t>", self._wrap_key(self.add_sub_tab))
        self.root.bind("<Control-T>", self._wrap_key(self.add_sub_tab))
        self.root.bind("<Control-k>", self._wrap_key(self.toggle_tab_search_bar))
        self.root.bind("<Control-K>", self._wrap_key(self.toggle_tab_search_bar))
        self.root.bind("<Control-q>", self._wrap_key(self.on_exit))
        self.root.bind("<Control-Q>", self._wrap_key(self.on_exit))
        self.root.bind("<Control-h>", self._wrap_key(self.open_find_replace))
        self.root.bind("<Control-H>", self._wrap_key(self.open_find_replace))
        self.root.bind("<Control-f>", self._on_ctrl_f)
        self.root.bind("<Control-F>", self._on_ctrl_f)
        self.root.bind("<Control-l>", self._on_ctrl_l)
        self.root.bind("<Control-L>", self._on_ctrl_l)
        self.root.bind("<Escape>", self._on_root_escape, add="+")
        self.root.bind("<FocusOut>", self._on_root_focus_out, add="+")
        self.root.bind("<F2>", self._wrap_key(lambda: self.rename_document(self.active_doc_idx)))
        self.root.bind("<F5>", self._wrap_key(self.insert_datetime))
        self.root.bind("<Control-equal>", self._wrap_key(lambda: self.adjust_font_size(1)))
        self.root.bind("<Control-plus>", self._wrap_key(lambda: self.adjust_font_size(1)))
        self.root.bind("<Control-KP_Add>", self._wrap_key(lambda: self.adjust_font_size(1)))
        self.root.bind("<Control-minus>", self._wrap_key(lambda: self.adjust_font_size(-1)))
        self.root.bind("<Control-KP_Subtract>", self._wrap_key(lambda: self.adjust_font_size(-1)))
        self.root.bind("<Alt-Left>", self._wrap_key(lambda: self._switch_sub_relative(-1)))
        self.root.bind("<Alt-Right>", self._wrap_key(lambda: self._switch_sub_relative(1)))
        self.root.bind("<Control-Tab>", self._on_ctrl_tab)
        # Shortcut non-konflik untuk fitur penulis & produktivitas
        self.root.bind("<Control-Alt-h>", self._wrap_key(self.toggle_highlight_selection))
        self.root.bind("<Control-Alt-H>", self._wrap_key(self.toggle_highlight_selection))
        self.root.bind("<Control-Alt-x>", self._wrap_key(self.clear_highlight_selection))
        self.root.bind("<Control-Alt-X>", self._wrap_key(self.clear_highlight_selection))
        self.root.bind("<Control-Alt-c>", self._wrap_key(self.toggle_checklist))
        self.root.bind("<Control-Alt-C>", self._wrap_key(self.toggle_checklist))
        self.root.bind("<Control-Alt-o>", self._wrap_key(self.open_outline_popup))
        self.root.bind("<Control-Alt-O>", self._wrap_key(self.open_outline_popup))
        self.root.bind("<Control-Alt-i>", self._wrap_key(self.show_quick_stats))
        self.root.bind("<Control-Alt-I>", self._wrap_key(self.show_quick_stats))
        self.root.bind("<Control-Alt-j>", self._wrap_key(self.insert_heading))
        self.root.bind("<Control-Alt-J>", self._wrap_key(self.insert_heading))
        self.root.bind("<Control-Alt-s>", self._wrap_key(self.toggle_split_view))
        self.root.bind("<Control-Alt-S>", self._wrap_key(self.toggle_split_view))
        self.root.bind("<Control-Alt-f>", self._wrap_key(self.open_font_dialog))
        self.root.bind("<Control-Alt-F>", self._wrap_key(self.open_font_dialog))
        self.root.bind("<Control-Alt-t>", self._wrap_key(self._toggle_theme_click))
        self.root.bind("<Control-Alt-T>", self._wrap_key(self._toggle_theme_click))
        self.root.bind("<Control-Alt-p>", self._wrap_key(self._toggle_always_on_top_click))
        self.root.bind("<Control-Alt-P>", self._wrap_key(self._toggle_always_on_top_click))
        self.root.bind("<Control-Alt-g>", self._wrap_key(self.insert_scene_separator))
        self.root.bind("<Control-Alt-G>", self._wrap_key(self.insert_scene_separator))

        for n in range(1, 10):
            self.root.bind(
                f"<Control-Key-{n}>",
                lambda _e, num=n: self._jump_file_tab_number(num),
            )
            self.root.bind(
                f"<Alt-Key-{n}>",
                lambda _e, num=n: self._jump_sub_tab_number(num),
            )

    def _wrap_key(self, fn: Callable[[], None]) -> Callable[[tk.Event], str]:
        def handler(_event: tk.Event) -> str:
            fn()
            return "break"
        return handler

    def _on_editor_ctrl_wheel(self, event: tk.Event) -> str:
        if not self.docs:
            return "break"
        if getattr(event, "num", None) == 4 or getattr(event, "delta", 0) > 0:
            delta = 1
        elif getattr(event, "num", None) == 5 or getattr(event, "delta", 0) < 0:
            delta = -1
        else:
            return "break"
        self._zoom_font_step(delta)
        return "break"

    def _zoom_font_step(self, delta: int) -> None:
        new_size = max(8, min(72, self.font_size + delta))
        if new_size == self.font_size:
            return
        self.set_editor_font(self.font_family, self.font_style, new_size, save=False)
        if self.font_dialog is not None and self.font_dialog.winfo_exists():
            self.font_dialog.sync_from_app()
        self._show_status_note(f"Font {self.font_size} pt", duration_ms=1400)
        if self._font_save_after_id is not None:
            try:
                self.root.after_cancel(self._font_save_after_id)
            except tk.TclError:
                pass
        self._font_save_after_id = self.root.after(400, self._flush_font_save)

    def _flush_font_save(self) -> None:
        self._font_save_after_id = None
        self._persist_settings()

    def _jump_file_tab_number(self, num: int) -> str:
        if not self.docs:
            return "break"
        target = len(self.docs) - 1 if num == 9 else num - 1
        if 0 <= target < len(self.docs):
            self.switch_document(target)
        return "break"

    def _jump_sub_tab_number(self, num: int) -> str:
        if not self.docs:
            return "break"
        doc = self.current_doc
        target = len(doc.subs) - 1 if num == 9 else num - 1
        if 0 <= target < len(doc.subs):
            self.switch_sub_tab(target)
        return "break"

    def _on_ctrl_s(self, event: tk.Event) -> str:
        self.save_document(save_as=bool(event.state & 0x0001))
        return "break"

    def _on_ctrl_f(self, event: tk.Event) -> str:
        if event.state & 0x0001:
            self.open_global_search()
        else:
            self.open_find_replace()
        return "break"

    def _on_ctrl_z(self, event: tk.Event) -> str:
        if event.state & 0x0001:
            return self._redo()
        return self._undo()

    def _on_ctrl_l(self, event: tk.Event) -> Optional[str]:
        if event.state & 0x0001:
            self.insert_bullet_list()
            return "break"
        return None

    def _on_ctrl_o(self, event: tk.Event) -> str:
        if event.state & 0x0001:  # Shift ditekan -> Ctrl+Shift+O
            self.insert_numbered_list()
        else:
            self.open_document_dialog()
        return "break"

    def _on_root_escape(self, _event: tk.Event) -> Optional[str]:
        if self._drag is not None and self._drag.get("active"):
            self._cancel_active_drag()
            return "break"
        return None

    def _on_root_focus_out(self, _event: tk.Event) -> None:
        if self._drag is None or not self._drag.get("active"):
            return
        try:
            self.root.after(40, self._check_drag_focus_lost)
        except tk.TclError:
            pass

    def _check_drag_focus_lost(self) -> None:
        if self._drag is None:
            return
        try:
            if self.root.focus_displayof() is None:
                self._cancel_active_drag()
        except tk.TclError:
            self._cancel_active_drag()

    def _on_ctrl_tab(self, event: tk.Event) -> str:
        if len(self.docs) <= 1:
            return "break"
        delta = -1 if (event.state & 0x0001) else 1
        new_idx = (self.active_doc_idx + delta) % len(self.docs)
        self.switch_document(new_idx)
        return "break"

    # -----------------------------------------------------------------------
    # Recent Files, Sesi Terakhir (MRU), & Drag-and-Drop File
    # -----------------------------------------------------------------------

    def _build_recent_files_submenu(self) -> List[Optional[Dict[str, object]]]:
        items: List[Optional[Dict[str, object]]] = []
        if not self.recent_files:
            items.append({"label": "(Belum ada file terbaru)", "enabled": False})
        else:
            name_counts: Dict[str, int] = {}
            for p in self.recent_files:
                bn = os.path.basename(p).lower()
                name_counts[bn] = name_counts.get(bn, 0) + 1

            for p in self.recent_files:
                exists = os.path.isfile(p)
                bn = os.path.basename(p)
                if name_counts.get(bn.lower(), 0) > 1:
                    parent = os.path.basename(os.path.dirname(p))
                    label = f"{shorten_text(bn, 24)} — {shorten_text(parent, 18)}"
                else:
                    label = shorten_text(bn, 36)
                if not exists:
                    label += " (hilang)"
                items.append(
                    {
                        "label": label,
                        "enabled": exists,
                        "command": lambda path=p: self._open_filepath(path),
                    }
                )
        items.append(None)
        items.append(
            {
                "label": "Hapus Riwayat File Terbaru",
                "enabled": bool(self.recent_files),
                "command": self._clear_recent_files,
            }
        )
        return items

    def _record_recent_file(self, filepath: str, save: bool = True) -> None:
        ap = os.path.abspath(filepath)
        key = norm_path_key(ap)
        if self.recent_files and norm_path_key(self.recent_files[0]) == key:
            return
        self.recent_files = [ap] + [
            p for p in self.recent_files if norm_path_key(p) != key
        ]
        self.recent_files = self.recent_files[:MAX_RECENT_FILES]
        if save:
            self._persist_settings()

    def _clear_recent_files(self) -> None:
        self.recent_files = []
        self._persist_settings()
        self._show_status_note("Riwayat file terbaru dihapus", duration_ms=2500)

    def _build_session_submenu(self) -> List[Optional[Dict[str, object]]]:
        cur_val = self.max_restore_tabs if self.restore_session else 0
        return [
            {
                "label": label,
                "marker": "●" if cur_val == limit else "",
                "command": lambda lim=limit: self._set_session_restore_limit(lim),
            }
            for label, limit in RESTORE_TAB_OPTIONS
        ]

    def _set_session_restore_limit(self, limit: int) -> None:
        if limit <= 0:
            self.restore_session = False
            self.max_restore_tabs = 0
            self.last_session = []
            self._show_status_note("Sesi terakhir dinonaktifkan", duration_ms=2800)
        else:
            self.restore_session = True
            self.max_restore_tabs = limit
            label = "hanya tab aktif terakhir" if limit == 1 else f"maks. {limit} tab"
            self._show_status_note(f"Sesi terakhir: {label}", duration_ms=2800)
        self._persist_settings()

    def _capture_last_session(self) -> List[Dict[str, object]]:
        if not self.restore_session or self.max_restore_tabs <= 0:
            return []
        saved_docs = [
            d for d in self.docs if d.filepath and os.path.isfile(d.filepath)
        ]
        if not saved_docs:
            return []
        if self.docs and self.current_doc in saved_docs:
            self.current_doc.last_active_ts = time.time()
        saved_docs.sort(key=lambda d: d.last_active_ts, reverse=True)
        seen = set()
        out: List[Dict[str, object]] = []
        for d in saved_docs:
            assert d.filepath is not None
            ap = os.path.abspath(d.filepath)
            k = norm_path_key(ap)
            if k in seen:
                continue
            seen.add(k)
            out.append(
                {
                    "path": ap,
                    "active_sub": max(0, min(d.active_sub, len(d.subs) - 1)),
                }
            )
            if len(out) >= self.max_restore_tabs:
                break
        return out

    def _restore_last_session(self) -> int:
        if not self.restore_session or self.max_restore_tabs <= 0 or not self.last_session:
            return 0
        target_items = [
            it
            for it in self.last_session[: self.max_restore_tabs]
            if os.path.isfile(str(it.get("path", "")))
        ]
        if not target_items:
            return 0

        most_recent_key: Optional[str] = None
        restored_count = 0
        for item in target_items:
            fp = os.path.abspath(str(item["path"]))
            sub_idx = int(item.get("active_sub", 0))
            key = norm_path_key(fp)
            if most_recent_key is None:
                most_recent_key = key

            already_open = any(
                d.filepath and norm_path_key(d.filepath) == key for d in self.docs
            )
            self._open_filepath(fp, render_now=False, record_recent=False)

            for d in self.docs:
                if d.filepath and norm_path_key(d.filepath) == key:
                    d.active_sub = max(0, min(sub_idx, len(d.subs) - 1))
                    break
            if not already_open:
                restored_count += 1

        if most_recent_key is not None:
            for idx, d in enumerate(self.docs):
                if d.filepath and norm_path_key(d.filepath) == most_recent_key:
                    self.active_doc_idx = idx
                    d.last_active_ts = time.time()
                    break
        return restored_count

    def _handle_dropped_files(self, paths: List[str]) -> None:
        if not self.root.winfo_exists():
            return
        txt_paths = [
            os.path.abspath(p)
            for p in paths
            if os.path.isfile(p) and os.path.splitext(p)[1].lower() == ".txt"
        ]
        skipped = len(paths) - len(txt_paths)
        if not txt_paths:
            self._show_status_note(
                "Hanya file .txt yang bisa dibuka lewat drag & drop", duration_ms=3500
            )
            return
        for p in txt_paths:
            self._open_filepath(p)
        try:
            self.root.lift()
            self.root.focus_force()
        except tk.TclError:
            pass
        if self.docs:
            self.editor.focus_set()
        if skipped > 0:
            self._show_status_note(
                f"{len(txt_paths)} dibuka, {skipped} dilewati (bukan .txt)",
                duration_ms=3500,
            )
        else:
            self._show_status_note(f"{len(txt_paths)} file dibuka", duration_ms=2500)

    # -----------------------------------------------------------------------
    # Tampilan Kosong vs Normal
    # -----------------------------------------------------------------------

    def _set_empty_view(self, is_empty: bool) -> None:
        if is_empty == self._is_empty_view:
            return
        self._is_empty_view = is_empty
        if is_empty:
            if self._search_bar_visible:
                self._search_bar_visible = False
                self.tab_search_bar.pack_forget()
                self.icon_search.set_active(False)
                self.tab_search_var.set("")
            self.sub_tab_row.pack_forget()
            self.editor_vsb.pack_forget()
            self.editor_hsb.pack_forget()
            self.editor.pack_forget()
            self._close_split_view()
            self.empty_frame.pack(fill="both", expand=True)
            if self.find_dialog is not None and self.find_dialog.winfo_exists():
                self.find_dialog.close()
        else:
            self.empty_frame.pack_forget()
            self.sub_tab_row.pack(fill="x", side="top", before=self.editor_frame)
            self.editor_vsb.pack(side="right", fill="y")
            if not self.word_wrap_var.get():
                self.editor_hsb.pack(side="bottom", fill="x")
            self.editor.pack(side="left", fill="both", expand=True)

    # -----------------------------------------------------------------------
    # Buka / Baru / Simpan / Rename / Tutup Tab File
    # -----------------------------------------------------------------------

    def _update_window_title(self) -> None:
        if not self.docs:
            self.root.title(APP_TITLE)
            self.icon_save.set_badge_dot(False)
            return
        doc = self.current_doc
        prefix = "*" if doc.dirty else ""
        self.root.title(f"{prefix}{doc.display_name} - {APP_TITLE}")
        self.icon_save.set_badge_dot(doc.dirty)

    def new_document(self) -> None:
        if self.docs:
            self._sync_editor_to_model()
        self.docs.append(self._make_blank_doc())
        self.active_doc_idx = len(self.docs) - 1
        self.tab_search_var.set("")
        self._render_all()
        self.editor.focus_set()

    def open_new_window(self) -> None:
        base = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, os.path.abspath(__file__)]
        cmd = base + ["--new-window"]
        try:
            subprocess.Popen(cmd)
        except Exception as exc:
            messagebox.showerror("Gagal Membuka Jendela", f"Nggak bisa bikin jendela baru:\n{exc}")

    def open_document_dialog(self) -> None:
        paths = filedialog.askopenfilenames(
            parent=self.root,
            title="Buka File .txt",
            filetypes=[("File Teks (*.txt)", "*.txt"), ("Semua File (*.*)", "*.*")],
        )
        if not paths:
            return
        for p in paths:
            self._open_filepath(os.path.abspath(p))

    def _open_filepath(
        self, filepath: str, render_now: bool = True, record_recent: bool = True
    ) -> None:
        norm_target = norm_path_key(filepath)
        for idx, d in enumerate(self.docs):
            if d.filepath and norm_path_key(d.filepath) == norm_target:
                d.last_active_ts = time.time()
                if record_recent and d.filepath:
                    self._record_recent_file(d.filepath)
                if render_now:
                    self.switch_document(idx)
                return

        try:
            raw, enc = read_txt_with_fallback(filepath)
        except Exception as exc:
            if render_now:
                messagebox.showerror("Gagal Membuka File", f"Nggak bisa membuka file:\n{filepath}\n\n{exc}")
            return

        if self.docs and render_now:
            self._sync_editor_to_model()

        parsed_subs = parse_txt_content(raw)
        apply_saved_highlights_to_subs(parsed_subs, filepath)

        new_doc = Document(
            filepath=os.path.abspath(filepath),
            untitled_name=os.path.basename(filepath),
            subs=parsed_subs,
            active_sub=0,
            dirty=False,
            source_encoding=enc,
            last_active_ts=time.time(),
        )

        if (
            len(self.docs) == 1
            and self.docs[0].filepath is None
            and not self.docs[0].dirty
            and len(self.docs[0].subs) == 1
            and self.docs[0].subs[0].content == ""
            and not self.docs[0].subs[0].highlights
        ):
            self.docs[0] = new_doc
            self.active_doc_idx = 0
        else:
            self.docs.append(new_doc)
            self.active_doc_idx = len(self.docs) - 1

        if record_recent and new_doc.filepath:
            self._record_recent_file(new_doc.filepath)

        self.tab_search_var.set("")
        if render_now:
            self._render_all()

    def save_document(
        self, save_as: bool = False, doc: Optional[Document] = None, silent: bool = False
    ) -> bool:
        if target_is_none := (doc is None):
            if not self.docs:
                return False
        target = self.current_doc if target_is_none else doc
        if target is None:
            return False
        if self.docs and target is self.current_doc:
            self._sync_editor_to_model()

        filepath = target.filepath
        if not filepath or save_as:
            if silent:
                return False
            chosen = filedialog.asksaveasfilename(
                parent=self.root,
                title="Simpan File .txt",
                initialfile=target.display_name,
                defaultextension=".txt",
                filetypes=[("File Teks (*.txt)", "*.txt"), ("Semua File (*.*)", "*.*")],
            )
            if not chosen:
                return False
            filepath = os.path.abspath(chosen)

        serialized = serialize_subs(target.subs)
        try:
            save_txt_with_backup(filepath, serialized)
        except Exception as exc:
            if not silent:
                messagebox.showerror(
                    "Gagal Menyimpan",
                    f"Ada error waktu nyimpan file:\n{filepath}\n\n{exc}",
                )
            return False

        target.filepath = filepath
        target.untitled_name = os.path.basename(filepath)
        target.source_encoding = "utf-8"
        target.dirty = False
        target.last_active_ts = time.time()
        self._record_recent_file(filepath, save=False)
        self._persist_settings()
        save_doc_highlights(filepath, target.subs)
        self._flush_recovery_now()
        self._rebuild_file_tabs()
        self._update_window_title()
        self._update_status_bar()
        return True

    def rename_document(self, idx: int) -> None:
        if not (0 <= idx < len(self.docs)):
            return
        doc = self.docs[idx]
        old_name = doc.display_name

        if doc.filepath is None:
            dlg = NameInputDialog(
                self.root,
                "Rename Tab File",
                "Nama baru tab (otomatis jadi .txt kalau tanpa ekstensi):",
                self.theme,
                initial=old_name,
                validator=validate_filename,
                select_stem_only=True,
            )
            self.root.wait_window(dlg)
            if not dlg.result or dlg.result == old_name:
                return
            doc.untitled_name = dlg.result
        else:
            old_path = doc.filepath
            folder = os.path.dirname(old_path)

            def check_collision(candidate: str) -> Optional[str]:
                target_path = os.path.join(folder, candidate)
                if (
                    os.path.normcase(old_path) != os.path.normcase(target_path)
                    and os.path.exists(target_path)
                ):
                    return f"File '{candidate}' udah ada di folder itu."
                return None

            dlg = NameInputDialog(
                self.root,
                "Rename File & Tab",
                "Nama file baru (file asli di folder ikut diubah):",
                self.theme,
                initial=old_name,
                validator=validate_filename,
                extra_check=check_collision,
                select_stem_only=True,
            )
            self.root.wait_window(dlg)
            if not dlg.result or dlg.result == old_name:
                return

            new_path = os.path.join(folder, dlg.result)
            try:
                os.rename(old_path, new_path)
            except Exception as exc:
                messagebox.showerror(
                    "Gagal Rename File",
                    f"Nggak bisa mengganti nama file:\n{old_path}\n\n{exc}",
                    parent=self.root,
                )
                return


            rename_doc_highlights(old_path, new_path)
            old_key = norm_path_key(old_path)
            pin_changed = False
            for p_idx, p_val in enumerate(self.pinned_paths):
                if norm_path_key(p_val) == old_key:
                    self.pinned_paths[p_idx] = os.path.abspath(new_path)
                    pin_changed = True
            for r_idx, r_val in enumerate(self.recent_files):
                if norm_path_key(r_val) == old_key:
                    self.recent_files[r_idx] = os.path.abspath(new_path)
                    pin_changed = True
            for s_item in self.last_session:
                if norm_path_key(str(s_item.get("path", ""))) == old_key:
                    s_item["path"] = os.path.abspath(new_path)
                    pin_changed = True
            if pin_changed:
                self._persist_settings()
                if self.pinned_dialog is not None and self.pinned_dialog.winfo_exists():
                    self.pinned_dialog.refresh()

            doc.filepath = new_path
            doc.untitled_name = dlg.result
            if doc.dirty:
                self._flush_recovery_now()

        self._rebuild_file_tabs()
        self._update_window_title()
        self._update_status_bar()

    def open_in_explorer(self, filepath: Optional[str]) -> None:
        if not filepath or not os.path.exists(filepath):
            return
        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer", f"/select,{os.path.normpath(filepath)}"])
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", filepath])
            else:
                subprocess.Popen(["xdg-open", os.path.dirname(filepath)])
        except Exception as exc:
            messagebox.showerror("Gagal Membuka Folder", str(exc))

    def switch_document(self, idx: int) -> None:
        if not (0 <= idx < len(self.docs)) or idx == self.active_doc_idx:
            return
        if self._hl_save_after_id is not None:
            self._flush_highlight_save()
        else:
            self._sync_editor_to_model()
        self.active_doc_idx = idx
        self.docs[idx].last_active_ts = time.time()
        self._render_all()

    def move_document(self, idx: int, delta: int) -> None:
        new_idx = idx + delta
        if not (0 <= idx < len(self.docs)) or not (0 <= new_idx < len(self.docs)):
            return
        self.docs[idx], self.docs[new_idx] = self.docs[new_idx], self.docs[idx]
        if self.active_doc_idx == idx:
            self.active_doc_idx = new_idx
        elif self.active_doc_idx == new_idx:
            self.active_doc_idx = idx
        self._sync_pinned_order_from_docs()
        self._rebuild_file_tabs()

    def close_document(self, idx: int) -> bool:
        if not (0 <= idx < len(self.docs)):
            return False
        if self._hl_save_after_id is not None:
            self._flush_highlight_save()
        else:
            self._sync_editor_to_model()
        doc = self.docs[idx]

        if doc.dirty:
            if idx != self.active_doc_idx:
                self.active_doc_idx = idx
                self._render_all()
            ans = messagebox.askyesnocancel(
                "Simpan perubahan?",
                f"Simpan perubahan ke '{doc.display_name}' sebelum menutup tab?",
                parent=self.root,
            )
            if ans is None:
                return False
            if ans is True:
                if not self.save_document(doc=doc):
                    return False

        if doc.filepath:
            save_doc_highlights(doc.filepath, doc.subs)
        del self.docs[idx]
        if not self.docs:
            self.active_doc_idx = 0
        elif self.active_doc_idx >= len(self.docs):
            self.active_doc_idx = len(self.docs) - 1
        elif idx < self.active_doc_idx:
            self.active_doc_idx -= 1

        self._flush_recovery_now()
        self._render_all()
        return True

    def close_other_documents(self, keep_idx: int) -> None:
        if not (0 <= keep_idx < len(self.docs)):
            return
        keep_doc = self.docs[keep_idx]
        for d in list(self.docs):
            if d is keep_doc:
                continue
            if not self.close_document(self.docs.index(d)):
                break
        if keep_doc in self.docs:
            self.active_doc_idx = self.docs.index(keep_doc)
            self._render_all()

    def on_exit(self) -> None:
        self._cancel_active_drag()
        self._close_active_popup()
        if self.docs:
            self._sync_editor_to_model()
        for idx, doc in enumerate(list(self.docs)):
            if doc.dirty:
                self.active_doc_idx = idx
                self._render_all()
                ans = messagebox.askyesnocancel(
                    "Simpan perubahan?",
                    f"File '{doc.display_name}' belum disimpan (*).\nSimpan sebelum keluar?",
                    parent=self.root,
                )
                if ans is None:
                    return
                if ans is True:
                    if not self.save_document(doc=doc):
                        return
        for doc in self.docs:
            if doc.filepath:
                save_doc_highlights(doc.filepath, doc.subs)
        if self._font_save_after_id is not None:
            self._flush_font_save()
        if not self._is_secondary_window:
            self.last_session = self._capture_last_session()
            self._persist_settings()
        if self._drop_target is not None:
            self._drop_target.uninstall()
        self._cancel_background_timers()
        if not self._is_secondary_window:
            clear_recovery_file()
        self.root.destroy()

    # -----------------------------------------------------------------------
    # Baris 1 (Tab File .txt) & Baris 4 (Sub-Tab) + Cari Tab
    # -----------------------------------------------------------------------

    def toggle_tab_search_bar(self) -> None:
        if not self.docs:
            return
        if self._search_bar_visible:
            self.hide_tab_search_bar()
        else:
            self._search_bar_visible = True
            self.tab_search_bar.pack(fill="x", side="top", before=self.sub_tab_row)
            self.icon_search.set_active(True)
            self.entry_search_tab.focus_set()

    def hide_tab_search_bar(self) -> None:
        self._search_bar_visible = False
        self.tab_search_bar.pack_forget()
        self.icon_search.set_active(False)
        if self.tab_search_var.get():
            self.tab_search_var.set("")
        if self.docs:
            self.editor.focus_set()

    def _on_tab_search_changed(self) -> None:
        if self.docs:
            self._rebuild_file_tabs()
            self._rebuild_sub_tabs()

    def _jump_first_matching_tab(self) -> None:
        if not self.docs:
            return
        q = self.tab_search_var.get().strip().lower()
        if not q:
            return
        for d_idx, doc in enumerate(self.docs):
            if q in doc.display_name.lower():
                self.switch_document(d_idx)
                return
            for s_idx, sub in enumerate(doc.subs):
                if q in sub.name.lower():
                    self.jump_to_location(doc, s_idx, 1, 0, 0)
                    return

    def _handle_file_tab_click(self, idx: int) -> None:
        now = time.monotonic()
        prev_idx, prev_t = self._last_file_click
        if prev_idx == idx and (now - prev_t) < 0.36:
            self._last_file_click = (-1, 0.0)
            self.rename_document(idx)
            return
        self._last_file_click = (idx, now)
        if idx != self.active_doc_idx:
            self.switch_document(idx)

    def _handle_sub_tab_click(self, idx: int) -> None:
        if not self.docs:
            return
        now = time.monotonic()
        prev_idx, prev_t = self._last_sub_click
        if prev_idx == idx and (now - prev_t) < 0.36:
            self._last_sub_click = (-1, 0.0)
            self.rename_sub_tab(idx)
            return
        self._last_sub_click = (idx, now)
        if idx != self.current_doc.active_sub:
            self.switch_sub_tab(idx)

    def _draw_mini_pin(self, canvas: tk.Canvas, color: str) -> None:
        canvas.delete("all")
        canvas.create_line(3, 2, 9, 2, fill=color, width=2)
        canvas.create_line(4, 3, 4, 6, fill=color, width=1)
        canvas.create_line(8, 3, 8, 6, fill=color, width=1)
        canvas.create_line(2, 6, 10, 6, fill=color, width=2)
        canvas.create_line(6, 7, 6, 11, fill=color, width=1)

    def _rebuild_file_tabs(self) -> None:
        self._cancel_active_drag()
        t = self.theme
        q = self.tab_search_var.get().strip().lower()
        self.file_tab_row.clear_items()
        self._file_tab_widgets.clear()
        active_widget: Optional[tk.Widget] = None

        visible_items: List[Tuple[int, Document, bool]] = []
        for idx, doc in enumerate(self.docs):
            name_match = bool(q) and q in doc.display_name.lower()
            sub_match = bool(q) and any(q in s.name.lower() for s in doc.subs)
            if q and not (name_match or sub_match):
                continue
            visible_items.append((idx, doc, name_match or sub_match))

        for pos, (idx, doc, matched) in enumerate(visible_items):
            is_active = idx == self.active_doc_idx
            is_pinned = self._is_doc_pinned(doc)
            if is_active:
                bg = t["tab_active_bg"]
                fg = t["tab_active_fg"]
                top_bar_color = t["accent"]
            elif matched:
                bg = t["match_highlight_bg"]
                fg = t["match_highlight_fg"]
                top_bar_color = bg
            else:
                bg = t["chrome_bg"]
                fg = t["muted_fg"]
                top_bar_color = bg

            tab_box = tk.Frame(self.file_tab_row.inner, bg=bg, bd=0, highlightthickness=0, takefocus=1)
            tab_box.pack(side="left", padx=(4 if pos == 0 else 1, 0), pady=(4, 0))

            accent_line = tk.Frame(tab_box, height=2, bg=top_bar_color, bd=0, highlightthickness=0)
            accent_line.pack(fill="x", side="top")

            row = tk.Frame(tab_box, bg=bg, bd=0, highlightthickness=0)
            row.pack(fill="x", side="top")

            pin_cv: Optional[tk.Canvas] = None
            pin_color = t["accent"] if is_active else t["muted_fg"]
            if is_pinned:
                pin_cv = tk.Canvas(
                    row, width=12, height=12, bg=bg, bd=0, highlightthickness=0, cursor="hand2"
                )
                pin_cv.pack(side="left", padx=(8, 0), pady=5)
                self._draw_mini_pin(pin_cv, pin_color)
                Tooltip(pin_cv, "Tab ter-pin (terbuka otomatis saat startup)")

            dirty_mark = "*" if doc.dirty else ""
            label_text = f"{dirty_mark}{shorten_text(doc.display_name, 26)}"
            name_lbl = tk.Label(
                row,
                text=label_text,
                bg=bg,
                fg=fg,
                font=(UI_FONT, 9, "bold" if is_active else "normal"),
                padx=6 if is_pinned else 12,
                pady=5,
                cursor="hand2",
            )
            name_lbl.pack(side="left")

            close_fg = t["muted_fg"] if is_active else t["chrome_bg"]
            close_lbl = tk.Label(
                row,
                text="×",
                bg=bg,
                fg=close_fg,
                font=(UI_FONT, 9),
                padx=6,
                pady=5,
                cursor="hand2",
            )
            close_lbl.pack(side="left", padx=(0, 2))
            Tooltip(close_lbl, "Tutup tab file (Ctrl+W)")

            if doc.filepath:
                tip_txt = f"{doc.filepath} (Pin Startup)" if is_pinned else doc.filepath
                Tooltip(name_lbl, tip_txt)

            meta: Dict[str, object] = {
                "kind": "file",
                "box": tab_box,
                "row": row,
                "label": name_lbl,
                "close": close_lbl,
                "accent": accent_line,
                "pin": pin_cv,
                "bg": bg,
                "fg": fg,
                "top_bar_color": top_bar_color,
                "close_fg": close_fg,
                "pin_color": pin_color,
                "text": label_text,
            }
            self._file_tab_widgets.append((idx, tab_box, meta))

            if not is_active and pos < len(visible_items) - 1 and visible_items[pos + 1][0] != self.active_doc_idx:
                sep = tk.Frame(self.file_tab_row.inner, width=1, height=16, bg=t["sep_fg"])
                sep.pack(side="left", pady=(10, 4), padx=1)

            def on_hover_in(_e, box=tab_box, r=row, nl=name_lbl, cl=close_lbl, al=accent_line, pv=pin_cv, active=is_active, m=matched, ti=idx):
                if not box.winfo_exists() or (self._drag is not None and self._drag.get("active")):
                    return
                th = self.theme
                if active or m:
                    cl.configure(fg=th["text_fg"])
                    return
                h = th["tab_hover"]
                for w in (box, r, nl, cl, al):
                    w.configure(bg=h)
                if pv is not None and pv.winfo_exists():
                    pv.configure(bg=h)
                nl.configure(fg=th["text_fg"])
                cl.configure(fg=th["muted_fg"])

            def on_hover_out(_e, box=tab_box, r=row, nl=name_lbl, cl=close_lbl, al=accent_line, pv=pin_cv, b=bg, f=fg, tc=top_bar_color, cf=close_fg, pc=pin_color):
                if not box.winfo_exists() or (self._drag is not None and self._drag.get("active")):
                    return
                box.configure(bg=b)
                r.configure(bg=b)
                nl.configure(bg=b, fg=f)
                cl.configure(bg=b, fg=cf)
                al.configure(bg=tc)
                if pv is not None and pv.winfo_exists():
                    pv.configure(bg=b)
                    self._draw_mini_pin(pv, pc)

            bind_targets: List[tk.Widget] = [tab_box, accent_line, row, name_lbl]
            if pin_cv is not None:
                bind_targets.append(pin_cv)

            for w in bind_targets:
                w.bind("<ButtonPress-1>", lambda e, i=idx, tb=tab_box: (tb.focus_set(), self._on_tab_drag_start("file", e, i)))
                w.bind("<B1-Motion>", self._on_tab_drag_motion)
                w.bind("<ButtonRelease-1>", lambda e, i=idx: self._on_tab_drag_release("file", e, i))
                w.bind("<Button-2>", lambda _e, i=idx: self.close_document(i))
                w.bind("<Button-3>", lambda e, i=idx: self._show_file_tab_menu(e, i))
                w.bind("<Delete>", lambda _e, i=idx: self.close_document(i))
                w.bind("<Enter>", on_hover_in, add="+")
                w.bind("<Leave>", on_hover_out, add="+")
                self.file_tab_row.bind_scroll_events(w)

            close_lbl.bind("<Button-1>", lambda _e, i=idx: self._close_click(i))
            close_lbl.bind("<Enter>", lambda _e, cl=close_lbl: cl.configure(bg=self.theme["close_hover_bg"], fg=self.theme["close_hover_fg"]) if cl.winfo_exists() else None)
            close_lbl.bind("<Leave>", lambda _e, cl=close_lbl, b=bg, cf=close_fg: cl.configure(bg=b, fg=cf) if cl.winfo_exists() else None)
            self.file_tab_row.bind_scroll_events(close_lbl)

            if is_active:
                active_widget = tab_box

        add_btn = tk.Label(
            self.file_tab_row.inner,
            text="+",
            bg=t["chrome_bg"],
            fg=t["text_fg"],
            font=(UI_FONT, 12),
            padx=10,
            pady=3,
            cursor="hand2",
        )
        add_btn.pack(side="left", padx=(4, 6), pady=(5, 2))
        add_btn.bind("<Button-1>", lambda _e: self.new_document())
        add_btn.bind("<Enter>", lambda _e: add_btn.configure(bg=self.theme["tab_hover"]))
        add_btn.bind("<Leave>", lambda _e: add_btn.configure(bg=self.theme["chrome_bg"]))
        self.file_tab_row.bind_scroll_events(add_btn)
        Tooltip(add_btn, "Tab file baru (Ctrl+N)")

        self.file_tab_row.refresh_scrollregion()
        self.file_tab_row.ensure_visible(active_widget)

    def _get_strip_and_widgets(
        self, kind: str
    ) -> Tuple[ScrollableStrip, List[Tuple[int, tk.Frame, Dict[str, object]]]]:
        if kind == "file":
            return self.file_tab_row, self._file_tab_widgets
        return self.sub_tab_row, self._sub_tab_widgets

    def _find_tab_meta(self, kind: str, idx: int) -> Optional[Dict[str, object]]:
        _strip, entries = self._get_strip_and_widgets(kind)
        for r_idx, _box, meta in entries:
            if r_idx == idx:
                return meta
        return None

    def _set_source_tab_dimmed(self, kind: str, meta: Optional[Dict[str, object]], dimmed: bool) -> None:
        if meta is None:
            return
        t = self.theme
        box = meta.get("box")
        if not isinstance(box, tk.Widget) or not box.winfo_exists():
            return
        if kind == "file":
            row = meta["row"]
            nl = meta["label"]
            cl = meta["close"]
            al = meta["accent"]
            pv = meta.get("pin")
            if dimmed:
                dim_bg = t["chrome_bg"]
                box.configure(bg=dim_bg)
                row.configure(bg=dim_bg)
                nl.configure(bg=dim_bg, fg=t["disabled_fg"])
                cl.configure(bg=dim_bg, fg=t["disabled_fg"])
                al.configure(bg=t["border"])
                if isinstance(pv, tk.Canvas) and pv.winfo_exists():
                    pv.configure(bg=dim_bg)
                    self._draw_mini_pin(pv, t["disabled_fg"])
            else:
                b = str(meta["bg"])
                box.configure(bg=b)
                row.configure(bg=b)
                nl.configure(bg=b, fg=str(meta["fg"]))
                cl.configure(bg=b, fg=str(meta["close_fg"]))
                al.configure(bg=str(meta["top_bar_color"]))
                if isinstance(pv, tk.Canvas) and pv.winfo_exists():
                    pv.configure(bg=b)
                    self._draw_mini_pin(pv, str(meta["pin_color"]))
        else:
            nl = meta["label"]
            ul = meta["underline"]
            if dimmed:
                dim_bg = t["sub_bar_bg"]
                box.configure(bg=dim_bg)
                nl.configure(bg=dim_bg, fg=t["disabled_fg"])
                ul.configure(bg=t["border"])
            else:
                b = str(meta["bg"])
                box.configure(bg=b)
                nl.configure(bg=b, fg=str(meta["fg"]))
                ul.configure(bg=str(meta["line_color"]))

    def _create_drag_overlays(self, kind: str, meta: Dict[str, object]) -> None:
        self._destroy_drag_overlays()
        t = self.theme
        strip, _entries = self._get_strip_and_widgets(kind)
        strip_h = max(strip.canvas.winfo_height() - 4, 24)

        ghost = tk.Toplevel(self.root)
        ghost.wm_overrideredirect(True)
        ghost.wm_attributes("-topmost", True)
        try:
            ghost.wm_attributes("-alpha", 0.88)
        except tk.TclError:
            pass
        ghost.configure(bg=t["accent"])
        pill_bg = t["tab_active_bg"] if kind == "file" else t["sub_active_bg"]
        pill_fg = t["tab_active_fg"] if kind == "file" else t["sub_active_fg"]
        inner = tk.Frame(ghost, bg=pill_bg, padx=12, pady=4 if kind == "file" else 3)
        inner.pack(padx=1, pady=1)
        tk.Label(
            inner,
            text=str(meta.get("text", "")),
            bg=pill_bg,
            fg=pill_fg,
            font=(UI_FONT, 9 if kind == "file" else 8, "bold"),
        ).pack()
        self._drag_ghost_win = ghost

        ind = tk.Toplevel(self.root)
        ind.wm_overrideredirect(True)
        ind.wm_attributes("-topmost", True)
        ind.configure(bg=t["accent"])
        ind.wm_geometry(f"3x{strip_h}+0+0")
        ind.withdraw()
        self._drag_indicator_win = ind

    def _destroy_drag_overlays(self) -> None:
        for attr in ("_drag_ghost_win", "_drag_indicator_win"):
            win = getattr(self, attr, None)
            setattr(self, attr, None)
            if win is not None:
                try:
                    win.destroy()
                except tk.TclError:
                    pass

    def _stop_drag_autoscroll(self) -> None:
        if self._drag is None:
            return
        aid = self._drag.get("autoscroll_after")
        self._drag["autoscroll_after"] = None
        if isinstance(aid, str):
            try:
                self.root.after_cancel(aid)
            except tk.TclError:
                pass

    def _is_cursor_in_strip_bounds(self, strip: ScrollableStrip, x_root: int, y_root: int) -> bool:
        try:
            cx = strip.canvas.winfo_rootx()
            cy = strip.canvas.winfo_rooty()
            cw = strip.canvas.winfo_width()
            ch = strip.canvas.winfo_height()
        except tk.TclError:
            return False
        margin_x = 36
        margin_y = 36
        return (cx - margin_x <= x_root <= cx + cw + margin_x) and (
            cy - margin_y <= y_root <= cy + ch + margin_y
        )

    def _compute_drop_gap(
        self, kind: str, x_root: int
    ) -> Tuple[Optional[int], Optional[int]]:
        strip, entries = self._get_strip_and_widgets(kind)
        valid = [(r, w) for r, w, _m in entries if w.winfo_exists()]
        if not valid:
            return None, None
        c_left = strip.canvas.winfo_rootx()
        c_right = c_left + max(strip.canvas.winfo_width(), 1)

        mids = [w.winfo_rootx() + (w.winfo_width() / 2.0) for _r, w in valid]
        gap = len(valid)
        for pos, mid in enumerate(mids):
            if x_root < mid:
                gap = pos
                break

        if gap == 0:
            ind_x = valid[0][1].winfo_rootx() - 1
        elif gap == len(valid):
            last_w = valid[-1][1]
            ind_x = last_w.winfo_rootx() + last_w.winfo_width() - 1
        else:
            prev_w = valid[gap - 1][1]
            next_w = valid[gap][1]
            ind_x = int((prev_w.winfo_rootx() + prev_w.winfo_width() + next_w.winfo_rootx()) / 2) - 1

        ind_x = max(c_left, min(c_right - 3, ind_x))
        return gap, ind_x

    def _update_drag_visuals(self, x_root: int, y_root: int) -> None:
        drag = self._drag
        if drag is None or not drag.get("active"):
            return
        kind = str(drag["kind"])
        strip, _entries = self._get_strip_and_widgets(kind)
        ghost = self._drag_ghost_win
        ind = self._drag_indicator_win

        strip_y = strip.canvas.winfo_rooty()
        strip_h = max(strip.canvas.winfo_height() - 4, 24)
        offset_x = int(drag.get("click_offset_x", 24))
        c_left = strip.canvas.winfo_rootx()
        c_right = c_left + max(strip.canvas.winfo_width(), 1)

        if ghost is not None and ghost.winfo_exists():
            ghost.update_idletasks()
            gw = ghost.winfo_reqwidth()
            gx = max(c_left - 24, min(c_right - gw + 24, x_root - offset_x))
            gy = strip_y + (2 if kind == "file" else 1)
            ghost.wm_geometry(f"+{gx}+{gy}")

        in_bounds = self._is_cursor_in_strip_bounds(strip, x_root, y_root)
        if in_bounds:
            gap, ind_x = self._compute_drop_gap(kind, x_root)
            drag["target_gap"] = gap
            if ind is not None and ind.winfo_exists() and ind_x is not None:
                ind.wm_geometry(f"3x{strip_h}+{ind_x}+{strip_y + 2}")
                ind.deiconify()
        else:
            drag["target_gap"] = None
            if ind is not None and ind.winfo_exists():
                ind.withdraw()

    def _drag_autoscroll_tick(self) -> None:
        drag = self._drag
        if drag is None or not drag.get("active"):
            return
        drag["autoscroll_after"] = None
        kind = str(drag["kind"])
        strip, _entries = self._get_strip_and_widgets(kind)
        x_root = int(drag.get("last_x_root", 0))
        y_root = int(drag.get("last_y_root", 0))
        c_left = strip.canvas.winfo_rootx()
        c_right = c_left + strip.canvas.winfo_width()
        scrolled = False
        if self._is_cursor_in_strip_bounds(strip, x_root, y_root):
            if x_root < c_left + 28:
                strip.scroll_by_units(-1)
                scrolled = True
            elif x_root > c_right - 28:
                strip.scroll_by_units(1)
                scrolled = True
        if scrolled:
            strip.canvas.update_idletasks()
            self._update_drag_visuals(x_root, y_root)
            try:
                drag["autoscroll_after"] = self.root.after(45, self._drag_autoscroll_tick)
            except tk.TclError:
                pass

    def _cancel_active_drag(self) -> None:
        drag = self._drag
        if drag is None:
            self._destroy_drag_overlays()
            return
        self._stop_drag_autoscroll()
        kind = str(drag["kind"])
        if drag.get("active"):
            self._set_source_tab_dimmed(kind, drag.get("meta"), False)
        self._drag = None
        self._destroy_drag_overlays()

    def _on_tab_drag_start(self, kind: str, event: tk.Event, idx: int) -> None:
        self._cancel_active_drag()
        if self.tab_search_var.get().strip():
            meta = None
            allow_drag = False
        else:
            meta = self._find_tab_meta(kind, idx)
            allow_drag = meta is not None
        click_offset = 24
        if meta is not None:
            box = meta.get("box")
            if isinstance(box, tk.Widget) and box.winfo_exists():
                click_offset = max(6, min(box.winfo_width() - 6, event.x_root - box.winfo_rootx()))
        self._drag = {
            "kind": kind,
            "src_idx": idx,
            "start_x_root": event.x_root,
            "start_y_root": event.y_root,
            "last_x_root": event.x_root,
            "last_y_root": event.y_root,
            "click_offset_x": click_offset,
            "active": False,
            "allow_drag": allow_drag,
            "meta": meta,
            "target_gap": None,
            "autoscroll_after": None,
        }

    def _on_tab_drag_motion(self, event: tk.Event) -> None:
        drag = self._drag
        if drag is None or not drag.get("allow_drag"):
            return
        drag["last_x_root"] = event.x_root
        drag["last_y_root"] = event.y_root
        if not drag.get("active"):
            dx = abs(event.x_root - int(drag["start_x_root"]))
            dy = abs(event.y_root - int(drag["start_y_root"]))
            if dx < DRAG_THRESHOLD_PX and dy < DRAG_THRESHOLD_PX:
                return
            meta = drag.get("meta")
            if not isinstance(meta, dict):
                return
            drag["active"] = True
            self._set_source_tab_dimmed(str(drag["kind"]), meta, True)
            self._create_drag_overlays(str(drag["kind"]), meta)

        self._update_drag_visuals(event.x_root, event.y_root)

        if drag.get("autoscroll_after") is None:
            strip, _entries = self._get_strip_and_widgets(str(drag["kind"]))
            c_left = strip.canvas.winfo_rootx()
            c_right = c_left + strip.canvas.winfo_width()
            if event.x_root < c_left + 28 or event.x_root > c_right - 28:
                try:
                    drag["autoscroll_after"] = self.root.after(45, self._drag_autoscroll_tick)
                except tk.TclError:
                    pass

    def _on_tab_drag_release(self, kind: str, event: tk.Event, idx: int) -> None:
        drag = self._drag
        if drag is None:
            return
        was_active = bool(drag.get("active"))
        src_idx = int(drag.get("src_idx", idx))
        meta = drag.get("meta")
        self._stop_drag_autoscroll()

        if not was_active:
            self._drag = None
            self._destroy_drag_overlays()
            if kind == "file":
                self._handle_file_tab_click(idx)
            else:
                self._handle_sub_tab_click(idx)
            return

        if kind == "file":
            self._last_file_click = (-1, 0.0)
        else:
            self._last_sub_click = (-1, 0.0)

        strip, _entries = self._get_strip_and_widgets(kind)
        in_bounds = self._is_cursor_in_strip_bounds(strip, event.x_root, event.y_root)
        target_gap = self._compute_drop_gap(kind, event.x_root)[0] if in_bounds else None

        self._drag = None
        self._destroy_drag_overlays()

        if not in_bounds or target_gap is None:
            self._set_source_tab_dimmed(kind, meta, False)
            return

        insert_idx = target_gap - 1 if target_gap > src_idx else target_gap
        if kind == "file":
            if not (0 <= src_idx < len(self.docs)) or not (0 <= insert_idx < len(self.docs)) or insert_idx == src_idx:
                self._set_source_tab_dimmed(kind, meta, False)
                return
            active_doc = self.docs[self.active_doc_idx]
            moved_doc = self.docs.pop(src_idx)
            self.docs.insert(insert_idx, moved_doc)
            self.active_doc_idx = self.docs.index(active_doc)
            self._sync_pinned_order_from_docs()
            self._rebuild_file_tabs()
        else:
            if not self.docs:
                return
            doc = self.current_doc
            if not (0 <= src_idx < len(doc.subs)) or not (0 <= insert_idx < len(doc.subs)) or insert_idx == src_idx:
                self._set_source_tab_dimmed(kind, meta, False)
                return
            active_sub_obj = doc.subs[doc.active_sub]
            moved_sub = doc.subs.pop(src_idx)
            doc.subs.insert(insert_idx, moved_sub)
            doc.active_sub = doc.subs.index(active_sub_obj)
            self._mark_dirty()
            self._rebuild_sub_tabs()
            self._update_status_bar()

    def _close_click(self, idx: int) -> str:
        self.close_document(idx)
        return "break"

    def _show_file_tab_menu(self, event: tk.Event, idx: int) -> None:
        if not (0 <= idx < len(self.docs)):
            return
        doc = self.docs[idx]
        is_pinned = self._is_doc_pinned(doc)
        items: List[Optional[Dict[str, object]]] = [
            {"label": "Rename (Klik 2x)", "shortcut": "F2", "command": lambda: self.rename_document(idx)},
            {
                "label": "Lepas Pin Tab (Startup)" if is_pinned else "Pin Tab (Startup)",
                "marker": "✓" if is_pinned else "",
                "command": lambda: self.toggle_pin_document(idx),
            },
            {"label": "Simpan", "shortcut": "Ctrl+S", "command": lambda: self.save_document(False, doc=doc)},
            {"label": "Simpan Sebagai...", "command": lambda: self.save_document(True, doc=doc)},
            {
                "label": "Buka di Folder",
                "enabled": bool(doc.filepath and os.path.exists(doc.filepath)),
                "command": lambda: self.open_in_explorer(doc.filepath),
            },
            None,
            {
                "label": "Geser Kiri (←)",
                "enabled": idx > 0,
                "command": lambda: self.move_document(idx, -1),
            },
            {
                "label": "Geser Kanan (→)",
                "enabled": idx < len(self.docs) - 1,
                "command": lambda: self.move_document(idx, 1),
            },
            None,
            {"label": "Tutup Tab", "shortcut": "Ctrl+W", "command": lambda: self.close_document(idx)},
            {
                "label": "Tutup Tab Lain",
                "enabled": len(self.docs) > 1,
                "command": lambda: self.close_other_documents(idx),
            },
        ]
        self._open_popup(items, event.x_root, event.y_root)

    def _rebuild_sub_tabs(self) -> None:
        self._cancel_active_drag()
        self.sub_tab_row.clear_items()
        self._sub_tab_widgets.clear()
        if not self.docs:
            return
        t = self.theme
        doc = self.current_doc
        q = self.tab_search_var.get().strip().lower()
        file_name_matches = bool(q) and q in doc.display_name.lower()
        active_widget: Optional[tk.Widget] = None

        for idx, sub in enumerate(doc.subs):
            sub_match = bool(q) and q in sub.name.lower()
            if q and not file_name_matches and not sub_match:
                continue

            is_active = idx == doc.active_sub
            if is_active:
                bg = t["sub_active_bg"]
                fg = t["sub_active_fg"]
                line_color = t["accent"]
            elif sub_match:
                bg = t["match_highlight_bg"]
                fg = t["match_highlight_fg"]
                line_color = bg
            else:
                bg = t["sub_bar_bg"]
                fg = t["muted_fg"]
                line_color = bg

            item_box = tk.Frame(self.sub_tab_row.inner, bg=bg, bd=0, highlightthickness=0)
            item_box.pack(side="left", padx=(6 if idx == 0 else 2, 0), pady=(3, 0))

            sub_display = f"📌 {sub.name}" if sub.pinned else sub.name
            lbl = tk.Label(
                item_box,
                text=sub_display,
                bg=bg,
                fg=fg,
                font=(UI_FONT, 8, "bold" if is_active else "normal"),
                padx=10,
                pady=4,
                cursor="hand2",
            )
            lbl.pack(side="top")

            underline = tk.Frame(item_box, height=2, bg=line_color, bd=0, highlightthickness=0)
            underline.pack(fill="x", side="top")

            meta: Dict[str, object] = {
                "kind": "sub",
                "box": item_box,
                "label": lbl,
                "underline": underline,
                "bg": bg,
                "fg": fg,
                "line_color": line_color,
                "text": sub.name,
            }
            self._sub_tab_widgets.append((idx, item_box, meta))

            def on_in(_e, box=item_box, lb=lbl, ul=underline, active=is_active, m=sub_match):
                if not box.winfo_exists() or (self._drag is not None and self._drag.get("active")):
                    return
                if active or m:
                    return
                th = self.theme
                h = th["sub_hover"]
                box.configure(bg=h)
                lb.configure(bg=h, fg=th["text_fg"])
                ul.configure(bg=h)

            def on_out(_e, box=item_box, lb=lbl, ul=underline, b=bg, f=fg, lc=line_color):
                if not box.winfo_exists() or (self._drag is not None and self._drag.get("active")):
                    return
                box.configure(bg=b)
                lb.configure(bg=b, fg=f)
                ul.configure(bg=lc)

            item_box.configure(takefocus=1)
            for w in (item_box, lbl, underline):
                w.bind("<ButtonPress-1>", lambda e, i=idx: self._on_tab_drag_start("sub", e, i))
                w.bind("<B1-Motion>", self._on_tab_drag_motion)
                w.bind("<ButtonRelease-1>", lambda e, i=idx: self._on_tab_drag_release("sub", e, i))
                w.bind("<Button-3>", lambda e, i=idx: self._show_sub_menu(e, i))
                w.bind("<Enter>", on_in, add="+")
                w.bind("<Leave>", on_out, add="+")
                self.sub_tab_row.bind_scroll_events(w)
            item_box.bind("<Delete>", lambda _e, i=idx: self.delete_sub_tab(i))

            if is_active:
                active_widget = item_box

        add_sub = tk.Label(
            self.sub_tab_row.inner,
            text="+",
            bg=t["sub_bar_bg"],
            fg=t["muted_fg"],
            font=(UI_FONT, 10, "bold"),
            padx=8,
            pady=3,
            cursor="hand2",
        )
        add_sub.pack(side="left", padx=(4, 8), pady=(2, 1))
        add_sub.bind("<Button-1>", lambda _e: self.add_sub_tab())
        add_sub.bind("<Enter>", lambda _e: add_sub.configure(bg=self.theme["sub_hover"], fg=self.theme["text_fg"]))
        add_sub.bind("<Leave>", lambda _e: add_sub.configure(bg=self.theme["sub_bar_bg"], fg=self.theme["muted_fg"]))
        self.sub_tab_row.bind_scroll_events(add_sub)
        Tooltip(add_sub, "Tambah Sub-Tab (Ctrl+T)")

        self.sub_tab_row.refresh_scrollregion()
        self.sub_tab_row.ensure_visible(active_widget)

    def _show_sub_menu(self, event: tk.Event, idx: int) -> None:
        if not self.docs:
            return
        doc = self.current_doc
        sub = doc.subs[idx]
        items: List[Optional[Dict[str, object]]] = [
            {"label": "Rename (Klik 2x)", "command": lambda: self.rename_sub_tab(idx)},
            {
                "label": "Lepas Pin Sub-Tab" if sub.pinned else "Pin Sub-Tab Favorit (Paling Kiri)",
                "marker": "📌" if sub.pinned else "",
                "command": lambda: self.toggle_pin_sub_tab(idx),
            },
            {
                "label": "Buka di Split View (Kanan)",
                "enabled": len(doc.subs) > 1,
                "command": lambda: self.open_sub_in_split_view(idx),
            },
            {"label": "Export Sub-Tab ke .txt...", "command": lambda: self.export_sub_tab_txt(idx)},
            None,
            {"label": "Duplikat", "command": lambda: self.duplicate_sub_tab(idx)},
            {"label": "Geser Kiri (←)", "enabled": idx > 0, "command": lambda: self.move_sub_tab(idx, -1)},
            {"label": "Geser Kanan (→)", "enabled": idx < len(doc.subs) - 1, "command": lambda: self.move_sub_tab(idx, 1)},
            None,
            {"label": "Hapus Sub-Tab", "enabled": len(doc.subs) > 1, "command": lambda: self.delete_sub_tab(idx)},
        ]
        self._open_popup(items, event.x_root, event.y_root)

    # -----------------------------------------------------------------------
    # Aksi Sub-Tab
    # -----------------------------------------------------------------------

    def switch_sub_tab(self, idx: int) -> None:
        if not self.docs:
            return
        doc = self.current_doc
        if not (0 <= idx < len(doc.subs)) or idx == doc.active_sub:
            return
        if self._hl_save_after_id is not None:
            self._flush_highlight_save()
        else:
            self._sync_editor_to_model()
        doc.active_sub = idx
        self._rebuild_sub_tabs()
        self._load_editor_from_model()
        self._update_status_bar()
        self.editor.focus_set()

    def _switch_sub_relative(self, delta: int) -> None:
        if not self.docs:
            return
        doc = self.current_doc
        if len(doc.subs) <= 1:
            return
        self.switch_sub_tab((doc.active_sub + delta) % len(doc.subs))

    def _move_active_sub(self, delta: int) -> None:
        if not self.docs:
            return
        self.move_sub_tab(self.current_doc.active_sub, delta)

    def add_sub_tab(self) -> None:
        if not self.docs:
            return
        self._sync_editor_to_model()
        doc = self.current_doc
        dlg = NameInputDialog(
            self.root,
            "Sub-Tab Baru",
            f"Nama Sub-Tab baru di '{doc.display_name}':",
            self.theme,
            initial=f"Bagian {len(doc.subs) + 1}",
        )
        self.root.wait_window(dlg)
        if not dlg.result:
            return
        doc.subs.append(SubTab(dlg.result, ""))
        doc.active_sub = len(doc.subs) - 1
        self._mark_dirty()
        self._rebuild_sub_tabs()
        self._load_editor_from_model()
        self._update_status_bar()
        self.editor.focus_set()

    def rename_sub_tab(self, idx: int) -> None:
        if not self.docs:
            return
        doc = self.current_doc
        if not (0 <= idx < len(doc.subs)):
            return
        dlg = NameInputDialog(
            self.root, "Rename Sub-Tab", "Nama baru Sub-Tab:", self.theme, initial=doc.subs[idx].name
        )
        self.root.wait_window(dlg)
        if not dlg.result:
            return
        doc.subs[idx].name = dlg.result
        self._mark_dirty()
        self._rebuild_sub_tabs()
        self._update_status_bar()

    def duplicate_sub_tab(self, idx: int) -> None:
        if not self.docs:
            return
        self._sync_editor_to_model()
        doc = self.current_doc
        if not (0 <= idx < len(doc.subs)):
            return
        src = doc.subs[idx]
        existing = [s.name for s in doc.subs]
        new_name = make_unique_copy_name(src.name, existing)
        doc.subs.insert(idx + 1, SubTab(new_name, src.content, list(src.highlights)))
        doc.active_sub = idx + 1
        self._mark_dirty()
        self._rebuild_sub_tabs()
        self._load_editor_from_model()
        self._update_status_bar()

    def move_sub_tab(self, idx: int, delta: int) -> None:
        if not self.docs:
            return
        doc = self.current_doc
        new_idx = idx + delta
        if not (0 <= idx < len(doc.subs)) or not (0 <= new_idx < len(doc.subs)):
            return
        doc.subs[idx], doc.subs[new_idx] = doc.subs[new_idx], doc.subs[idx]
        if doc.active_sub == idx:
            doc.active_sub = new_idx
        elif doc.active_sub == new_idx:
            doc.active_sub = idx
        self._mark_dirty()
        self._rebuild_sub_tabs()
        self._update_status_bar()

    def delete_sub_tab(self, idx: int) -> None:
        if not self.docs:
            return
        doc = self.current_doc
        if len(doc.subs) <= 1:
            messagebox.showinfo(
                "Tidak Bisa Menghapus",
                "Minimal harus ada 1 Sub-Tab di dalam file ini.",
                parent=self.root,
            )
            return
        target = doc.subs[idx]
        if not messagebox.askyesno(
            "Hapus Sub-Tab",
            f"Yakin ingin menghapus Sub-Tab '{target.name}'?",
            parent=self.root,
        ):
            return
        self._sync_editor_to_model()
        del doc.subs[idx]
        if doc.active_sub >= len(doc.subs):
            doc.active_sub = len(doc.subs) - 1
        self._mark_dirty()
        self._rebuild_sub_tabs()
        self._load_editor_from_model()
        self._update_status_bar()

    # -----------------------------------------------------------------------
    # Sinkronisasi Editor, Stabilo (Sidecar Visual), Recovery & Status Bar
    # -----------------------------------------------------------------------

    def _render_all(self) -> None:
        if not self.docs:
            self._set_empty_view(True)
            self._rebuild_file_tabs()
            self._update_window_title()
            self._update_status_bar()
            return
        self._set_empty_view(False)
        self._rebuild_file_tabs()
        self._rebuild_sub_tabs()
        self._load_editor_from_model()
        if self.split_view_active:
            doc = self.current_doc
            if len(doc.subs) < 2 or not (0 <= self.split_sub_idx < len(doc.subs)):
                self._close_split_view()
            else:
                self._load_split_editor()
        self._update_window_title()
        self._update_status_bar()

    def _get_editor_text(self) -> str:
        text = self.editor.get("1.0", "end-1c")
        return text.replace("\r\n", "\n").replace("\r", "\n")

    def _offset_from_index(self, tk_index: str) -> int:
        try:
            cnt = self.editor.count("1.0", tk_index, "chars")
            return int(cnt[0]) if cnt else 0
        except (tk.TclError, TypeError, ValueError):
            return 0

    def _extract_highlight_ranges_from_editor(self) -> List[Tuple[int, int]]:
        try:
            raw = self.editor.tag_ranges("user_hl")
        except tk.TclError:
            return []
        ranges: List[Tuple[int, int]] = []
        for i in range(0, len(raw) - 1, 2):
            s = self._offset_from_index(str(raw[i]))
            e = self._offset_from_index(str(raw[i + 1]))
            if e > s:
                ranges.append((s, e))
        return merge_highlight_ranges(ranges)

    def _apply_highlight_ranges_to_editor(self, ranges: List[Tuple[int, int]]) -> None:
        self.editor.tag_remove("user_hl", "1.0", "end")
        if not ranges:
            return
        max_len = self._offset_from_index("end-1c")
        for s, e in merge_highlight_ranges(ranges, max_len):
            self.editor.tag_add("user_hl", f"1.0+{s}c", f"1.0+{e}c")
        try:
            self.editor.tag_raise("sel")
            self.editor.tag_raise("search_hit")
        except tk.TclError:
            pass

    def _sync_editor_to_model(self) -> None:
        if not self._loading_editor and self.docs:
            sub = self.current_sub
            sub.content = self._get_editor_text()
            sub.highlights = self._extract_highlight_ranges_from_editor()
        if (
            self.split_view_active
            and not self._split_loading
            and self.split_editor is not None
            and self.split_editor.winfo_exists()
            and self.docs
        ):
            doc = self.current_doc
            # Kalau Sub-Tab yang sama tampil di dua panel, editor utama yang jadi sumber kebenaran;
            # kalau tidak, isi panel split yang basi akan menimpa ketikan di editor utama.
            if 0 <= self.split_sub_idx < len(doc.subs) and self.split_sub_idx != doc.active_sub:
                doc.subs[self.split_sub_idx].content = (
                    self.split_editor.get("1.0", "end-1c").replace("\r\n", "\n").replace("\r", "\n")
                )

    def _load_editor_from_model(self) -> None:
        if not self.docs:
            return
        self._loading_editor = True
        try:
            self.editor.delete("1.0", "end")
            sub = self.current_sub
            self.editor.insert("1.0", sub.content)
            self._apply_highlight_ranges_to_editor(sub.highlights)
            self.editor.edit_reset()
            self.editor.edit_modified(False)
            self.editor.mark_set("insert", "1.0")
            self.editor.see("1.0")
        finally:
            self._loading_editor = False

    def _on_editor_modified(self, _event=None) -> None:
        if self._loading_editor or not self.docs:
            self.editor.edit_modified(False)
            return
        if self.editor.edit_modified():
            self._sync_editor_to_model()
            self._refresh_split_if_same_sub()
            self._mark_dirty()
            self.editor.edit_modified(False)
            self._schedule_status_update()

    def _refresh_split_if_same_sub(self) -> None:
        """Jika panel split menampilkan Sub-Tab yang sama dengan editor utama, samakan isinya."""
        if not self.split_view_active or self.split_editor is None or not self.docs:
            return
        if not self.split_editor.winfo_exists():
            return
        doc = self.current_doc
        if self.split_sub_idx != doc.active_sub or not (0 <= self.split_sub_idx < len(doc.subs)):
            return
        new_txt = doc.subs[self.split_sub_idx].content
        if self.split_editor.get("1.0", "end-1c") == new_txt:
            return
        self._split_loading = True
        try:
            pos = self.split_editor.index("insert")
            top = self.split_editor.yview()[0]
            self.split_editor.delete("1.0", "end")
            self.split_editor.insert("1.0", new_txt)
            try:
                self.split_editor.mark_set("insert", pos)
            except tk.TclError:
                pass
            self.split_editor.yview_moveto(top)
            self.split_editor.edit_modified(False)
        finally:
            self._split_loading = False

    def _mark_dirty(self) -> None:
        if not self.docs:
            return
        doc = self.current_doc
        if not doc.dirty:
            doc.dirty = True
            self._rebuild_file_tabs()
            self._update_window_title()
        else:
            self.icon_save.set_badge_dot(True)
        self._schedule_recovery_save()

    # --- Pin Tab Startup (tanpa batas jumlah) ---

    def _is_doc_pinned(self, doc: Document) -> bool:
        if not doc.filepath:
            return False
        k = norm_path_key(doc.filepath)
        return any(norm_path_key(p) == k for p in self.pinned_paths)

    def _sync_pinned_order_from_docs(self) -> None:
        if not self.pinned_paths:
            return
        pin_map = {norm_path_key(p): p for p in self.pinned_paths}
        new_order: List[str] = []
        used = set()
        for d in self.docs:
            if not d.filepath:
                continue
            k = norm_path_key(d.filepath)
            if k in pin_map and k not in used:
                new_order.append(os.path.abspath(d.filepath))
                used.add(k)
        for p in self.pinned_paths:
            k = norm_path_key(p)
            if k not in used:
                new_order.append(p)
                used.add(k)
        if [norm_path_key(x) for x in new_order] != [norm_path_key(x) for x in self.pinned_paths]:
            self.pinned_paths = new_order
            self._persist_settings()
            if self.pinned_dialog is not None and self.pinned_dialog.winfo_exists():
                self.pinned_dialog.refresh()

    def toggle_pin_document(self, idx: int) -> None:
        if not (0 <= idx < len(self.docs)):
            return
        doc = self.docs[idx]
        if not doc.filepath:
            ans = messagebox.askyesno(
                "Simpan File Dulu?",
                f"Tab '{doc.display_name}' belum tersimpan di disk.\nSimpan sebagai file .txt dulu supaya bisa di-pin untuk startup?",
                parent=self.root,
            )
            if not ans or not self.save_document(save_as=True, doc=doc):
                return
        assert doc.filepath is not None
        ap = os.path.abspath(doc.filepath)
        k = norm_path_key(ap)
        active_doc_obj = self.docs[self.active_doc_idx]
        if any(norm_path_key(p) == k for p in self.pinned_paths):
            self.pinned_paths = [p for p in self.pinned_paths if norm_path_key(p) != k]
            orig_idx = doc.pre_pin_idx
            doc.pre_pin_idx = None
            if doc in self.docs:
                self.docs.remove(doc)
                if orig_idx is not None:
                    pinned_count = sum(1 for d in self.docs if self._is_doc_pinned(d))
                    restore_pos = max(pinned_count, min(orig_idx, len(self.docs)))
                    self.docs.insert(restore_pos, doc)
                else:
                    self.docs.append(doc)
                self.active_doc_idx = self.docs.index(active_doc_obj)
            self._show_status_note(f"Pin dilepas: {doc.display_name}", duration_ms=2600)
        else:
            doc.pre_pin_idx = idx
            self.pinned_paths.append(ap)
            pinned_docs = [d for d in self.docs if self._is_doc_pinned(d)]
            unpinned_docs = [d for d in self.docs if not self._is_doc_pinned(d)]
            self.docs = pinned_docs + unpinned_docs
            self.active_doc_idx = self.docs.index(active_doc_obj)
            self._show_status_note(f"Tab di-pin untuk startup: {doc.display_name}", duration_ms=2800)
        self._persist_settings()
        self._rebuild_file_tabs()
        if self.pinned_dialog is not None and self.pinned_dialog.winfo_exists():
            self.pinned_dialog.refresh()

    def open_pinned_tabs_dialog(self) -> None:
        if self.pinned_dialog is not None and self.pinned_dialog.winfo_exists():
            self.pinned_dialog.lift()
            self.pinned_dialog.focus_set()
            return
        self.pinned_dialog = PinnedTabsDialog(self)

    # --- Cadangan Versi (folder tersembunyi, bukan file .bak) ---

    def open_restore_dialog(self) -> None:
        if not self.docs:
            return
        self._sync_editor_to_model()
        doc = self.current_doc
        if not doc.filepath:
            self._show_status_note("Simpan file dulu — cadangan versi dibuat per file .txt", duration_ms=3200)
            return
        if self.restore_dialog is not None and self.restore_dialog.winfo_exists():
            self.restore_dialog.lift()
            self.restore_dialog.focus_set()
            return
        self.restore_dialog = RestoreVersionDialog(self, doc)

    def restore_backup_version(self, doc: Document, version_path: str) -> bool:
        if doc not in self.docs:
            return False
        try:
            raw, _enc = read_txt_with_fallback(version_path)
        except Exception as exc:
            messagebox.showerror("Gagal Memulihkan", f"Tidak bisa membaca cadangan:\n{exc}", parent=self.root)
            return False
        idx = self.docs.index(doc)
        if idx != self.active_doc_idx:
            self.switch_document(idx)
        self._sync_editor_to_model()
        if doc.filepath:
            try:
                snapshot_subs_now(doc.filepath, doc.subs)  # amankan kondisi sekarang dulu
            except Exception:
                pass
        subs = parse_txt_content(raw)
        entry = load_backup_highlights(version_path)
        if entry:
            apply_highlight_entry_to_subs(subs, entry)
        if self.split_view_active:
            self._close_split_view()
        doc.subs = subs
        doc.active_sub = 0
        doc.dirty = True
        self._render_all()
        self._schedule_recovery_save()
        self._show_status_note("Versi lama dipulihkan — tekan Ctrl+S untuk menyimpan", duration_ms=4200)
        return True

    # --- Auto-Save File Asli & Auto-Recovery Draft ---

    def _toggle_auto_save_files(self) -> None:
        self.auto_save_files = not self.auto_save_files
        self._persist_settings()
        msg = "Auto-Save .txt aktif (tiap 25 dtk)" if self.auto_save_files else "Auto-Save .txt nonaktif"
        self._show_status_note(msg, duration_ms=3200)

    def _schedule_highlight_save(self) -> None:
        if self._hl_save_after_id is not None:
            try:
                self.root.after_cancel(self._hl_save_after_id)
            except tk.TclError:
                pass
        self._hl_save_after_id = self.root.after(HIGHLIGHT_SAVE_DEBOUNCE_MS, self._flush_highlight_save)

    def _flush_highlight_save(self) -> None:
        self._hl_save_after_id = None
        if not self.docs:
            return
        doc = self.current_doc
        self._sync_editor_to_model()
        if doc.filepath:
            save_doc_highlights(doc.filepath, doc.subs)
        if doc.dirty:
            self._schedule_recovery_save()

    def _schedule_recovery_save(self) -> None:
        self._recovery_dirty = True
        if self._recovery_after_id is not None:
            try:
                self.root.after_cancel(self._recovery_after_id)
            except tk.TclError:
                pass
        self._recovery_after_id = self.root.after(RECOVERY_DEBOUNCE_MS, self._flush_recovery_now)

    def _flush_recovery_now(self) -> None:
        if self._recovery_after_id is not None:
            try:
                self.root.after_cancel(self._recovery_after_id)
            except tk.TclError:
                pass
            self._recovery_after_id = None
        self._recovery_dirty = False
        if self._is_secondary_window:
            return
        if self.docs:
            self._sync_editor_to_model()
        save_recovery_payload(self.docs)

    def _schedule_maintenance_tick(self) -> None:
        self._maintenance_after_id = self.root.after(AUTO_SAVE_INTERVAL_MS, self._maintenance_tick)

    def _maintenance_tick(self) -> None:
        self._maintenance_after_id = None
        if not self.root.winfo_exists():
            return
        if self.auto_save_files and self.docs:
            saved_any = 0
            for d in list(self.docs):
                if d.dirty and d.filepath:
                    if self.save_document(save_as=False, doc=d, silent=True):
                        saved_any += 1
            if saved_any > 0:
                self._show_status_note(f"Auto-saved {saved_any} file", duration_ms=2600)
        if self._recovery_dirty:
            self._flush_recovery_now()
        self._schedule_maintenance_tick()

    def _cancel_background_timers(self) -> None:
        for attr in (
            "_status_after_id",
            "_status_note_after_id",
            "_recovery_after_id",
            "_hl_save_after_id",
            "_maintenance_after_id",
            "_font_save_after_id",
        ):
            aid = getattr(self, attr, None)
            if aid is not None:
                try:
                    self.root.after_cancel(aid)
                except tk.TclError:
                    pass
                setattr(self, attr, None)

    def _check_startup_recovery(self) -> None:
        data = load_recovery_payload()
        drafts = data.get("drafts")
        if not isinstance(drafts, list) or not drafts:
            return
        valid_drafts = [d for d in drafts if isinstance(d, dict) and isinstance(d.get("subs"), list)]
        if not valid_drafts:
            clear_recovery_file()
            return
        saved_at = str(data.get("saved_at", "")).replace("T", " ")
        ans = messagebox.askyesno(
            "Pulihkan Draft yang Belum Tersimpan?",
            f"Ditemukan {len(valid_drafts)} draft dari sesi sebelumnya ({saved_at}) yang belum disimpan/ditutup normal.\n\nPulihkan semua draft sekarang?",
            parent=self.root,
        )
        if not ans:
            clear_recovery_file()
            return
        restored = 0
        for item in valid_drafts:
            raw_subs = item.get("subs", [])
            subs: List[SubTab] = []
            for s in raw_subs:
                if not isinstance(s, dict):
                    continue
                s_name = sanitize_marker_name(str(s.get("name", "Catatan")))
                s_content = str(s.get("content", "")).replace("\r\n", "\n").replace("\r", "\n")
                s_hl_raw = s.get("highlights", [])
                s_hl = merge_highlight_ranges(s_hl_raw, len(s_content)) if isinstance(s_hl_raw, list) else []
                subs.append(SubTab(s_name, s_content, s_hl))
            if not subs:
                subs = [SubTab("Catatan", "")]
            raw_fp = item.get("filepath")
            fp = os.path.abspath(raw_fp) if isinstance(raw_fp, str) and raw_fp.strip() else None
            u_name = str(item.get("untitled_name") or (os.path.basename(fp) if fp else self._next_untitled_name()))
            act_sub = max(0, min(int(item.get("active_sub", 0) or 0), len(subs) - 1))
            enc = str(item.get("source_encoding", "utf-8"))
            doc_id = str(item.get("doc_id") or uuid.uuid4().hex)

            replaced = False
            if fp:
                key = norm_path_key(fp)
                for d_idx, existing_doc in enumerate(self.docs):
                    if existing_doc.filepath and norm_path_key(existing_doc.filepath) == key:
                        existing_doc.subs = subs
                        existing_doc.active_sub = act_sub
                        existing_doc.dirty = True
                        existing_doc.source_encoding = enc
                        self.active_doc_idx = d_idx
                        replaced = True
                        break
            if not replaced:
                new_doc = Document(
                    filepath=fp,
                    untitled_name=u_name,
                    subs=subs,
                    active_sub=act_sub,
                    dirty=True,
                    source_encoding=enc,
                    doc_id=doc_id,
                )
                self.docs.append(new_doc)
                self.active_doc_idx = len(self.docs) - 1
            restored += 1

        self._render_all()
        if restored:
            self._show_status_note(f"{restored} draft dipulihkan", duration_ms=4000)

    def _show_status_note(self, text: str, duration_ms: int = 3000) -> None:
        self._status_note_text = text
        self.lbl_status_note.config(text=text)
        if self._status_note_after_id is not None:
            try:
                self.root.after_cancel(self._status_note_after_id)
            except tk.TclError:
                pass
        self._status_note_after_id = self.root.after(duration_ms, self._clear_status_note)

    def _clear_status_note(self) -> None:
        self._status_note_after_id = None
        self._status_note_text = ""
        self.lbl_status_note.config(text="")

    def _schedule_status_update(self) -> None:
        if self._status_after_id is not None:
            try:
                self.root.after_cancel(self._status_after_id)
            except tk.TclError:
                pass
        self._status_after_id = self.root.after(150, self._update_status_bar)

    def _update_cursor_status(self) -> None:
        if not self.docs:
            self.lbl_status_pos.config(text="—")
            return
        try:
            idx = self.editor.index("insert")
            line, col = idx.split(".")
            self.lbl_status_pos.config(text=f"Ln {line}, Col {int(col) + 1}")
        except (tk.TclError, ValueError):
            pass

    def _update_status_bar(self) -> None:
        self._status_after_id = None
        if not self.docs:
            self.lbl_status_pos.config(text="—")
            self.lbl_status_stats.config(text="Tidak ada tab")
            self.lbl_status_loc.config(text="")
            self.lbl_status_file.config(text="—")
            self.lbl_status_enc.config(text="UTF-8 .txt")
            return
        doc = self.current_doc
        sub = self.current_sub
        text = self._get_editor_text()
        chars = len(text)
        words = len(text.split())
        self._update_cursor_status()
        self.lbl_status_stats.config(
            text=f"{format_number_id(chars)} kar · {format_number_id(words)} kata"
        )
        self.lbl_status_loc.config(text=sub.name)
        self.lbl_status_file.config(text=shorten_text(doc.display_name, 34))
        self.lbl_status_enc.config(text=f"{doc.source_encoding.upper()} .txt")

    # -----------------------------------------------------------------------
    # Fitur Penulis (Highlight, Checklist, Outline, Stats, Tanggal, List, Heading, dll.)
    # -----------------------------------------------------------------------

    def _sync_highlights_and_persist(self) -> None:
        if not self.docs:
            return
        sub = self.current_sub
        sub.highlights = self._extract_highlight_ranges_from_editor()
        self._schedule_highlight_save()
        if self.current_doc.dirty:
            self._schedule_recovery_save()

    def toggle_highlight_selection(self) -> None:
        """Toggle stabilo/highlight visual pada teks terseleksi (tidak mengubah file .txt)."""
        if not self.docs:
            return
        ed = self.editor
        if not ed.tag_ranges("sel"):
            self._show_status_note("Blok teks dulu untuk distabilo", duration_ms=2600)
            return
        sel_start = ed.index("sel.first")
        sel_end = ed.index("sel.last")
        ranges = ed.tag_ranges("user_hl")
        fully_covered = False
        for i in range(0, len(ranges), 2):
            if ed.compare(ranges[i], "<=", sel_start) and ed.compare(ranges[i + 1], ">=", sel_end):
                fully_covered = True
                break
        if fully_covered:
            ed.tag_remove("user_hl", sel_start, sel_end)
            self._show_status_note("Highlight dihapus", duration_ms=2000)
        else:
            ed.tag_add("user_hl", sel_start, sel_end)
            try:
                ed.tag_raise("sel")
                ed.tag_raise("search_hit")
            except tk.TclError:
                pass
            self._show_status_note("Highlight visual tersimpan (sidecar)", duration_ms=2400)
        self._sync_highlights_and_persist()

    def clear_highlight_selection(self) -> None:
        """Hapus highlight pada seleksi; jika tidak ada seleksi, tawarkan bersihkan semua di sub-tab ini."""
        if not self.docs:
            return
        ed = self.editor
        if ed.tag_ranges("sel"):
            ed.tag_remove("user_hl", "sel.first", "sel.last")
            self._sync_highlights_and_persist()
            self._show_status_note("Highlight pada seleksi dihapus", duration_ms=2200)
        else:
            if ed.tag_ranges("user_hl"):
                if messagebox.askyesno(
                    "Hapus Semua Highlight",
                    "Hapus semua stabilo/highlight di Sub-Tab ini?",
                    parent=self.root,
                ):
                    ed.tag_remove("user_hl", "1.0", "end")
                    self._sync_highlights_and_persist()
                    self._show_status_note("Semua highlight di sub-tab dihapus", duration_ms=2400)

    def toggle_checklist(self) -> None:
        """Toggle prefix checklist '[ ] ' / '[x] ' pada baris terseleksi/aktif."""
        if not self.docs:
            return
        ed = self.editor
        ed.edit_separator()
        if ed.tag_ranges("sel"):
            start_ln = int(ed.index("sel.first").split(".")[0])
            end_ln = int(ed.index("sel.last").split(".")[0])
            if ed.index("sel.last").endswith(".0") and end_ln > start_ln:
                end_ln -= 1
        else:
            start_ln = end_ln = int(ed.index("insert").split(".")[0])

        for ln in range(start_ln, end_ln + 1):
            line = ed.get(f"{ln}.0", f"{ln}.end")
            if line.startswith("[ ] "):
                ed.delete(f"{ln}.0", f"{ln}.4")
                ed.insert(f"{ln}.0", "[x] ")
            elif line.startswith("[x] ") or line.startswith("[X] "):
                ed.delete(f"{ln}.0", f"{ln}.4")
            else:
                ed.insert(f"{ln}.0", "[ ] ")

        self._sync_editor_to_model()
        self._mark_dirty()
        ed.focus_set()

    def open_outline_popup(self) -> None:
        """Tampilkan daftar heading '#' dari Sub-Tab aktif untuk lompat cepat."""
        if not self.docs:
            return
        self._sync_editor_to_model()
        headings: List[Tuple[int, str]] = []
        for idx, line in enumerate(self.current_sub.content.splitlines(), start=1):
            st = line.lstrip()
            if st.startswith("#"):
                txt = st.lstrip("#").strip() or "(Tanpa judul)"
                lvl = len(st) - len(st.lstrip("#"))
                indent = "  " * max(0, min(lvl - 1, 3))
                headings.append((idx, f"{indent}{txt}  (L{idx})"))

        if not headings:
            messagebox.showinfo(
                "Outline Kosong",
                "Belum ada heading berawalan '#' di Sub-Tab ini.\nGunakan tombol H1 atau ketik '# Judul'.",
                parent=self.root,
            )
            return

        x = self.btn_outline.winfo_rootx()
        y = self.btn_outline.winfo_rooty() + self.btn_outline.winfo_height() + 4
        items: List[Optional[Dict[str, object]]] = [
            {
                "label": shorten_text(label, 42),
                "command": lambda ln=line_no: self._jump_to_line(ln),
            }
            for line_no, label in headings
        ]
        self._open_popup(items, x, y)

    def _jump_to_line(self, line_no: int) -> None:
        if not self.docs:
            return
        self.editor.mark_set("insert", f"{line_no}.0")
        self.editor.see(f"{line_no}.0")
        self.editor.focus_set()
        self._update_cursor_status()

    def show_quick_stats(self) -> None:
        """Tampilkan ringkasan kata, karakter, baris untuk sub-tab aktif & seluruh file."""
        if not self.docs:
            return
        self._sync_editor_to_model()
        doc = self.current_doc
        sub = self.current_sub
        s_txt = sub.content
        s_words = len(s_txt.split())
        s_chars = len(s_txt)
        s_chars_nospace = len(re.sub(r"\s+", "", s_txt))
        s_lines = len(s_txt.splitlines()) if s_txt else 0
        s_read = max(1, round(s_words / 200)) if s_words else 0

        f_words = sum(len(x.content.split()) for x in doc.subs)
        f_chars = sum(len(x.content) for x in doc.subs)
        f_hl = sum(len(x.highlights) for x in doc.subs)

        msg = (
            f"Sub-Tab aktif: {sub.name}\n"
            f"• Kata: {format_number_id(s_words)}\n"
            f"• Karakter: {format_number_id(s_chars)} (tanpa spasi: {format_number_id(s_chars_nospace)})\n"
            f"• Baris: {format_number_id(s_lines)}\n"
            f"• Estimasi baca: ~{s_read} menit\n\n"
            f"Total File ({doc.display_name}, {len(doc.subs)} sub-tab):\n"
            f"• Kata: {format_number_id(f_words)}\n"
            f"• Karakter: {format_number_id(f_chars)}\n"
            f"• Highlight visual tersimpan: {f_hl} rentang"
        )
        messagebox.showinfo("Quick Stats", msg, parent=self.root)

    def insert_datetime(self) -> None:
        if not self.docs:
            return
        now_str = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")
        self.editor.insert("insert", now_str)
        self.editor.focus_set()

    def insert_scene_separator(self) -> None:
        if not self.docs:
            return
        col = int(self.editor.index("insert").split(".")[1])
        snippet = f"{SCENE_SEPARATOR}\n" if col == 0 else f"\n{SCENE_SEPARATOR}\n"
        self.editor.insert("insert", snippet)
        self.editor.focus_set()

    def insert_heading(self) -> None:
        if not self.docs:
            return
        ln = self.editor.index("insert").split(".")[0]
        line = self.editor.get(f"{ln}.0", f"{ln}.end")
        self.editor.edit_separator()
        if line.startswith("# "):
            self.editor.delete(f"{ln}.0", f"{ln}.2")
        else:
            self.editor.insert(f"{ln}.0", "# ")
        self.editor.focus_set()

    def insert_bullet_list(self) -> None:
        if not self.docs:
            return
        ed = self.editor
        ed.edit_separator()
        if ed.tag_ranges("sel"):
            start_ln = int(ed.index("sel.first").split(".")[0])
            end_ln = int(ed.index("sel.last").split(".")[0])
            if ed.index("sel.last").endswith(".0") and end_ln > start_ln:
                end_ln -= 1
            for ln in range(start_ln, end_ln + 1):
                line = ed.get(f"{ln}.0", f"{ln}.end")
                if not line.strip():
                    continue
                if line.startswith("• "):
                    ed.delete(f"{ln}.0", f"{ln}.2")
                else:
                    ed.insert(f"{ln}.0", "• ")
        else:
            ln = ed.index("insert").split(".")[0]
            line = ed.get(f"{ln}.0", f"{ln}.end")
            if line.strip():
                if line.startswith("• "):
                    ed.delete(f"{ln}.0", f"{ln}.2")
                else:
                    ed.insert(f"{ln}.0", "• ")
        ed.focus_set()

    def insert_numbered_list(self) -> None:
        if not self.docs:
            return
        ed = self.editor
        ed.edit_separator()
        num_re = re.compile(r"^(\d+)\.\s+")
        if ed.tag_ranges("sel"):
            start_ln = int(ed.index("sel.first").split(".")[0])
            end_ln = int(ed.index("sel.last").split(".")[0])
            if ed.index("sel.last").endswith(".0") and end_ln > start_ln:
                end_ln -= 1
            non_empty = [
                ln for ln in range(start_ln, end_ln + 1)
                if ed.get(f"{ln}.0", f"{ln}.end").strip()
            ]
            if non_empty:
                all_numbered = all(
                    num_re.match(ed.get(f"{ln}.0", f"{ln}.end")) for ln in non_empty
                )
                counter = 1
                for ln in non_empty:
                    line = ed.get(f"{ln}.0", f"{ln}.end")
                    m = num_re.match(line)
                    if all_numbered and m:
                        ed.delete(f"{ln}.0", f"{ln}.{m.end()}")
                    else:
                        if m:
                            ed.delete(f"{ln}.0", f"{ln}.{m.end()}")
                        ed.insert(f"{ln}.0", f"{counter}. ")
                        counter += 1
        else:
            ln = ed.index("insert").split(".")[0]
            line = ed.get(f"{ln}.0", f"{ln}.end")
            if line.strip():
                m = num_re.match(line)
                if m:
                    ed.delete(f"{ln}.0", f"{ln}.{m.end()}")
                else:
                    ed.insert(f"{ln}.0", "1. ")
        ed.focus_set()

    def _toggle_word_wrap_menu(self) -> None:
        self.word_wrap_var.set(not self.word_wrap_var.get())
        self._apply_word_wrap()

    def _apply_word_wrap(self) -> None:
        wrap_mode = tk.WORD if self.word_wrap_var.get() else tk.NONE
        self.editor.configure(wrap=wrap_mode)
        if self.split_editor is not None and self.split_editor.winfo_exists():
            self.split_editor.configure(wrap=wrap_mode)
        if self.word_wrap_var.get():
            self.editor_hsb.pack_forget()
        else:
            if self.docs:
                self.editor_hsb.pack(side="bottom", fill="x", before=self.editor)

    def _toggle_always_on_top_click(self) -> None:
        new_val = not self.always_on_top_var.get()
        self.always_on_top_var.set(new_val)
        self.root.wm_attributes("-topmost", new_val)
        self.icon_pin.set_active(new_val)

    def set_editor_font(
        self, family: str, style: str, size: int, save: bool = True
    ) -> None:
        self.font_family = family
        self.font_style = style if style in FONT_STYLES else DEFAULT_FONT_STYLE
        self.font_size = max(8, min(72, int(size)))
        weight, slant = FONT_STYLES[self.font_style]
        try:
            self.editor_font.configure(
                family=self.font_family,
                size=self.font_size,
                weight=weight,
                slant=slant,
            )
        except tk.TclError:
            pass
        if save:
            self._persist_settings()

    def adjust_font_size(self, delta: int) -> None:
        new_size = max(8, min(72, self.font_size + delta))
        self.set_editor_font(self.font_family, self.font_style, new_size, save=True)
        if self.font_dialog is not None and self.font_dialog.winfo_exists():
            self.font_dialog.sync_from_app()

    def open_font_dialog(self) -> None:
        if self.font_dialog is not None and self.font_dialog.winfo_exists():
            self.font_dialog.lift()
            self.font_dialog.focus_set()
            return
        self.font_dialog = FontDialog(self)

    def _select_all(self, _event=None) -> str:
        self.editor.tag_add("sel", "1.0", "end-1c")
        self.editor.mark_set("insert", "end-1c")
        return "break"

    def _undo(self, _event=None) -> str:
        try:
            self.editor.edit_undo()
        except tk.TclError:
            pass
        return "break"

    def _redo(self, _event=None) -> str:
        try:
            self.editor.edit_redo()
        except tk.TclError:
            pass
        return "break"

    def _show_editor_context_menu(self, event: tk.Event) -> None:
        if not self.docs:
            return
        items: List[Optional[Dict[str, object]]] = [
            {"label": "Undo", "shortcut": "Ctrl+Z", "command": self._undo},
            {"label": "Redo", "shortcut": "Ctrl+Y", "command": self._redo},
            None,
            {"label": "Cut", "shortcut": "Ctrl+X", "command": lambda: self.editor.event_generate("<<Cut>>")},
            {"label": "Copy", "shortcut": "Ctrl+C", "command": lambda: self.editor.event_generate("<<Copy>>")},
            {"label": "Paste", "shortcut": "Ctrl+V", "command": lambda: self.editor.event_generate("<<Paste>>")},
            {"label": "Select All", "shortcut": "Ctrl+A", "command": self._select_all},
            None,
            {"label": "Cari & Ganti...", "shortcut": "Ctrl+H", "command": self.open_find_replace},
            {"label": "Cari Lintas Tab...", "shortcut": "Ctrl+Shift+F", "command": self.open_global_search},
            None,
            {"label": "Toggle Highlight (Stabilo)", "command": self.toggle_highlight_selection},
            {"label": "Hapus Highlight", "command": self.clear_highlight_selection},
            {"label": "Toggle Checklist [ ] / [x]", "command": self.toggle_checklist},
            None,
            {"label": "Sisip Tanggal/Waktu", "shortcut": "F5", "command": self.insert_datetime},
            {"label": "Toggle • List", "shortcut": "Ctrl+Shift+L", "command": self.insert_bullet_list},
            {"label": "Toggle 1. List", "shortcut": "Ctrl+Shift+O", "command": self.insert_numbered_list},
            {"label": "Toggle # Judul", "command": self.insert_heading},
            {"label": "Sisip Garis Pemisah", "command": self.insert_scene_separator},
        ]
        self._open_popup(items, event.x_root, event.y_root)

    def open_find_replace(self) -> None:
        if not self.docs:
            return
        if self.find_dialog is not None and self.find_dialog.winfo_exists():
            self.find_dialog.lift()
            self.find_dialog.entry_find.focus_set()
            return
        self.find_dialog = FindReplaceDialog(self)

    def open_global_search(self) -> None:
        if not self.docs:
            return
        if self.global_search_dialog is not None and self.global_search_dialog.winfo_exists():
            self.global_search_dialog.lift()
            self.global_search_dialog.entry_q.focus_set()
            return
        self.global_search_dialog = GlobalSearchDialog(self)

    def jump_to_location(
        self, doc_obj: Document, sub_idx: int, line_no: int, col_start: int, col_end: int
    ) -> bool:
        if doc_obj not in self.docs:
            return False
        doc_idx = self.docs.index(doc_obj)
        if doc_idx != self.active_doc_idx:
            self.switch_document(doc_idx)
        if 0 <= sub_idx < len(doc_obj.subs) and sub_idx != doc_obj.active_sub:
            self.switch_sub_tab(sub_idx)
        self.editor.tag_remove("search_hit", "1.0", "end")
        self.editor.tag_remove("sel", "1.0", "end")
        pos_start = f"{line_no}.{col_start}"
        pos_end = f"{line_no}.{col_end}"
        if col_end > col_start:
            self.editor.tag_add("search_hit", pos_start, pos_end)
            self.editor.tag_add("sel", pos_start, pos_end)
        self.editor.mark_set("insert", pos_end)
        self.editor.see(pos_start)
        self._update_cursor_status()
        return True


    # -----------------------------------------------------------------------
    # Fitur Baru: Smart Pair, Pin Sub-Tab, Split View 2 Sub-Tab, Export Sub-Tab
    # -----------------------------------------------------------------------

    def _toggle_smart_pair(self) -> None:
        self.smart_pair_var.set(not self.smart_pair_var.get())
        self._persist_settings()
        status = "aktif" if self.smart_pair_var.get() else "nonaktif"
        self._show_status_note(f"Smart Pair / Auto-Close {status}", duration_ms=2200)

    def _on_editor_smart_pair(self, event: tk.Event) -> Optional[str]:
        if not self.smart_pair_var.get() or not self.docs:
            return None
        if event.state & (0x0004 | 0x0008):  # Ctrl or Alt pressed
            return None
        ch = event.char
        pairs = {"(": ")", "[": "]", '"': '"'}
        if ch not in pairs:
            return None
        ed = event.widget if isinstance(event.widget, tk.Text) else self.editor
        closing = pairs[ch]
        try:
            if ed.tag_ranges("sel"):
                sel_text = ed.get("sel.first", "sel.last")
                ed.delete("sel.first", "sel.last")
                ed.insert("insert", f"{ch}{sel_text}{closing}")
                return "break"
            ed.insert("insert", f"{ch}{closing}")
            ed.mark_set("insert", "insert-1c")
            return "break"
        except tk.TclError:
            return None

    def toggle_pin_sub_tab(self, idx: int) -> None:
        if not self.docs:
            return
        doc = self.current_doc
        if not (0 <= idx < len(doc.subs)):
            return
        self._sync_editor_to_model()
        target = doc.subs[idx]
        active_sub_obj = doc.subs[doc.active_sub]
        if not target.pinned:
            # Simpan indeks asli sebelum dipindah ke paling kiri
            target.pre_pin_idx = idx
            target.pinned = True
            pinned_list = [s for s in doc.subs if s.pinned]
            unpinned_list = [s for s in doc.subs if not s.pinned]
            doc.subs = pinned_list + unpinned_list
        else:
            # Lepas pin dan kembalikan ke posisi semula
            target.pinned = False
            orig_idx = target.pre_pin_idx
            target.pre_pin_idx = None
            doc.subs.remove(target)
            if orig_idx is not None:
                pinned_count = sum(1 for s in doc.subs if s.pinned)
                restore_pos = max(pinned_count, min(orig_idx, len(doc.subs)))
                doc.subs.insert(restore_pos, target)
            else:
                doc.subs.append(target)
        doc.active_sub = doc.subs.index(active_sub_obj)
        self._rebuild_sub_tabs()
        self._update_status_bar()
        msg = f"Sub-Tab di-pin: {target.name}" if target.pinned else f"Pin dilepas: {target.name}"
        self._show_status_note(msg, duration_ms=2200)

    def export_sub_tab_txt(self, idx: int) -> None:
        if not self.docs:
            return
        self._sync_editor_to_model()
        doc = self.current_doc
        if not (0 <= idx < len(doc.subs)):
            return
        sub = doc.subs[idx]
        safe_name = re.sub(r'[<>:"/\\|?*]', "_", sub.name).strip() or "sub_tab"
        chosen = filedialog.asksaveasfilename(
            parent=self.root,
            title=f"Export Sub-Tab '{sub.name}' ke .txt",
            initialfile=f"{safe_name}.txt",
            defaultextension=".txt",
            filetypes=[("File Teks (*.txt)", "*.txt"), ("Semua File (*.*)", "*.*")],
        )
        if not chosen:
            return
        try:
            with open(chosen, "w", encoding="utf-8", newline="\n") as f:
                f.write(sub.content)
            self._show_status_note(f"Export berhasil: {os.path.basename(chosen)}", duration_ms=2800)
        except Exception as exc:
            messagebox.showerror("Gagal Export", f"Tidak bisa mengekspor sub-tab:\n{exc}", parent=self.root)

    def toggle_split_view(self) -> None:
        if not self.docs:
            return
        if self.split_view_active:
            self._close_split_view()
        else:
            doc = self.current_doc
            if len(doc.subs) < 2:
                self._show_status_note("Minimal butuh 2 Sub-Tab untuk Split View", duration_ms=2600)
                return
            other_idx = (doc.active_sub + 1) % len(doc.subs)
            self.open_sub_in_split_view(other_idx)

    def open_sub_in_split_view(self, idx: int) -> None:
        if not self.docs:
            return
        doc = self.current_doc
        if not (0 <= idx < len(doc.subs)):
            return
        self._sync_editor_to_model()
        self.split_sub_idx = idx
        t = self.theme
        if not self.split_view_active:
            self.split_view_active = True
            self.split_divider = tk.Frame(
                self.editor_frame,
                width=SPLIT_DIVIDER_W,
                bg=t["editor_bg"],
                bd=0,
                highlightthickness=0,
                cursor="sb_h_double_arrow",
            )
            self.split_divider_line = tk.Frame(
                self.split_divider,
                width=1,
                bg=t["border"],
                bd=0,
                highlightthickness=0,
                cursor="sb_h_double_arrow",
            )
            self.split_divider_line.place(relx=0.5, y=0, relheight=1, width=1, anchor="n")
            for _w in (self.split_divider, self.split_divider_line):
                _w.bind("<Enter>", self._on_split_divider_enter)
                _w.bind("<Leave>", self._on_split_divider_leave)
                _w.bind("<ButtonPress-1>", self._on_split_divider_press)
                _w.bind("<B1-Motion>", self._on_split_divider_drag)
                _w.bind("<ButtonRelease-1>", self._on_split_divider_release)
                _w.bind("<Double-Button-1>", self._on_split_divider_reset)
            self.split_frame = tk.Frame(self.editor_frame, bg=t["editor_bg"], bd=0, highlightthickness=0)
            self.split_frame.pack_propagate(False)

            self.split_header = tk.Frame(self.split_frame, bg=t["sub_bar_bg"], height=26, bd=0, highlightthickness=0)
            self.split_header.pack(fill="x", side="top")
            self.split_header.pack_propagate(False)

            self.split_sub_label = tk.Label(
                self.split_header,
                text="",
                bg=t["sub_bar_bg"],
                fg=t["text_fg"],
                font=(UI_FONT, 8, "bold"),
                padx=8,
            )
            self.split_sub_label.pack(side="left", pady=3)

            btn_close_split = tk.Label(
                self.split_header,
                text="×",
                bg=t["sub_bar_bg"],
                fg=t["muted_fg"],
                font=(UI_FONT, 10, "bold"),
                padx=8,
                cursor="hand2",
            )
            btn_close_split.pack(side="right", pady=2)
            btn_close_split.bind("<Button-1>", lambda _e: self._close_split_view())

            self.split_editor = tk.Text(
                self.split_frame,
                wrap=tk.WORD if self.word_wrap_var.get() else tk.NONE,
                undo=True,
                bd=0,
                highlightthickness=0,
                padx=14,
                pady=10,
                insertwidth=2,
                font=self.editor_font,
                bg=t["editor_bg"],
                fg=t["editor_fg"],
                insertbackground=t["insert_fg"],
                selectbackground=t["select_bg"],
                selectforeground=t["select_fg"],
            )
            self.split_vsb = ThinVScroll(self.split_frame, self.split_editor, width=8)
            self.split_vsb.apply_colors(t["editor_bg"], t["scroll_thumb"], t["scroll_thumb_hover"])
            self.split_editor.configure(yscrollcommand=self.split_vsb.set)
            self.split_vsb.pack(side="right", fill="y")
            self.split_editor.pack(side="left", fill="both", expand=True)

            self.split_editor.bind("<<Modified>>", self._on_split_editor_modified)
            self.split_editor.bind("<KeyPress>", self._on_editor_smart_pair, add="+")

            # Panel split dipack paling kanan dengan lebar tetap (bisa digeser lewat divider),
            # editor utama mengisi sisa ruang di sebelah kiri.
            self.editor.pack_forget()
            self.editor_vsb.pack_forget()
            self.split_frame.pack(side="right", fill="y", expand=False)
            self.split_divider.pack(side="right", fill="y")
            self.editor_vsb.pack(side="right", fill="y")
            self.editor.pack(side="left", fill="both", expand=True)
            self._apply_split_width()
            self.root.after_idle(self._apply_split_width)

        self._load_split_editor()
        self._show_status_note(f"Split View: {doc.subs[self.split_sub_idx].name}", duration_ms=2200)

    # --- Atur lebar panel split view (geser divider ke kiri / kanan) ---------
    def _split_avail_width(self) -> int:
        return max(1, self.editor_frame.winfo_width() - SPLIT_DIVIDER_W)

    def _apply_split_width(self) -> None:
        if not self.split_view_active or self.split_frame is None:
            return
        if not self.split_frame.winfo_exists():
            return
        avail = self._split_avail_width()
        if avail <= 2:
            return
        w = int(round(avail * self.split_ratio))
        if avail >= SPLIT_MIN_PANE_W * 2:
            w = max(SPLIT_MIN_PANE_W, min(avail - SPLIT_MIN_PANE_W, w))
        self.split_frame.configure(width=max(1, w))

    def _on_editor_frame_configure(self, _event=None) -> None:
        if self.split_view_active and not self._split_dragging:
            self._apply_split_width()

    def _set_split_line_color(self, hovering: bool) -> None:
        if self.split_divider_line is None or not self.split_divider_line.winfo_exists():
            return
        t = self.theme
        self.split_divider_line.configure(bg=t["scroll_thumb_hover"] if hovering else t["border"])

    def _on_split_divider_enter(self, _event=None) -> None:
        self._set_split_line_color(True)

    def _on_split_divider_leave(self, _event=None) -> None:
        if not self._split_dragging:
            self._set_split_line_color(False)

    def _on_split_divider_press(self, _event=None) -> str:
        self._split_dragging = True
        self._set_split_line_color(True)
        return "break"

    def _on_split_divider_drag(self, event) -> str:
        if not self.split_view_active or not self._split_dragging:
            return "break"
        avail = self._split_avail_width()
        x = event.x_root - self.editor_frame.winfo_rootx()
        split_w = self.editor_frame.winfo_width() - x - SPLIT_DIVIDER_W // 2
        if avail >= SPLIT_MIN_PANE_W * 2:
            split_w = max(SPLIT_MIN_PANE_W, min(avail - SPLIT_MIN_PANE_W, split_w))
        self.split_ratio = max(0.05, min(0.95, split_w / avail))
        self._apply_split_width()
        return "break"

    def _on_split_divider_release(self, event=None) -> str:
        was_dragging = self._split_dragging
        self._split_dragging = False
        hovering = False
        if event is not None and self.split_divider is not None and self.split_divider.winfo_exists():
            under = self.split_divider.winfo_containing(event.x_root, event.y_root)
            hovering = under in (self.split_divider, self.split_divider_line)
        self._set_split_line_color(hovering)
        if was_dragging:
            self._save_split_ratio()
        return "break"

    def _on_split_divider_reset(self, _event=None) -> str:
        self.split_ratio = 0.5
        self._apply_split_width()
        self._save_split_ratio()
        return "break"

    def _save_split_ratio(self) -> None:
        try:
            payload = load_settings()
            payload["split_ratio"] = round(float(self.split_ratio), 4)
            save_settings(payload)
        except Exception:
            pass

    def _load_split_editor(self) -> None:
        if not self.split_view_active or not self.split_editor or not self.docs:
            return
        doc = self.current_doc
        if not (0 <= self.split_sub_idx < len(doc.subs)):
            self._close_split_view()
            return
        sub = doc.subs[self.split_sub_idx]
        if self.split_sub_label is not None:
            self.split_sub_label.configure(text=f"◫ {sub.name}")
        self._split_loading = True
        try:
            self.split_editor.delete("1.0", "end")
            self.split_editor.insert("1.0", sub.content)
            self.split_editor.edit_modified(False)
        finally:
            self._split_loading = False

    def _on_split_editor_modified(self, _event=None) -> None:
        if self._split_loading or not self.split_editor or not self.docs:
            return
        if self.split_editor.edit_modified():
            doc = self.current_doc
            if 0 <= self.split_sub_idx < len(doc.subs):
                txt = self.split_editor.get("1.0", "end-1c").replace("\r\n", "\n").replace("\r", "\n")
                doc.subs[self.split_sub_idx].content = txt
                if self.split_sub_idx == doc.active_sub:
                    self._patch_editor_text_in_place(txt)
                    doc.subs[self.split_sub_idx].highlights = self._extract_highlight_ranges_from_editor()
                self._mark_dirty()
            self.split_editor.edit_modified(False)

    def _patch_editor_text_in_place(self, new_txt: str) -> None:
        """
        Ubah editor utama hanya di bagian yang berbeda (bukan memuat ulang semuanya),
        supaya kursor, posisi scroll, stabilo, dan riwayat Undo editor utama tidak ter-reset.
        """
        old = self._get_editor_text()
        if old == new_txt:
            return
        n = min(len(old), len(new_txt))
        i = 0
        while i < n and old[i] == new_txt[i]:
            i += 1
        j = 0
        while j < n - i and old[len(old) - 1 - j] == new_txt[len(new_txt) - 1 - j]:
            j += 1
        old_end = len(old) - j
        new_end = len(new_txt) - j
        self._loading_editor = True
        try:
            if old_end > i:
                self.editor.delete(f"1.0+{i}c", f"1.0+{old_end}c")
            if new_end > i:
                self.editor.insert(f"1.0+{i}c", new_txt[i:new_end])
            self.editor.edit_separator()
        finally:
            self._loading_editor = False
            self.editor.edit_modified(False)

    def _close_split_view(self) -> None:
        if not self.split_view_active:
            return
        self.split_view_active = False
        self.split_sub_idx = -1
        for w in (self.split_frame, self.split_divider):
            if w is not None:
                try:
                    w.destroy()
                except tk.TclError:
                    pass
        self.split_frame = None
        self.split_divider = None
        self.split_divider_line = None
        self._split_dragging = False
        self.split_editor = None
        self.split_sub_label = None
        self.split_header = None
        self.split_vsb = None
        if self.docs:
            self.editor.pack_forget()
            self.editor_vsb.pack_forget()
            self.editor_vsb.pack(side="right", fill="y")
            self.editor.pack(side="left", fill="both", expand=True)
            self._rebuild_sub_tabs()

def main() -> None:
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "ChronicleNotes.Desktop.App"
            )
        except Exception:
            pass

    args = sys.argv[1:]
    is_secondary = "--new-window" in args
    cli_files = [a for a in args if a != "--new-window"]

    root = tk.Tk()
    root.title(APP_TITLE)
    apply_window_icon(root)
    NotepadTabApp(root, initial_files=cli_files, is_secondary_window=is_secondary)
    root.mainloop()


if __name__ == "__main__":
    main()
