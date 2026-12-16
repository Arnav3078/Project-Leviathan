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
"""

from __future__ import annotations

import argparse
import re
import struct
import subprocess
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
        if f" {sym_name} " in rl or rl.rstrip().endswith(f" {sym_name}"):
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
    patch_libprocessgroup_setup(system_dir)
    print("Native ELF patching complete.")


def main() -> int:
    ap = argparse.ArgumentParser(description="Patch Project-Leviathan native ELF binaries")
    ap.add_argument("--work-dir", type=Path, required=True, help="Staged work dir with system/ & vendor/")
    args = ap.parse_args()
    patch_native(args.work_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
