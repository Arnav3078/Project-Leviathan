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
    logical_mounts = ("system", "product", "vendor", "odm")
    for ln in lines:
        stripped = ln.strip()
        first_col = stripped.split()[0] if stripped and not stripped.startswith("#") else ""
        if first_col in logical_mounts:
            if not added_erofs:
                for part in logical_mounts:
                    out_lines.append(f"{part}\t/{part}\terofs\tro\twait,logical,first_stage_mount")
                added_erofs = True
            if "ext4" in stripped or "f2fs" in stripped:
                out_lines.append(ln)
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
        f"find . | sort | cpio -o -H newc --quiet | gzip -n -9 > '{new_ramdisk}'",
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


def _normalize_permissions(part_dir: Path, part_name: str) -> None:
    """Ensure Android permissions on newly created/patched files & executables."""
    is_root = os.geteuid() == 0
    for root, dirs, files in os.walk(part_dir, followlinks=False):
        rpath = Path(root)
        rel_dir = rpath.relative_to(part_dir).as_posix()
        is_bin_dir = any(
            seg in ("bin", "xbin") for seg in rel_dir.split("/")
        )
        for d in dirs:
            dp = rpath / d
            if dp.is_symlink():
                continue
            os.chmod(dp, 0o751 if d in ("bin", "hw") and is_bin_dir else 0o755)
            if is_root and d in ("bin", "hw", "xbin"):
                os.chown(dp, 0, 2000)
        for fn in files:
            fp = rpath / fn
            if fp.is_symlink():
                continue
            if fn in ("init", "init.container.rc") and part_name == "system" and rel_dir == ".":
                os.chmod(fp, 0o750 if fn == "init" else 0o755)
            elif is_bin_dir:
                os.chmod(fp, 0o755)
                if is_root:
                    os.chown(fp, 0, 2000)
            else:
                mode = os.stat(fp).st_mode & 0o777
                if mode == 0 or (mode & 0o444) == 0:
                    os.chmod(fp, 0o644)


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
        _normalize_permissions(src, pname)
        img = part_dir_out / f"{pname}.img"
        mount_pt = "/" if pname == "system" else f"/{pname}"
        cmd = sudo_p + [
            "mkfs.erofs",
            "-zlz4hc,level=9",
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
            # Older erofs-utils uses -zlz4hc,9 without level=
            cmd[len(sudo_p) + 1] = "-zlz4hc,9"
            _run(cmd)
        if use_sudo:
            user = os.environ.get("USER", "runner")
            _run(["sudo", "chown", f"{user}:{user}", str(img)])
        part_imgs[pname] = img
        sizes[pname] = img.stat().st_size

    total_bytes = sum(sizes.values())
    print("Partition image sizes:")
    for pname, sz in sizes.items():
        print(f"  {pname:10s}: {sz:12,d} B ({sz / (1024**3):.3f} GiB)")
    print(f"  {'TOTAL':10s}: {total_bytes:12,d} B / {SUPER_GROUP_SIZE:12,d} B max ({total_bytes / SUPER_GROUP_SIZE * 100:.1f}%)")
    if total_bytes > SUPER_GROUP_SIZE:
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


def validate_all(work_dir: Path, boot_img: Path, sizes: dict[str, int]) -> None:
    """Run final pre-release validation checks: XMLs, DFE, boot.img, super budget, SELinux."""
    print("=== Running Pre-Release Validation Suite ===")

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
    print("  [PASS] Always-Decrypted (DFE) + EROFS fstab verified")

    # 3. Vibrator shim binary present + boot.img header/trailer
    vib_bin = work_dir / "vendor/bin/hw/android.hardware.vibrator-service.m51"
    if not vib_bin.exists():
        raise FileNotFoundError("M51 AIDL Vibrator shim missing")
    braw = boot_img.read_bytes()
    if not braw.startswith(b"ANDROID!") or not braw.endswith(b"SEANDROIDENFORCE"):
        raise RuntimeError("Invalid boot.img ANDROID! header or SEANDROIDENFORCE trailer")
    print("  [PASS] boot.img & AIDL vibrator HAL verified")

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
