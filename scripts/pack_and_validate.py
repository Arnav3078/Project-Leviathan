#!/usr/bin/env python3
"""Repack boot.img (LostPrime + DFE/EROFS ramdisk), pack EROFS super.img, validate & build TWRP ZIP."""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

SUPER_PARTITION_SIZE = 8053063680
SUPER_GROUP_NAME = "qti_dynamic_partitions"
SUPER_GROUP_SIZE = 8048869376
BOOT_PARTITION_SIZE = 67108864
DTBO_PARTITION_SIZE = 10485760
PART_CHUNK_BYTES = 1400 * 1024 * 1024  # 1.4 GiB chunks to avoid 4GiB ZIP32/busybox unzip limits


def _run(cmd: list[str], cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess:
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, cwd=cwd, check=check)


def _strip_fde_and_add_erofs_fstab(fstab_text: str) -> str:
    """Strip all FBE/encryption & AVB flags and prepend EROFS dynamic partition mounts."""
    txt = fstab_text
    for pat in (
        r",?fileencryption=[^,\s]+",
        r",?metadata_encryption=[^,\s]+",
        r",?keydirectory=[^,\s]+",
        r",?forceencrypt=[^,\s]+",
        r",?forcefde=[^,\s]+",
        r",?avb(?:=[^,\s]+)?",
        r",?avb_keys=[^,\s]+",
    ):
        txt = re.sub(pat, "", txt)
    txt = re.sub(r",{2,}", ",", txt)
    txt = re.sub(r",([ \t]*(?:\n|$))", r"\1", txt)

    lines = txt.splitlines()
    out_lines: list[str] = []
    added_erofs = False
    logical_mounts = ("system", "product", "vendor", "odm", "system_ext")
    for ln in lines:
        stripped = ln.strip()
        first_col = stripped.split()[0] if stripped and not stripped.startswith("#") else ""
        if first_col in logical_mounts:
            if not added_erofs:
                for part in ("system", "product", "vendor", "odm"):
                    out_lines.append(f"{part}\t/{part}\terofs\tro\twait,logical,first_stage_mount")
                added_erofs = True
            # Never emit duplicate ext4/f2fs logical lines (causes first_stage_init -EBUSY panic)
        else:
            out_lines.append(ln)
    return "\n".join(out_lines) + "\n"


def _patch_proca_kernel_if_present(kernel_raw: bytes) -> bytes:
    """Neutralize Samsung PROCA config in raw ARM64 kernel Image if present."""
    if len(kernel_raw) < 64:
        return kernel_raw
    buf = bytearray(kernel_raw)
    changed = False
    proca_hdr = buf[40:44]
    if proca_hdr not in (b"\x00\x00\x00\x00", b"\xef\xec\xef\xec"):
        buf[40:44] = b"\xef\xec\xef\xec"
        changed = True
    if b"proca_config\x00" in buf:
        buf = bytearray(bytes(buf).replace(b"proca_config\x00", b"fuck_u_sammy\x00"))
        changed = True
    if changed:
        print("  [+] Neutralized PROCA header/string in kernel Image")
    return bytes(buf)


def repack_boot_img(
    firmware_bins: Path,
    kernel_dir: Path,
    out_dir: Path,
    tmp_dir: Path,
) -> tuple[Path, Path | None]:
    """Repack M51 boot.img with LostPrime KSU Image + DFE/EROFS ramdisk + SEANDROIDENFORCE."""
    print("=== Repacking boot.img (LostPrime + DFE/EROFS ramdisk) ===")
    stock_boot = firmware_bins / "boot.img"
    if not stock_boot.exists():
        raise FileNotFoundError(f"Stock M51 boot.img missing: {stock_boot}")

    unpack_dir = tmp_dir / "boot_unpack"
    shutil.rmtree(unpack_dir, ignore_errors=True)
    unpack_dir.mkdir(parents=True, exist_ok=True)

    res = subprocess.run(
        ["unpack_bootimg", "--boot_img", str(stock_boot), "--out", str(unpack_dir), "--format", "mkbootimg"],
        capture_output=True,
        text=True,
        check=True,
    )
    mkargs = shlex.split(res.stdout.strip())

    # 1. Repack stock ramdisk with DFE + EROFS fstab
    ramdisk_in = unpack_dir / "ramdisk"
    ramdisk_ext = unpack_dir / "ramdisk_ext"
    ramdisk_ext.mkdir(parents=True, exist_ok=True)

    subprocess.run(
        f"gzip -dc '{ramdisk_in}' | cpio -idmu --quiet",
        shell=True,
        cwd=ramdisk_ext,
        check=True,
    )
    patched_fstabs = 0
    for fstab in sorted(ramdisk_ext.glob("fstab*")):
        if fstab.is_file():
            fstab.write_text(_strip_fde_and_add_erofs_fstab(fstab.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
            patched_fstabs += 1
    if patched_fstabs == 0:
        raise RuntimeError("No fstab found inside stock boot ramdisk")

    new_ramdisk = unpack_dir / "ramdisk.new"
    subprocess.run(
        f"find . | sort | cpio -o -H newc -R 0:0 --quiet | gzip -n -9 > '{new_ramdisk}'",
        shell=True,
        cwd=ramdisk_ext,
        check=True,
    )

    # 2. Match stock kernel compression format (gz vs raw) for LostPrime Image
    stock_kernel_head = (unpack_dir / "kernel").read_bytes()[:4]
    stock_is_gz = stock_kernel_head[:2] == b"\x1f\x8b"
    stock_is_lz4 = stock_kernel_head == b"\x04\x22\x4d\x18"

    lp_imgs = [
        p
        for name in ("Image", "Image.gz", "Image.lz4", "zImage")
        for p in kernel_dir.rglob(name)
        if p.is_file()
    ]
    if not lp_imgs:
        raise FileNotFoundError(f"LostPrime kernel Image not found in {kernel_dir}")
    lp_img = lp_imgs[0]
    raw_bytes = lp_img.read_bytes()
    if raw_bytes[:2] == b"\x1f\x8b":
        raw_bytes = subprocess.check_output(["gzip", "-dc"], input=raw_bytes)
    elif raw_bytes[:4] == b"\x04\x22\x4d\x18":
        raw_bytes = subprocess.check_output(["lz4", "-d", "-c"], input=raw_bytes)

    raw_bytes = _patch_proca_kernel_if_present(raw_bytes)
    final_kernel = unpack_dir / "kernel.new"
    if stock_is_gz:
        final_kernel.write_bytes(subprocess.check_output(["gzip", "-n", "-9", "-c"], input=raw_bytes))
    elif stock_is_lz4:
        final_kernel.write_bytes(subprocess.check_output(["lz4", "-9", "-c"], input=raw_bytes))
    else:
        final_kernel.write_bytes(raw_bytes)

    # 3. Prefer LostPrime dtb & dtbo if supplied
    lp_dtb = next((p for p in kernel_dir.rglob("dtb") if p.is_file()), None)
    final_dtb = lp_dtb if lp_dtb is not None else (unpack_dir / "dtb")

    # Patch mkargs paths
    for i, tok in enumerate(mkargs):
        if tok == "--kernel" and i + 1 < len(mkargs):
            mkargs[i + 1] = str(final_kernel)
        elif tok == "--ramdisk" and i + 1 < len(mkargs):
            mkargs[i + 1] = str(new_ramdisk)
        elif tok == "--dtb" and i + 1 < len(mkargs) and final_dtb.exists():
            mkargs[i + 1] = str(final_dtb)

    out_boot = out_dir / "boot.img"
    out_boot.parent.mkdir(parents=True, exist_ok=True)
    _run(["mkbootimg", *mkargs, "-o", str(out_boot)])
    with out_boot.open("ab") as f:
        f.write(b"SEANDROIDENFORCE")

    b_size = out_boot.stat().st_size
    if b_size > BOOT_PARTITION_SIZE:
        raise RuntimeError(f"Repacked boot.img exceeds M51 limit: {b_size} > {BOOT_PARTITION_SIZE}")
    print(f"  [PASS] boot.img repacked -> {b_size} bytes (DFE ramdisk + LostPrime + SEANDROIDENFORCE)")

    lp_dtbo = next((p for p in kernel_dir.rglob("dtbo.img") if p.is_file()), None)
    stock_dtbo = firmware_bins / "dtbo.img"
    src_dtbo = lp_dtbo if lp_dtbo is not None else (stock_dtbo if stock_dtbo.exists() else None)
    out_dtbo: Path | None = None
    if src_dtbo is not None:
        out_dtbo = out_dir / "dtbo.img"
        shutil.copy2(src_dtbo, out_dtbo)
        if out_dtbo.stat().st_size > DTBO_PARTITION_SIZE:
            raise RuntimeError(f"dtbo.img exceeds M51 limit: {out_dtbo.stat().st_size} > {DTBO_PARTITION_SIZE}")

    return out_boot, out_dtbo


def build_combined_file_contexts(work_dir: Path, out_fc: Path) -> Path:
    """Combine partition SELinux file_contexts into one master context map for mkfs.erofs."""
    fc_sources = [
        work_dir / "system/system/etc/selinux/plat_file_contexts",
        work_dir / "system/system/system_ext/etc/selinux/system_ext_file_contexts",
        work_dir / "product/etc/selinux/product_file_contexts",
        work_dir / "vendor/etc/selinux/vendor_file_contexts",
        work_dir / "odm/etc/selinux/odm_file_contexts",
    ]
    lines: list[str] = []
    seen: set[str] = set()
    for src in fc_sources:
        if not src.exists():
            continue
        for ln in src.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = ln.strip()
            if not s or s.startswith("#"):
                continue
            # Normalize single-line whitespace for mkfs.erofs parser
            if s not in seen:
                seen.add(s)
                lines.append(s)
    out_fc.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return out_fc


def _apply_android_ownership_and_caps(
    part_dir: Path,
    part_name: str,
    meta_tsv: Path | None,
    use_sudo: bool,
) -> None:
    """Restore real Android UID/GID/mode/capabilities and default new files to root/shell (never host UID 1001)."""
    py_script = (
        "import os, shutil, subprocess, sys\n"
        "from pathlib import Path\n"
        "part_dir = Path(sys.argv[1])\n"
        "part_name = sys.argv[2]\n"
        "meta_path = Path(sys.argv[3]) if sys.argv[3] else None\n"
        "meta = {}\n"
        "if meta_path and meta_path.exists():\n"
        "    for ln in meta_path.read_text(encoding='utf-8').splitlines():\n"
        "        if not ln.strip(): continue\n"
        "        rel, uid, gid, mode, cap = ln.split('\\t')\n"
        "        meta[rel] = (int(uid), int(gid), int(mode, 8), cap)\n"
        "# 1. Reset everything to 0:0 first so zero host UIDs (e.g. 1001 runner) leak\n"
        "os.lchown(part_dir, 0, 0)\n"
        "for cur, dirs, files in os.walk(part_dir, followlinks=False):\n"
        "    cp = Path(cur)\n"
        "    for name in dirs + files:\n"
        "        fp = cp / name\n"
        "        os.lchown(fp, 0, 0)\n"
        "# 2. Restore original Android UID/GID/mode/caps from extracted firmware manifest\n"
        "restored = 0\n"
        "caps_set = 0\n"
        "for rel, (uid, gid, mode, cap) in meta.items():\n"
        "    fp = part_dir if rel == '.' else part_dir / rel\n"
        "    if not (fp.exists() or fp.is_symlink()):\n"
        "        continue\n"
        "    os.lchown(fp, uid, gid)\n"
        "    if not fp.is_symlink():\n"
        "        os.chmod(fp, mode)\n"
        "        if cap:\n"
        "            os.setxattr(fp, b'security.capability', bytes.fromhex(cap), follow_symlinks=False)\n"
        "            caps_set += 1\n"
        "    restored += 1\n"
        "# 3. Apply clean Android defaults for newly created/modified paths not in meta\n"
        "for cur, dirs, files in os.walk(part_dir, followlinks=False):\n"
        "    cp = Path(cur)\n"
        "    rel_dir = cp.relative_to(part_dir).as_posix()\n"
        "    is_bin_dir = any(seg in ('bin', 'xbin') for seg in rel_dir.split('/'))\n"
        "    for d in dirs:\n"
        "        dp = cp / d\n"
        "        rel = dp.relative_to(part_dir).as_posix()\n"
        "        if dp.is_symlink() or rel in meta:\n"
        "            continue\n"
        "        if d in ('bin', 'hw', 'xbin') and (is_bin_dir or d in ('bin', 'xbin')):\n"
        "            os.lchown(dp, 0, 2000)\n"
        "            os.chmod(dp, 0o751)\n"
        "        else:\n"
        "            os.lchown(dp, 0, 0)\n"
        "            os.chmod(dp, 0o755)\n"
        "    for fn in files:\n"
        "        fp = cp / fn\n"
        "        rel = fp.relative_to(part_dir).as_posix()\n"
        "        if fp.is_symlink():\n"
        "            continue\n"
        "        if fn == 'android.hardware.vibrator-service.m51' or (rel not in meta and is_bin_dir):\n"
        "            os.lchown(fp, 0, 2000)\n"
        "            os.chmod(fp, 0o755)\n"
        "        elif rel not in meta:\n"
        "            os.lchown(fp, 0, 0)\n"
        "            mode = os.lstat(fp).st_mode & 0o777\n"
        "            if fn in ('init', 'init.environ.rc') and part_name == 'system' and rel_dir == '.':\n"
        "                os.chmod(fp, 0o750)\n"
        "            elif mode & 0o111:\n"
        "                os.chmod(fp, 0o755)\n"
        "            else:\n"
        "                os.chmod(fp, 0o644)\n"
        "# 4. Ensure run-as / simpleperf_app_runner have cap_setuid,cap_setgid (0xc0) if present\n"
        "for bname in ('system/bin/run-as', 'system/bin/simpleperf_app_runner'):\n"
        "    bp = part_dir / bname\n"
        "    if bp.exists() and not bp.is_symlink():\n"
        "        try:\n"
        "            has_cap = bool(os.getxattr(bp, b'security.capability', follow_symlinks=False))\n"
        "        except OSError:\n"
        "            has_cap = False\n"
        "        if not has_cap and shutil.which('setcap'):\n"
        "            subprocess.run(['setcap', 'cap_setuid,cap_setgid+ep', str(bp)], check=True)\n"
        "print(f'  [+] {part_name}: restored {restored} fs_meta entries ({caps_set} xattr caps), 0:0 default')\n"
    )
    sudo_p = ["sudo"] if use_sudo else []
    _run(sudo_p + ["python3", "-c", py_script, str(part_dir), part_name, str(meta_tsv or "")])


def _validate_erofs_inline_bounds(img_path: Path) -> int:
    """Verify no EROFS inline symlink/dir/file crosses a block boundary (fatal on Linux 4.14)."""
    import struct

    with img_path.open("rb") as f:
        f.seek(1024)
        sb = f.read(128)
        magic = struct.unpack_from("<I", sb, 0)[0]
        if magic != 0xE0F5E1E2:
            raise RuntimeError(f"{img_path.name}: invalid EROFS superblock magic 0x{magic:08x}")
        blkszbits = sb[12]
        blksize = 1 << blkszbits
        root_nid = struct.unpack_from("<H", sb, 14)[0]
        meta_blkaddr = struct.unpack_from("<I", sb, 40)[0]
        meta_base = meta_blkaddr * blksize

        visited: set[int] = set()
        queue: list[tuple[int, str]] = [(root_nid, "/")]
        checked = 0
        violations: list[str] = []

        while queue:
            nid, path = queue.pop()
            if nid in visited:
                continue
            visited.add(nid)
            checked += 1

            inode_off = meta_base + nid * 32
            f.seek(inode_off)
            hdr = f.read(64)
            i_format, i_xattr_icount, i_mode = struct.unpack_from("<HHH", hdr, 0)
            version = i_format & 1
            datalayout = (i_format >> 1) & 0x7
            isize = 64 if version else 32
            xsize = 0 if i_xattr_icount == 0 else 12 + (i_xattr_icount - 1) * 4

            if version == 0:
                i_size = struct.unpack_from("<I", hdr, 8)[0]
                i_u = struct.unpack_from("<I", hdr, 16)[0]
            else:
                i_size = struct.unpack_from("<Q", hdr, 8)[0]
                i_u = struct.unpack_from("<I", hdr, 16)[0]

            tail = i_size % blksize
            if datalayout == 2 and tail > 0:
                blk_off = inode_off % blksize
                if blk_off + isize + xsize + tail > blksize:
                    violations.append(
                        f"{path} (nid={nid}, mode=0o{i_mode:o}, blk_off={blk_off}, isize={isize}, xsize={xsize}, tail={tail})"
                    )

            # Traverse uncompressed directories (FLAT_PLAIN=0 or FLAT_INLINE=2)
            if (i_mode & 0o170000) == 0o040000 and datalayout in (0, 2) and i_size > 0:
                dir_chunks: list[bytes] = []
                n_full = i_size // blksize if datalayout == 2 else (i_size + blksize - 1) // blksize
                for b in range(n_full):
                    f.seek((i_u + b) * blksize)
                    want = min(blksize, i_size - b * blksize)
                    dir_chunks.append(f.read(want))
                if datalayout == 2 and tail > 0:
                    f.seek(inode_off + isize + xsize)
                    dir_chunks.append(f.read(tail))

                for chunk in dir_chunks:
                    if len(chunk) < 12:
                        continue
                    _nid0, nameoff0, _ft0, _r0 = struct.unpack_from("<QHBB", chunk, 0)
                    count = nameoff0 // 12
                    if nameoff0 < 12 or nameoff0 > len(chunk):
                        raise RuntimeError(f"{img_path.name}: corrupt dirent header in {path} (nameoff0={nameoff0})")
                    for j in range(count):
                        cnid, noff, _ft, _res = struct.unpack_from("<QHBB", chunk, j * 12)
                        if j + 1 < count:
                            nend = struct.unpack_from("<H", chunk, (j + 1) * 12 + 8)[0]
                        else:
                            nend = len(chunk)
                        cname = chunk[noff:nend].split(b"\x00", 1)[0].decode("utf-8", "replace")
                        if cname in ("", ".", ".."):
                            continue
                        if cnid not in visited:
                            cpath = f"/{cname}" if path == "/" else f"{path}/{cname}"
                            queue.append((cnid, cpath))

        if violations:
            preview = "; ".join(violations[:5])
            raise RuntimeError(
                f"{img_path.name}: {len(violations)} EROFS inline inode(s) cross 4KB block boundary: {preview}"
            )
        return checked


def pack_erofs_and_super(work_dir: Path, out_dir: Path, tmp_dir: Path) -> tuple[dict[str, Path], Path]:
    """Pack {system,product,vendor,odm} into LZ4HC EROFS images and assemble raw super.img."""
    print("=== Packing EROFS Partitions & Dynamic super.img ===")
    fc_path = build_combined_file_contexts(work_dir, tmp_dir / "combined_file_contexts")
    part_dir_out = tmp_dir / "erofs_imgs"
    part_dir_out.mkdir(parents=True, exist_ok=True)

    use_sudo = os.geteuid() != 0 and shutil.which("sudo") is not None
    sudo_p = ["sudo"] if use_sudo else []

    part_imgs: dict[str, Path] = {}
    sizes: dict[str, int] = {}
    for pname in ("system", "product", "vendor", "odm"):
        src = work_dir / pname
        meta_tsv = work_dir / "fs_meta" / f"{pname}.tsv"
        _apply_android_ownership_and_caps(src, pname, meta_tsv if meta_tsv.exists() else None, use_sudo=use_sudo)
        img = part_dir_out / f"{pname}.img"
        mount_pt = "/" if pname == "system" else f"/{pname}"
        cmd = sudo_p + [
            "mkfs.erofs",
            "-zlz4hc,12",
            "-Enoinline_data",
            "-b", "4096",
            "-T", "1640995200",
            "--all-time",
            f"--mount-point={mount_pt}",
            f"--file-contexts={fc_path}",
            str(img),
            str(src),
        ]
        res = subprocess.run(cmd, text=True)
        if res.returncode != 0:
            # Older/newer syntax compatibility fallback
            cmd = [a for a in cmd]
            cmd[len(sudo_p) + 1] = "-zlz4hc,level=9"
            cmd[len(sudo_p) + 2] = "-E^inline_data"
            _run(cmd)
        if use_sudo:
            user = os.environ.get("USER", "runner")
            _run(["sudo", "chown", f"{user}:{user}", str(img)])
        inodes_ok = _validate_erofs_inline_bounds(img)
        print(f"  [PASS] {pname}.img EROFS inline boundary check passed ({inodes_ok} inodes)")
        part_imgs[pname] = img
        sizes[pname] = img.stat().st_size

    total_bytes = sum(sizes.values())
    print("Partition image sizes:")
    for pname, sz in sizes.items():
        print(f"  {pname:10s}: {sz:12,d} B ({sz / (1024**3):.3f} GiB)")
    print(f"  {'TOTAL':10s}: {total_bytes:12,d} B / {SUPER_GROUP_SIZE:12,d} B max ({total_bytes / SUPER_GROUP_SIZE * 100:.1f}%)")
    if total_bytes > SUPER_GROUP_SIZE:
        for sub in ("product/app", "product/priv-app", "system/system/app", "system/system/priv-app", "vendor/etc/saiv/image_understanding/db"):
            sd = work_dir / sub
            if sd.is_dir():
                rows = []
                for ch in sd.iterdir():
                    sz = sum(f.stat().st_size for f in ch.rglob("*") if f.is_file()) if ch.is_dir() else (ch.stat().st_size if ch.is_file() else 0)
                    rows.append((sz, ch.name))
                rows.sort(reverse=True)
                print(f"  [top {sub}] " + ", ".join(f"{n}={s/1048576:.1f}M" for s, n in rows[:8]))
        raise RuntimeError(
            f"Dynamic partition images exceed M51 super group budget by {total_bytes - SUPER_GROUP_SIZE:,d} bytes!"
        )

    out_super = out_dir / "super.img"
    lpmake_cmd = [
        "lpmake",
        "--metadata-size", "65536",
        "--super-name", "super",
        "--metadata-slots", "2",
        "--device", f"super:{SUPER_PARTITION_SIZE}",
        "--group", f"{SUPER_GROUP_NAME}:{SUPER_GROUP_SIZE}",
    ]
    for pname in ("system", "product", "vendor", "odm"):
        sz = sizes[pname]
        lpmake_cmd += [
            "--partition", f"{pname}:readonly:{sz}:{SUPER_GROUP_NAME}",
            "--image", f"{pname}={part_imgs[pname]}",
        ]
    lpmake_cmd += ["--output", str(out_super)]
    _run(lpmake_cmd)
    print(f"  [PASS] super.img built -> {out_super.stat().st_size:,d} bytes")
    return part_imgs, out_super


def validate_pre_pack(work_dir: Path) -> None:
    """Validate staged work_dir contents before root ownership/0600 permissions are applied."""
    print("=== Running Pre-Pack Workdir Validation Suite ===")

    # 1. XML well-formedness across modified/key configs
    xml_targets = [
        work_dir / "system/system/etc/floating_feature.xml",
        work_dir / "vendor/etc/floating_feature.xml",
        work_dir / "system/system/cameradata/camera-feature.xml",
        work_dir / "vendor/etc/vintf/manifest.xml",
        work_dir / "system/system/etc/vintf/compatibility_matrix.device.xml",
        work_dir / "system/system/system_ext/etc/vintf/manifest.xml",
    ] + list((work_dir / "vendor/etc/vintf/manifest").glob("*.xml")) \
      + list((work_dir / "vendor/etc").glob("media_codecs*.xml")) \
      + list((work_dir / "vendor/etc").glob("mixer_paths*.xml"))
    xml_count = 0
    for xf in xml_targets:
        if xf.exists():
            ET.parse(xf)
            xml_count += 1
    print(f"  [PASS] Validated {xml_count} XML files")

    # 1b. Android 17 SELinuxMMAC validation across all *_mac_permissions.xml
    for mp_xml in (
        work_dir / "system/system/etc/selinux/plat_mac_permissions.xml",
        work_dir / "system/system/system_ext/etc/selinux/system_ext_mac_permissions.xml",
        work_dir / "product/etc/selinux/product_mac_permissions.xml",
        work_dir / "vendor/etc/selinux/vendor_mac_permissions.xml",
        work_dir / "odm/etc/selinux/odm_mac_permissions.xml",
    ):
        if not mp_xml.exists():
            continue
        mp_root = ET.parse(mp_xml).getroot()
        for idx, signer in enumerate(mp_root.findall("signer")):
            if signer.find("package") is not None:
                raise RuntimeError(f"Android 17 SELinuxMMAC violation: <package> tag in {mp_xml} signer #{idx}")
            if signer.find("seinfo") is None or (not signer.attrib.get("signature") and signer.find("cert") is None):
                raise RuntimeError(f"Invalid MMAC <signer> #{idx} (missing cert or <seinfo>) in {mp_xml}")
    plat_mac = work_dir / "system/system/etc/selinux/plat_mac_permissions.xml"
    plat_cert = work_dir.parent / "keys/platform.x509.pem"
    if plat_mac.exists() and plat_cert.exists():
        import base64 as _b64
        b64 = "".join(ln.strip() for ln in plat_cert.read_text(encoding="utf-8").splitlines() if "CERTIFICATE" not in ln)
        cert_hex = _b64.b64decode(b64).hex()
        if cert_hex not in plat_mac.read_text(encoding="utf-8"):
            raise RuntimeError("plat_mac_permissions.xml does not contain Leviathan platform.x509.pem cert")
    elif plat_mac.exists() and not plat_cert.exists():
        print("  [WARN] platform.x509.pem not found alongside work_dir; skipped cert match check")
    print("  [PASS] Android 17 SELinuxMMAC mac_permissions.xml + platform cert verified")

    # 2. DFE check (no encryption flags in vendor fstab*)
    enc_tokens = ("fileencryption=", "metadata_encryption=", "forceencrypt=", "forcefde=")
    for fstab in (work_dir / "vendor/etc").glob("fstab*"):
        if not fstab.is_file():
            continue
        txt = fstab.read_text(encoding="utf-8")
        for tok in enc_tokens:
            if tok in txt:
                raise RuntimeError(f"DFE violation: {tok} still present in {fstab}")
    fdef = (work_dir / "vendor/etc/fstab.default").read_text(encoding="utf-8")
    for p in ("system", "product", "vendor", "odm"):
        if f"{p}\t/{p}\terofs" not in fdef:
            raise RuntimeError(f"Missing EROFS fstab entry for /{p} in vendor/etc/fstab.default")
        cnt = sum(
            1
            for ln in fdef.splitlines()
            if ln.strip() and not ln.strip().startswith("#") and ln.strip().split()[0] == p
        )
        if cnt != 1:
            raise RuntimeError(f"Expected 1 fstab.default entry for {p}, found {cnt} (duplicate mount_point causes -EBUSY)")
    print("  [PASS] Always-Decrypted (DFE) + deduplicated EROFS fstab verified")

    # 2b. Verify no duplicate property/service/hwservice contexts across partitions
    for ctx_group, paths in (
        ("property_contexts", [
            work_dir / "system/system/etc/selinux/plat_property_contexts",
            work_dir / "system/system/system_ext/etc/selinux/system_ext_property_contexts",
            work_dir / "product/etc/selinux/product_property_contexts",
            work_dir / "vendor/etc/selinux/vendor_property_contexts",
            work_dir / "odm/etc/selinux/odm_property_contexts",
        ]),
        ("service_contexts", [
            work_dir / "system/system/etc/selinux/plat_service_contexts",
            work_dir / "system/system/system_ext/etc/selinux/system_ext_service_contexts",
            work_dir / "product/etc/selinux/product_service_contexts",
            work_dir / "vendor/etc/selinux/vendor_service_contexts",
            work_dir / "odm/etc/selinux/odm_service_contexts",
        ]),
        ("hwservice_contexts", [
            work_dir / "system/system/etc/selinux/plat_hwservice_contexts",
            work_dir / "system/system/system_ext/etc/selinux/system_ext_hwservice_contexts",
            work_dir / "product/etc/selinux/product_hwservice_contexts",
            work_dir / "vendor/etc/selinux/vendor_hwservice_contexts",
            work_dir / "odm/etc/selinux/odm_hwservice_contexts",
        ]),
    ):
        seen_ctx: set[tuple[str, bool]] = set()
        for cp in paths:
            if not cp.exists():
                continue
            for ln in cp.read_text(encoding="utf-8", errors="ignore").splitlines():
                st = ln.strip()
                if not st or st.startswith("#"):
                    continue
                toks = st.split()
                k = (toks[0], "exact" in toks) if ctx_group == "property_contexts" else (toks[0], False)
                if k in seen_ctx:
                    raise RuntimeError(f"Duplicate {ctx_group} key {toks[0]!r} in {cp}")
                seen_ctx.add(k)
    print("  [PASS] Zero duplicate property/service/hwservice contexts across partitions")

    # 3. Vibrator shim, 32-bit linker/ld.config32, and zygote64 props
    vib_bin = work_dir / "vendor/bin/hw/android.hardware.vibrator-service.m51"
    if not vib_bin.exists():
        raise FileNotFoundError("M51 AIDL Vibrator shim missing")
    linker32 = work_dir / "system/system/bin/linker"
    ldcfg32 = work_dir / "system/system/etc/ld.config32.txt"
    if not linker32.exists() or not ldcfg32.exists():
        raise FileNotFoundError("32-bit linker or /system/etc/ld.config32.txt missing for M51 32-bit vendor HALs")
    if b"/linkerconfig/ld.config.txt\x00" in linker32.read_bytes():
        raise RuntimeError("32-bit /system/bin/linker still references /linkerconfig/ld.config.txt")
    vdef = (work_dir / "vendor/default.prop").read_text(encoding="utf-8", errors="ignore")
    if "ro.zygote=zygote64\n" not in vdef and not vdef.endswith("ro.zygote=zygote64"):
        raise RuntimeError("vendor/default.prop missing ro.zygote=zygote64 (init.zygote64_32.rc does not exist on S26U)")
    if "ro.vendor.product.cpu.abilist32=\n" not in vdef:
        raise RuntimeError("vendor/default.prop missing cleared ro.vendor.product.cpu.abilist32=")
    print("  [PASS] 32-bit linker/ld.config32.txt, zygote64, and AIDL vibrator shim verified")

    # 4. netbpfload, libnetd_updatabl_.so & vold M51 compatibility checks
    bpf_bin = work_dir / "system/system/bin/netbpfload"
    bpf_rc = work_dir / "system/system/etc/init/netbpfload.rc"
    plat_fc = work_dir / "system/system/etc/selinux/plat_file_contexts"
    netd_bin = work_dir / "system/system/bin/netd"
    netd_upd_so = work_dir / "system/system/lib64/libnetd_updatabl_.so"
    if not bpf_bin.exists():
        raise FileNotFoundError("Patched /system/bin/netbpfload missing")
    if not netd_upd_so.exists() or netd_upd_so.stat().st_size == 0:
        raise FileNotFoundError("Patched /system/lib64/libnetd_updatabl_.so missing")
    netd_raw = netd_bin.read_bytes()
    if b"libnetd_updatabl_.so\x00" not in netd_raw or b"libnetd_updatable.so\x00" in netd_raw:
        raise RuntimeError("/system/bin/netd not bound to patched /system/lib64/libnetd_updatabl_.so")
    rc_txt = bpf_rc.read_text(encoding="utf-8", errors="ignore")
    if (
        not rc_txt.startswith("# 2026 ")
        or "exec_start bpfloader_m51" not in rc_txt
        or "service bpfloader_m51 /system/bin/netbpfload" not in rc_txt
    ):
        raise RuntimeError("system/etc/init/netbpfload.rc missing M51 bpfloader_m51 wiring or version header")
    if "/system/bin/netbpfload" not in plat_fc.read_text(encoding="utf-8", errors="ignore"):
        raise RuntimeError("plat_file_contexts missing /system/bin/netbpfload u:object_r:bpfloader_exec:s0")
    print("  [PASS] M51 netbpfload, libnetd_updatabl_.so, netbpfload.rc, and SELinux context verified")


def validate_all(work_dir: Path, boot_img: Path, sizes: dict[str, int]) -> None:
    """Run post-pack validation checks: ownership, boot.img header/ramdisk, super budget."""
    print("=== Running Post-Pack Validation Suite ===")
    vib_bin = work_dir / "vendor/bin/hw/android.hardware.vibrator-service.m51"
    init_bin = work_dir / "system/system/bin/init"
    if init_bin.exists() and os.lstat(init_bin).st_uid != 0:
        raise RuntimeError(f"Invalid init UID {os.lstat(init_bin).st_uid} (expected 0)")
    if os.lstat(vib_bin).st_uid != 0:
        raise RuntimeError(f"Invalid vibrator HAL UID {os.lstat(vib_bin).st_uid} (expected 0)")
    braw = boot_img.read_bytes()
    if not braw.startswith(b"ANDROID!") or not braw.endswith(b"SEANDROIDENFORCE"):
        raise RuntimeError("Invalid boot.img ANDROID! header or SEANDROIDENFORCE trailer")
    with tempfile.TemporaryDirectory() as bt_tmp:
        _run(["unpack_bootimg", "--boot_img", str(boot_img), "--out", bt_tmp])
        rd = Path(bt_tmp) / "ramdisk"
        rd_ext = Path(bt_tmp) / "rd"
        rd_ext.mkdir()
        cpio_list = subprocess.check_output(f"gzip -dc < '{rd}' | cpio -itvn", shell=True, text=True)
        for line in cpio_list.splitlines():
            cols = line.split()
            if len(cols) >= 4 and (cols[2] != "0" or cols[3] != "0"):
                raise RuntimeError(f"Non-root UID/GID leaked into boot ramdisk: {line}")
        subprocess.run(f"gzip -dc < '{rd}' | cpio -idmu --quiet", shell=True, cwd=rd_ext, check=True)
        for rf in rd_ext.glob("fstab*"):
            rtxt = rf.read_text(encoding="utf-8")
            for p in ("system", "product", "vendor", "odm"):
                cnt = sum(1 for ln in rtxt.splitlines() if ln.strip() and not ln.strip().startswith("#") and ln.strip().split()[0] == p)
                if cnt != 1:
                    raise RuntimeError(f"Boot ramdisk {rf.name} has {cnt} entries for {p} (expected 1)")
    print("  [PASS] boot.img ramdisk (0:0 UIDs + single EROFS fstab) & AIDL vibrator HAL verified")

    # 4. Super budget
    tot = sum(sizes.values())
    if tot > SUPER_GROUP_SIZE:
        raise RuntimeError(f"Super group size exceeded: {tot} > {SUPER_GROUP_SIZE}")
    print(f"  [PASS] Dynamic partition total {tot:,d} <= {SUPER_GROUP_SIZE:,d} bytes")


def create_twrp_zip(
    firmware_bins: Path,
    boot_img: Path,
    dtbo_img: Path | None,
    super_img: Path,
    out_zip: Path,
    tmp_dir: Path,
) -> Path:
    """Create flashable TWRP recovery ZIP containing split gzipped super, boot, dtbo & M51 BL/CP bins."""
    print(f"=== Creating Flashable TWRP ZIP: {out_zip.name} ===")
    gz_super = tmp_dir / "super.img.gz"
    _run(["bash", "-c", f"gzip -1 -c '{super_img}' > '{gz_super}'"])

    chunks: list[Path] = []
    with gz_super.open("rb") as fin:
        idx = 0
        while True:
            buf = fin.read(PART_CHUNK_BYTES)
            if not buf:
                break
            cpath = tmp_dir / f"super.img.gz.part{idx:02d}"
            cpath.write_bytes(buf)
            chunks.append(cpath)
            idx += 1
    gz_super.unlink(missing_ok=True)
    print(f"  Split gzipped super.img into {len(chunks)} chunks")

    # M51 bootloader/modem/optics/prism targets (matching stock SM-M515F partition table)
    fw_map = {
        "modem.bin": "/dev/block/by-name/modem",
        "vbmeta.img": "/dev/block/by-name/vbmeta",
        "abl.elf": "/dev/block/by-name/abl",
        "aop.mbn": "/dev/block/by-name/aop",
        "apdp.mbn": "/dev/block/by-name/apdp",
        "bksecapp.mbn": "/dev/block/by-name/bksecapp",
        "cmnlib.mbn": "/dev/block/by-name/cmnlib",
        "cmnlib64.mbn": "/dev/block/by-name/cmnlib64",
        "devcfg.mbn": "/dev/block/by-name/devcfg",
        "dspso.bin": "/dev/block/by-name/dsp",
        "hyp.mbn": "/dev/block/by-name/hyp",
        "keymaster64.mbn": "/dev/block/by-name/keymaster",
        "msadp.mbn": "/dev/block/by-name/msadp",
        "optics.img": "/dev/block/by-name/optics",
        "prism.img": "/dev/block/by-name/prism",
        "qupv3fw.elf": "/dev/block/by-name/qupfw",
        "sec.elf": "/dev/block/by-name/secdata",
        "storsec.mbn": "/dev/block/by-name/storsec",
        "tz.mbn": "/dev/block/by-name/tz",
        "uefi_sec.mbn": "/dev/block/by-name/uefisecapp",
        "vaultkeeper.mbn": "/dev/block/by-name/vk",
        "xbl.elf": "/dev/block/by-name/xbl",
        "xbl_config.elf": "/dev/block/by-name/xbl_config",
        "NON-HLOS.bin": "/dev/block/by-name/apnhlos",
    }

    bundled_fw = [f for f in fw_map if (firmware_bins / f).exists()]
    fw_lines = "\n".join(
        f'if [ -e "{fw_map[f]}" ]; then ui_print "Flashing {f}..."; unzip -p "$ZIPFILE" "firmware/{f}" > "{fw_map[f]}"; fi'
        for f in bundled_fw
    )
    chunk_expr = " ".join(f'"super/{c.name}"' for c in chunks)

    update_binary = f"""#!/sbin/sh
# Project-Leviathan TWRP / OrangeFox Installer for Galaxy M51 (SM-M515F)
OUTFD="$2"
ZIPFILE="$3"

ui_print() {{
    echo "ui_print $1" > "/proc/self/fd/$OUTFD"
    echo "ui_print" > "/proc/self/fd/$OUTFD"
}}

ui_print "========================================"
ui_print " Project-Leviathan - One UI 9.5 (A17)"
ui_print " Device: Samsung Galaxy M51 (SM-M515F)"
ui_print " Mode  : Always Decrypted (DFE) EROFS"
ui_print "========================================"

BL_PROP="$(getprop ro.boot.bootloader)"
case "$BL_PROP" in
    *M515F*|*m51*) ;;
    "") ;;
    *) ui_print "! Warning: unexpected bootloader $BL_PROP" ;;
esac

ui_print "Flashing super dynamic partitions (system/product/vendor/odm)..."
(
    for entry in {chunk_expr}; do
        unzip -p "$ZIPFILE" "$entry" || exit 1
    done
) | gzip -dc | dd of=/dev/block/by-name/super bs=4194304 || {{
    ui_print "! Failed writing super partition"
    exit 1
}}

ui_print "Flashing LostPrime KSU boot.img..."
unzip -p "$ZIPFILE" "boot.img" > /dev/block/by-name/boot || exit 1
{"ui_print 'Flashing dtbo.img...'; unzip -p \"$ZIPFILE\" 'dtbo.img' > /dev/block/by-name/dtbo || exit 1" if dtbo_img else ""}

ui_print "Flashing SM-M515F firmware images..."
{fw_lines}

ui_print "Cleaning stale KnoxGuard / dalvik / rescue caches..."
rm -rf /data/data/com.samsung.android.kgclient /data/user/0/com.samsung.android.kgclient /data/user_de/0/com.samsung.android.kgclient
rm -rf /data/system/users/0/kg /data/system/kg /data/dalvik-cache /data/system/package_cache /metadata/bootstat
rm -f /data/property/persistent_properties /data/log/power_off_reset_reason.txt /data/log/prev_dump.log

ui_print "========================================"
ui_print " Project-Leviathan flash complete!"
ui_print " Wipe Data / Format Data if coming from"
ui_print " encrypted stock or another ROM."
ui_print "========================================"
exit 0
"""

    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
        # Scripts + boot/dtbo
        zinfo = zipfile.ZipInfo("META-INF/com/google/android/update-binary")
        zinfo.external_attr = 0o755 << 16
        zf.writestr(zinfo, update_binary.encode("utf-8"))
        zf.writestr("META-INF/com/google/android/updater-script", "# Dummy updater-script (handled by update-binary)\n")
        zf.write(boot_img, "boot.img", compress_type=zipfile.ZIP_DEFLATED)
        if dtbo_img is not None:
            zf.write(dtbo_img, "dtbo.img", compress_type=zipfile.ZIP_DEFLATED)
        # Pre-compressed super chunks stored without re-compressing
        for c in chunks:
            zf.write(c, f"super/{c.name}", compress_type=zipfile.ZIP_STORED)
            c.unlink(missing_ok=True)
        for f in bundled_fw:
            zf.write(firmware_bins / f, f"firmware/{f}", compress_type=zipfile.ZIP_DEFLATED)

    print(f"  [PASS] TWRP ROM ZIP built -> {out_zip} ({out_zip.stat().st_size / (1024**3):.2f} GiB)")
    return out_zip


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate, pack EROFS+super+boot and create TWRP ZIP")
    ap.add_argument("--layout", type=Path, required=True)
    ap.add_argument("--work-dir", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--tmp-dir", type=Path, required=True)
    ap.add_argument("--zip-name", default="Project-Leviathan-OneUI9.5-SM-M515F.zip")
    args = ap.parse_args()

    layout = json.loads(args.layout.read_text(encoding="utf-8"))
    fw_bins = Path(layout["m51"]["firmware_bins"])
    kernel_dir = Path(layout["kernel_dir"])

    args.out_dir.mkdir(parents=True, exist_ok=True)
    args.tmp_dir.mkdir(parents=True, exist_ok=True)

    validate_pre_pack(args.work_dir)
    boot_img, dtbo_img = repack_boot_img(fw_bins, kernel_dir, args.out_dir, args.tmp_dir)
    part_imgs, super_img = pack_erofs_and_super(args.work_dir, args.out_dir, args.tmp_dir)
    sizes = {k: v.stat().st_size for k, v in part_imgs.items()}
    validate_all(args.work_dir, boot_img, sizes)

    # Free uncompressed raw partition imgs before chunking & zipping super.img
    for p in part_imgs.values():
        p.unlink(missing_ok=True)

    out_zip = args.out_dir / args.zip_name
    create_twrp_zip(fw_bins, boot_img, dtbo_img, super_img, out_zip, args.tmp_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
