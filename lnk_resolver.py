# -*- coding: utf-8 -*-
"""
Fast Shell Link (.lnk / .url) Resolver & Arrow-Free Win32 Icon Extractor.

Resolves shortcut targets and custom IconLocation directly in memory via the
MS-SHLLINK binary specification (< 0.1 ms, zero COM startup penalty), falling
back to win32com only when needed. Extracts pure icons via ExtractIconExW /
SHGetFileInfoW without SHGFI_LINKOVERLAY so shortcut arrows never appear.
"""
import os
import struct
import ctypes
from ctypes import wintypes

_CACHE = {}

SHGFI_ICON = 0x000000100
SHGFI_PIDL = 0x000000008
SHGFI_LARGEICON = 0x000000000

_shell32 = None
_user32 = None
_ole32 = None


class _SHFILEINFOW(ctypes.Structure):
    _fields_ = [
        ("hIcon", wintypes.HICON),
        ("iIcon", ctypes.c_int),
        ("dwAttributes", wintypes.DWORD),
        ("szDisplayName", wintypes.WCHAR * 260),
        ("szTypeName", wintypes.WCHAR * 80),
    ]


def _init_win32_icon_apis():
    global _shell32, _user32, _ole32
    if _shell32 is not None:
        return
    _shell32 = ctypes.windll.shell32
    _user32 = ctypes.windll.user32
    _ole32 = ctypes.windll.ole32

    _shell32.SHGetFileInfoW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.POINTER(_SHFILEINFOW),
        wintypes.UINT,
        wintypes.UINT,
    ]
    _shell32.SHGetFileInfoW.restype = ctypes.c_size_t

    _shell32.SHParseDisplayName.argtypes = [
        wintypes.LPCWSTR,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _shell32.SHParseDisplayName.restype = ctypes.c_long

    _shell32.ExtractIconExW.argtypes = [
        wintypes.LPCWSTR,
        ctypes.c_int,
        ctypes.POINTER(wintypes.HICON),
        ctypes.POINTER(wintypes.HICON),
        wintypes.UINT,
    ]
    _shell32.ExtractIconExW.restype = wintypes.UINT

    _user32.DestroyIcon.argtypes = [wintypes.HICON]
    _user32.DestroyIcon.restype = wintypes.BOOL
    _ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    _ole32.CoTaskMemFree.restype = None


def _extract_shell_namespace_icon(path: str):
    pidl = ctypes.c_void_p()
    result = _shell32.SHParseDisplayName(path, None, ctypes.byref(pidl), 0, None)
    if result != 0 or not pidl.value:
        return None

    try:
        shfi = _SHFILEINFOW()
        result = _shell32.SHGetFileInfoW(
            ctypes.cast(pidl, wintypes.LPCWSTR),
            0,
            ctypes.byref(shfi),
            ctypes.sizeof(shfi),
            SHGFI_ICON | SHGFI_LARGEICON | SHGFI_PIDL,
        )
        return shfi.hIcon if result and shfi.hIcon else None
    finally:
        _ole32.CoTaskMemFree(pidl)


def _read_null_terminated(data: bytes, offset: int, unicode_mode: bool) -> str:
    if offset <= 0 or offset >= len(data):
        return ""
    if unicode_mode:
        end = offset
        while end + 1 < len(data):
            if data[end] == 0 and data[end + 1] == 0:
                break
            end += 2
        return data[offset:end].decode("utf-16-le", errors="ignore")
    null_pos = data.find(b"\x00", offset)
    if null_pos == -1:
        return ""
    return data[offset:null_pos].decode("mbcs", errors="ignore")


def _parse_binary_lnk_details(lnk_path: str) -> tuple[str, str, int]:
    """
    Pure Python MS-SHLLINK parser returning (target_path, icon_location, icon_index).
    Reads LinkInfo (MBCS & Unicode) and StringData (RelativePath & IconLocation).
    """
    try:
        with open(lnk_path, "rb") as f:
            data = f.read(65536)

        if len(data) < 76 or data[0:4] != b"\x4c\x00\x00\x00":
            return ("", "", 0)

        flags = struct.unpack("<I", data[20:24])[0]
        icon_index = struct.unpack("<i", data[56:60])[0]
        is_unicode = bool(flags & 0x80)

        pos = 76
        if flags & 0x01:  # HasLinkTargetIDList
            if pos + 2 > len(data):
                return ("", "", icon_index)
            id_list_size = struct.unpack("<H", data[pos:pos + 2])[0]
            pos += 2 + id_list_size

        target_path = ""
        if flags & 0x02:  # HasLinkInfo
            if pos + 28 > len(data):
                return ("", "", icon_index)
            link_info_pos = pos
            link_info_size = struct.unpack("<I", data[link_info_pos:link_info_pos + 4])[0]
            link_info_header_size = struct.unpack("<I", data[link_info_pos + 4:link_info_pos + 8])[0]
            link_info_flags = struct.unpack("<I", data[link_info_pos + 8:link_info_pos + 12])[0]

            if link_info_flags & 0x01:  # VolumeIDAndLocalBasePath
                if link_info_header_size >= 0x24 and link_info_pos + 32 <= len(data):
                    uni_offset = struct.unpack("<I", data[link_info_pos + 28:link_info_pos + 32])[0]
                    if uni_offset and uni_offset < link_info_size:
                        target_path = _read_null_terminated(data, link_info_pos + uni_offset, True)
                if not target_path:
                    local_offset = struct.unpack("<I", data[link_info_pos + 16:link_info_pos + 20])[0]
                    if local_offset and local_offset < link_info_size:
                        target_path = _read_null_terminated(data, link_info_pos + local_offset, False)

            pos += link_info_size

        # StringData in exact flag order: NAME(0x04), RELATIVE_PATH(0x08), WORKING_DIR(0x10), ARGUMENTS(0x20), ICON_LOCATION(0x40)
        rel_path = ""
        icon_location = ""
        for bit in (0x04, 0x08, 0x10, 0x20, 0x40):
            if flags & bit:
                if pos + 2 > len(data):
                    break
                char_count = struct.unpack("<H", data[pos:pos + 2])[0]
                pos += 2
                byte_len = char_count * 2 if is_unicode else char_count
                if pos + byte_len > len(data):
                    break
                raw_str = data[pos:pos + byte_len]
                val = raw_str.decode("utf-16-le" if is_unicode else "mbcs", errors="ignore")
                pos += byte_len
                if bit == 0x08:
                    rel_path = val
                elif bit == 0x40:
                    icon_location = val

        if not target_path and rel_path:
            cand = os.path.normpath(os.path.join(os.path.dirname(lnk_path), rel_path))
            if os.path.exists(cand):
                target_path = cand

        if target_path:
            target_path = os.path.expandvars(target_path)
        if icon_location:
            icon_location = os.path.expandvars(icon_location)

        return (target_path, icon_location, icon_index)
    except Exception:
        return ("", "", 0)


def _parse_binary_lnk(lnk_path: str) -> str:
    target, _, _ = _parse_binary_lnk_details(lnk_path)
    return target


def _parse_url_details(url_path: str) -> tuple[str, str, int]:
    """Parses a Windows .url InternetShortcut file for target URL and IconFile."""
    target = ""
    icon_file = ""
    icon_index = 0
    try:
        with open(url_path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                s = line.strip()
                low = s.lower()
                if low.startswith("url="):
                    target = s[4:].strip()
                elif low.startswith("iconfile="):
                    icon_file = os.path.expandvars(s[9:].strip().strip('"'))
                elif low.startswith("iconindex="):
                    try:
                        icon_index = int(s[10:].strip())
                    except ValueError:
                        icon_index = 0
    except Exception:
        pass
    return (target, icon_file, icon_index)


def _resolve_via_com(norm_path: str) -> tuple[str, str, int]:
    """COM fallback for special Windows shortcuts (thread-safe CoInitialize)."""
    coinit_done = False
    try:
        import pythoncom
        pythoncom.CoInitialize()
        coinit_done = True
    except Exception:
        pass

    try:
        import win32com.client
        shell = win32com.client.Dispatch("WScript.Shell")
        shortcut = shell.CreateShortcut(norm_path)
        target = os.path.expandvars(shortcut.TargetPath or "")
        icon_loc = shortcut.IconLocation or ""
        icon_path = ""
        icon_index = 0
        if icon_loc:
            parts = icon_loc.rsplit(",", 1)
            icon_path = os.path.expandvars(parts[0].strip().strip('"'))
            if len(parts) == 2:
                try:
                    icon_index = int(parts[1].strip())
                except ValueError:
                    icon_index = 0
        return (target, icon_path, icon_index)
    except Exception:
        return ("", "", 0)
    finally:
        if coinit_done:
            try:
                import pythoncom
                pythoncom.CoUninitialize()
            except Exception:
                pass


def resolve_lnk_details(lnk_path: str) -> dict:
    """
    Resolves a Windows shortcut (.lnk or .url) into {'target', 'icon_path', 'icon_index'}.
    Uses pure Python binary parsing first (<0.1ms) and COM fallback only if needed.
    """
    if not lnk_path or not os.path.exists(lnk_path):
        return {"target": lnk_path, "icon_path": "", "icon_index": 0}

    norm_path = os.path.normpath(lnk_path)
    try:
        mtime = os.path.getmtime(norm_path)
    except OSError:
        mtime = 0

    cached = _CACHE.get(norm_path)
    if cached and cached[0] == mtime:
        return cached[1]

    low = norm_path.lower()
    if low.endswith(".url"):
        target, icon_path, icon_index = _parse_url_details(norm_path)
        info = {
            "target": target or norm_path,
            "icon_path": icon_path,
            "icon_index": icon_index,
        }
        _CACHE[norm_path] = (mtime, info)
        return info

    # 1. Instant binary parser first
    target, icon_path, icon_index = _parse_binary_lnk_details(norm_path)

    # 2. COM fallback only when target does not resolve to an existing file
    if not target or not os.path.exists(target):
        com_target, com_icon, com_idx = _resolve_via_com(norm_path)
        if com_target:
            target = com_target
        if com_icon and not icon_path:
            icon_path = com_icon
            icon_index = com_idx

    info = {
        "target": target or norm_path,
        "icon_path": icon_path,
        "icon_index": icon_index,
    }
    _CACHE[norm_path] = (mtime, info)
    return info


def resolve_lnk(lnk_path: str) -> str:
    """
    Resolves a Windows shortcut (.lnk) to its target path.
    Fast binary parsing first, COM fallback when needed, cached in memory.
    """
    return resolve_lnk_details(lnk_path)["target"]


resolve_shortcut = resolve_lnk


def extract_icon_image(path: str, size: int = 40):
    """
    Extracts a clean QImage icon for an executable, shortcut (.lnk / .url), or file
    WITHOUT any Windows shortcut arrow overlay.
    Thread-safe: initializes COM apartment on caller thread if needed and uses QImage.
    """
    is_apps_folder_item = bool(path) and path.lower().startswith("shell:appsfolder\\")
    if not path or (not is_apps_folder_item and not os.path.exists(path)):
        return None

    from PyQt6.QtGui import QImage
    from PyQt6.QtCore import Qt

    _init_win32_icon_apis()
    coinit_hr = None
    try:
        coinit_hr = _ole32.CoInitialize(None)
    except Exception:
        pass

    hicon = None
    try:
        low = path.lower()
        icon_source = path
        icon_index = 0

        if is_apps_folder_item:
            hicon = _extract_shell_namespace_icon(path)

        if low.endswith((".lnk", ".url")):
            details = resolve_lnk_details(path)
            cand_icon = details.get("icon_path", "")
            cand_target = details.get("target", "")
            if cand_icon and os.path.exists(cand_icon):
                icon_source = cand_icon
                icon_index = details.get("icon_index", 0)
            elif cand_target and os.path.exists(cand_target):
                icon_source = cand_target

        # 1. If explicit icon_index or .ico/.exe/.dll, try ExtractIconExW first
        if icon_source.lower().endswith((".exe", ".dll", ".ico")):
            large_hicon = wintypes.HICON()
            extracted = _shell32.ExtractIconExW(
                icon_source,
                icon_index,
                ctypes.byref(large_hicon),
                None,
                1,
            )
            if extracted > 0 and large_hicon.value:
                hicon = large_hicon.value

        # 2. SHGetFileInfoW WITHOUT SHGFI_LINKOVERLAY or SHGFI_ADDOVERLAYS (no shortcut arrow!)
        if not hicon:
            shfi = _SHFILEINFOW()
            res = _shell32.SHGetFileInfoW(
                icon_source,
                0,
                ctypes.byref(shfi),
                ctypes.sizeof(shfi),
                SHGFI_ICON | SHGFI_LARGEICON,
            )
            if res and shfi.hIcon:
                hicon = shfi.hIcon

        # 3. Last fallback on original shortcut path without overlay flags
        if not hicon and icon_source != path:
            shfi = _SHFILEINFOW()
            res = _shell32.SHGetFileInfoW(
                path,
                0,
                ctypes.byref(shfi),
                ctypes.sizeof(shfi),
                SHGFI_ICON | SHGFI_LARGEICON,
            )
            if res and shfi.hIcon:
                hicon = shfi.hIcon

        if not hicon:
            return None

        img = QImage.fromHICON(hicon)
        if img.isNull():
            return None
        img = img.copy()
        if size > 0 and (img.width() != size or img.height() != size):
            img = img.scaled(
                size,
                size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        return img
    except Exception:
        return None
    finally:
        if hicon:
            try:
                _user32.DestroyIcon(hicon)
            except Exception:
                pass
        if coinit_hr in (0, 1):
            try:
                _ole32.CoUninitialize()
            except Exception:
                pass
