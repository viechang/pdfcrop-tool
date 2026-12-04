"""PE 清理：抹掉调试目录、PDB 路径、Rich header、时间戳与校验和。

打包链路（tools/build_exe.py）在 PyInstaller 收集完二进制之后、封装之前调用本模块，
让最终 exe（以及其中的 .pyd / .dll）里不再残留：

* ``IMAGE_DIRECTORY_ENTRY_DEBUG``（CodeView 调试目录，内含 PDB 绝对路径、构建机路径）；
* Rich header（MSVC 版本指纹与编译环境信息）；
* PE 时间戳与校验和（可暴露构建时间、且对旧版工具是"可改写"信号）。

实现方式是纯字节级打补丁（不改文件大小、不重排节表），因此可以安全地作用在
已经追加了 PyInstaller 归档的 onefile exe 上。命令行用法::

    python tools/packaging/pe_clean.py dist/xxx.exe
"""

from __future__ import annotations

import struct
import sys
from pathlib import Path

IMAGE_DIRECTORY_ENTRY_DEBUG = 6
_DEBUG_TYPE_CODEVIEW = 2


def _u16(buf: bytes, off: int) -> int:
    return struct.unpack_from("<H", buf, off)[0]


def _u32(buf: bytes, off: int) -> int:
    return struct.unpack_from("<I", buf, off)[0]


def _sections(buf: bytes, pe_off: int, opt_off: int) -> list[tuple[int, int, int]]:
    """返回 [(VirtualAddress, VirtualSize, PointerToRawData), ...]。"""
    size_of_opt = _u16(buf, pe_off + 20)
    num_sections = _u16(buf, pe_off + 6)
    table = opt_off + size_of_opt
    out = []
    for i in range(num_sections):
        off = table + i * 40
        if off + 40 > len(buf):
            break
        vsize = _u32(buf, off + 8)
        vaddr = _u32(buf, off + 12)
        raw_size = _u32(buf, off + 16)
        raw_ptr = _u32(buf, off + 20)
        out.append((vaddr, max(vsize, raw_size), raw_ptr))
    return out


def _rva_to_offset(sections: list[tuple[int, int, int]], rva: int) -> int | None:
    for vaddr, vsize, raw_ptr in sections:
        if vaddr <= rva < vaddr + vsize:
            return raw_ptr + (rva - vaddr)
    return None


def _zero_rich_header(buf: bytearray) -> bool:
    """把 ``DanS``-``Rich`` 之间的 MSVC 构建指纹整段清零。"""
    rich = buf.find(b"Rich", 0x40, 0x400)
    if rich < 0:
        return False
    key = _u32(bytes(buf), rich + 4)
    marker = struct.pack("<I", 0x536E6144 ^ key)  # "DanS" ^ key
    start = buf.find(marker, 0x40, rich)
    if start < 0:
        return False
    for i in range(start, rich + 8):
        buf[i] = 0
    return True


def strip_pe_debug(data: bytes) -> bytes:
    """返回清理后的字节；非 PE 或解析失败时原样返回。"""
    if len(data) < 0x40 or data[:2] != b"MZ":
        return data
    buf = bytearray(data)
    pe_off = _u32(data, 0x3C)
    if data[pe_off : pe_off + 4] != b"PE\0\0":
        return data

    coff = pe_off + 4
    opt_off = coff + 20
    magic = _u16(data, opt_off)
    if magic == 0x20B:  # PE32+
        dd_off = opt_off + 112
        checksum_off = opt_off + 64
    elif magic == 0x10B:  # PE32
        dd_off = opt_off + 96
        checksum_off = opt_off + 64
    else:
        return data

    num_dirs = _u32(data, dd_off - 4)
    sections = _sections(data, pe_off, opt_off)
    changed = False

    # 1) CodeView 调试数据（PDB 绝对路径）整段清零，并抹掉调试目录项
    if num_dirs > IMAGE_DIRECTORY_ENTRY_DEBUG:
        entry = dd_off + IMAGE_DIRECTORY_ENTRY_DEBUG * 8
        dbg_rva = _u32(data, entry)
        dbg_size = _u32(data, entry + 4)
        if dbg_rva and dbg_size:
            dbg_off = _rva_to_offset(sections, dbg_rva)
            if dbg_off is not None:
                for i in range(0, min(dbg_size, 0x2000) // 28):
                    rec = dbg_off + i * 28
                    if rec + 28 > len(buf):
                        break
                    if _u32(data, rec + 12) != _DEBUG_TYPE_CODEVIEW:
                        continue
                    size = _u32(data, rec + 16)
                    ptr = _u32(data, rec + 24)
                    if ptr and size and ptr + size <= len(buf):
                        for j in range(ptr, min(ptr + size, len(buf))):
                            buf[j] = 0
                        changed = True
            struct.pack_into("<II", buf, entry, 0, 0)
            changed = True

    # 2) Rich header
    if _zero_rich_header(buf):
        changed = True

    # 3) 时间戳、校验和
    if _u32(data, coff + 4):
        struct.pack_into("<I", buf, coff + 4, 0)
        changed = True
    if _u32(data, checksum_off):
        struct.pack_into("<I", buf, checksum_off, 0)
        changed = True

    return bytes(buf) if changed else data


def strip_file(path: str | Path) -> bool:
    p = Path(path)
    data = p.read_bytes()
    new = strip_pe_debug(data)
    if new is data:
        return False
    p.write_bytes(new)
    return True


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    for arg in argv[1:]:
        ok = strip_file(arg)
        print(f"{'cleaned' if ok else 'skipped'}: {arg}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
