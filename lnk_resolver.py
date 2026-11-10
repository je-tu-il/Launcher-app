import os
import struct

_SHELL = None
_CACHE = {}


def _get_wscript_shell():
    global _SHELL
    if _SHELL is None:
        try:
            import win32com.client
            _SHELL = win32com.client.Dispatch("WScript.Shell")
        except Exception:
            _SHELL = False
    return _SHELL if _SHELL is not False else None


def _parse_binary_lnk(lnk_path: str) -> str:
    """
    Pure Python parser for Windows Shell Link (.lnk) files.
    Extracts the local base path from the LinkInfo structure.
    Zero external dependencies, instant execution (< 0.1 ms).
    """
    try:
        with open(lnk_path, "rb") as f:
            data = f.read(2048)

        if len(data) < 76 or data[0:4] != b"\x4c\x00\x00\x00":
            return ""

        flags = struct.unpack("<I", data[20:24])[0]
        has_link_target_id_list = bool(flags & 0x01)
        has_link_info = bool(flags & 0x02)

        if not has_link_info:
            return ""

        pos = 76
        if has_link_target_id_list:
            if pos + 2 > len(data):
                return ""
            id_list_size = struct.unpack("<H", data[pos:pos + 2])[0]
            pos += 2 + id_list_size

        if pos + 28 > len(data):
            return ""

        link_info_pos = pos
        link_info_size = struct.unpack("<I", data[link_info_pos:link_info_pos + 4])[0]
        local_base_path_offset = struct.unpack("<I", data[link_info_pos + 16:link_info_pos + 20])[0]

        if local_base_path_offset and local_base_path_offset < link_info_size:
            target_pos = link_info_pos + local_base_path_offset
            null_pos = data.find(b"\x00", target_pos)
            if null_pos != -1:
                return data[target_pos:null_pos].decode("mbcs", errors="ignore")
    except Exception:
        pass
    return ""


def resolve_lnk(lnk_path: str) -> str:
    """
    Resolves a Windows shortcut (.lnk) to its target path.
    Uses win32com if available, with a pure Python binary parser fallback.
    Results are cached in-memory for instant subsequent lookups.
    """
    if not lnk_path or not os.path.exists(lnk_path):
        return lnk_path

    norm_path = os.path.normpath(lnk_path)
    try:
        mtime = os.path.getmtime(norm_path)
    except OSError:
        mtime = 0

    cached = _CACHE.get(norm_path)
    if cached and cached[0] == mtime:
        return cached[1]

    # 1. Try win32com
    shell = _get_wscript_shell()
    if shell:
        try:
            shortcut = shell.CreateShortcut(norm_path)
            target = shortcut.TargetPath
            if target and os.path.exists(target):
                _CACHE[norm_path] = (mtime, target)
                return target
            elif target:
                _CACHE[norm_path] = (mtime, target)
                return target
        except Exception:
            pass

    # 2. Try pure binary LNK parser
    target = _parse_binary_lnk(norm_path)
    if target:
        _CACHE[norm_path] = (mtime, target)
        return target

    _CACHE[norm_path] = (mtime, norm_path)
    return norm_path


resolve_shortcut = resolve_lnk
