#!/usr/bin/env python3
"""Native ELF / vendor binary patcher for Project-Leviathan (SM-M515F).

Applies verified, symbol-and-disassembly-driven patches (no blind offsets):
  - vendor/bin/hw/android.hardware.graphics.composer@2.4-service: ignore unknown SF display commands
  - vendor/lib*/vendor.samsung.hardware.tlc.iccc@1.0-impl.so: neutralize TZ_ICCC_* calls
  - vendor/lib*/*camera*.so & system/lib*/libstagefright.so: ro.boot.em.model + fortify fread guard
  - system/system/bin/sem_daemon: enable TEE SPI in setCosNameProp()
  - system/system/bin/netd: bypass 4.14 kernel checks in MobileBBController
  - system/system/bin/surfaceflinger: remove first_api_level < 34 gate on display extensions
  - system/system/lib64/libmeminfo.so: neutralize 4.14 BPF GPU memory tracking aborts
  - system/system/bin/netbpfload: extract from tethering APEX & bypass 4.19..6.1 kernel gate
  - system/system/bin/vold: bypass DFE-incompatible /data/sec_pass class-C bindmount failure
"""

from __future__ import annotations

import argparse
import re
import shutil
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path


def _elf_vaddr_map(elf_bytes: bytes):
    """Return (is_64, vaddr_to_offset_fn) from ELF PT_LOAD headers."""
    is_64 = elf_bytes[4] == 2
    if is_64:
        e_phoff = struct.unpack("<Q", elf_bytes[32:40])[0]
        e_phentsize = struct.unpack("<H", elf_bytes[54:56])[0]
        e_phnum = struct.unpack("<H", elf_bytes[56:58])[0]
    else:
        e_phoff = struct.unpack("<I", elf_bytes[28:32])[0]
        e_phentsize = struct.unpack("<H", elf_bytes[42:44])[0]
        e_phnum = struct.unpack("<H", elf_bytes[44:46])[0]

    segments = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        if is_64:
            p_type, _flags, p_offset, p_vaddr, _paddr, p_filesz, _memsz, _align = struct.unpack(
                "<IIQQQQQQ", elf_bytes[off : off + 56]
            )
        else:
            p_type, p_offset, p_vaddr, _paddr, p_filesz, _memsz, _flags, _align = struct.unpack(
                "<IIIIIIII", elf_bytes[off : off + 32]
            )
        if p_type == 1:
            segments.append((p_vaddr, p_vaddr + p_filesz, p_offset))

    def to_off(vaddr: int) -> int:
        for vs, ve, fo in segments:
            if vs <= vaddr < ve:
                return fo + (vaddr - vs)
        raise RuntimeError(f"Virtual address 0x{vaddr:x} not mapped in any PT_LOAD segment")

    return is_64, to_off


def _nm_dynamic(path: Path) -> dict[str, int]:
    out = subprocess.check_output(["nm", "-D", str(path)], text=True)
    syms: dict[str, int] = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[1] in ("T", "W", "t"):
            syms[parts[2]] = int(parts[0], 16)
    return syms


def _objdump_lines(path: Path, start: int | None = None, stop: int | None = None) -> list[str]:
    cmd = ["aarch64-linux-gnu-objdump", "-d"]
    if start is not None:
        cmd.append(f"--start-address=0x{start:x}")
    if stop is not None:
        cmd.append(f"--stop-address=0x{stop:x}")
    cmd.append(str(path))
    return subprocess.check_output(cmd, text=True).splitlines()


def _offset_to_vaddr(elf_bytes: bytes, file_off: int) -> int:
    """Map an ELF file offset inside a PT_LOAD segment to its virtual address."""
    e_phoff = struct.unpack_from("<Q", elf_bytes, 0x20)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", elf_bytes, 0x36)
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type, _flags, p_offset, p_vaddr, _paddr, p_filesz, _memsz, _align = struct.unpack_from(
            "<IIQQQQQQ", elf_bytes, off
        )
        if p_type == 1 and p_offset <= file_off < p_offset + p_filesz:
            return p_vaddr + (file_off - p_offset)
    raise RuntimeError(f"File offset 0x{file_off:x} not mapped in any PT_LOAD segment")


def _find_str_vaddrs(elf_bytes: bytes, marker: bytes) -> list[int]:
    """Find all virtual addresses of exact literal byte string in ELF PT_LOAD data."""
    hits: list[int] = []
    pos = 0
    while True:
        idx = elf_bytes.find(marker, pos)
        if idx < 0:
            break
        hits.append(_offset_to_vaddr(elf_bytes, idx))
        pos = idx + 1
    if not hits:
        raise RuntimeError(f"String marker {marker!r} not found in ELF")
    return hits


def _find_str_vaddr(elf_bytes: bytes, marker: bytes) -> int:
    """Find virtual address of first occurrence of literal byte string in ELF PT_LOAD data."""
    return _find_str_vaddrs(elf_bytes, marker)[0]


def _find_adrp_add_sites(lines: list[str], str_vaddr: int, reg: str | None = None) -> list[tuple[int, int]]:
    """Return list of (adrp_va, add_va) instruction pairs referencing str_vaddr."""
    page = str_vaddr & ~0xFFF
    page_off = str_vaddr & 0xFFF
    reg_pat = re.escape(reg) if reg else r"x\d+"
    adrp_pat = re.compile(rf"^\s*([0-9a-f]+):\s+[0-9a-f]{{8}}\s+adrp\s+({reg_pat}),\s+(?:0x)?{page:x}\b")
    hits: list[tuple[int, int]] = []
    for i, line in enumerate(lines):
        m = adrp_pat.match(line)
        if not m:
            continue
        adrp_va = int(m.group(1), 16)
        r = m.group(2)
        if page_off == 0:
            hits.append((adrp_va, adrp_va))
            continue
        add_pat = re.compile(
            rf"^\s*([0-9a-f]+):\s+[0-9a-f]{{8}}\s+add\s+{re.escape(r)},\s+{re.escape(r)},\s+#0x{page_off:x}\b"
        )
        for j in range(i + 1, min(i + 5, len(lines))):
            m2 = add_pat.match(lines[j])
            if m2:
                hits.append((adrp_va, int(m2.group(1), 16)))
                break
    return hits


def _encode_arm64_b(site_va: int, target_va: int) -> bytes:
    """Encode an unconditional AArch64 branch (B <target_va>) at site_va."""
    delta = (target_va - site_va) >> 2
    if delta < -(1 << 25) or delta >= (1 << 25):
        raise ValueError(f"AArch64 B branch out of range: 0x{site_va:x} -> 0x{target_va:x}")
    return struct.pack("<I", 0x14000000 | (delta & 0x03FFFFFF))


def patch_composer(vendor_dir: Path) -> None:
    target = vendor_dir / "bin/hw/android.hardware.graphics.composer@2.4-service"
    if not target.exists():
        raise FileNotFoundError(f"Missing M51 composer HAL binary: {target}")
    data = bytearray(target.read_bytes())

    # stp w8, wzr, [x22, #40]; tbz w0, #0, ...; ldr w8, [x22, #16]
    # 29057ec8 + 36000360 + b94012c8 -> LE bytes:
    old = bytes.fromhex("c87e052960030036c81240b9")
    new = bytes.fromhex("c87e05291f2003d5c81240b9")
    if new in data:
        print("  [=] composer@2.4-service already patched")
        return
    count = data.count(old)
    if count != 1:
        raise RuntimeError(f"composer@2.4-service: expected 1 match for command-loop guard, found {count}")
    idx = data.index(old)
    data[idx : idx + len(old)] = new
    target.write_bytes(data)
    print(f"  [+] composer@2.4-service: patched tbz w0,#0 -> nop at 0x{idx + 4:x}")


def patch_iccc(vendor_dir: Path) -> None:
    patched_files = 0
    for lib_dir_name in ("lib64", "lib"):
        lib_dir = vendor_dir / lib_dir_name
        if not lib_dir.is_dir():
            continue
        for so in sorted(lib_dir.glob("*iccc*.so")):
            data = bytearray(so.read_bytes())
            is_64, to_off = _elf_vaddr_map(data)
            syms = _nm_dynamic(so)
            hits = [(sym, v) for sym, v in syms.items() if "TZ_ICCC" in sym]
            if not hits:
                continue
            code = bytes.fromhex("00008052c0035fd6") if is_64 else bytes.fromhex("00207047")
            for sym, vaddr in hits:
                off = to_off(vaddr if is_64 else (vaddr & ~1))
                data[off : off + len(code)] = code
                print(f"  [+] {so.name}: neutralized {sym} at 0x{off:x}")
            so.write_bytes(data)
            patched_files += 1
    if patched_files == 0:
        raise RuntimeError("No TZ_ICCC symbols found in vendor iccc libraries")


def _find_plt_vaddr(path: Path, sym_name: str) -> int | None:
    relocs = subprocess.check_output(["readelf", "-rW", str(path)], text=True).splitlines()
    got_vaddr: int | None = None
    for rl in relocs:
        if f" {sym_name} " in rl or f" {sym_name}@" in rl or rl.rstrip().endswith(f" {sym_name}"):
            m = re.match(r"^\s*([0-9a-fA-F]+)\s+", rl)
            if m:
                got_vaddr = int(m.group(1), 16)
                break
    if got_vaddr is None:
        return None
    page = got_vaddr & ~0xFFF
    off = got_vaddr & 0xFFF
    plt_lines = subprocess.check_output(["aarch64-linux-gnu-objdump", "-d", "-j", ".plt", str(path)], text=True).splitlines()
    for idx, pl in enumerate(plt_lines):
        if "adrp\tx16," in pl and f"{page:x}" in pl and idx + 1 < len(plt_lines):
            nxt = plt_lines[idx + 1]
            if f"[x16, #{off}]" in nxt or f"#0x{off:x}" in nxt:
                m_addr = re.match(r"^\s*([0-9a-fA-F]+):", pl)
                if m_addr:
                    return int(m_addr.group(1), 16)
    return None


def patch_sem_daemon(system_dir: Path) -> None:
    target = system_dir / "system/bin/sem_daemon"
    if not target.exists():
        raise FileNotFoundError(f"Missing sem_daemon: {target}")
    data = bytearray(target.read_bytes())
    _, to_off = _elf_vaddr_map(data)
    lines = _objdump_lines(target)
    plt_vaddr = _find_plt_vaddr(target, "setCosNameProp")
    bl_pat = re.compile(rf"\tbl\s+{plt_vaddr:x}\b") if plt_vaddr is not None else None

    hits: list[int] = []
    for i, line in enumerate(lines):
        is_hit = ("setCosNameProp@plt" in line and "\tbl\t" in line) or (bl_pat is not None and bl_pat.search(line))
        if is_hit:
            if i == 0:
                continue
            m = re.match(r"^\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+", lines[i - 1])
            if not m:
                continue
            vaddr = int(m.group(1), 16)
            insn_word = int(m.group(2), 16)
            # mov w0, wzr -> 0x2a1f03e0 ; mov w0, #1 -> 0x52800020
            if insn_word not in (0x2A1F03E0, 0x52800020):
                raise RuntimeError(
                    f"sem_daemon: unexpected instruction before setCosNameProp@plt at 0x{vaddr:x}: 0x{insn_word:08x}"
                )
            hits.append(vaddr)

    if not hits:
        raise RuntimeError("sem_daemon: no setCosNameProp@plt call site found")

    for vaddr in hits:
        off = to_off(vaddr)
        if data[off : off + 4] == bytes.fromhex("20008052"):
            print(f"  [=] sem_daemon at 0x{off:x} already patched")
            continue
        assert data[off : off + 4] == bytes.fromhex("e0031f2a")
        data[off : off + 4] = bytes.fromhex("20008052")
        print(f"  [+] sem_daemon: setCosNameProp TEE arg forced to 1 at 0x{off:x}")
    target.write_bytes(data)


def patch_netd(system_dir: Path) -> None:
    target = system_dir / "system/bin/netd"
    if not target.exists():
        raise FileNotFoundError(f"Missing netd: {target}")
    data = bytearray(target.read_bytes())
    _, to_off = _elf_vaddr_map(data)
    lines = _objdump_lines(target)

    # Locate movk wX, #0x3431, lsl #16 (part of comparing kernel version to "4.14")
    patched_cmp = 0
    patched_beq = 0
    for i, line in enumerate(lines):
        if "#0x3431, lsl #16" not in line:
            continue
        window = lines[max(0, i - 4) : min(len(lines), i + 10)]
        joined = "\n".join(window)
        if "#0x2e34" not in joined:
            continue
        for j in range(i + 1, min(len(lines), i + 8)):
            m = re.match(r"^\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+(.*)", lines[j])
            if not m:
                continue
            vaddr = int(m.group(1), 16)
            word = int(m.group(2), 16)
            asm = m.group(3)
            if asm.startswith("cmp\tw8, w"):
                # Case 1: hotspotOn checks cmp w8, w10 followed shortly by csel
                subw = "\n".join(lines[j : j + 6])
                if "csel" in subw:
                    off = to_off(vaddr)
                    # cmp w8, w10 -> 0x6b0a011f ; replace with cmp w0, #1 -> 0x7100041f (LE: 1f040071)
                    if word == 0x6B0A011F:
                        data[off : off + 4] = struct.pack("<I", 0x7100041F)
                        print(f"  [+] netd hotspotOn 4.14 cmp neutralized at 0x{off:x}")
                    elif word != 0x7100041F:
                        raise RuntimeError(f"netd: unexpected cmp insn at 0x{vaddr:x}: {asm}")
                    patched_cmp += 1
                    break
                # Case 2: isMBBPathsPresent checks cmp w8, w9 followed immediately by b.eq
                if j + 1 < len(lines):
                    m2 = re.match(r"^\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+b\.eq\b", lines[j + 1])
                    if m2:
                        v2 = int(m2.group(1), 16)
                        off2 = to_off(v2)
                        data[off2 : off2 + 4] = bytes.fromhex("1f2003d5")  # nop
                        print(f"  [+] netd isMBBPathsPresent b.eq -> nop at 0x{off2:x}")
                        patched_beq += 1
                        break

    # Idempotency: if already patched previously, accept!
    if patched_cmp == 0 or patched_beq == 0:
        # Check if already patched (hotspotOn has cmp w0, #1 near #0x2e34/#0x3431 and isMBBPathsPresent has nop after cmp w8, w9)
        already_cmp = False
        already_beq = False
        for i, line in enumerate(lines):
            if "#0x3431, lsl #16" in line and "#0x2e34" in "\n".join(lines[max(0, i - 4) : i + 1]):
                for j in range(i + 1, min(len(lines), i + 8)):
                    if "cmp\tw0, #0x1" in lines[j] and "csel" in "\n".join(lines[j : j + 6]):
                        already_cmp = True
                    if j + 1 < len(lines) and "cmp\tw8, w9" in lines[j] and "\tnop" in lines[j + 1]:
                        already_beq = True
        if not (patched_cmp or already_cmp) or not (patched_beq or already_beq):
            raise RuntimeError(
                f"netd: failed to locate 4.14 check sites (cmp={patched_cmp}/{already_cmp}, beq={patched_beq}/{already_beq})"
            )
    target.write_bytes(data)


def patch_surfaceflinger(system_dir: Path) -> None:
    target = system_dir / "system/bin/surfaceflinger"
    if not target.exists():
        raise FileNotFoundError(f"Missing surfaceflinger: {target}")
    data = bytearray(target.read_bytes())
    _, to_off = _elf_vaddr_map(data)

    # Find file offset of "vendor.display.enable_display_extensions\0"
    prop_str = b"vendor.display.enable_display_extensions\x00"
    prop_off = data.find(prop_str)
    if prop_off == -1:
        raise RuntimeError("surfaceflinger: property string vendor.display.enable_display_extensions not found")

    # Convert file offset back to vaddr (in rodata, vaddr == file offset for page-aligned PT_LOAD 0)
    # Use objdump on .text, find `cmp wXX, #0x22` followed by `b.lt` near adrp+add matching prop_off page & page_off
    prop_page = prop_off & ~0xFFF
    prop_pageoff = prop_off & 0xFFF
    lines = _objdump_lines(target)

    patched = 0
    already = 0
    for i, line in enumerate(lines):
        if "cmp\tw" not in line or "#0x22" not in line:
            continue
        if i + 5 >= len(lines):
            continue
        win = "\n".join(lines[i + 1 : i + 6])
        if f" {prop_page:x} " not in win or f"#0x{prop_pageoff:x}" not in win:
            continue
        nxt = lines[i + 1]
        m = re.match(r"^\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+(\S+)", nxt)
        if not m:
            continue
        vaddr = int(m.group(1), 16)
        insn = m.group(3)
        off = to_off(vaddr)
        if insn == "b.lt":
            data[off : off + 4] = bytes.fromhex("1f2003d5")
            print(f"  [+] surfaceflinger: bypassed first_api_level < 34 display_extensions check at 0x{off:x}")
            patched += 1
        elif insn == "nop":
            already += 1
        else:
            raise RuntimeError(f"surfaceflinger: unexpected insn after cmp #0x22 at 0x{vaddr:x}: {nxt}")

    if patched == 0 and already == 0:
        raise RuntimeError("surfaceflinger: no first_api_level < 34 display_extensions sites found")
    if patched == 0:
        print(f"  [=] surfaceflinger already patched ({already} sites)")
    target.write_bytes(data)


def patch_libmeminfo(system_dir: Path) -> None:
    target = system_dir / "system/lib64/libmeminfo.so"
    if not target.exists():
        raise FileNotFoundError(f"Missing libmeminfo.so: {target}")
    data = bytearray(target.read_bytes())
    _, to_off = _elf_vaddr_map(data)
    syms = _nm_dynamic(target)

    gpu_usage = syms.get("_ZN7android7meminfo21ReadProcessGpuUsageKbEjjPm")
    per_proc = syms.get(
        "_ZN7android7meminfo20ReadPerProcessGpuMemEPNSt3__113unordered_mapIjmNS1_4hashIjEENS1_8equal_toIjEENS1_9allocatorINS1_4pairIKjmEEEEEE"
    )
    if gpu_usage is None or per_proc is None:
        raise RuntimeError("libmeminfo.so: required GPU meminfo symbols not found")

    # Identify BpfMapRO::abortOnMismatch BEFORE stubbing ReadProcessGpuUsageKb:
    # Look for the second internal `bl` (after 0x27180 BpfMap open wrapper and page_pfn) inside ReadProcessGpuUsageKb
    gpu_off = to_off(gpu_usage)
    stub_gpu = bytes.fromhex("420000b45f0000f9e0031f2ac0035fd6")
    stub_perproc = bytes.fromhex("e0031f2ac0035fd6")

    if data[gpu_off : gpu_off + len(stub_gpu)] != stub_gpu:
        lines = _objdump_lines(target, gpu_usage, gpu_usage + 0xB0)
        abort_mismatch_vaddr = None
        for i, line in enumerate(lines):
            # ReadProcessGpuUsageKb checks `add x0, sp, #0xc; bl <abortOnMismatch>; ldr w8, [sp, #12]; tbnz w8, #31`
            if "ldr\tw8, [sp, #12]" in line and i > 0 and i + 1 < len(lines) and "tbnz\tw8, #31" in lines[i + 1]:
                m = re.search(r"\bbl\s+([0-9a-f]+)", lines[i - 1])
                if m:
                    abort_mismatch_vaddr = int(m.group(1), 16)
                    break
        if abort_mismatch_vaddr is None:
            raise RuntimeError("libmeminfo.so: could not locate BpfMapRO::abortOnMismatch from ReadProcessGpuUsageKb")

        # Verify abort_mismatch actually calls abort-like PLT
        am_off = to_off(abort_mismatch_vaddr)
        am_lines = "\n".join(_objdump_lines(target, abort_mismatch_vaddr, abort_mismatch_vaddr + 0x220))
        if "tbnz\tw8, #31" not in am_lines:
            raise RuntimeError(f"libmeminfo.so: unexpected body at abortOnMismatch 0x{abort_mismatch_vaddr:x}")
        data[am_off : am_off + 4] = bytes.fromhex("c0035fd6")  # ret
        print(f"  [+] libmeminfo.so: neutralized BpfMapRO::abortOnMismatch at 0x{am_off:x}")

    data[gpu_off : gpu_off + len(stub_gpu)] = stub_gpu
    pp_off = to_off(per_proc)
    data[pp_off : pp_off + len(stub_perproc)] = stub_perproc
    print(f"  [+] libmeminfo.so: stubbed ReadProcessGpuUsageKb (0x{gpu_off:x}) & ReadPerProcessGpuMem (0x{pp_off:x})")
    target.write_bytes(data)


def patch_libstagefright(system_dir: Path, vendor_dir: Path) -> None:
    libsf64 = system_dir / "system/lib64/libstagefright.so"
    if not libsf64.exists():
        raise FileNotFoundError(f"Missing libstagefright.so: {libsf64}")

    data = bytearray(libsf64.read_bytes())
    _, to_off = _elf_vaddr_map(data)
    syms = _nm_dynamic(libsf64)

    # 1. Fortify __fread_chk guard + safe stub in ACodec::reconfigEncoder4OtherApps
    reconf_vaddr = syms.get("_ZN7android6ACodec25reconfigEncoder4OtherAppsERKNS_2spINS_8AMessageEEE")
    if reconf_vaddr is None:
        raise RuntimeError("libstagefright.so: reconfigEncoder4OtherApps symbol not found")
    reconf_off = to_off(reconf_vaddr)
    stub = bytes.fromhex("e0031f2ac0035fd6")
    # Also fix internal mov w2, #0x200 -> mov w2, #0xfe right before mov w4, #0xff
    ov_old = bytes.fromhex("02408052e30316aa")  # mov w2, #0x200 ; mov x3, x22
    # Scan within 0x100 bytes of reconf_off for 02408052 followed within 16B by e41f8052
    fn_slice = data[reconf_off : reconf_off + 0x140]
    if b"\x02\x40\x80\x52" in fn_slice and b"\xe4\x1f\x80\x52" in fn_slice:
        idx = fn_slice.index(b"\x02\x40\x80\x52")
        data[reconf_off + idx : reconf_off + idx + 4] = bytes.fromhex("c21f8052")
        print(f"  [+] libstagefright.so: clamped fread 0x200 -> 0xfe at 0x{reconf_off + idx:x}")
    data[reconf_off : reconf_off + len(stub)] = stub
    print(f"  [+] libstagefright.so: stubbed reconfigEncoder4OtherApps at 0x{reconf_off:x}")

    # 2. Replace ro.product.model -> ro.boot.em.model in libstagefright & vendor camera libs
    old_prop = b"ro.product.model\x00"
    new_prop = b"ro.boot.em.model\x00"
    assert len(old_prop) == len(new_prop)
    if old_prop in data:
        data = bytearray(bytes(data).replace(old_prop, new_prop))
        print("  [+] libstagefright.so: patched ro.product.model -> ro.boot.em.model")
    libsf64.write_bytes(data)

    for lib32 in (system_dir / "system/lib/libstagefright.so",):
        if lib32.exists():
            b32 = lib32.read_bytes()
            if old_prop in b32:
                lib32.write_bytes(b32.replace(old_prop, new_prop))
                print("  [+] lib/libstagefright.so: patched ro.product.model -> ro.boot.em.model")

    cam_model_hits = 0
    for so in vendor_dir.rglob("*.so"):
        if "camera" not in str(so).lower():
            continue
        raw = so.read_bytes()
        if old_prop in raw:
            so.write_bytes(raw.replace(old_prop, new_prop))
            cam_model_hits += 1
    if cam_model_hits:
        print(f"  [+] Patched ro.product.model -> ro.boot.em.model in {cam_model_hits} vendor camera .so files")


def patch_libprocessgroup_setup(system_dir: Path) -> None:
    """Clear cgroup2 'memory_recursiveprot' mount option unsupported on 4.14 kernels."""
    target = system_dir / "system/lib64/libprocessgroup_setup.so"
    if not target.exists():
        raise FileNotFoundError(f"Missing libprocessgroup_setup.so: {target}")
    data = bytearray(target.read_bytes())
    _, to_off = _elf_vaddr_map(data)
    marker = b"memory_recursiveprot\x00"
    str_off = bytes(data).find(marker)
    if str_off < 0:
        raise RuntimeError("libprocessgroup_setup.so: 'memory_recursiveprot' string not found")

    # Convert file offset in RO segment to vaddr via PT_LOAD
    str_vaddr: int | None = None
    e_phoff = struct.unpack_from("<Q", data, 0x20)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", data, 0x36)
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        p_type, _flags, p_offset, p_vaddr, _paddr, p_filesz, _memsz, _align = struct.unpack_from("<IIQQQQQQ", data, off)
        if p_type == 1 and p_offset <= str_off < p_offset + p_filesz:
            str_vaddr = p_vaddr + (str_off - p_offset)
            break
    if str_vaddr is None:
        raise RuntimeError("libprocessgroup_setup.so: could not map 'memory_recursiveprot' file offset to vaddr")

    page = str_vaddr & ~0xFFF
    page_off = str_vaddr & 0xFFF
    lines = _objdump_lines(target)
    adrp_pat = re.compile(rf"\badrp\s+x4,\s+(?:0x)?{page:x}\b")
    hits: list[int] = []
    for i, line in enumerate(lines):
        if adrp_pat.search(line):
            for j in range(i + 1, min(i + 4, len(lines))):
                if f"add\tx4, x4, #0x{page_off:x}" in lines[j] and any("\tbl\t" in lines[k] for k in range(j + 1, min(j + 4, len(lines)))):
                    m = re.match(r"^\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+", lines[j])
                    if m:
                        hits.append(int(m.group(1), 16))
                        break
    if not hits:
        # Also allow already-patched binary (mov x4, xzr -> 0xaa1f03e4)
        for i, line in enumerate(lines):
            if adrp_pat.search(line) and i + 1 < len(lines) and "mov\tx4, xzr" in lines[i + 1]:
                m = re.match(r"^\s*([0-9a-f]+):\s+([0-9a-f]{8})\s+", lines[i + 1])
                if m:
                    hits.append(int(m.group(1), 16))
    if not hits:
        raise RuntimeError(f"libprocessgroup_setup.so: no adrp/add x4 mount site for 0x{str_vaddr:x}")

    mov_x4_xzr = bytes.fromhex("e4031faa")
    for vaddr in hits:
        off = to_off(vaddr)
        if data[off : off + 4] == mov_x4_xzr:
            print(f"  [=] libprocessgroup_setup.so at 0x{off:x} already patched")
            continue
        data[off : off + 4] = mov_x4_xzr
        print(f"  [+] libprocessgroup_setup.so: cleared cgroup2 memory_recursiveprot option (mov x4, xzr) at 0x{off:x}")
    target.write_bytes(data)



def _extract_from_compressed_apex(apex_path: Path, inner_rel: str, dst: Path, mode: int = 0o755) -> None:
    """Extract a file from a compressed APEX payload image via debugfs."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        orig_apex = td_p / "original_apex"
        with zipfile.ZipFile(apex_path, "r") as zf:
            orig_apex.write_bytes(zf.read("original_apex"))
        payload_img = td_p / "apex_payload.img"
        with zipfile.ZipFile(orig_apex, "r") as zf:
            payload_img.write_bytes(zf.read("apex_payload.img"))
        if dst.exists():
            dst.unlink()
        subprocess.run(
            [shutil.which("debugfs") or "/usr/sbin/debugfs", "-R", f"dump {inner_rel} {dst}", str(payload_img)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
    if not dst.exists() or dst.stat().st_size == 0:
        raise RuntimeError(f"Failed to extract {inner_rel} from {apex_path}")
    dst.chmod(mode)


def patch_netbpfload(system_dir: Path) -> None:
    """Extract netbpfload from tethering APEX to /system/bin/netbpfload & bypass >4.14 kernel gates."""
    apex_path = system_dir / "system/apex/com.google.android.tethering_compressed.apex"
    dst = system_dir / "system/bin/netbpfload"
    if apex_path.exists():
        _extract_from_compressed_apex(apex_path, "./bin/netbpfload", dst, 0o755)
    elif not dst.exists():
        raise FileNotFoundError(f"Missing both {apex_path} and {dst}")

    data = bytearray(dst.read_bytes())
    _, to_off = _elf_vaddr_map(data)
    lines = _objdump_lines(dst)

    # 1. Bypass OS kernel-version gates (4.19..6.1) while preserving w9 (isAtLeastV) AND x20 (feature base)
    v419_str = _find_str_vaddr(data, b"Android V requires kernel 4.19.\x00")
    v419_refs = _find_adrp_add_sites(lines, v419_str, "x2")
    if len(v419_refs) != 1:
        raise RuntimeError(f"netbpfload: expected 1 ref to Android V 4.19 string, found {len(v419_refs)}")
    ref_idx = next(i for i, l in enumerate(lines) if re.match(rf"^\s*{v419_refs[0][0]:x}:", l))

    site_idx = None
    reg_v = None
    for j in range(ref_idx - 1, max(ref_idx - 9, -1), -1):
        m_hi = re.match(r"^\s*([0-9a-f]+):\s+[0-9a-f]{8}\s+(b\.hi|b)\s+([0-9a-f]+)", lines[j])
        m_ld = re.match(r"^\s*[0-9a-f]+:\s+[0-9a-f]{8}\s+ldrb\s+(w\d+),", lines[j - 1]) if j > 0 else None
        if m_hi and m_ld:
            site_idx = j
            reg_v = m_ld.group(1)
            break
    if site_idx is None or reg_v is None:
        raise RuntimeError("netbpfload: could not locate 4.19 ldrb/b.hi kernel gate site")
    site_va = int(lines[site_idx].split(":")[0].strip(), 16)

    lts_idx = None
    for k in range(site_idx + 1, min(site_idx + 75, len(lines) - 1)):
        if re.match(rf"^\s*[0-9a-f]+:\s+[0-9a-f]{{8}}\s+cbz\s+{re.escape(reg_v)},", lines[k]) and "\tbl\t" in lines[k + 1]:
            lts_idx = k
            break
    if lts_idx is None:
        raise RuntimeError(f"netbpfload: could not locate post-gate `cbz {reg_v}` / `bl isLtsKernel` target")
    lts_va = int(lines[lts_idx].split(":")[0].strip(), 16)

    x20_va = None
    for k in range(site_idx + 1, lts_idx):
        m_x20 = re.match(r"^\s*([0-9a-f]+):\s+[0-9a-f]{8}\s+adrp\s+x20,", lines[k])
        if m_x20:
            x20_va = int(m_x20.group(1), 16)
            break
    if x20_va is None or x20_va + 4 >= lts_va:
        raise RuntimeError("netbpfload: could not locate adrp x20 between 4.19 gate and isLtsKernel")

    b1_target = x20_va
    b2_va = x20_va + 4
    b1_bytes = _encode_arm64_b(site_va, b1_target)
    b2_bytes = _encode_arm64_b(b2_va, lts_va)
    changed = False
    for va, pb, desc in (
        (site_va, b1_bytes, f"0x{site_va:x} -> b 0x{b1_target:x} (keep x20)"),
        (b2_va, b2_bytes, f"0x{b2_va:x} -> b 0x{lts_va:x} (skip 5.4..6.1)"),
    ):
        off = to_off(va)
        if data[off : off + 4] == pb:
            print(f"  [=] netbpfload gate {desc} already patched")
        else:
            data[off : off + 4] = pb
            changed = True
            print(f"  [+] netbpfload: {desc}")

    # 2. Make missing /proc/sys/net/core/bpf_jit_* sysctls non-fatal on 4.14 kernels
    nop_bytes = bytes.fromhex("1f2003d5")
    for sysctl in (b"/proc/sys/net/core/bpf_jit_enable\x00", b"/proc/sys/net/core/bpf_jit_kallsyms\x00"):
        s_va = _find_str_vaddr(data, sysctl)
        s_refs = _find_adrp_add_sites(lines, s_va, "x0")
        if len(s_refs) != 1:
            raise RuntimeError(f"netbpfload: expected 1 ref to {sysctl!r}, found {len(s_refs)}")
        s_idx = next(i for i, l in enumerate(lines) if re.match(rf"^\s*{s_refs[0][0]:x}:", l))
        bl_idx = next(
            (j for j in range(s_idx + 1, min(s_idx + 8, len(lines))) if "\tbl\t" in lines[j]),
            None,
        )
        if bl_idx is None:
            raise RuntimeError(f"netbpfload: no write call found after {sysctl!r}")
        tbz_idx = next(
            (j for j in range(bl_idx + 1, min(bl_idx + 5, len(lines))) if re.search(r"(?:\btbz\s+w0,\s+#0,|\bnop\b)", lines[j])),
            None,
        )
        if tbz_idx is None:
            raise RuntimeError(f"netbpfload: no tbz w0,#0 check found after write for {sysctl!r}")
        tbz_va = int(lines[tbz_idx].split(":")[0].strip(), 16)
        tbz_off = to_off(tbz_va)
        if data[tbz_off : tbz_off + 4] == nop_bytes:
            print(f"  [=] netbpfload sysctl guard at 0x{tbz_va:x} already nopped")
        else:
            data[tbz_off : tbz_off + 4] = nop_bytes
            changed = True
            print(f"  [+] netbpfload: made missing {sysctl.decode(errors='ignore').rstrip(chr(0))} non-fatal at 0x{tbz_va:x}")

    # 2b. Bypass /proc/self/exe st_dev == bpf_object st_dev check (netbpfload runs from /system/bin, .o from tethering APEX)
    dev_err_va = _find_str_vaddr(data, b"file %s is on device %llu, while we are on device %llu\x00")
    dev_err_refs = _find_adrp_add_sites(lines, dev_err_va, "x2")
    if len(dev_err_refs) != 1:
        raise RuntimeError(f"netbpfload: expected 1 ref to st_dev error string, found {len(dev_err_refs)}")
    d_idx = next(i for i, l in enumerate(lines) if re.match(rf"^\s*{dev_err_refs[0][0]:x}:", l))
    guard_b_va = None
    for j in range(d_idx - 1, max(d_idx - 10, -1), -1):
        m_b = re.match(r"^\s*[0-9a-f]+:\s+[0-9a-f]{8}\s+b\s+([0-9a-f]+)", lines[j])
        if m_b:
            guard_b_va = int(m_b.group(1), 16)
            break
    if guard_b_va is None:
        raise RuntimeError("netbpfload: could not find cxa_guard branch target before st_dev error")
    g_idx = next(i for i, l in enumerate(lines) if re.match(rf"^\s*{guard_b_va:x}:", l))
    dev_bne_va = None
    for k in range(g_idx, min(g_idx + 8, len(lines) - 1)):
        if re.search(r"\bcmp\s+x\d+,\s+x\d+\b", lines[k]):
            m_next = re.match(r"^\s*([0-9a-f]+):\s+[0-9a-f]{8}\s+(?:b\.ne|nop)\b", lines[k + 1])
            if m_next:
                dev_bne_va = int(m_next.group(1), 16)
                break
    if dev_bne_va is None:
        raise RuntimeError("netbpfload: could not locate st_dev cmp/b.ne check in loadBpfObject")
    dev_bne_off = to_off(dev_bne_va)
    if data[dev_bne_off : dev_bne_off + 4] == nop_bytes:
        print(f"  [=] netbpfload st_dev guard at 0x{dev_bne_va:x} already nopped")
    else:
        data[dev_bne_off : dev_bne_off + 4] = nop_bytes
        changed = True
        print(f"  [+] netbpfload: bypassed st_dev APEX mismatch abort at 0x{dev_bne_va:x}")

    if changed:
        dst.write_bytes(data)

    # 3. Point netbpfload.rc to /system/bin/netbpfload via dedicated bpfloader_m51 service
    rc_path = system_dir / "system/etc/init/netbpfload.rc"
    if not rc_path.exists():
        raise FileNotFoundError(f"Missing netbpfload.rc: {rc_path}")
    rc_txt = rc_path.read_text(encoding="utf-8")
    if not rc_txt.startswith("# 2026 "):
        raise RuntimeError(f"Unexpected netbpfload.rc header: {rc_txt.splitlines()[0]!r}")
    if "exec_start bpfloader_m51" not in rc_txt:
        if "exec_start bpfloader" not in rc_txt:
            raise RuntimeError("netbpfload.rc missing 'exec_start bpfloader'")
        rc_txt = rc_txt.replace("exec_start bpfloader", "exec_start bpfloader_m51", 1)
    if "service bpfloader_m51 " not in rc_txt:
        rc_txt = rc_txt.rstrip() + """

service bpfloader_m51 /system/bin/netbpfload
    disabled
    capabilities CHOWN SYS_ADMIN NET_ADMIN SYSLOG
    group root graphics network_stack net_admin net_bw_acct net_bw_stats net_raw system
    user root
    file /dev/kmsg w
    rlimit memlock 1073741824 1073741824
    oneshot
    reboot_on_failure reboot,bpfloader-failed
"""
    rc_path.write_text(rc_txt, encoding="utf-8", newline="\n")
    print("  [+] netbpfload.rc: wired exec_start bpfloader_m51 -> /system/bin/netbpfload")


def patch_cameraserver(system_dir: Path) -> None:
    """Allow ServiceListener::initialize to succeed when 4.14 binder lacks freeze notifications."""
    target = system_dir / "system/bin/cameraserver"
    if not target.exists():
        raise FileNotFoundError(f"Missing cameraserver: {target}")
    sym = "_ZN7android7IBinder28addFrozenStateChangeCallbackERKNS_2wpINS0_25FrozenStateChangeCallbackEEE"
    plt_vaddr = _find_plt_vaddr(target, sym)
    if plt_vaddr is None:
        raise RuntimeError(f"Could not locate PLT entry for {sym} in cameraserver")

    data = bytearray(target.read_bytes())
    _, to_off = _elf_vaddr_map(data)
    lines = _objdump_lines(target)
    bl_pat = re.compile(rf"\tbl\s+{plt_vaddr:x}\b")

    patched = 0
    already = 0
    for i, line in enumerate(lines):
        if not bl_pat.search(line):
            continue
        for nxt in lines[i + 1 : i + 4]:
            m = re.match(r"^\s*([0-9a-fA-F]+):\s+[0-9a-fA-F]+\s+mov\s+w\d+,\s+(w0|wzr)\b", nxt)
            if not m:
                continue
            va = int(m.group(1), 16)
            off = to_off(va)
            insn = struct.unpack_from("<I", data, off)[0]
            if m.group(2) == "wzr" and (insn & 0xFFFFFFE0) == 0x2A1F03E0:
                already += 1
                break
            if m.group(2) == "w0" and (insn & 0xFFFFFFE0) == 0x2A0003E0:
                new_insn = insn | (31 << 16)  # Rm = wzr -> status = OK (0)
                struct.pack_into("<I", data, off, new_insn)
                patched += 1
                print(f"  [+] cameraserver: bypassed addFrozenStateChangeCallback error check at 0x{va:x} (0x{insn:08x} -> 0x{new_insn:08x})")
                break
    if not patched and not already:
        raise RuntimeError("No addFrozenStateChangeCallback status capture found in cameraserver")
    if patched:
        target.write_bytes(data)


def patch_vold(system_dir: Path) -> None:
    """Bypass DFE-incompatible /data/sec_pass (class C keep bindmount) check in vold init_user0."""
    target = system_dir / "system/bin/vold"
    if not target.exists():
        raise FileNotFoundError(f"Missing vold binary: {target}")
    data = bytearray(target.read_bytes())
    _, to_off = _elf_vaddr_map(data)

    err_str = _find_str_vaddr(data, b"<3>FsCrypt: Failed to prepare keep BindMount for user 0, class C\x00")
    sec_pass_strs = _find_str_vaddrs(data, b"/data/sec_pass\x00")

    lines = _objdump_lines(target)
    err_refs = _find_adrp_add_sites(lines, err_str, "x1")
    if len(err_refs) != 1:
        raise RuntimeError(f"vold: expected 1 ref to keep BindMount error string, found {len(err_refs)}")
    err_va = err_refs[0][0]
    err_idx = next(i for i, l in enumerate(lines) if re.match(rf"^\s*{err_va:x}:", l))

    ret1_va = None
    saw_fail_zero = False
    for k in range(err_idx + 1, min(err_idx + 35, len(lines))):
        if re.search(r"\bmov\s+w0,\s+wzr\b", lines[k]):
            saw_fail_zero = True
        elif saw_fail_zero and re.search(r"\bmov\s+w0,\s+#0x1\b", lines[k]):
            m_prev = re.match(r"^\s*([0-9a-f]+):\s+[0-9a-f]{8}\s+bl\s+", lines[k - 1])
            m_cur = re.match(r"^\s*([0-9a-f]+):", lines[k])
            ret1_va = int(m_prev.group(1), 16) if m_prev else int(m_cur.group(1), 16)
            break
    if ret1_va is None:
        raise RuntimeError("vold: could not locate success `mov w0, #0x1` return block after keep BindMount")

    sp_refs = sorted(
        [(a, b) for va in sec_pass_strs for (a, b) in _find_adrp_add_sites(lines, va, "x1") if err_va - 0x700 < a < err_va]
    )
    if not sp_refs:
        raise RuntimeError("vold: could not find /data/sec_pass reference in keep BindMount function")
    first_sp_va = sp_refs[0][0]
    sp_idx = next(i for i, l in enumerate(lines) if re.match(rf"^\s*{first_sp_va:x}:", l))
    site_va = None
    for j in range(sp_idx - 1, max(sp_idx - 5, -1), -1):
        if re.search(r"\b(?:adrp\s+x0,|b\s+[0-9a-f]+)", lines[j]):
            site_va = int(lines[j].split(":")[0].strip(), 16)
            break
    if site_va is None:
        raise RuntimeError(f"vold: could not locate StringPrintf/branch site before /data/sec_pass at 0x{first_sp_va:x}")

    patch_bytes = _encode_arm64_b(site_va, ret1_va)
    site_off = to_off(site_va)
    if data[site_off : site_off + 4] == patch_bytes:
        print(f"  [=] vold at 0x{site_va:x} -> b 0x{ret1_va:x} already patched")
    else:
        data[site_off : site_off + 4] = patch_bytes
        target.write_bytes(data)
        print(f"  [+] vold: bypassed /data/sec_pass keep BindMount (0x{site_va:x} -> b 0x{ret1_va:x})")


def patch_netd_updatable(system_dir: Path) -> None:
    """Bypass netd sockops (5.15+ BPF) gate via system copy /system/lib64/libnetd_updatabl_.so."""
    apex_path = system_dir / "system/apex/com.google.android.tethering_compressed.apex"
    netd_bin = system_dir / "system/bin/netd"
    dst_so = system_dir / "system/lib64/libnetd_updatabl_.so"
    if not netd_bin.exists():
        raise FileNotFoundError(f"Missing netd binary: {netd_bin}")
    if apex_path.exists():
        _extract_from_compressed_apex(apex_path, "./lib64/libnetd_updatable.so", dst_so, 0o644)
    elif not dst_so.exists():
        raise FileNotFoundError(f"Missing both {apex_path} and {dst_so}")

    old_lib = b"libnetd_updatable.so\x00"
    new_lib = b"libnetd_updatabl_.so\x00"
    assert len(old_lib) == len(new_lib)
    for elf_p in (netd_bin, dst_so):
        raw = elf_p.read_bytes()
        cnt = raw.count(old_lib)
        if cnt == 1:
            elf_p.write_bytes(raw.replace(old_lib, new_lib, 1))
            print(f"  [+] {elf_p.name}: bound to {new_lib[:-1].decode()}")
        elif new_lib in raw and cnt == 0:
            print(f"  [=] {elf_p.name}: already bound to {new_lib[:-1].decode()}")
        else:
            raise RuntimeError(f"{elf_p.name}: expected 1 {old_lib!r} entry, found {cnt}")

    data = bytearray(dst_so.read_bytes())
    _, to_off = _elf_vaddr_map(data)
    lines = _objdump_lines(dst_so)

    sockops_va = _find_str_vaddr(data, b"/sys/fs/bpf/netd_shared/prog_netd_sockops_prog\x00")
    sockops_refs = _find_adrp_add_sites(lines, sockops_va, "x0")
    if len(sockops_refs) != 1:
        raise RuntimeError(f"libnetd_updatabl_.so: expected 1 ref to prog_netd_sockops_prog, found {len(sockops_refs)}")
    s_idx = next(i for i, l in enumerate(lines) if re.match(rf"^\s*{sockops_refs[0][0]:x}:", l))

    flag_off = None
    for j in range(s_idx - 1, max(s_idx - 18, -1), -1):
        m_ld = re.match(r"^\s*[0-9a-f]+:\s+[0-9a-f]{8}\s+ldrb\s+(w\d+),\s+\[x\d+,\s+#(\d+)\]", lines[j])
        if m_ld and j + 1 < s_idx:
            reg = re.escape(m_ld.group(1))
            if re.search(rf"(?:\btbnz\s+{reg},\s+#0,|\bnop\b)", lines[j + 1]):
                flag_off = int(m_ld.group(2))
                break
    if flag_off is None:
        raise RuntimeError("libnetd_updatabl_.so: could not locate 26Q4 flag offset before prog_netd_sockops_prog")

    nop_bytes = bytes.fromhex("1f2003d5")
    ld_pat = re.compile(rf"^\s*[0-9a-f]+:\s+[0-9a-f]{{8}}\s+ldrb\s+(w\d+),\s+\[x\d+,\s+#{flag_off}\]")
    sites: list[int] = []
    for i, line in enumerate(lines[:-1]):
        m_ld = ld_pat.match(line)
        if not m_ld:
            continue
        reg = re.escape(m_ld.group(1))
        m_br = re.match(rf"^\s*([0-9a-f]+):\s+[0-9a-f]{{8}}\s+(?:tbnz\s+{reg},\s+#0,|nop\b)", lines[i + 1])
        if m_br:
            sites.append(int(m_br.group(1), 16))
    if len(sites) < 2:
        raise RuntimeError(f"libnetd_updatabl_.so: expected >= 2 sockops guard sites for #{flag_off}, found {len(sites)}")

    changed = False
    for va in sites:
        off = to_off(va)
        if data[off : off + 4] == nop_bytes:
            print(f"  [=] libnetd_updatabl_.so sockops override at 0x{va:x} already nopped")
        else:
            data[off : off + 4] = nop_bytes
            changed = True
            print(f"  [+] libnetd_updatabl_.so: bypassed unconditional sockops (#{flag_off}) at 0x{va:x}")
    if changed:
        dst_so.write_bytes(data)



def patch_libgui(system_dir: Path) -> None:
    """Fix Android 17 H2BGraphicBufferProducer::V1_0::queueBuffer off-by-one unflatten bug.

    Android 17 / One UI 9.5 QueueBufferInput::flatten writes an extra 1-byte bool at +0x2d
    immediately after getFrameTimestamps (+0x2c). V1_0::H2BGraphicBufferProducer::queueBuffer
    only skips 1 byte instead of 2, so Fence::unflatten reads garbage into numFds (> 1) and
    returns EINVAL (-22) with 'H2BGraphicBufferProducer::queueBuffer - Invalid input'.
    This breaks Screen Recorder (SmartCapture), adb shell screenrecord, and all HIDL
    GraphicBufferSource video encoders (both OMX and Codec2).
    """
    lib64 = system_dir / "system/lib64/libgui.so"
    if lib64.exists():
        b = bytearray(lib64.read_bytes())
        sig1 = bytes.fromhex("680040f9" "1fb500f1" "e2000054")  # ldr x8,[x3]; cmp x8,#0x2d; b.cs
        i1 = b.find(sig1)
        if i1 == -1:
            raise RuntimeError("libgui.so (arm64): V1_0 queueBuffer cmp #0x2d signature not found")
        if b.find(sig1, i1 + 1) != -1:
            raise RuntimeError("libgui.so (arm64): V1_0 queueBuffer cmp #0x2d signature not unique")
        sig2 = bytes.fromhex(
            "00c00091" "480040f9" "08050091" "480000f9" "680040f9" "080500d1" "680000f9"
        )  # add x0,x0,#0x30; ldr x8,[x2]; add x8,x8,#1; str; ldr x8,[x3]; sub x8,x8,#1; str
        i2 = b.find(sig2, i1, i1 + 0x160)
        if i2 == -1 or b.find(sig2, i2 + 1, i1 + 0x160) != -1:
            raise RuntimeError("libgui.so (arm64): V1_0 queueBuffer byte-skip signature not unique")
        b[i1 + 4:i1 + 8] = bytes.fromhex("1fb900f1")    # cmp x8, #0x2e
        b[i2 + 8:i2 + 12] = bytes.fromhex("08090091")   # add x8, x8, #0x2
        b[i2 + 20:i2 + 24] = bytes.fromhex("080900d1")  # sub x8, x8, #0x2
        lib64.write_bytes(bytes(b))
        print(f"  [+] lib64/libgui.so: fixed V1_0 H2BGraphicBufferProducer::queueBuffer (+0x2d -> +0x2e) @ 0x{i1+4:x}, 0x{i2+8:x}, 0x{i2+20:x}")

    lib32 = system_dir / "system/lib/libgui.so"
    if lib32.exists():
        b = bytearray(lib32.read_bytes())
        reps = (
            (bytes.fromhex("2d2f" "cdf810a0" "33d3"), bytes.fromhex("2d2f"), bytes.fromhex("2e2f"), "cmp r7,#0x2e"),
            (bytes.fromhex("a7f12d00" "2b69" "0428"), bytes.fromhex("a7f12d00"), bytes.fromhex("a7f12e00"), "sub.w r0,r7,#0x2e"),
            (bytes.fromhex("d5f82d00" "4ff00008" "a7f13101"), bytes.fromhex("d5f82d00" "4ff00008" "a7f13101"), bytes.fromhex("d5f82e00" "4ff00008" "a7f13201"), "ldr [r5,#0x2e]/sub #0x32"),
            (bytes.fromhex("d5f83110" "0438" "0690"), bytes.fromhex("d5f83110"), bytes.fromhex("d5f83210"), "ldr [r5,#0x32]"),
            (bytes.fromhex("05f1350c" "a3f1010e"), bytes.fromhex("05f1350c"), bytes.fromhex("05f1360c"), "add.w ip,r5,#0x36"),
        )
        for sig, old, new, label in reps:
            idx = b.find(sig)
            if idx == -1 or b.find(sig, idx + 1) != -1:
                raise RuntimeError(f"libgui.so (arm32): signature not unique for {label}")
            b[idx:idx + len(old)] = new
        lib32.write_bytes(bytes(b))
        print("  [+] lib/libgui.so: fixed V1_0 H2BGraphicBufferProducer::queueBuffer (+0x2d -> +0x2e, 5 sites)")

    _patch_libgui_conversion(system_dir)


def _patch_libgui_conversion(system_dir: Path) -> None:
    """Fix Android 17 conversion::{getFlattenedSize,flatten,unflatten,convertTo} for V1_0::QueueBufferInput.

    Android 17 QueueBufferInput::flatten/unflatten expects 2 bytes (+0x2c getFrameTimestamps
    and +0x2d extra bool) before Fence::unflatten (min 0x32, total 0x3e + 16*N).
    While H2BGraphicBufferProducer (cameraserver -> HIDL) was fixed above, the reverse path
    used by libmediandk.so (AImageReader in face@3.0-service) calls
    android::conversion::convertTo(QueueBufferInput*, V1_0::QueueBufferInput const&), which
    flattens only 1 byte (+0x2d instead of +0x2e) via conversion::flatten() and passes it to
    QueueBufferInput::unflatten(). That shifts Fence::numFds by 1 byte, returns false, and
    makes libmediandk.so return BAD_VALUE (-22) on every Face Unlock camera frame.
    """
    lib64 = system_dir / "system/lib64/libgui.so"
    if lib64.exists():
        b = bytearray(lib64.read_bytes())
        reps64 = (
            ("getFlattenedSize #0x3d->#0x3e",
             bytes.fromhex("084840b9" "08ed7cd3" "00f50091" "c0035fd6"), 8, bytes.fromhex("00f90091")),
            ("flatten size #0x3d->#0x3e",
             bytes.fromhex("084840b9" "690040f9" "08ed7cd3" "08f50091" "3f0108eb"), 12, bytes.fromhex("08f90091")),
            ("unflatten cmp #0x31->#0x32",
             bytes.fromhex("680040f9" "1fc500f1" "e2000054" "60018012"), 4, bytes.fromhex("1fc900f1")),
            ("unflatten skip +2",
             bytes.fromhex("00c00091" "480040f9" "08050091" "480000f9" "680040f9" "080500d1" "680000f9"), 8, bytes.fromhex("08090091")),
            ("unflatten skip -2",
             bytes.fromhex("00c00091" "480040f9" "08090091" "480000f9" "680040f9" "080500d1" "680000f9"), 20, bytes.fromhex("080900d1")),
            ("convertTo alloc #0x3d->#0x3e",
             bytes.fromhex("08ed7cd3" "16f50091" "e00316aa"), 4, bytes.fromhex("16f90091")),
        )
        for label, sig, off, repl in reps64:
            idx = b.find(sig)
            if idx == -1 or b.find(sig, idx + 1) != -1:
                raise RuntimeError(f"libgui.so (arm64): conversion signature not unique for {label}")
            b[idx + off:idx + off + len(repl)] = repl

        # Inline conversion::flatten tail (0x14e040..0x14e070, 48 bytes):
        # write transform (4) + stickyTransform (4) + getFrameTimestamps (1) + 0x00 (1) = 10 bytes.
        p0 = bytes.fromhex("a2920091" "e00314aa" "e10313aa")  # add x2,x21,#0x24; mov x0,x20; mov x1,x19
        p1 = bytes.fromhex("a2a20091" "e00314aa" "e10313aa")  # add x2,x21,#0x28; mov x0,x20; mov x1,x19
        p2 = bytes.fromhex("a2420191" "e00314aa" "e10313aa")  # add x2,x21,#0x50; mov x0,x20; mov x1,x19
        hits = []
        pos = 0
        while True:
            i = b.find(p0, pos)
            if i == -1:
                break
            if b[i + 16:i + 28] == p1 and b[i + 32:i + 44] == p2:
                hits.append(i)
            pos = i + 4
        if len(hits) != 1:
            raise RuntimeError(f"libgui.so (arm64): conversion::flatten inline site count={len(hits)} (expected 1)")
        fi = hits[0]
        # ldr x8,[x20]; ldp w9,w10,[x21,#0x24]; str w9,[x8]; str w10,[x8,#4];
        # ldrb w9,[x21,#0x50]; strh w9,[x8,#8]; add x8,x8,#0xa; str x8,[x20];
        # ldr x8,[x19]; sub x8,x8,#0xa; str x8,[x19]; nop
        inline64 = bytes.fromhex(
            "880240f9" "a9aa4429" "090100b9" "0a0500b9"
            "a9424139" "09110079" "08290091" "880200f9"
            "680240f9" "082900d1" "680200f9" "1f2003d5"
        )
        assert len(inline64) == 48
        b[fi:fi + 48] = inline64
        lib64.write_bytes(bytes(b))
        print(f"  [+] lib64/libgui.so: fixed V1_0 conversion::{{getFlattenedSize,flatten,unflatten,convertTo}} (+0x2d -> +0x2e, inline @ 0x{fi:x})")

    lib32 = system_dir / "system/lib/libgui.so"
    if lib32.exists():
        b = bytearray(lib32.read_bytes())
        reps32 = (
            ("getFlattenedSize #0x3e",
             bytes.fromhex("806c" "3d21" "01eb0010" "7047"), 2, bytes.fromhex("3e21")),
            ("flatten size #0x3e",
             bytes.fromhex("3d21" "d0f800a0" "daf80000" "0690" "b06c" "1a68" "01eb0010"), 0, bytes.fromhex("3e21")),
            ("flatten strh +2/-2",
             bytes.fromhex("2868" "96f85010" "0170" "2868" "0130" "2860" "1868" "0138" "1860"), 6,
             bytes.fromhex("0180" "2868" "0230" "2860" "1868" "0238" "1860")),
            ("unflatten cmp #0x32",
             bytes.fromhex("1868" "3128" "02d2" "6ff00b00"), 2, bytes.fromhex("3228")),
            ("unflatten skip +2/-2",
             bytes.fromhex("2868" "0078" "86f85000" "2868" "0130" "2860" "2068" "0138" "2060"), 10,
             bytes.fromhex("0230" "2860" "2068" "0238" "2060")),
            ("convertTo alloc #0x3e",
             bytes.fromhex("0c46" "3d22" "7844" "d0f800a0"), 2, bytes.fromhex("3e22")),
        )
        for label, sig, off, repl in reps32:
            idx = b.find(sig)
            if idx == -1 or b.find(sig, idx + 1) != -1:
                raise RuntimeError(f"libgui.so (arm32): conversion signature not unique for {label}")
            b[idx + off:idx + off + len(repl)] = repl
        lib32.write_bytes(bytes(b))
        print("  [+] lib/libgui.so: fixed V1_0 conversion::{getFlattenedSize,flatten,unflatten,convertTo} (+0x2d -> +0x2e, 6 sites)")


def patch_codecsolution_helper(vendor_dir: Path) -> None:
    """Disable vendor libcodecsolutionhelper_vendor.so IPC lookup.

    32-bit Android 12 media.codec calls waitForService('vendor.samsung.frameworks.
    codecsolution.ISehCodecSolution/default') once secmm.codecsolution.ready == '1',
    hits a Parcel object-list mismatch against Android 17 servicemanager, and stalls
    every Video / Screen Recording start for 5.006s before returning NULL.
    Renaming the checked property key (exact same length) makes getService() return
    NULL in 0 ms, matching libhdrsolutionhelper.so's property_get(..., "0") != '1' path.
    """
    old_prop = b"secmm.codecsolution.ready\x00"
    new_prop = b"secmm.codecsolution.off__\x00"
    assert len(old_prop) == len(new_prop)
    patched = 0
    for rel in ("lib/libcodecsolutionhelper_vendor.so", "lib64/libcodecsolutionhelper_vendor.so"):
        so = vendor_dir / rel
        if not so.exists():
            continue
        raw = so.read_bytes()
        if old_prop in raw:
            so.write_bytes(raw.replace(old_prop, new_prop))
            print(f"  [+] {rel}: disabled secmm.codecsolution.ready lookup (eliminates 5s encode stall)")
            patched += 1
        elif new_prop in raw:
            print(f"  [=] {rel}: secmm.codecsolution.ready already patched")
            patched += 1
        else:
            print(f"  [!] {rel}: secmm.codecsolution.ready string not found")
    if patched == 0:
        print("  [!] Note: no libcodecsolutionhelper_vendor.so patched")


def patch_native(work_dir: Path) -> None:
    system_dir = work_dir / "system"
    vendor_dir = work_dir / "vendor"
    print("=== Applying Native ELF Patches ===")
    patch_composer(vendor_dir)
    patch_iccc(vendor_dir)
    patch_sem_daemon(system_dir)
    patch_netd(system_dir)
    patch_surfaceflinger(system_dir)
    patch_libmeminfo(system_dir)
    patch_libstagefright(system_dir, vendor_dir)
    patch_codecsolution_helper(vendor_dir)
    patch_libgui(system_dir)
    patch_libprocessgroup_setup(system_dir)
    patch_netbpfload(system_dir)
    patch_netd_updatable(system_dir)
    patch_cameraserver(system_dir)
    patch_vold(system_dir)
    print("Native ELF patching complete.")


def main() -> int:
    ap = argparse.ArgumentParser(description="Patch Project-Leviathan native ELF binaries")
    ap.add_argument("--work-dir", type=Path, required=True, help="Staged work dir with system/ & vendor/")
    args = ap.parse_args()
    patch_native(args.work_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
