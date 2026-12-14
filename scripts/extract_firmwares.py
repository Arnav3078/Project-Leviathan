#!/usr/bin/env python3
"""Extract S26U Beta 2, M51 Stock, and LostPrime kernel cleanly (only 2 firmwares)."""

from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path


def run(cmd: list[str], cwd: Path | None = None) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=cwd, check=True)


def extract_tar_members(tar_path: Path, dest: Path, wanted: list[str] | None = None) -> list[Path]:
    dest.mkdir(parents=True, exist_ok=True)
    extracted = []
    with tarfile.open(tar_path, "r:*") as tf:
        for member in tf.getmembers():
            if wanted is not None and member.name not in wanted:
                continue
            tf.extract(member, dest)
            extracted.append(dest / member.name)
    return extracted


def decompress_lz4_dir(directory: Path) -> None:
    for lz4_file in sorted(directory.glob("*.lz4")):
        out = lz4_file.with_suffix("")
        run(["lz4", "-d", "-f", "--rm", str(lz4_file), str(out)])


def ensure_raw_image(img_path: Path) -> None:
    with img_path.open("rb") as f:
        magic = f.read(4)
    if magic == b"\x3a\xff\x26\xed":
        raw_tmp = img_path.with_suffix(".raw.tmp")
        run(["simg2img", str(img_path), str(raw_tmp)])
        os.replace(raw_tmp, img_path)


def extract_super_partitions(ap_tar: Path, work_dir: Path) -> dict[str, Path]:
    img_dir = work_dir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    extract_tar_members(ap_tar, img_dir, ["super.img.lz4"])
    decompress_lz4_dir(img_dir)
    super_img = img_dir / "super.img"
    if not super_img.exists():
        raise FileNotFoundError(f"super.img missing after extracting {ap_tar}")
    ensure_raw_image(super_img)
    parts_dir = work_dir / "parts"
    parts_dir.mkdir(parents=True, exist_ok=True)
    run(["lpunpack", str(super_img), str(parts_dir)])
    super_img.unlink(missing_ok=True)
    return {p.stem: p for p in sorted(parts_dir.glob("*.img"))}


def extract_erofs(img_path: Path, out_dir: Path) -> None:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    run(["fsck.erofs", f"--extract={out_dir}", "--xattrs", "--preserve", str(img_path)])


def extract_ext4_or_erofs(img_path: Path, out_dir: Path) -> None:
    ft = subprocess.check_output(["file", str(img_path)], text=True)
    if "EROFS" in ft:
        extract_erofs(img_path, out_dir)
        return
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    # Try debugfs or mount -o loop,ro (CI has sudo on ubuntu-latest)
    if os.geteuid() == 0 or shutil.which("sudo"):
        mp = out_dir.parent / f".mnt_{out_dir.name}"
        mp.mkdir(parents=True, exist_ok=True)
        sudo_prefix = [] if os.geteuid() == 0 else ["sudo"]
        try:
            run(sudo_prefix + ["mount", "-o", "loop,ro", str(img_path), str(mp)])
            run(sudo_prefix + ["cp", "-a", f"{mp}/.", str(out_dir)])
            if sudo_prefix:
                user = os.environ.get("USER", "runner")
                run(["sudo", "chown", "-R", f"{user}:{user}", str(out_dir)])
        finally:
            subprocess.run(sudo_prefix + ["umount", str(mp)], check=False)
            shutil.rmtree(mp, ignore_errors=True)
    else:
        run(["debugfs", "-R", f"rdump / {out_dir}", str(img_path)])


def extract_s26u(s26u_zip: Path, out_root: Path) -> dict[str, Path]:
    s26_dir = out_root / "s26u"
    s26_dir.mkdir(parents=True, exist_ok=True)
    tar_dir = s26_dir / "tars"
    with zipfile.ZipFile(s26u_zip) as zf:
        ap_names = [n for n in zf.namelist() if Path(n).name.startswith("AP_")]
        if not ap_names:
            raise RuntimeError(f"AP tar not found in {s26u_zip}")
        ap_member = ap_names[0]
        ap_path = tar_dir / Path(ap_member).name
        if not ap_path.exists():
            tar_dir.mkdir(parents=True, exist_ok=True)
            with zf.open(ap_member) as src, ap_path.open("wb") as dst:
                shutil.copyfileobj(src, dst, 8 * 1024 * 1024)

    parts = extract_super_partitions(ap_path, s26_dir)
    ap_path.unlink(missing_ok=True)
    fs_out = {}
    for pname in ["system_a", "product_a", "system_ext_a"]:
        if pname not in parts:
            raise RuntimeError(f"Missing {pname} in S26U super")
        short = pname[:-2]
        dest = s26_dir / short
        extract_erofs(parts[pname], dest)
        parts[pname].unlink(missing_ok=True)
        fs_out[short] = dest

    if "vendor_a" in parts:
        v_tmp = s26_dir / "_vendor_tmp"
        extract_erofs(parts["vendor_a"], v_tmp)
        parts["vendor_a"].unlink(missing_ok=True)
        v_keep = s26_dir / "vendor_blobs"
        if v_keep.exists():
            shutil.rmtree(v_keep)
        v_keep.mkdir(parents=True, exist_ok=True)
        keep_rel = [
            "bin/hw/vendor.samsung.hardware.vibrator-service",
            "etc/init/vendor.samsung.hardware.vibrator-default.rc",
            "etc/vintf/manifest/vendor.samsung.hardware.vibrator-default.xml",
            "lib64/libawlcc.so",
            "lib64/android.hardware.vibrator-V3-ndk.so",
            "lib64/vendor.samsung.hardware.vibrator-V5-ndk.so",
            "etc/midas",
            "etc/saiv",
            "etc/singletake",
            "saiv",
        ]
        for rel in keep_rel:
            src_p = v_tmp / rel
            if src_p.exists():
                dst_p = v_keep / rel
                dst_p.parent.mkdir(parents=True, exist_ok=True)
                if src_p.is_dir():
                    shutil.copytree(src_p, dst_p, symlinks=True, dirs_exist_ok=True)
                else:
                    shutil.copy2(src_p, dst_p)
        shutil.rmtree(v_tmp, ignore_errors=True)
        fs_out["vendor_blobs"] = v_keep

    for left in (s26_dir / "parts").glob("*.img"):
        left.unlink(missing_ok=True)
    return fs_out


def extract_m51(m51_zip: Path, out_root: Path) -> dict[str, Path]:
    m51_dir = out_root / "m51_stock"
    tars = m51_dir / "tars"
    tars.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(m51_zip) as zf:
        zf.extractall(tars)

    ap_tar = sorted(tars.glob("AP_*.tar*"))[0]
    bl_tar = sorted(tars.glob("BL_*.tar*"))[0]
    cp_tar = sorted(tars.glob("CP_*.tar*"))[0]
    csc_tar = sorted(tars.glob("CSC_*.tar*"))[0]

    parts = extract_super_partitions(ap_tar, m51_dir)
    fs_out = {}
    for pname in ["vendor", "odm", "system", "product"]:
        if pname in parts and parts[pname].stat().st_size > 0:
            dest = m51_dir / pname
            extract_ext4_or_erofs(parts[pname], dest)
            fs_out[pname] = dest
            parts[pname].unlink(missing_ok=True)

    # Extract BL/CP/optics/prism/vbmeta/boot/dtbo directly for TWRP flasher
    fw_out = m51_dir / "firmware_bins"
    fw_out.mkdir(parents=True, exist_ok=True)
    extract_tar_members(ap_tar, fw_out, ["boot.img.lz4", "dtbo.img.lz4", "vbmeta.img.lz4"])
    extract_tar_members(bl_tar, fw_out)
    extract_tar_members(cp_tar, fw_out)
    extract_tar_members(csc_tar, fw_out, ["optics.img.lz4", "prism.img.lz4"])
    decompress_lz4_dir(fw_out)
    for img in fw_out.glob("*.img"):
        ensure_raw_image(img)
    for binf in fw_out.glob("*.bin"):
        ensure_raw_image(binf)

    # Patch vbmeta verification disable byte (offset 123 = 0x03)
    vb = fw_out / "vbmeta.img"
    if vb.exists():
        data = bytearray(vb.read_bytes())
        if len(data) > 123:
            data[123] = 0x03
            vb.write_bytes(data)

    shutil.rmtree(tars, ignore_errors=True)
    fs_out["firmware_bins"] = fw_out
    return fs_out


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract S26U + M51 stock + LostPrime kernel")
    ap.add_argument("--sources", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args()

    sources = json.loads(args.sources.read_text(encoding="utf-8"))
    s26_paths = extract_s26u(Path(sources["s26u_zip"]), args.out_dir)
    m51_paths = extract_m51(Path(sources["m51_zip"]), args.out_dir)

    lp_dir = args.out_dir / "kernel"
    lp_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(sources["kernel_zip"]) as zf:
        zf.extractall(lp_dir)

    layout = {
        "s26u": {k: str(v) for k, v in s26_paths.items()},
        "m51": {k: str(v) for k, v in m51_paths.items()},
        "kernel_dir": str(lp_dir),
    }
    (args.out_dir / "extracted_layout.json").write_text(json.dumps(layout, indent=2), encoding="utf-8")
    print("Extraction complete:", json.dumps(layout, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
