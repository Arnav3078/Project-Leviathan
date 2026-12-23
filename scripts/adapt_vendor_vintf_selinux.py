#!/usr/bin/env python3
"""Stage partitions and apply M51 hardware/VINTF/SELinux/DFE adaptations.

Strictly uses ONLY S26U Beta 2 (base), M51 Stock (target), LostPrime kernel, and
in-repo M51 configs/open-source shims (zero 3rd/4th donor firmwares).
Keeps all S26U AI/Bixby/Now Brief/Gallery features enabled while ensuring clean boot.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from smali_utils import build_target, decode_target, ensure_platform_keys, sign_apk

REPO_ROOT = Path(__file__).resolve().parent.parent
M51_RES_DIR = REPO_ROOT / "resources" / "m51"
VIB_SHIM_C = REPO_ROOT / "scripts" / "vibrator_shim" / "m51_vibrator_aidl.c"


def _set_prop(prop_file: Path, key: str, value: str | None) -> None:
    """Set or delete a key in an Android build.prop / default.prop file."""
    if not prop_file.exists():
        if value is None:
            return
        prop_file.parent.mkdir(parents=True, exist_ok=True)
        prop_file.write_text(f"{key}={value}\n", encoding="utf-8", newline="\n")
        return

    lines = prop_file.read_text(encoding="utf-8", errors="ignore").splitlines()
    out: list[str] = []
    replaced = False
    prefix = f"{key}="
    for line in lines:
        if line.startswith(prefix):
            if value is not None and not replaced:
                out.append(f"{key}={value}")
                replaced = True
            # drop duplicate keys or deleted keys
        else:
            out.append(line)
    if value is not None and not replaced:
        out.append(f"{key}={value}")
    prop_file.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")


def _set_floating_feature(xml_path: Path, tag: str, value: str | None) -> None:
    if not xml_path.exists():
        return
    txt = xml_path.read_text(encoding="utf-8")
    if value is None:
        pat = re.compile(rf"[ \t]*<{re.escape(tag)}>.*?</{re.escape(tag)}>\s*\n?", re.DOTALL)
        txt = pat.sub("", txt)
    else:
        pat = re.compile(rf"<{re.escape(tag)}>.*?</{re.escape(tag)}>", re.DOTALL)
        rep = f"<{tag}>{value}</{tag}>"
        if pat.search(txt):
            txt = pat.sub(rep, txt, count=1)
        else:
            txt = txt.replace("</SecFloatingFeatureSet>", f"    {rep}\n</SecFloatingFeatureSet>")
    xml_path.write_text(txt, encoding="utf-8", newline="\n")


def stage_work_dir(layout: dict, work_dir: Path, move_mode: bool = False) -> None:
    """Stage S26U system/system_ext/product + M51 vendor/odm into work_dir/."""
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    s26 = layout["s26u"]
    m51 = layout["m51"]

    def _transfer(src: Path, dst: Path) -> None:
        if move_mode:
            shutil.move(str(src), str(dst))
        else:
            shutil.copytree(src, dst, symlinks=True)

    print("Staging S26U system, product & folding system_ext -> system/system/system_ext...")
    _transfer(Path(s26["system"]), work_dir / "system")
    _transfer(Path(s26["product"]), work_dir / "product")

    # M51 has NO separate system_ext partition: fold system_ext into /system/system/system_ext
    # and make /system/system_ext -> /system/system_ext (plus handle root symlink /system_ext)
    sys_root = work_dir / "system"
    top_sext = sys_root / "system_ext"
    if top_sext.is_dir() and not top_sext.is_symlink():
        shutil.rmtree(top_sext)
    elif top_sext.is_symlink():
        top_sext.unlink()
    top_sext.symlink_to("/system/system_ext")

    inner_sext = sys_root / "system" / "system_ext"
    if inner_sext.exists() or inner_sext.is_symlink():
        if inner_sext.is_dir() and not inner_sext.is_symlink():
            shutil.rmtree(inner_sext)
        else:
            inner_sext.unlink()
    _transfer(Path(s26["system_ext"]), inner_sext)

    print("Staging M51 vendor & odm...")
    _transfer(Path(m51["vendor"]), work_dir / "vendor")
    if "odm" in m51 and Path(m51["odm"]).exists():
        _transfer(Path(m51["odm"]), work_dir / "odm")
    else:
        (work_dir / "odm").mkdir(parents=True, exist_ok=True)

    # Copy S26U Gallery AI / PhotoEditor SAIV model DBs (fixes libPetDetector/AI Editor crashes)
    s26_vendor = Path(s26["vendor"]) if s26.get("vendor") else None
    if s26_vendor and s26_vendor.exists():
        saiv_rels = (
            "etc/saiv/image_understanding/db/hs_segmenter",
            "etc/saiv/image_understanding/db/fm",
            "etc/saiv/image_understanding/db/aic_pet_detector",
            "etc/saiv/image_understanding/db/ai_segmenter",
            "etc/saiv/image_understanding/db/pet_detector",
            "etc/saiv/image_understanding/db/pet_mypetsearch",
            "etc/saiv/image_understanding/db/aig_classifier",
            "etc/saiv/image_understanding/db/aig_document_classifier",
            "etc/saiv/image_understanding/db/aig_document_detector",
            "etc/saiv/image_understanding/db/sce_detector",
            "saiv/image_understanding/db/pet_detector",
            "saiv/image_understanding/db/pet_mypetsearch",
            "saiv/image_understanding/db/aig_classifier",
            "saiv/image_understanding/db/aig_document_classifier",
            "saiv/image_understanding/db/aig_document_detector",
            "saiv/image_understanding/db/sce_detector",
        )
        iu_db = s26_vendor / "etc/saiv/image_understanding/db"
        if iu_db.is_dir():
            avail = sorted(c.name for c in iu_db.iterdir())
            print(f"  [i] S26U vendor etc/saiv/image_understanding/db subdirs: {avail}")
        for rel in saiv_rels:
            src_d = s26_vendor / rel
            dst_d = work_dir / "vendor" / rel
            if src_d.is_dir():
                if dst_d.exists():
                    shutil.rmtree(dst_d)
                dst_d.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(src_d, dst_d, symlinks=True)
                print(f"  [+] Copied S26U SAIV DB: vendor/{rel}")

    # Apply M51 vendor overrides (proven 1.5::IRadio RIL stack + a73xqxx light/brightness & face@3.0 HALs)
    v_ovr = Path(__file__).resolve().parent.parent / "resources/m51/vendor_overrides/vendor"
    if v_ovr.is_dir():
        for obsolete in (
            "bin/hw/vendor.samsung.hardware.biometrics.face@2.0-service",
            "etc/init/vendor.samsung.hardware.biometrics.face@2.0-service.rc",
        ):
            (work_dir / "vendor" / obsolete).unlink(missing_ok=True)
        for src_f in sorted(v_ovr.rglob("*")):
            if not src_f.is_file():
                continue
            rel = src_f.relative_to(v_ovr)
            dst_f = work_dir / "vendor" / rel
            dst_f.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_f, dst_f)
            if rel.as_posix().startswith("bin/hw/"):
                dst_f.chmod(0o755)
            else:
                dst_f.chmod(0o644)
        print("  [+] Applied M51 vendor overrides (1.5::IRadio RIL stack + a73xqxx light & face@3.0 HALs)")

    # Stage original Android fs metadata (uid/gid/mode/capabilities) so pack_and_validate restores them
    meta_out = work_dir / "fs_meta"
    meta_out.mkdir(parents=True, exist_ok=True)
    s26_meta = s26.get("meta", {})
    m51_meta = m51.get("meta", {})

    sys_meta_rows: list[str] = []
    if s26_meta.get("system") and Path(s26_meta["system"]).exists():
        sys_meta_rows.extend(Path(s26_meta["system"]).read_text(encoding="utf-8").splitlines())
    if s26_meta.get("system_ext") and Path(s26_meta["system_ext"]).exists():
        for ln in Path(s26_meta["system_ext"]).read_text(encoding="utf-8").splitlines():
            if not ln.strip():
                continue
            rel, rest = ln.split("\t", 1)
            if rel == ".":
                sys_meta_rows.append(f"system/system/system_ext\t{rest}")
            else:
                sys_meta_rows.append(f"system/system/system_ext/{rel}\t{rest}")
    if sys_meta_rows:
        (meta_out / "system.tsv").write_text("\n".join(sys_meta_rows) + "\n", encoding="utf-8", newline="\n")

    for pname, src_m in (("product", s26_meta.get("product")), ("vendor", m51_meta.get("vendor")), ("odm", m51_meta.get("odm"))):
        if src_m and Path(src_m).exists():
            shutil.copy2(src_m, meta_out / f"{pname}.tsv")


def install_vndk_v30(work_dir: Path, m51_sys_dir: Path) -> None:
    print("Installing VNDK v30 APEX from M51 stock system...")
    candidates = [
        m51_sys_dir / "system/system_ext/apex/com.android.vndk.v30.apex",
        m51_sys_dir / "system_ext/apex/com.android.vndk.v30.apex",
    ]
    src_apex = next((p for p in candidates if p.exists()), None)
    if src_apex is None:
        raise FileNotFoundError("com.android.vndk.v30.apex not found in M51 stock system")

    dst_apex = work_dir / "system/system/system_ext/apex/com.android.vndk.v30.apex"
    dst_apex.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_apex, dst_apex)

    sext_manifest = work_dir / "system/system/system_ext/etc/vintf/manifest.xml"
    txt = sext_manifest.read_text(encoding="utf-8")
    if "<version>30</version>" not in txt:
        txt = txt.replace(
            "</manifest>",
            "    <vendor-ndk>\n        <version>30</version>\n    </vendor-ndk>\n</manifest>",
        )
        sext_manifest.write_text(txt, encoding="utf-8", newline="\n")
    ET.parse(sext_manifest)


def _extract_apex_files(apex_path: Path, out_dir: Path, rel_paths: list[str]) -> dict[str, Path]:
    """Extract specific files from an .apex archive's ext4 apex_payload.img using debugfs."""
    import zipfile

    out_dir.mkdir(parents=True, exist_ok=True)
    payload = out_dir / f"{apex_path.stem}_payload.img"
    with zipfile.ZipFile(apex_path) as zf:
        with zf.open("apex_payload.img") as src, payload.open("wb") as dst:
            shutil.copyfileobj(src, dst, 4 * 1024 * 1024)

    extracted: dict[str, Path] = {}
    try:
        for rel in rel_paths:
            dst = out_dir / rel.lstrip("/")
            dst.parent.mkdir(parents=True, exist_ok=True)
            res = subprocess.run(["debugfs", "-R", f"dump {rel} {dst}", str(payload)], capture_output=True, text=True)
            if res.returncode == 0 and dst.exists() and dst.stat().st_size > 0:
                extracted[rel.lstrip("/")] = dst
    finally:
        payload.unlink(missing_ok=True)
    return extracted


def _list_apex_dir_files(apex_path: Path, tmp_dir: Path, inner_dir: str) -> set[str]:
    """List regular files inside a directory of an .apex ext4 payload via debugfs."""
    import zipfile

    payload = tmp_dir / f"{apex_path.stem}_ls.img"
    names: set[str] = set()
    with zipfile.ZipFile(apex_path) as zf:
        with zf.open("apex_payload.img") as src, payload.open("wb") as dst:
            shutil.copyfileobj(src, dst, 4 * 1024 * 1024)
    try:
        out = subprocess.check_output(["debugfs", "-R", f"ls -l {inner_dir}", str(payload)], text=True, stderr=subprocess.DEVNULL)
        for ln in out.splitlines():
            for tok in re.findall(r"[A-Za-z0-9_.@+-]+\.so", ln):
                names.add(tok)
    finally:
        payload.unlink(missing_ok=True)
    return names


def _elf32_needed(path: Path) -> list[str]:
    """Parse DT_NEEDED library names from a 32-bit LSB ELF file (no external tools required)."""
    import struct

    try:
        data = path.read_bytes()
    except OSError:
        return []
    if len(data) < 52 or data[:5] != b"\x7fELF\x01":
        return []
    e_shoff = struct.unpack_from("<I", data, 32)[0]
    e_shentsize, e_shnum = struct.unpack_from("<HH", data, 46)
    if not e_shoff or e_shoff + e_shnum * e_shentsize > len(data):
        return []
    needed: list[str] = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        _n, sh_type, _f, _a, sh_offset, sh_size, sh_link, _i, _al, _es = struct.unpack_from("<10I", data, off)
        if sh_type == 6 and sh_link < e_shnum:  # SHT_DYNAMIC
            l_off = e_shoff + sh_link * e_shentsize
            str_off, str_sz = struct.unpack_from("<II", data, l_off + 16)
            dynstr = data[str_off : str_off + str_sz]
            for j in range(0, sh_size - 7, 8):
                d_tag, d_val = struct.unpack_from("<iI", data, sh_offset + j)
                if d_tag == 0:
                    break
                if d_tag == 1 and d_val < len(dynstr):
                    name = dynstr[d_val:].split(b"\x00", 1)[0].decode("utf-8", "ignore")
                    if name:
                        needed.append(name)
    return needed


def install_m51_32bit_vendor_support(work_dir: Path, m51_sys_dir: Path, tmp_dir: Path) -> None:
    """Provide 32-bit Bionic linker + LL-NDK from M51 stock so 32-bit vendor HALs execute on 64-bit S26U system."""
    print("Installing 32-bit native vendor execution support from M51 stock...")
    sys_dir = work_dir / "system/system"
    bin32 = sys_dir / "bin"
    boot_bin32 = bin32 / "bootstrap"
    lib32 = sys_dir / "lib"
    boot_lib32 = lib32 / "bootstrap"
    lib32.mkdir(parents=True, exist_ok=True)
    boot_lib32.mkdir(parents=True, exist_ok=True)
    boot_bin32.mkdir(parents=True, exist_ok=True)

    m51_sys = m51_sys_dir / "system" if (m51_sys_dir / "system/build.prop").exists() else m51_sys_dir
    apex_tmp = tmp_dir / "m51_rt_apex"

    # 1. Extract 32-bit runtime linker + Bionic libs from M51 stock com.android.runtime.apex
    m51_rt_apex = m51_sys / "apex/com.android.runtime.apex"
    rt_files: dict[str, Path] = {}
    if m51_rt_apex.exists():
        rt_files = _extract_apex_files(
            m51_rt_apex,
            apex_tmp,
            [
                "/bin/linker",
                "/lib/bionic/libc.so",
                "/lib/bionic/libm.so",
                "/lib/bionic/libdl.so",
                "/lib/bionic/libdl_android.so",
            ],
        )

    # Also locate M51 bootstrap linker/bionic
    boot_linker_src = m51_sys / "bin/bootstrap/linker"
    linker_src = rt_files.get("bin/linker") or (boot_linker_src if boot_linker_src.exists() else None)
    if linker_src is None or not linker_src.exists():
        raise FileNotFoundError("32-bit linker not found in M51 stock com.android.runtime.apex or bin/bootstrap/linker")

    # Point 32-bit linker to dedicated /system/etc/ld.config32.txt so 64-bit /linkerconfig stays untouched
    old_cfg = b"/linkerconfig/ld.config.txt\x00"
    new_cfg = b"/system/etc/ld.config32.txt\x00"
    assert len(old_cfg) == len(new_cfg)
    for src_l, dst_l in (
        (linker_src, bin32 / "linker"),
        (boot_linker_src if boot_linker_src.exists() else linker_src, boot_bin32 / "linker"),
    ):
        ldata = bytearray(src_l.read_bytes())
        if old_cfg not in ldata:
            raise RuntimeError(f"Expected {old_cfg!r} in M51 32-bit {src_l.name} to redirect 32-bit ld.config")
        ldata = bytearray(bytes(ldata).replace(old_cfg, new_cfg))
        dst_l.write_bytes(ldata)
        os.chmod(dst_l, 0o755)
    for alias in ("linker_asan", "linker_hwasan"):
        ap = bin32 / alias
        if ap.exists() or ap.is_symlink():
            ap.unlink()
        ap.symlink_to("linker")

    # Install 32-bit Bionic runtime + bootstrap libs as real files (avoid dangling S26U 64-only apex symlinks)
    bionic_names = ("libc.so", "libm.so", "libdl.so", "libdl_android.so")
    for bn in bionic_names:
        bs_src = m51_sys / "lib/bootstrap" / bn
        rt_src = rt_files.get(f"lib/bionic/{bn}") or (bs_src if bs_src.exists() else None)
        if rt_src is None or not rt_src.exists():
            raise FileNotFoundError(f"Missing M51 32-bit bionic lib: {bn}")
        shutil.copy2(rt_src, lib32 / bn)
        if bs_src.exists():
            shutil.copy2(bs_src, boot_lib32 / bn)
        else:
            shutil.copy2(rt_src, boot_lib32 / bn)

    # 2. Extract 32-bit libs from M51 i18n APEX if any transitive dep (e.g. libicuuc/libicui18n) points there
    m51_i18n_apex = m51_sys / "apex/com.android.i18n.apex"
    if m51_i18n_apex.exists():
        i18n_files = _extract_apex_files(
            m51_i18n_apex,
            apex_tmp / "i18n",
            ["/lib/libicuuc.so", "/lib/libicui18n.so", "/lib/libandroidicu.so", "/lib/libicu.so"],
        )
        for rel, fp in i18n_files.items():
            shutil.copy2(fp, lib32 / Path(rel).name)

    # 3. Resolve M51 32-bit library search helper across M51 system/lib + system_ext/lib
    def _find_m51_sys_lib32(name: str) -> Path | None:
        for base in (m51_sys / "lib", m51_sys / "system_ext/lib", m51_sys_dir / "system_ext/lib"):
            cand = base / name
            if not (cand.exists() or cand.is_symlink()):
                continue
            cur = cand
            for _ in range(6):
                if cur.is_symlink():
                    tgt = Path(os.readlink(cur))
                    if tgt.is_absolute():
                        # Map /system/... or /apex/... into M51 staging/apex
                        s_tgt = tgt.as_posix()
                        if s_tgt.startswith("/system/"):
                            cur = m51_sys / s_tgt[len("/system/") :]
                        elif s_tgt.startswith("/apex/com.android.i18n/"):
                            cur = apex_tmp / "i18n" / s_tgt[len("/apex/com.android.i18n/") :]
                        else:
                            cur = None
                            break
                    else:
                        cur = (cur.parent / tgt).resolve()
                else:
                    break
            if cur is not None and cur.exists() and cur.is_file():
                hdr = cur.read_bytes()[:5]
                if hdr == b"\x7fELF\x01":
                    return cur
        return None

    # 4. Collect libs provided by vendor, odm, and VNDK v30 APEX
    vndk_v30_apex = sys_dir / "system_ext/apex/com.android.vndk.v30.apex"
    vndk30_libs = _list_apex_dir_files(vndk_v30_apex, apex_tmp, "/lib") if vndk_v30_apex.exists() else set()
    vnd_libs: set[str] = set()
    for d in (work_dir / "vendor/lib", work_dir / "odm/lib"):
        if d.is_dir():
            for p in d.rglob("*.so"):
                vnd_libs.add(p.name)

    # Seed BFS queue with all 32-bit ELF binaries/libs in vendor/ + odm/ + S26U LL-NDK names
    bfs_queue: list[Path] = []
    for root_dir in (work_dir / "vendor/bin", work_dir / "vendor/lib", work_dir / "odm/bin", work_dir / "odm/lib"):
        if not root_dir.is_dir():
            continue
        for p in root_dir.rglob("*"):
            if p.is_file() and not p.is_symlink():
                try:
                    if p.open("rb").read(5) == b"\x7fELF\x01":
                        bfs_queue.append(p)
                except OSError:
                    pass

    seed_llndk = {
        "libEGL.so", "libGLESv1_CM.so", "libGLESv2.so", "libGLESv3.so", "libRS.so",
        "libandroid_net.so", "libbinder_ndk.so", "libcgrouprc.so", "libft2.so", "liblog.so",
        "libmediandk.so", "libnativewindow.so", "libselinux.so", "libsync.so",
        "libvendorsupport.so", "libvndksupport.so", "libvulkan.so", "libz.so",
        "libcamera2ndk.so", "libandroid.so", "libjnigraphics.so", "libz_stable.so",
    }
    llndk_txt = sys_dir / "etc/llndk.libraries.txt"
    if llndk_txt.exists():
        for ln in llndk_txt.read_text(encoding="utf-8", errors="ignore").splitlines():
            ln = ln.strip()
            if ln.endswith(".so") and "aarch64" not in ln:
                seed_llndk.add(ln)

    copied_32: set[str] = set(bionic_names)
    for lib_name in sorted(seed_llndk):
        if lib_name in copied_32 or (lib32 / lib_name).exists():
            continue
        src_l = _find_m51_sys_lib32(lib_name)
        if src_l is not None:
            shutil.copy2(src_l, lib32 / lib_name)
            copied_32.add(lib_name)
            bfs_queue.append(lib32 / lib_name)

    seen_needed: set[str] = set(bionic_names)
    while bfs_queue:
        elf = bfs_queue.pop()
        for dep in _elf32_needed(elf):
            if dep in seen_needed or dep in vnd_libs or dep in vndk30_libs:
                continue
            seen_needed.add(dep)
            if (lib32 / dep).exists():
                continue
            src_l = _find_m51_sys_lib32(dep)
            if src_l is not None:
                shutil.copy2(src_l, lib32 / dep)
                copied_32.add(dep)
                bfs_queue.append(lib32 / dep)

    # Phase 2: resolve dependencies of M51 system/lib32 binaries themselves WITHOUT skipping
    # vndk30_libs (M51 system/lib LL-NDK like libbinder_ndk.so & libgraphicsenv.so are Android 12
    # and require Android 12 libbinder.so/libutils.so/libc++.so in namespace.system rather than
    # falling back to Android 11 VNDK v30 libs).
    sys_queue: list[Path] = [
        p for p in sorted(lib32.glob("*.so"))
        if p.is_file() and not p.is_symlink() and p.name not in bionic_names
    ]
    seen_sys_needed: set[str] = set(bionic_names) | {p.name for p in sys_queue}
    copied_sys32: set[str] = set()
    missing_sys32: set[str] = set()
    while sys_queue:
        elf = sys_queue.pop()
        for dep in _elf32_needed(elf):
            if dep in seen_sys_needed:
                continue
            seen_sys_needed.add(dep)
            if (lib32 / dep).exists():
                continue
            src_l = _find_m51_sys_lib32(dep)
            if src_l is not None:
                shutil.copy2(src_l, lib32 / dep)
                copied_32.add(dep)
                copied_sys32.add(dep)
                sys_queue.append(lib32 / dep)
            elif dep not in vnd_libs and dep not in vndk30_libs:
                missing_sys32.add(dep)
    print(f"  [+] Resolved {len(copied_sys32)} additional M51 32-bit system/lib deps (missing={sorted(missing_sys32)})")

    # 5. Write /system/etc/ld.config32.txt for 32-bit vendor HAL namespaces
    ld_cfg32 = """# Dedicated 32-bit linker namespace config for SM-M515F 32-bit vendor HALs
dir.vendor = /vendor/bin/
dir.vendor = /odm/bin/
dir.system = /system/bin/

[vendor]
additional.namespaces = runtime,vndk,system,sphal,rs
namespace.default.isolated = true
namespace.default.visible = true
namespace.default.search.paths = /vendor/lib:/odm/lib:/vendor/lib/hw:/vendor/lib/egl:/odm/lib/hw:/odm/lib/egl
namespace.default.permitted.paths = /vendor:/odm:/data:/system/vendor:/system/lib:/apex/com.android.vndk.v30/lib
namespace.default.links = runtime,vndk,system,sphal
namespace.default.link.runtime.shared_libs = libc.so:libm.so:libdl.so:libdl_android.so
namespace.default.link.system.shared_libs = libEGL.so:libGLESv1_CM.so:libGLESv2.so:libGLESv3.so:libRS.so:libandroid_net.so:libbinder_ndk.so:libcgrouprc.so:libft2.so:liblog.so:libmediandk.so:libnativewindow.so:libselinux.so:libsync.so:libvendorsupport.so:libvndksupport.so:libvulkan.so:libz.so
namespace.default.link.vndk.allow_all_shared_libs = true
namespace.default.link.sphal.allow_all_shared_libs = true

namespace.runtime.isolated = true
namespace.runtime.visible = true
namespace.runtime.search.paths = /system/lib
namespace.runtime.permitted.paths = /system/lib
namespace.runtime.links = system
namespace.runtime.link.system.shared_libs = libdl_android.so

namespace.system.isolated = true
namespace.system.visible = true
namespace.system.search.paths = /system/lib
namespace.system.permitted.paths = /system/lib:/vendor/lib:/vendor/lib/hw:/vendor/lib/egl
namespace.system.links = runtime,sphal
namespace.system.link.runtime.shared_libs = libc.so:libm.so:libdl.so:libdl_android.so
namespace.system.link.sphal.allow_all_shared_libs = true

namespace.vndk.isolated = true
namespace.vndk.visible = true
namespace.vndk.search.paths = /apex/com.android.vndk.v30/lib:/vendor/lib/vndk:/vendor/lib/vndk-sp
namespace.vndk.permitted.paths = /apex/com.android.vndk.v30/lib:/vendor/lib:/odm/lib:/system/lib
namespace.vndk.links = runtime,system,default
namespace.vndk.link.runtime.shared_libs = libc.so:libm.so:libdl.so:libdl_android.so
namespace.vndk.link.system.shared_libs = libEGL.so:libGLESv1_CM.so:libGLESv2.so:libGLESv3.so:libandroid_net.so:libbinder_ndk.so:libcgrouprc.so:libft2.so:liblog.so:libmediandk.so:libnativewindow.so:libselinux.so:libsync.so:libvendorsupport.so:libvndksupport.so:libvulkan.so:libz.so
namespace.vndk.link.default.allow_all_shared_libs = true

namespace.sphal.isolated = true
namespace.sphal.visible = true
namespace.sphal.search.paths = /vendor/lib:/vendor/lib/egl:/vendor/lib/hw:/odm/lib:/odm/lib/egl:/odm/lib/hw
namespace.sphal.permitted.paths = /vendor:/odm:/system/lib
namespace.sphal.links = runtime,vndk,system
namespace.sphal.link.runtime.shared_libs = libc.so:libm.so:libdl.so:libdl_android.so
namespace.sphal.link.vndk.allow_all_shared_libs = true
namespace.sphal.link.system.allow_all_shared_libs = true

namespace.rs.isolated = false
namespace.rs.search.paths = /vendor/lib:/odm/lib:/system/lib

[system]
additional.namespaces = runtime,vndk
namespace.default.isolated = false
namespace.default.search.paths = /system/lib:/system/lib/bootstrap:/system/system_ext/lib:/product/lib:/apex/com.android.vndk.v30/lib:/vendor/lib
namespace.default.permitted.paths = /system:/vendor:/odm:/apex:/data
"""
    (sys_dir / "etc/ld.config32.txt").write_text(ld_cfg32, encoding="utf-8", newline="\n")
    shutil.rmtree(apex_tmp, ignore_errors=True)
    print(f"  [+] Installed 32-bit linker + /system/etc/ld.config32.txt + {len(copied_32)} 32-bit M51 libs")


def install_m51_aidl_vibrator(work_dir: Path) -> None:
    """Compile and install open-source AIDL android.hardware.vibrator IVibrator/default service."""
    print("Building M51 open-source AIDL Vibrator HAL shim...")
    vendor = work_dir / "vendor"
    lib_ndk = work_dir / "system/system/lib64/libbinder_ndk.so"
    lib_c = work_dir / "system/system/lib64/bootstrap/libc.so"
    if not lib_c.exists():
        lib_c = work_dir / "system/system/lib64/libc.so"
    if not lib_ndk.exists() or not lib_c.exists():
        raise FileNotFoundError("Missing S26U libbinder_ndk.so / libc.so to link AIDL vibrator shim")

    out_bin = vendor / "bin/hw/android.hardware.vibrator-service.m51"
    out_bin.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "clang",
            "--target=aarch64-linux-android30",
            "-Os",
            "-Wall",
            "-Wextra",
            "-fPIE",
            "-pie",
            "-nostdlib",
            "-ffreestanding",
            "-Wl,--dynamic-linker=/system/bin/linker64",
            "-Wl,-z,now",
            "-Wl,-z,relro",
            "-Wl,-s",
            "-fuse-ld=lld",
            str(VIB_SHIM_C),
            str(lib_ndk),
            str(lib_c),
            "-o",
            str(out_bin),
        ],
        check=True,
    )
    os.chmod(out_bin, 0o755)

    # Remove old HIDL vibrator service & @2.x libraries
    for rel in (
        "bin/hw/vendor.samsung.hardware.vibrator@2.2-service",
        "etc/init/vendor.samsung.hardware.vibrator@2.2-service.rc",
        "lib64/vendor.samsung.hardware.vibrator@2.0.so",
        "lib64/vendor.samsung.hardware.vibrator@2.1.so",
        "lib64/vendor.samsung.hardware.vibrator@2.2.so",
        "lib/vendor.samsung.hardware.vibrator@2.0.so",
        "lib/vendor.samsung.hardware.vibrator@2.1.so",
        "lib/vendor.samsung.hardware.vibrator@2.2.so",
    ):
        (vendor / rel).unlink(missing_ok=True)

    rc_path = vendor / "etc/init/android.hardware.vibrator-service.m51.rc"
    rc_path.parent.mkdir(parents=True, exist_ok=True)
    rc_path.write_text(
        "service vendor.vibrator-m51 /vendor/bin/hw/android.hardware.vibrator-service.m51\n"
        "    class hal\n"
        "    user system\n"
        "    group system\n"
        "    shutdown critical\n",
        encoding="utf-8",
        newline="\n",
    )

    xml_path = vendor / "etc/vintf/manifest/android.hardware.vibrator-service.m51.xml"
    xml_path.parent.mkdir(parents=True, exist_ok=True)
    xml_path.write_text(
        '<manifest version="1.0" type="device">\n'
        '    <hal format="aidl">\n'
        "        <name>android.hardware.vibrator</name>\n"
        "        <version>4</version>\n"
        "        <fqname>IVibrator/default</fqname>\n"
        "    </hal>\n"
        "</manifest>\n",
        encoding="utf-8",
        newline="\n",
    )
    ET.parse(xml_path)


def adapt_vintf(work_dir: Path, m51_sys_dir: Path) -> None:
    print("Adapting VINTF manifests & device compatibility matrix...")
    vm = work_dir / "vendor/etc/vintf/manifest.xml"
    txt = vm.read_text(encoding="utf-8")

    # FCM 4 -> 5, upgrade IRadio manifest entry to 1.5, and add ISehBiometricsFace 3.0 to match face@3.0 override
    txt = re.sub(r'type="device" target-level="4">', 'type="device" target-level="5">', txt)
    txt = txt.replace("1.4::IRadio", "1.5::IRadio")

    def _bump_face_hal(m: re.Match[str]) -> str:
        blk = m.group(0)
        if "<version>3.0</version>" not in blk:
            blk = blk.replace(
                "<version>2.0</version>",
                "<version>2.0</version>\n        <version>3.0</version>",
                1,
            )
        if "@3.0::ISehBiometricsFace/default" not in blk:
            blk = blk.replace(
                "<fqname>@2.0::ISehBiometricsFace/default</fqname>",
                "<fqname>@2.0::ISehBiometricsFace/default</fqname>\n        <fqname>@3.0::ISehBiometricsFace/default</fqname>",
                1,
            )
        return blk

    txt = re.sub(
        r"<hal\b[^>]*>\s*<name>vendor\.samsung\.hardware\.biometrics\.face</name>(?:(?!</hal>).)*?</hal>",
        _bump_face_hal,
        txt,
        flags=re.DOTALL,
    )

    # Remove HIDL configstore & HIDL vibrator blocks (AIDL shim replaces HIDL vibrator).
    # Negative lookahead (?:(?!</hal>).)*? ensures matching stays strictly inside a single <hal> element.
    hal_before = len(re.findall(r"<hal\b", txt))
    txt = re.sub(
        r'\s*<hal\b[^>]*>(?:(?!</hal>).)*?<name>android\.hardware\.(?:configstore|vibrator)</name>(?:(?!</hal>).)*?</hal>',
        "",
        txt,
        flags=re.DOTALL,
    )
    hal_after = len(re.findall(r"<hal\b", txt))
    if hal_before - hal_after > 2:
        raise RuntimeError(f"adapt_vintf removed too many <hal> blocks ({hal_before} -> {hal_after})")
    if hal_before >= 10 and "<name>android.hardware.audio</name>" not in txt:
        raise RuntimeError("adapt_vintf unexpectedly dropped android.hardware.audio from vendor manifest.xml")
    if '<kernel target-level="5"' not in txt:
        txt = txt.replace("</manifest>", '    <kernel target-level="5"/>\n</manifest>')
    vm.write_text(txt, encoding="utf-8", newline="\n")
    ET.parse(vm)

    for rel in (
        "bin/hw/android.hardware.configstore@1.1-service",
        "etc/init/android.hardware.configstore@1.1-service.rc",
        "etc/seccomp_policy/configstore@1.1.policy",
    ):
        (work_dir / "vendor" / rel).unlink(missing_ok=True)

    # M51 compatibility_matrix.device.xml -> version 9.0 + Android 17 sepolicy-version 202604
    src_cm = m51_sys_dir / "system/etc/vintf/compatibility_matrix.device.xml"
    dst_cm = work_dir / "system/system/etc/vintf/compatibility_matrix.device.xml"
    cm_txt = src_cm.read_text(encoding="utf-8")
    cm_txt = re.sub(r'(<compatibility-matrix[^>]*\bversion=")[^"]*"', r'\g<1>9.0"', cm_txt, count=1)
    se_block = "\n".join(
        f"        <sepolicy-version>{v}</sepolicy-version>"
        for v in ("29.0", "30.0", "31.0", "32.0", "33.0", "34.0", "202404", "202504", "202604")
    )
    cm_txt = re.sub(
        r"(?:\s*<sepolicy-version>[^<]+</sepolicy-version>)+",
        "\n" + se_block,
        cm_txt,
        count=1,
    )
    dst_cm.write_text(cm_txt, encoding="utf-8", newline="\n")
    ET.parse(dst_cm)


def adapt_selinux(work_dir: Path, m51: dict) -> None:
    print("Adapting SELinux mappings & M51 policies (and validating with secilc)...")
    vers_file = work_dir / "vendor/etc/selinux/plat_sepolicy_vers.txt"
    ver = vers_file.read_text(encoding="utf-8").strip().splitlines()[0].strip()
    suffix = "_" + ver.replace(".", "_")

    m51_sys = Path(m51["system"])
    m51_prd = Path(m51.get("product", ""))

    # Copy M51 stock mapping CIL & compat CIL
    copies = [
        (m51_sys / f"system/etc/selinux/mapping/{ver}.cil", work_dir / f"system/system/etc/selinux/mapping/{ver}.cil"),
        (m51_sys / f"system/etc/selinux/mapping/{ver}.compat.cil", work_dir / f"system/system/etc/selinux/mapping/{ver}.compat.cil"),
        (m51_sys / f"system/system_ext/etc/selinux/mapping/{ver}.cil", work_dir / f"system/system/system_ext/etc/selinux/mapping/{ver}.cil"),
        (m51_sys / f"system/system_ext/etc/selinux/mapping/{ver}.compat.cil", work_dir / f"system/system/system_ext/etc/selinux/mapping/{ver}.compat.cil"),
        (m51_prd / f"etc/selinux/mapping/{ver}.cil", work_dir / f"product/etc/selinux/mapping/{ver}.cil"),
    ]
    mappings: list[Path] = []
    for src, dst in copies:
        if src.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            if dst.name == f"{ver}.cil":
                mappings.append(dst)

    # Collect all defined typeattributes across all CIL files
    cil_dirs = [
        work_dir / "system/system/etc/selinux",
        work_dir / "system/system/system_ext/etc/selinux",
        work_dir / "product/etc/selinux",
        work_dir / "vendor/etc/selinux",
        work_dir / "odm/etc/selinux",
    ]
    declared_attrs: set[str] = set()
    for d in cil_dirs:
        if not d.is_dir():
            continue
        for cil in d.rglob("*.cil"):
            for m in re.finditer(r"^\(typeattribute\s+([A-Za-z0-9_]+)\)", cil.read_text(encoding="utf-8", errors="ignore"), re.MULTILINE):
                declared_attrs.add(m.group(1))

    # Append vendor & plat allow rules first so types/attributes are accounted for
    vendor_cil = work_dir / "vendor/etc/selinux/vendor_sepolicy.cil"
    v_txt = vendor_cil.read_text(encoding="utf-8")
    extra_vendor_rules = [
        "(allow vaultkeeperd block_device (lnk_file (read getattr open)))",
        "(allow keystore hal_keymaster_default (binder (call transfer)))",
        "(allow hal_keymaster_default keystore (binder (transfer)))",
        "(allow surfaceflinger kgsl_device (chr_file (ioctl read write getattr lock append map open watch watch_reads)))",
        "(allow surfaceflinger gpu_device (chr_file (ioctl read write getattr lock append map open watch watch_reads)))",
        "(allow surfaceflinger ion_device (chr_file (ioctl read write getattr lock append map open watch watch_reads)))",
        "(allow surfaceflinger vendor_sysfs_kgsl (dir (ioctl read getattr lock open watch watch_reads search)))",
        "(allow surfaceflinger vendor_sysfs_kgsl (file (ioctl read write getattr lock map open watch watch_reads)))",
        "(allow surfaceflinger vendor_sysfs_kgsl (lnk_file (ioctl read getattr lock map open watch watch_reads)))",
        "(allow hal_camera_default kgsl_device (chr_file (ioctl read write getattr lock append map open watch watch_reads)))",
        "(allow hal_camera_default gpu_device (chr_file (ioctl read write getattr lock append map open watch watch_reads)))",
        "(allow hal_camera_default ion_device (chr_file (ioctl read write getattr lock append map open watch watch_reads)))",
        "(allow hal_camera_default vendor_sysfs_kgsl (dir (ioctl read getattr lock open watch watch_reads search)))",
        "(allow hal_camera_default vendor_sysfs_kgsl (file (ioctl read write getattr lock map open watch watch_reads)))",
        f"(allow system_app{suffix} logpersistd_logging_prop{suffix} (property_service (set)))",
        f"(allow system_app{suffix} logd_prop{suffix} (property_service (set)))",
        "(allow samsungpowersoundplay audio_service (service_manager (find)))",
        "(allow samsungpowersoundplay audioserver (binder (call transfer)))",
        "(allow audioserver samsungpowersoundplay (binder (transfer)))",
    ]
    for r in extra_vendor_rules:
        if r not in v_txt:
            v_txt += "\n" + r
    vendor_cil.write_text(v_txt + "\n", encoding="utf-8", newline="\n")

    plat_cil = work_dir / "system/system/etc/selinux/plat_sepolicy.cil"
    p_txt = plat_cil.read_text(encoding="utf-8")
    for r in (
        "(allow system_app logpersistd_logging_prop (property_service (set)))",
        "(allow system_app logd_prop (property_service (set)))",
    ):
        if r not in p_txt:
            p_txt += "\n" + r

    # Restore /dev/ion and /dev/kgsl* contexts + ION access rules
    plat_fc = work_dir / "system/system/etc/selinux/plat_file_contexts"
    fc_txt = plat_fc.read_text(encoding="utf-8")
    if "/dev/kgsl-3d0" not in fc_txt:
        fc_txt += (
            "\n/dev/kgsl-3d0            u:object_r:gpu_device:s0\n"
            "/dev/kgsl                u:object_r:gpu_device:s0\n"
            "/dev/kgsl-[0-9a-z]*      u:object_r:gpu_device:s0\n"
            "/dev/ion                 u:object_r:ion_device:s0\n"
            "/dev/genlock             u:object_r:gpu_device:s0\n"
        )
        plat_fc.write_text(fc_txt, encoding="utf-8", newline="\n")
    if "/system/bin/netbpfload" not in fc_txt:
        fc_txt = fc_txt.rstrip() + "\n/system/bin/netbpfload\tu:object_r:bpfloader_exec:s0\n"
        plat_fc.write_text(fc_txt, encoding="utf-8", newline="\n")

    if "(type ion_device)" in p_txt and "leviathan_ion_" not in p_txt:
        def _has_dom(dom: str) -> bool:
            return bool(re.search(rf"^\((?:type|typeattribute)\s+{re.escape(dom)}\)", p_txt, re.MULTILINE))

        ion_r = [
            d for d in (
                "hal_gatekeeper", "gatekeeperd", "hal_keymaster", "hal_keymint_server", "hal_authgraph_server",
                "hal_audio", "hal_fingerprint", "fingerprintd", "hal_face", "hal_neuralnetworks_server",
                "hal_codec2_server", "hal_codec2_client", "hal_graphics_allocator", "hal_graphics_composer",
                "gpuservice", "surfaceflinger", "system_server", "zygote", "mediaserver", "dumpstate", "rs",
                "bufferhubd", "fwk_bufferhub",
            ) if _has_dom(d)
        ]
        ion_rw = [
            d for d in (
                "hal_camera", "cameraserver", "hal_drm", "hal_cas", "hal_omx_server", "bootanim", "adbd", "shell",
            ) if _has_dom(d)
        ]
        if ion_r:
            p_txt += f"\n(typeattribute leviathan_ion_r)\n(typeattributeset leviathan_ion_r ({' '.join(ion_r)}))\n(allow leviathan_ion_r ion_device (chr_file (getattr open read ioctl lock map watch watch_reads)))\n"
        if ion_rw:
            p_txt += f"(typeattribute leviathan_ion_rw)\n(typeattributeset leviathan_ion_rw ({' '.join(ion_rw)}))\n(allow leviathan_ion_rw ion_device (chr_file (getattr open read write append ioctl lock map watch watch_reads)))\n"
        if _has_dom("appdomain") and _has_dom("isolated_app_all"):
            p_txt += "(typeattribute leviathan_ion_app)\n(typeattributeset leviathan_ion_app (and (appdomain) (not (isolated_app_all))))\n(allow leviathan_ion_app ion_device (chr_file (getattr open read ioctl lock map watch watch_reads)))\n"
    if "(type ksu)" not in p_txt:
        p_txt += """
; Pre-declared for LostPrime KernelSU-Next (Linux 4.14 GFP_ATOMIC add_type workaround)
(type ksu)
(typeattributeset domain (ksu))
(typeattributeset mlstrustedsubject (ksu))
(typeattributeset netdomain (ksu))
(typeattributeset bluetoothdomain (ksu))
(typepermissive ksu)
(type ksu_file)
(typeattributeset file_type (ksu_file))
(typeattributeset mlstrustedobject (ksu_file))
(allow domain ksu_file (dir (open read write search getattr add_name remove_name create rmdir rename setattr)))
(allow domain ksu_file (file (open read write create unlink getattr setattr rename append ioctl map execute execute_no_trans lock)))
(allow kernel packages_list_file (dir (open read search getattr)))
(allow kernel packages_list_file (file (open read getattr)))
(allow kernel apk_data_file (dir (open read search getattr)))
(allow kernel apk_data_file (file (open read getattr)))
(allow kernel system_data_file (dir (open read search getattr)))
(allow kernel system_data_file (file (open read getattr)))
(allow kernel adb_data_file (dir (open read write search getattr add_name remove_name create rmdir rename setattr)))
(allow kernel adb_data_file (file (open read write create unlink getattr setattr rename append)))
(allow kernel shell_data_file (file (open read write create unlink getattr setattr rename append)))
(allow kernel kernel (capability (dac_override)))
(allow init adb_data_file (dir (open read write search getattr add_name remove_name create rmdir rename setattr)))
(allow init adb_data_file (file (open read write create unlink getattr setattr rename append execute execute_no_trans)))
(allow init ksu (process (transition dyntransition siginh rlimitinh noatsecure getattr sigkill signal)))
(allow zygote adb_data_file (dir (search getattr)))
(allow servicemanager ksu (dir (search read)))
(allow servicemanager ksu (file (open read getattr)))
(allow servicemanager ksu (process (getattr)))
(allow hwservicemanager ksu (dir (search read)))
(allow hwservicemanager ksu (file (open read getattr)))
(allow hwservicemanager ksu (process (getattr)))
(allow logd ksu (dir (search)))
(allow logd ksu (file (open read getattr)))
(allow domain ksu (process (sigchld)))
(allow domain ksu (fd (use)))
(allow domain ksu (fifo_file (read write open getattr)))
(allow domain ksu (unix_stream_socket (read write connectto getopt getattr)))
(allow domain ksu (binder (call transfer)))
(allow system_server ksu (process (getpgid sigkill)))
"""
        print("  [+] Pre-declared ksu & ksu_file SELinux types/rules in plat_sepolicy.cil")
    plat_cil.write_text(p_txt + "\n", encoding="utf-8", newline="\n")

    # Add vendor file_contexts for our AIDL vibrator binary and vendor_mac_permissions.xml
    vfc = work_dir / "vendor/etc/selinux/vendor_file_contexts"
    if vfc.exists():
        vfc_txt = vfc.read_text(encoding="utf-8")
        if "android\\.hardware\\.vibrator-service\\.m51" not in vfc_txt:
            vfc_txt += "\n/(vendor|system/vendor)/bin/hw/android\\.hardware\\.vibrator-service\\.m51   u:object_r:hal_vibrator_default_exec:s0\n"
        if "vendor_mac_permissions\\.xml" not in vfc_txt:
            vfc_txt += "\n/(vendor|system/vendor)/etc/selinux/vendor_mac_permissions\\.xml   u:object_r:mac_perms_file:s0\n"
        ovr_fc = [
            ("/(vendor|system/vendor)/bin/hw/rild", "u:object_r:rild_exec:s0"),
            ("/(vendor|system/vendor)/bin/hw/vendor\\.samsung\\.hardware\\.light-service", "u:object_r:hal_light_default_exec:s0"),
            ("/(vendor|system/vendor)/bin/hw/vendor\\.samsung\\.hardware\\.biometrics\\.face@3\\.0-service", "u:object_r:hal_face_default_exec:s0"),
            ("/(vendor|system/vendor)/etc/init/vendor\\.samsung\\.hardware\\.biometrics\\.face@3\\.0-service\\.rc", "u:object_r:vendor_configs_file:s0"),
            ("/(vendor|system/vendor)/lib/vendor\\.samsung\\.hardware\\.biometrics\\.face@2\\.0\\.so", "u:object_r:vendor_file:s0"),
            ("/(vendor|system/vendor)/lib/vendor\\.samsung\\.hardware\\.biometrics\\.face@3\\.0\\.so", "u:object_r:vendor_file:s0"),
            ("/(vendor|system/vendor)/lib64/vendor\\.samsung\\.hardware\\.biometrics\\.face@2\\.0\\.so", "u:object_r:vendor_file:s0"),
            ("/(vendor|system/vendor)/lib64/vendor\\.samsung\\.hardware\\.biometrics\\.face@3\\.0\\.so", "u:object_r:vendor_file:s0"),
            ("/(vendor|system/vendor)/lib64/libSemDataProps\\.so", "u:object_r:vendor_file:s0"),
            ("/(vendor|system/vendor)/lib64/libSemTelephonyProps\\.so", "u:object_r:vendor_file:s0"),
            ("/(vendor|system/vendor)/lib64/libqmiservices-ext\\.so", "u:object_r:vendor_file:s0"),
            ("/(vendor|system/vendor)/lib64/libqmiservices\\.so", "u:object_r:vendor_file:s0"),
            ("/(vendor|system/vendor)/lib64/libsemnativecarrierfeature\\.so", "u:object_r:vendor_file:s0"),
        ]
        for pat, ctx in ovr_fc:
            if pat not in vfc_txt:
                vfc_txt += f"\n{pat}   {ctx}\n"
        vfc.write_text(vfc_txt, encoding="utf-8", newline="\n")

    # Fix com.samsung.android.kgclient (oem_5959) SELinux context lookup failure in Zygote
    plat_seapp = work_dir / "system/system/etc/selinux/plat_seapp_contexts"
    if plat_seapp.exists():
        sa_txt = plat_seapp.read_text(encoding="utf-8")
        kg_rule = "user=oem_5959 seinfo=platform name=com.samsung.android.kgclient domain=platform_app type=app_data_file levelFrom=all"
        extra_rules = []
        if "name=com.samsung.android.kgclient" not in sa_txt:
            extra_rules.append(kg_rule)
        spay_rule = "user=oem_5279 seinfo=platform name=com.samsung.android.spayfw domain=platform_app type=app_data_file levelFrom=all"
        if "name=com.samsung.android.spayfw" not in sa_txt:
            extra_rules.append(spay_rule)
        if extra_rules:
            plat_seapp.write_text(sa_txt.rstrip() + "\n" + "\n".join(extra_rules) + "\n", encoding="utf-8", newline="\n")
            print(f"  [+] Added {len(extra_rules)} OEM seapp_contexts rule(s): kgclient/spayfw")

    # Android 17 SELinuxMMAC sets ignore_mac_permissions_package=true and rejects any <signer> whose only
    # child is <package>...</package>; hoist nested <seinfo> to <signer> and strip <package> tags.
    for mp_xml in (
        work_dir / "system/system/etc/selinux/plat_mac_permissions.xml",
        work_dir / "system/system/system_ext/etc/selinux/system_ext_mac_permissions.xml",
        work_dir / "product/etc/selinux/product_mac_permissions.xml",
        work_dir / "vendor/etc/selinux/vendor_mac_permissions.xml",
        work_dir / "odm/etc/selinux/odm_mac_permissions.xml",
    ):
        if not mp_xml.exists():
            continue
        tree = ET.parse(mp_xml)
        root = tree.getroot()
        changed = False
        for signer in list(root.findall("signer")):
            pkgs = signer.findall("package")
            if not pkgs:
                continue
            changed = True
            has_seinfo = signer.find("seinfo") is not None
            for pkg in pkgs:
                if not has_seinfo:
                    nested_se = pkg.find("seinfo")
                    if nested_se is not None and nested_se.attrib.get("value"):
                        se_el = ET.Element("seinfo", {"value": nested_se.attrib["value"]})
                        signer.append(se_el)
                        has_seinfo = True
                signer.remove(pkg)
            if signer.find("seinfo") is None:
                root.remove(signer)
        if changed:
            tree.write(mp_xml, encoding="utf-8", xml_declaration=True)
            ET.parse(mp_xml)
            print(f"  [+] Adapted {mp_xml.name} for Android 17 SELinuxMMAC (hoisted nested <seinfo>, removed <package>)")

    # Prune undefined versioned typeattributes from copied 30.0.cil mappings (looping until secilc or clean)
    for mp in mappings:
        m_txt = mp.read_text(encoding="utf-8")
        used = set(re.findall(rf"\(expandtypeattribute\s+\(([a-z0-9_]+{re.escape(suffix)})\)", m_txt))
        removed = [a for a in sorted(used) if a not in declared_attrs]
        if removed:
            rem_set = set(removed)
            lines = [
                ln for ln in m_txt.splitlines()
                if not (
                    re.match(rf"^\(expandtypeattribute\s+\(([a-z0-9_]+)\)", ln)
                    and re.match(rf"^\(expandtypeattribute\s+\(([a-z0-9_]+)\)", ln).group(1) in rem_set
                )
                and not (
                    re.match(rf"^\(typeattributeset\s+([a-z0-9_]+)\s+", ln)
                    and re.match(rf"^\(typeattributeset\s+([a-z0-9_]+)\s+", ln).group(1) in rem_set
                )
            ]
            mp.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
            print(f"  Pruned {len(removed)} orphaned {suffix} attributes in {mp.name}")

    # Compile-check entire SELinux CIL policy using secilc
    cil_inputs = [
        plat_cil,
        work_dir / f"system/system/etc/selinux/mapping/{ver}.cil",
        work_dir / f"system/system/etc/selinux/mapping/{ver}.compat.cil",
        work_dir / "system/system/system_ext/etc/selinux/system_ext_sepolicy.cil",
        work_dir / f"system/system/system_ext/etc/selinux/mapping/{ver}.cil",
        work_dir / f"system/system/system_ext/etc/selinux/mapping/{ver}.compat.cil",
        work_dir / "product/etc/selinux/product_sepolicy.cil",
        work_dir / f"product/etc/selinux/mapping/{ver}.cil",
        work_dir / "vendor/etc/selinux/plat_pub_versioned.cil",
        work_dir / "vendor/etc/selinux/vendor_sepolicy.cil",
        work_dir / "odm/etc/selinux/odm_sepolicy.cil",
    ]
    # Deduplicate property_contexts, service_contexts & hwservice_contexts across partitions
    for ctx_group, cfiles in (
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
        seen_keys: set[tuple[str, bool]] = set()
        for cf in cfiles:
            if not cf.exists():
                continue
            out_lines: list[str] = []
            removed = 0
            for ln in cf.read_text(encoding="utf-8", errors="ignore").splitlines():
                st = ln.strip()
                if not st or st.startswith("#"):
                    out_lines.append(ln)
                    continue
                toks = st.split()
                key = toks[0]
                is_exact = ("exact" in toks) if ctx_group == "property_contexts" else False
                if (key, is_exact) in seen_keys:
                    out_lines.append(f"#SEC_DUPLICATE: {ln}")
                    removed += 1
                else:
                    seen_keys.add((key, is_exact))
                    out_lines.append(ln)
            if removed:
                cf.write_text("\n".join(out_lines) + "\n", encoding="utf-8", newline="\n")
                print(f"  [+] Commented out {removed} duplicate {ctx_group} entry/entries in {cf.name}")

    existing_cils = [str(p) for p in cil_inputs if p.exists()]
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(
            ["secilc", "-m", "-M", "true", "-N", "-G", "-c", "30", "-o", f"{td}/sepolicy", "-f", f"{td}/fc", *existing_cils],
            check=True,
        )
    print(f"  [PASS] secilc compiled combined SELinux policy ({len(existing_cils)} CIL files)!")


def apply_dfe_erofs_fstab_and_init(work_dir: Path, m51_sys_dir: Path) -> None:
    print("Applying Always-Decrypted (DFE) + EROFS fstab + Keymaster/stune/ueventd init fixes...")

    # 1. Strip encryption & AVB across ALL vendor/etc/fstab* and configure EROFS logical mounts
    for fstab in sorted((work_dir / "vendor/etc").glob("fstab*")):
        if not fstab.is_file():
            continue
        txt = fstab.read_text(encoding="utf-8")
        if fstab.name in ("fstab.ramplus", "fstab.emmc"):
            txt = re.sub(r"zramsize=[^,\s]+", "zramsize=0", txt)

        # Strip encryption options cleanly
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

        if fstab.name in ("fstab.default", "fstab.qcom"):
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
                    # Do NOT keep duplicate ext4/f2fs logical lines (causes first_stage_init -EBUSY panic on /product)
                else:
                    out_lines.append(ln)
            txt = "\n".join(out_lines) + "\n"

        fstab.write_text(txt, encoding="utf-8", newline="\n")

    # 2. init.rc: Keymaster 4.0 + /dev/kgsl + /dev/stune + task_profiles
    init_rc = work_dir / "system/system/etc/init/hw/init.rc"
    itxt = init_rc.read_text(encoding="utf-8")
    for old_ln, new_ln in (
        ("exec - system system -- /system/bin/vdc keymaster earlyBootEnded", "# exec - system system -- /system/bin/vdc keymaster earlyBootEnded"),
        ("wait_for_prop keystore.module_hash.sent true", "setprop keystore.module_hash.sent true"),
        ("start odsign", "# start odsign"),
        ("wait_for_prop odsign.key.done 1", "setprop odsign.key.done 1"),
        ("wait_for_prop odsign.verification.done 1", "setprop odsign.verification.done 1"),
    ):
        itxt = itxt.replace(old_ln, new_ln)

    itxt = "\n".join(ln for ln in itxt.splitlines() if "ro.hwui.use_vulkan" not in ln) + "\n"

    if "chmod 0666 /dev/kgsl-3d0" not in itxt:
        gpu_block = (
            "on init\n"
            "    chmod 0666 /dev/kgsl-3d0\n"
            "    chown system graphics /dev/kgsl-3d0\n"
            "    restorecon /dev/kgsl-3d0\n"
            "    chmod 0666 /dev/kgsl\n"
            "    chown system graphics /dev/kgsl\n"
            "    restorecon /dev/kgsl\n"
            "    chmod 0664 /dev/ion\n"
            "    chown system system /dev/ion\n"
            "    restorecon /dev/ion"
        )
        itxt = itxt.replace("on init", gpu_block, 1)

    if "/dev/stune/foreground" not in itxt:
        stune_block = (
            "    mkdir /dev/socket/ot-daemon 0770 thread_network thread_network\n\n"
            "    # Create energy-aware scheduler tuning nodes\n"
            "    mkdir /dev/stune/foreground\n"
            "    mkdir /dev/stune/background\n"
            "    mkdir /dev/stune/top-app\n"
            "    mkdir /dev/stune/rt\n"
            "    chown system system /dev/stune\n"
            "    chown system system /dev/stune/foreground\n"
            "    chown system system /dev/stune/background\n"
            "    chown system system /dev/stune/top-app\n"
            "    chown system system /dev/stune/rt\n"
            "    chown system system /dev/stune/tasks\n"
            "    chown system system /dev/stune/foreground/tasks\n"
            "    chown system system /dev/stune/background/tasks\n"
            "    chown system system /dev/stune/top-app/tasks\n"
            "    chown system system /dev/stune/rt/tasks\n"
            "    chown system system /dev/stune/cgroup.procs\n"
            "    chown system system /dev/stune/foreground/cgroup.procs\n"
            "    chown system system /dev/stune/background/cgroup.procs\n"
            "    chown system system /dev/stune/top-app/cgroup.procs\n"
            "    chown system system /dev/stune/rt/cgroup.procs\n"
            "    chmod 0664 /dev/stune/tasks\n"
            "    chmod 0664 /dev/stune/foreground/tasks\n"
            "    chmod 0664 /dev/stune/background/tasks\n"
            "    chmod 0664 /dev/stune/top-app/tasks\n"
            "    chmod 0664 /dev/stune/rt/tasks\n"
            "    chmod 0664 /dev/stune/cgroup.procs\n"
            "    chmod 0664 /dev/stune/foreground/cgroup.procs\n"
            "    chmod 0664 /dev/stune/background/cgroup.procs\n"
            "    chmod 0664 /dev/stune/top-app/cgroup.procs\n"
            "    chmod 0664 /dev/stune/rt/cgroup.procs\n\n"
            "    mkdir /dev/stune/audio-app\n"
            "    chown system system /dev/stune/audio-app\n"
            "    chown system system /dev/stune/audio-app/tasks\n"
            "    chmod 0664 /dev/stune/audio-app/tasks\n\n"
            "    mkdir /dev/stune/camera-daemon\n"
            "    chown system system /dev/stune/camera-daemon\n"
            "    chown system system /dev/stune/camera-daemon/tasks\n"
            "    chown system system /dev/stune/camera-daemon/cgroup.procs\n"
            "    chmod 0664 /dev/stune/camera-daemon/tasks\n"
            "    chmod 0664 /dev/stune/camera-daemon/cgroup.procs\n"
            "    write /dev/stune/camera-daemon/schedtune.boost 15\n"
            "    write /dev/stune/camera-daemon/schedtune.prefer_idle 1\n\n"
            "    mkdir /dev/stune/nnapi-hal\n"
            "    chown system system /dev/stune/nnapi-hal\n"
            "    chown system system /dev/stune/nnapi-hal/tasks\n"
            "    chown system system /dev/stune/nnapi-hal/cgroup.procs\n"
            "    chmod 0664 /dev/stune/nnapi-hal/tasks\n"
            "    chmod 0664 /dev/stune/nnapi-hal/cgroup.procs\n"
            "    write /dev/stune/nnapi-hal/schedtune.boost 1\n"
            "    write /dev/stune/nnapi-hal/schedtune.prefer_idle 1"
        )
        if "mkdir /dev/socket/ot-daemon" in itxt:
            itxt = itxt.replace("    mkdir /dev/socket/ot-daemon 0770 thread_network thread_network", stune_block, 1)
        else:
            itxt = itxt.replace("on early-init", "on early-init\n" + stune_block, 1)

    init_rc.write_text(itxt, encoding="utf-8", newline="\n")

    for tp_name in ("cgroups_28.json", "cgroups_29.json", "cgroups_30.json", "task_profiles_28.json", "task_profiles_29.json", "task_profiles_30.json"):
        src_tp = m51_sys_dir / "system/etc/task_profiles" / tp_name
        if src_tp.exists():
            dst_tp = work_dir / "system/system/etc/task_profiles" / tp_name
            dst_tp.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_tp, dst_tp)

    sf_rc = work_dir / "system/system/etc/init/surfaceflinger.rc"
    if sf_rc.exists() and "chmod 0666 /dev/kgsl-3d0" not in sf_rc.read_text(encoding="utf-8"):
        sf_rc.write_text(
            sf_rc.read_text(encoding="utf-8")
            + "\non early-boot\n    chmod 0666 /dev/kgsl-3d0\n    chown system graphics /dev/kgsl-3d0\n    restorecon /dev/kgsl-3d0\n",
            encoding="utf-8",
            newline="\n",
        )

    nfc_rc = work_dir / "system/system/etc/init/nfc_persist.rc"
    nfc_rc.write_text(
        "on boot\n"
        "    setprop persist.device_config.nfc.nfc_default_on false\n"
        "    setprop persist.device_config.nfc.nfc_state_change_during_boot_completed_enabled false\n\n"
        "on property:sys.boot_completed=1\n"
        '    exec_background - system system -- /system/bin/sh -c "if [ \\"$(settings get global nfc_on 2>/dev/null)\\" = \\"0\\" ]; then svc nfc disable; fi"\n',
        encoding="utf-8",
        newline="\n",
    )

    # 3. ueventd.rc (system + vendor) + camera sysfs diff
    sys_uev = work_dir / "system/system/etc/ueventd.rc"
    if sys_uev.exists():
        u_txt = sys_uev.read_text(encoding="utf-8")
        if "import /vendor/ueventd.rc" not in u_txt:
            u_txt = "import /vendor/ueventd.rc\n" + u_txt
        if "/dev/kgsl-3d0" not in u_txt:
            u_txt += (
                "\n# Qualcomm SM7150 Core Hardware Nodes\n"
                "/dev/kgsl                 0666   system     system\n"
                "/dev/kgsl-3d0             0666   system     graphics\n"
                "/dev/ion                  0664   system     system\n"
                "/dev/qseecom              0660   system     drmrpc\n"
                "/dev/adsprpc-smd          0664   system     system\n"
                "/dev/adsprpc-smd-secure   0664   system     system\n"
                "/dev/msm_rotator          0660   system     graphics\n"
                "/dev/hw_random            0660   system     system\n"
                "/dev/media*               0660   system     camera\n"
                "/dev/v4l-subdev*          0660   system     camera\n"
                "/dev/video*               0660   system     camera\n"
            )
        sys_uev.write_text(u_txt, encoding="utf-8", newline="\n")

    vnd_uev = work_dir / "vendor/ueventd.rc"
    cam_diff = (M51_RES_DIR / "camera/ueventd.rc.diff").read_text(encoding="utf-8")
    if vnd_uev.exists() and "SVC_rear_module" not in vnd_uev.read_text(encoding="utf-8"):
        vnd_uev.write_text(vnd_uev.read_text(encoding="utf-8") + "\n" + cam_diff, encoding="utf-8", newline="\n")
        vnd_etc_uev = work_dir / "vendor/etc/ueventd.rc"
        vnd_etc_uev.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(vnd_uev, vnd_etc_uev)


def apply_props_and_floating_features(work_dir: Path) -> None:
    print("Applying build.prop & floating_feature.xml adaptations...")
    sys_prop = work_dir / "system/system/build.prop"
    prd_prop = work_dir / "product/etc/build.prop"
    vnd_prop = work_dir / "vendor/build.prop"
    vnd_def_prop = work_dir / "vendor/default.prop"
    odm_prop = work_dir / "odm/etc/build.prop"

    # Always Decrypted (DFE) + remove FRP
    _set_prop(sys_prop, "ro.crypto.state", "unencrypted")
    _set_prop(sys_prop, "ro.crypto.type", "none")
    _set_prop(sys_prop, "ro.frp.pst", None)
    _set_prop(vnd_prop, "ro.crypto.state", "unencrypted")
    _set_prop(vnd_prop, "ro.crypto.type", "none")
    _set_prop(vnd_prop, "ro.crypto.override", "false")
    _set_prop(vnd_prop, "ro.frp.pst", None)
    if vnd_def_prop.exists():
        _set_prop(vnd_def_prop, "ro.frp.pst", None)
    if odm_prop.exists():
        _set_prop(odm_prop, "ro.frp.pst", None)

    # Enforce 64-bit Zygote (S26U only has init.zygote64.rc / app_process64) and clean app ABI lists
    _set_prop(sys_prop, "ro.zygote", "zygote64")
    _set_prop(sys_prop, "ro.product.cpu.abilist", "arm64-v8a")
    _set_prop(sys_prop, "ro.product.cpu.abilist32", "")
    _set_prop(sys_prop, "ro.product.cpu.abilist64", "arm64-v8a")
    if vnd_def_prop.exists():
        _set_prop(vnd_def_prop, "ro.zygote", "zygote64")
        _set_prop(vnd_def_prop, "ro.vendor.product.cpu.abilist", "arm64-v8a")
        _set_prop(vnd_def_prop, "ro.vendor.product.cpu.abilist32", "")
        _set_prop(vnd_def_prop, "ro.vendor.product.cpu.abilist64", "arm64-v8a")
    _set_prop(vnd_prop, "ro.vendor.product.cpu.abilist", "arm64-v8a")
    _set_prop(vnd_prop, "ro.vendor.product.cpu.abilist32", "")
    _set_prop(vnd_prop, "ro.vendor.product.cpu.abilist64", "arm64-v8a")
    if odm_prop.exists():
        _set_prop(odm_prop, "ro.odm.product.cpu.abilist", "arm64-v8a")
        _set_prop(odm_prop, "ro.odm.product.cpu.abilist32", "")
        _set_prop(odm_prop, "ro.odm.product.cpu.abilist64", "arm64-v8a")

    # M51 Display (420 DPI for 6.7" 1080x2400 — fixes 213dpi fallback), SkiaGL blur, Edge Lighting, Dexopt, RIL, Emulated Storage, Audio & Media
    sys_updates = {
        "ro.build.version.oneui": "90500",
        "ro.build.version.sep": "180500",
        "ro.factory.model": "SM-A715F",
        "ro.netflix.bsp_rev": "Q7250-19133-1",
        "ro.sf.lcd_density": "420",
        "ro.sf.init.lcd_density": "420",
        "media.extractor.sec.pcm-32bit": None,
        "ro.sf.blurs_are_expensive": None,
        "debug.renderengine.backend": None,
        "debug.egl.hw": "1",
        "debug.sf.hw": "1",
        "debug.sf.disable_backpressure": None,
        "dalvik.vm.dexopt.thermal-cutoff": "0",
        "debug.hwui.use_buffer_age": "false",
        "debug.hwui.skia_atrace_enabled": "false",
        "ro.hwui.use_vulkan": "false",
        "debug.hwui.renderer": "skiagl",
        "ro.surface_flinger.supports_background_blur": "1",
        "ro.surface_flinger.use_content_detection_for_refresh_rate": "false",
        "persist.sys.unica.nativeblur": "true",
        "persist.sys.unica.pif": "true",
        "persist.sys.pif.version": "20261205",
        "persist.sys.pif.product": "bluejay_beta",
        "persist.sys.pif.device": "bluejay",
        "persist.sys.pif.manufacturer": "Google",
        "persist.sys.pif.brand": "google",
        "persist.sys.pif.model": "Pixel 6a",
        "persist.sys.pif.release": "CANARY",
        "persist.sys.pif.incremental": "17159518",
        "persist.sys.pif.id": "ZP11.261120.006",
        "persist.sys.pif.fingerprint": "google/bluejay_beta/bluejay:CANARY/ZP11.261120.006/17159518:user/release-keys",
        "persist.sys.pif.security_patch": "2026-12-05",
        "persist.sys.pif.first_api_level": "32",
        "persist.dbg.volte_avail_ovr": "1",
        "persist.dbg.ims_volte_enable": "1",
        "persist.dbg.vt_avail_ovr": "1",
        "persist.dbg.wfc_avail_ovr": "1",
        "persist.radio.volte_enable": "1",
        "persist.sys.ims.supportmmtel1": "1",
        "persist.sys.ims.supportmmtel2": "1",
        "renderthread.skia.reduceopstasksplitting": "true",
        "ro.surface_flinger.max_frame_buffer_acquired_buffers": "3",
        "persist.sys.scrollingcache": "3",
        "debug.performance.tuning": "1",
        "video.accelerate.hw": "1",
        "ro.sys.fw.bg_apps_limit": "24",
        "ro.config.max_starting_bg": "2",
        "debug.sf.early_phase_offset_ns": None,
        "debug.sf.early_app_phase_offset_ns": None,
        "sys.sysctl.swappiness": "100",
        "ro.slmk.dha_cached_max": "16",
        "ro.slmk.dha_empty_max": "16",
        "ro.slmk.custom_sw_limit": "2048",
        "ro.slmk.upgrade_pressure": "80",
        "ro.slmk.freelimit_val": "11",
        "ro.lmk.swap_free_low_percentage": "10",
        "ro.slmk.swap_free_low_percentage": "10",
        "dalvik.vm.dex2oat-threads": "4",
        "dalvik.vm.boot-dex2oat-threads": "8",
        "dalvik.vm.image-dex2oat-threads": "6",
        "dalvik.vm.dex2oat-cpu-set": "0,1,2,3,4,5",
        "dalvik.vm.boot-dex2oat-cpu-set": "0,1,2,3,4,5,6,7",
        "dalvik.vm.background-dex2oat-threads": "2",
        "dalvik.vm.background-dex2oat-cpu-set": "0,1,2,3",
        "dalvik.vm.dex2oat64.enabled": "true",
        "dalvik.vm.heapgrowthlimit": "384m",
        "dalvik.vm.heapsize": "512m",
        "dalvik.vm.heapminfree": "8m",
        "dalvik.vm.heapmaxfree": "32m",
        "media.stagefright.thumbnail.prefer_hw_codecs": "true",
    }
    for k, v in sys_updates.items():
        _set_prop(sys_prop, k, v)

    _set_prop(prd_prop, "ro.build.version.oneui", "90500")
    _set_prop(prd_prop, "ro.build.version.sep", "180500")
    _set_prop(prd_prop, "ro.sf.lcd_density", "420")
    _set_prop(prd_prop, "ro.frp.pst", None)

    vnd_updates = {
        "ro.build.version.oneui": "90500",
        "ro.build.version.sep": "180500",
        "ro.sf.lcd_density": "420",
        "ro.sf.init.lcd_density": "420",
        "vendor.display.lcd_density": "420",
        "vendor.display.enable_optimize_refresh": "0",
        "ro.crypto.dm_default_key.options_format.version": "2",
        "ro.crypto.volume.metadata.method": "dm-default-key",
        "ro.crypto.volume.options": "::v2",
        "ro.security.ese.cosname": "JCOP4.0_0050534A",
        "vendor.audio.offload.buffer.size.kb": "256",
        "debug.sf.latch_unsignaled": "1",
        "debug.sf.disable_backpressure": None,
        "vendor.display.disable_excl_rect_partial_fb": "1",
        "vendor.display.use_smooth_motion": "0",
        "debug.sf.enable_advanced_sf_phase_offset": "0",
        "vendor.display.disable_offline_rotator": "1",
        "vendor.display.enable_async_powermode": "0",
        "vendor.display.enable_early_wakeup": "0",
        "external_storage.projid.enabled": "1",
        "external_storage.casefold.enabled": "1",
        "external_storage.sdcardfs.enabled": "0",
        "persist.sys.fuse.passthrough.enable": "true",
        "dalvik.vm.dex2oat64.enabled": "true",
        "debug.egl.hw": "1",
        "debug.sf.hw": "1",
        "ro.hwui.use_vulkan": "false",
        "debug.hwui.renderer": "skiagl",
        "ro.surface_flinger.supports_background_blur": "1",
        "ro.surface_flinger.use_content_detection_for_refresh_rate": "false",
        "persist.sys.unica.nativeblur": "true",
        "renderthread.skia.reduceopstasksplitting": "true",
        "ro.surface_flinger.max_frame_buffer_acquired_buffers": "3",
        "sys.sysctl.swappiness": "100",
        "ro.slmk.dha_cached_max": "16",
        "ro.slmk.dha_empty_max": "16",
        "ro.slmk.custom_sw_limit": "2048",
        "ro.slmk.upgrade_pressure": "80",
        "ro.slmk.freelimit_val": "11",
        "ro.lmk.swap_free_low_percentage": "10",
        "ro.slmk.swap_free_low_percentage": "10",
        "ro.sf.blurs_are_expensive": None,
        "debug.renderengine.backend": None,
        "media.stagefright.thumbnail.prefer_hw_codecs": "true",
    }
    for k, v in vnd_updates.items():
        _set_prop(vnd_prop, k, v)

    # Preserve ALL S26U AI/Bixby/Search Intelligence/Gallery features while setting M51 HW & AI/NowBrief flags
    ff_updates = {
        "SEC_FLOATING_FEATURE_AUDIO_CONFIG_RECORDALIVE_LIB_VERSION": "07010",
        "SEC_FLOATING_FEATURE_AUDIO_NUMBER_OF_SPEAKER": "2",
        "SEC_FLOATING_FEATURE_AUDIO_SUPPORT_DUAL_SPEAKER": "TRUE",
        "SEC_FLOATING_FEATURE_COMMON_CONFIG_MDNIE_MODE": "62481",
        "SEC_FLOATING_FEATURE_CAMERA_CONFIG_CAMID_WIDE": "0",
        "SEC_FLOATING_FEATURE_CAMERA_CONFIG_CAMID_UW": "50",
        "SEC_FLOATING_FEATURE_CAMERA_CONFIG_CAMID_MACRO": "54",
        "SEC_FLOATING_FEATURE_CAMERA_CONFIG_CAMID_TELE2": "-1",
        "SEC_FLOATING_FEATURE_CAMERA_CONFIG_CAMID_TELE_STANDARD_CROP": "-1",
        "SEC_FLOATING_FEATURE_CAMERA_CONFIG_CAMID_TELE_BINNING": "-1",
        "SEC_FLOATING_FEATURE_CAMERA_CONFIG_CAMID_BOKEH": "-1",
        "SEC_FLOATING_FEATURE_DVFSAPP_CONFIG_DVFS_POLICY_FILENAME": "dvfs_policy_sm7150_xx",
        "SEC_FLOATING_FEATURE_DVFSAPP_CONFIG_SSRM_POLICY_FILENAME": "siop_m51_sm7150",
        "SEC_FLOATING_FEATURE_BIOAUTH_CONFIG_FINGERPRINT_FEATURE": "google_touch_side,settings=3,navi=1",
        "SEC_FLOATING_FEATURE_LCD_CONFIG_COLOR_WEAKNESS_SOLUTION": "3",
        "SEC_FLOATING_FEATURE_LCD_CONFIG_CONTROL_AUTO_BRIGHTNESS": "3",
        "SEC_FLOATING_FEATURE_LCD_CONFIG_HFR_DEFAULT_REFRESH_RATE": "60",
        "SEC_FLOATING_FEATURE_LCD_CONFIG_HFR_MODE": "0",
        "SEC_FLOATING_FEATURE_LCD_SUPPORT_MDNIE_HW": "TRUE",
        "SEC_FLOATING_FEATURE_LCD_SUPPORT_EXTRA_BRIGHTNESS": "TRUE",
        "SEC_FLOATING_FEATURE_RIL_CONFIG_SOLUTIONS": "onebinary embms_qc",
        "SEC_FLOATING_FEATURE_COMMON_CONFIG_AI_VERSION": "20263",
        "SEC_FLOATING_FEATURE_FRAMEWORK_SUPPORT_PERSONALIZED_DATA_CORE": "TRUE",
        "SEC_FLOATING_FEATURE_FRAMEWORK_SUPPORT_AI_BRIEF_FOR_UT": "TRUE",
        "SEC_FLOATING_FEATURE_FRAMEWORK_SUPPORT_NOW_BRIEF": "TRUE",
        "SEC_FLOATING_FEATURE_FRAMEWORK_SUPPORT_SMART_SUGGESTIONS_WIDGET": "TRUE",
        "SEC_FLOATING_FEATURE_SYSTEMUI_SUPPORT_BRIEF_NOTIFICATION": "TRUE",
        "SEC_FLOATING_FEATURE_GENAI_CONFIG_LLM_VERSION": "1.70",
        "SEC_FLOATING_FEATURE_MSCH_SUPPORT_NLSEARCH": "TRUE",
        "SEC_FLOATING_FEATURE_COMMON_SUPPORT_APP_LOCK": "TRUE",
        "SEC_FLOATING_FEATURE_FRAMEWORK_SUPPORT_APP_LOCK": "TRUE",
        "SEC_FLOATING_FEATURE_LOCKSCREEN_CONFIG_WALLPAPER_STYLE": "VIDEO,COVER_MP4,BLOOM",
        "SEC_FLOATING_FEATURE_COMMON_CONFIG_WALLPAPER_STYLE": "BLOOM",
        "SEC_FLOATING_FEATURE_LOCKSCREEN_SUPPORT_WALLPAPER_EFFECT": "TRUE",
        "SEC_FLOATING_FEATURE_LOCKSCREEN_SUPPORT_DEPTH_EFFECT": "TRUE",
        "SEC_FLOATING_FEATURE_GRAPHICS_SUPPORT_3D_SURFACE_TRANSITION": "TRUE",
        "SEC_FLOATING_FEATURE_GRAPHICS_SUPPORT_3D_SURFACE_TRANSITION_FLAG": "TRUE",
        "SEC_FLOATING_FEATURE_GRAPHICS_SUPPORT_CAPTURED_BLUR": "TRUE",
        "SEC_FLOATING_FEATURE_GRAPHICS_SUPPORT_PARTIAL_BLUR": "TRUE",
        # Remove foundational_segmentation (broken SNPE 2.46 NPU lib) so stock PhotoEditor_AIFull
        # switches cleanly to AILassoWrapper + AIEraserReleaseOnStopWrapper using the bundled
        # CPU/GPU TFLite models in /system/etc/objectremoval/db/ (matches UN1CA M51).
        "SEC_FLOATING_FEATURE_VIDEO_CONFIG_VIDEO_CLIPPING_MODE": None,
    }
    for ff in (work_dir / "system/system/etc/floating_feature.xml", work_dir / "vendor/etc/floating_feature.xml"):
        if not ff.exists():
            continue
        for k, v in ff_updates.items():
            _set_floating_feature(ff, k, v)
        ET.parse(ff)


def adapt_camera_audio_codecs_perf_and_perms(work_dir: Path, m51_sys_dir: Path) -> None:
    print("Adapting Camera, Audio, Codecs, DVFS/Perf & GenUI permissions...")

    # Camera feature XML
    cam_xml = work_dir / "system/system/cameradata/camera-feature.xml"
    cam_xml.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(M51_RES_DIR / "camera/camera-feature.xml", cam_xml)
    ET.parse(cam_xml)

    # Copy any M51-specific camera helper libs from M51 stock system if absent in S26U
    for clib in (
        "liblow_light_hdr.arcsoft.so",
        "libhigh_dynamic_range.arcsoft.so",
        "libhumantracking.arcsoft.so",
        "libhumantracking_util.camera.samsung.so",
        "libveengine.arcsoft.so",
    ):
        dst = work_dir / "system/system/lib64" / clib
        if not dst.exists():
            for cand in (m51_sys_dir / "system/lib64" / clib, m51_sys_dir / "lib64" / clib):
                if cand.exists():
                    shutil.copy2(cand, dst)
                    break

    # Codecs: remove legacy OMX AVC, bump encoder input buffer pool (11 -> 16) for 4K30 stability,
    # and patch c2 seccomp policy
    for mf in (work_dir / "vendor/etc").glob("media_codecs*.xml"):
        txt = mf.read_text(encoding="utf-8")
        new_txt = re.sub(
            r'\s*<MediaCodec\s+name="OMX\.qcom\.video\.decoder\.avc(?:\.secure)?"[^>]*>.*?</MediaCodec>',
            "",
            txt,
            flags=re.DOTALL,
        )
        new_txt = re.sub(
            r'(<Setting\s+name="max-video-encoder-input-buffers"\s+value=")11(")',
            r'\g<1>16\2',
            new_txt,
        )
        if new_txt != txt:
            mf.write_text(new_txt, encoding="utf-8", newline="\n")
            ET.parse(mf)

    c2_pol = work_dir / "vendor/etc/seccomp_policy/samsung.software.media.c2-base-policy"
    if c2_pol.exists():
        c2_pol.write_text(c2_pol.read_text(encoding="utf-8").replace("mremap: arg3 == 3", "mremap: 1"), encoding="utf-8")

    # Audio mixer volume boost 85 -> 90
    for mp in (work_dir / "vendor/etc").glob("mixer_paths*.xml"):
        txt = mp.read_text(encoding="utf-8")
        new_txt = re.sub(
            r'(<ctl\s+name="WSA_RX[01]\s+Digital Volume"[^>]*\bvalue=")[^"]*(")',
            r'\g<1>90\2',
            txt,
        )
        if new_txt != txt:
            mp.write_text(new_txt, encoding="utf-8", newline="\n")
            ET.parse(mp)

    # Enable safe Dual / Stereo Speaker on Galaxy M51 media playback (bottom WSA speaker + top RX earpiece).
    # Leaves <path name="spk"/> (used by call-speaker / voip / wifi-call-speaker) and <path name="handset"/>
    # completely stock so calls stay clear with zero echo. Explicitly sets RDAC3_MUX=RX1 + RX_EAR Mode=ON
    # (both default OFF/ZERO on M51 mixer files!) across idp, qrd, and wcd9375qrd.
    mm_routes = (
        ("deep-buffer-playback speaker", "MultiMedia1"),
        ("primary-playback speaker", "MultiMedia11"),
        ("low-latency-playback speaker", "MultiMedia5"),
        ("audio-ull-playback speaker", "MultiMedia8"),
        ("compress-offload-playback speaker", "MultiMedia4"),
        ("compress-offload-playback2 speaker", "MultiMedia7"),
        ("mmap-playback speaker", "MultiMedia16"),
    )
    for mp_name in ("mixer_paths_idp.xml", "mixer_paths_qrd.xml", "mixer_paths_wcd9375qrd.xml"):
        mp_file = work_dir / "vendor/etc" / mp_name
        if not mp_file.exists():
            continue
        mt = mp_file.read_text(encoding="utf-8")
        m_spk = re.search(r'(<path name="speaker">)(.*?)(</path>)', mt, re.S)
        if not m_spk:
            continue
        spk_body = m_spk.group(2)
        if 'name="RX_EAR Mode"' not in spk_body:
            if '<path name="spk"' in spk_body:
                ear_ctls = (
                    '\n        <path name="rcv" />'
                    '\n        <ctl name="RDAC3_MUX" value="RX1" />'
                    '\n        <ctl name="RX_EAR Mode" value="ON" />'
                    '\n        <ctl name="RX_RX0 Digital Volume" value="84" />'
                    '\n        <ctl name="EAR PA Gain" value="G_6_DB" />\n    '
                )
            else:
                ear_ctls = (
                    '\n        <ctl name="RX_MACRO RX0 MUX" value="AIF1_PB" />'
                    '\n        <ctl name="RX_CDC_DMA_RX_0 Channels" value="One" />'
                    '\n        <ctl name="RX INT0_1 MIX1 INP0" value="RX0" />'
                    '\n        <ctl name="RX INT0 DEM MUX" value="CLSH_DSM_OUT" />'
                    '\n        <ctl name="EAR_RDAC Switch" value="1" />'
                    '\n        <ctl name="RDAC3_MUX" value="RX1" />'
                    '\n        <ctl name="RX_EAR Mode" value="ON" />'
                    '\n        <ctl name="RX_RX0 Digital Volume" value="84" />\n    '
                )
            new_spk_body = spk_body.rstrip() + ear_ctls
            mt = mt[:m_spk.start(2)] + new_spk_body + mt[m_spk.end(2):]
        added_routes = 0
        target_routes = mm_routes if mp_name == "mixer_paths_idp.xml" else tuple(
            (p.replace(" speaker", ""), mm) for p, mm in mm_routes
        ) + (
            ("compress-offload-playback3", "MultiMedia10"),
            ("compress-offload-playback4", "MultiMedia11"),
            ("compress-offload-playback5", "MultiMedia12"),
            ("compress-offload-playback6", "MultiMedia13"),
            ("compress-offload-playback7", "MultiMedia14"),
            ("compress-offload-playback8", "MultiMedia15"),
            ("compress-offload-playback9", "MultiMedia16"),
        )
        for p_name, mm in target_routes:
            wsa_ctl = f'<ctl name="WSA_CDC_DMA_RX_0 Audio Mixer {mm}" value="1" />'
            rx_ctl = f'<ctl name="RX_CDC_DMA_RX_0 Audio Mixer {mm}" value="1" />'
            m_blk = re.search(rf'(<path name="{re.escape(p_name)}">)(.*?)(</path>)', mt, re.S)
            if m_blk and wsa_ctl in m_blk.group(2) and rx_ctl not in m_blk.group(2):
                new_body = m_blk.group(2).rstrip() + f"\n        {rx_ctl}\n    "
                mt = mt[:m_blk.start(2)] + new_body + mt[m_blk.end(2):]
                added_routes += 1
        mp_file.write_text(mt, encoding="utf-8", newline="\n")
        ET.parse(mp_file)
        print(f"  [+] Enabled Dual/Stereo Speaker in {mp_name} (RDAC3_MUX=RX1, RX_EAR Mode=ON, vol=80, +{added_routes} media routes)")

    # GenUI permissions for SystemUI + AODService Now Brief cards
    sysui_perm = work_dir / "system/system/system_ext/etc/permissions/com.android.systemui.xml"
    if sysui_perm.exists():
        pt = sysui_perm.read_text(encoding="utf-8")
        if "BIND_GENUI_SERVICE" not in pt:
            pt = pt.replace(
                '<privapp-permissions package="com.android.systemui">',
                '<privapp-permissions package="com.android.systemui">\n        <permission name="com.samsung.android.smartsuggestions.permission.BIND_GENUI_SERVICE"/>',
                1,
            )
            sysui_perm.write_text(pt, encoding="utf-8", newline="\n")
            ET.parse(sysui_perm)

    aod_perm = work_dir / "system/system/etc/permissions/privapp-permissions-com.samsung.android.app.aodservice.xml"
    if aod_perm.exists():
        at = aod_perm.read_text(encoding="utf-8")
        if "BIND_GENUI_SERVICE" not in at:
            at = at.replace(
                '<privapp-permissions package="com.samsung.android.app.aodservice">',
                '<privapp-permissions package="com.samsung.android.app.aodservice">\n'
                '        <permission name="com.samsung.android.smartsuggestions.permission.BIND_GENUI_SERVICE"/>\n'
                '        <permission name="com.samsung.android.smartsuggestions.search.permission.READ"/>\n'
                '        <permission name="com.samsung.android.smartsuggestions.search.permission.WRITE"/>\n'
                '        <permission name="com.samsung.android.smartsuggestions.search.permission.UPDATE_INDEX"/>',
                1,
            )
            aod_perm.write_text(at, encoding="utf-8", newline="\n")
            ET.parse(aod_perm)

    # Perf & Hyper tuning
    perf_xml = work_dir / "vendor/etc/perf/perfboostsconfig.xml"
    if perf_xml.exists():
        tree = ET.parse(perf_xml)
        pb = tree.getroot().find("PerfBoost")
        if pb is not None and not any(c.get("Id") == "0x00001087" and c.get("Target") == "msmsteppe" for c in pb.findall("Config")):
            cfg = ET.Element("Config", {
                "Id": "0x00001087",
                "Type": "1",
                "Enable": "true",
                "Timeout": "0",
                "Target": "msmsteppe",
                "Resources": "0x40800000, 1324, 0x40800100, 1248",
            })
            pb.append(cfg)
            tree.write(perf_xml, encoding="utf-8", xml_declaration=True)

    hyper_json = work_dir / "vendor/etc/hyper/config_vendor.json"
    if hyper_json.exists():
        data = json.loads(hyper_json.read_text(encoding="utf-8"))
        changed = False
        for hint in data.get("Hints", []):
            if hint.get("Hint") == "IMS_VIDEO_ENGINE_AI_SCALER":
                for res in hint.get("ResoureList", []):
                    if res.get("Resource") == "GPUMaxFreq" and res.get("Value") == "377":
                        res["Value"] = "700"
                        changed = True
        if changed:
            hyper_json.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")

    # Unlock full CPU/GPU clocks, reduce kswapd0 thrash, and bump I/O readahead buffers after boot
    perf_rc = work_dir / "system/system/etc/init/leviathan_perf.rc"
    perf_rc.parent.mkdir(parents=True, exist_ok=True)
    perf_rc.write_text(
        "on property:sys.boot_completed=1\n"
        "    # Balanced UFS read-ahead (avoids random 4K read amplification after boot)\n"
        "    write /sys/block/sda/queue/read_ahead_kb 512\n"
        "    write /sys/block/mmcblk0/queue/read_ahead_kb 512\n"
        "    # Unlock full CPU max frequencies on SM7150 (little 0-5 @ 1.8GHz, big 6-7 @ 2.2GHz)\n"
        "    write /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor schedutil\n"
        "    write /sys/devices/system/cpu/cpu6/cpufreq/scaling_governor schedutil\n"
        "    write /sys/devices/system/cpu/cpu0/cpufreq/scaling_max_freq 1804800\n"
        "    write /sys/devices/system/cpu/cpu6/cpufreq/scaling_max_freq 2208000\n"
        "    write /sys/devices/system/cpu/cpu0/cpufreq/schedutil/up_rate_limit_us 500\n"
        "    write /sys/devices/system/cpu/cpu0/cpufreq/schedutil/down_rate_limit_us 20000\n"
        "    write /sys/devices/system/cpu/cpu6/cpufreq/schedutil/up_rate_limit_us 500\n"
        "    write /sys/devices/system/cpu/cpu6/cpufreq/schedutil/down_rate_limit_us 20000\n"
        "    # Full stock Adreno 618 GPU (700 MHz max; 750 MHz caused GMU faults/KP on speed-bin 146)\n"
        "    write /sys/class/kgsl/kgsl-3d0/devfreq/governor msm-adreno-tz\n"
        "    write /sys/class/kgsl/kgsl-3d0/force_clk_on 0\n"
        "    # Keep camera-daemon/encoder responsive during 4K30 recording\n"
        "    write /dev/stune/camera-daemon/schedtune.boost 15\n"
        "    write /dev/stune/camera-daemon/schedtune.prefer_idle 1\n"
        "    # Stop userspace thermal-engine throttling (kernel critical shutdown stays active)\n"
        "    stop thermal-engine\n"
        "    # Stop crashing perfetto traced daemon loop (was respawning 25x/sec and burning CPU)\n"
        "    setprop persist.traced.enable 0\n"
        "    setprop debug.perfmond.default.perfetto 0\n"
        "    stop traced\n"
        "    stop traced_probes\n"
        "on early-boot\n"
        "    # Apply VM reclaim tuning early so post-boot unlock doesn't thrash kswapd0\n"
        "    write /proc/sys/vm/swappiness 100\n"
        "    write /proc/sys/vm/vfs_cache_pressure 50\n"
        "    write /proc/sys/vm/dirty_ratio 15\n"
        "    write /proc/sys/vm/watermark_scale_factor 20\n"
        "    write /proc/sys/vm/extra_free_kbytes 32768\n"
        "    write /proc/sys/vm/dirty_background_ratio 5\n"
        "    setprop persist.traced.enable 0\n"
        "    setprop secmm.codecsolution.ready 0\n"
        "    setprop debug.perfmond.default.perfetto 0\n"
        "on property:secmm.codecsolution.ready=1\n"
        "    setprop secmm.codecsolution.ready 0\n"
        "on property:init.svc.traced=running\n"
        "    stop traced\n"
        "on property:init.svc.traced_probes=running\n"
        "    stop traced_probes\n",
        encoding="utf-8",
        newline="\n",
    )
    print("  [+] Installed /system/etc/init/leviathan_perf.rc for CPU/GPU/IO/VM tuning")

    # Pre-install bundled user apps from resources/m51/apps/ (preserving original signatures)
    bundled_onefluid = Path(__file__).resolve().parent.parent / "resources/m51/apps/OneFluid.apk"
    if bundled_onefluid.is_file():
        import zipfile
        app_dir = work_dir / "system/system/app/OneFluid"
        if app_dir.exists():
            shutil.rmtree(app_dir)
        app_dir.mkdir(parents=True, exist_ok=True)
        dst_of = app_dir / "OneFluid.apk"
        shutil.copy2(bundled_onefluid, dst_of)
        dst_of.chmod(0o644)
        lib_dir = app_dir / "lib/arm64"
        extracted_libs = 0
        with zipfile.ZipFile(bundled_onefluid, "r") as zf:
            for member in zf.namelist():
                if member.startswith("lib/arm64-v8a/") and member.endswith(".so"):
                    lib_dir.mkdir(parents=True, exist_ok=True)
                    out_so = lib_dir / Path(member).name
                    out_so.write_bytes(zf.read(member))
                    out_so.chmod(0o644)
                    extracted_libs += 1
        print(f"  [+] Pre-installed OneFluid.apk -> /system/app/OneFluid/ ({extracted_libs} arm64 libs extracted)")
        allow_xml = work_dir / "system/system/etc/sysconfig/onefluid-allowed-preload.xml"
        allow_xml.parent.mkdir(parents=True, exist_ok=True)
        allow_xml.write_text(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<config>\n'
            '    <allowed-system-preload package="com.fluidmilk.notifications"/>\n'
            '</config>\n',
            encoding="utf-8",
            newline="\n",
        )
        allow_xml.chmod(0o644)
        print("  [+] Allowlisted com.fluidmilk.notifications in /system/etc/sysconfig/onefluid-allowed-preload.xml")

    # Stop S26U insthk daemon from looping 3x/sec on missing AIDL ISehHdcp/default
    insthk_rc = work_dir / "system/system/etc/init/insthk_qsee.rc"
    if insthk_rc.exists():
        irc = insthk_rc.read_text(encoding="utf-8")
        irc_new = re.sub(r"(?m)^([ \t]*start insthk)\b", r"    # disabled on M51 (no AIDL ISehHdcp/default): \1", irc)
        if irc_new != irc:
            insthk_rc.write_text(irc_new, encoding="utf-8", newline="\n")
            print("  [+] Disabled S26U insthk start in insthk_qsee.rc (stops ISehHdcp 3x/sec binder stall)")

    # Remove only crashing non-M51 SoC shims (sbauth if missing in M51, fabric_crypto without Fkeymaster HAL, + QCC telemetry)
    if not (m51_sys_dir / "system/bin/sbauth").exists():
        (work_dir / "system/system/bin/sbauth").unlink(missing_ok=True)
        (work_dir / "system/system/etc/init/sbauth.rc").unlink(missing_ok=True)

    for rel in (
        "system/system/bin/fabric_crypto",
        "system/system/etc/init/fabric_crypto.rc",
        "system/system/etc/permissions/FabricCryptoLib.xml",
        "system/system/etc/permissions/privapp-permissions-com.samsung.android.kmxservice.xml",
        "system/system/etc/vintf/manifest/fabric_crypto_manifest.xml",
        "system/system/framework/FabricCryptoLib.jar",
        "system/system/lib64/com.samsung.security.fabric.cryptod-V1-cpp.so",
        "system/system/lib64/vendor.samsung.hardware.security.fkeymaster-V1-cpp.so",
        "system/system/lib64/vendor.samsung.hardware.security.fkeymaster-V1-ndk.so",
        "system/system/priv-app/KmxService",
        "system/system/system_ext/app/QCC",
        "system/system/system_ext/bin/qccsyshal@1.2-service",
        "system/system/system_ext/bin/qccsyshal_aidl-service",
        "system/system/system_ext/etc/init/vendor.qti.hardware.qccsyshal@1.2-service.rc",
        "system/system/system_ext/etc/init/vendor.qti.qccsyshal_aidl-service.rc",
        "system/system/system_ext/etc/permissions/com.qti.qcc.vendor_qcc.xml",
    ):
        p = work_dir / rel
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()


def trim_dexpreopt_and_nonfeature_bloat(work_dir: Path) -> None:
    """Remove prebuilt dexpreopt caches and non-feature third-party/dead-HW preloads to fit 7.5GiB super."""
    print("Trimming dexpreopt caches and non-feature preloads (preserving all S26U features)...")
    for part in ("system", "product"):
        pdir = work_dir / part
        if pdir.is_dir():
            for oat in list(pdir.rglob("oat")):
                if oat.is_dir():
                    shutil.rmtree(oat, ignore_errors=True)

    fw_dir = work_dir / "system/system/framework"
    for arm_dir in (fw_dir / "arm", fw_dir / "arm64"):
        if arm_dir.is_dir():
            shutil.rmtree(arm_dir, ignore_errors=True)
    if fw_dir.is_dir():
        for vdex in fw_dir.glob("*.vdex"):
            vdex.unlink(missing_ok=True)

    for rel in (
        "system/system/etc/boot-image.prof",
        "system/system/etc/boot-image.bprof",
        "system/dpolicy_system",
        "system/system/etc/proca.db",
        "system/system/preload",
        "system/system/hidden/SmartTutor",
        "system/system/app/PlayAutoInstallConfig",
        "system/system/app/MAPSAgent",
        "system/system/app/FBAppManager_NS",
        "system/system/priv-app/FBInstaller_NS",
        "system/system/priv-app/FBServices",
        "system/system/etc/default-permissions/default-permissions-meta.xml",
        "system/system/etc/permissions/privapp-permissions-meta.xml",
        "system/system/etc/sysconfig/meta-hiddenapi-package-allowlist.xml",
        "system/system/priv-app/OneDrive_Samsung_v3",
        "system/system/etc/permissions/privapp-permissions-com.microsoft.skydrive.xml",
        "system/system/priv-app/GameDriver-SM8450",
        "system/system/priv-app/GameDriver-SM8750",
        "system/system/priv-app/GameDriver-SM8850",
        "product/app/Drive",
        "product/app/Photos",
        "product/app/GoogleTTS",
        "system/system/priv-app/EarphoneTypeC",
        "system/system/etc/permissions/privapp-permissions-com.samsung.android.app.earphonetypec.xml",
        "system/system/priv-app/LedCoverService",
        "system/system/etc/permissions/privapp-permissions-com.sec.android.cover.ledcover.xml",
        "system/system/app/WifiRROverlayAppH2E",
        "system/system/app/WifiRROverlayAppLls",
        "system/system/bin/mafpc_write",
        "system/system/bin/dhkprov",
        "system/system/bin/qchdcpkprov",
        "system/system/etc/init/dhkprov.rc",
        "system/system/lib64/vendor.samsung.hardware.security.hdcp.keyprovisioning@1.0.so",
        "system/system/app/Cameralyzer",
        "system/system/app/FactoryAirCommandManager",
        "system/system/app/FactoryCameraFB",
        "system/system/app/HMT",
        "system/system/app/WlanTest",
        "system/system/priv-app/FacAtFunction",
        "system/system/priv-app/FactoryTestProvider",
        "system/system/app/DsmsAPK",
        "system/system/priv-app/DeviceQualityAgent36",
        "system/system/priv-app/DiagMonAgent95",
        "system/system/priv-app/SOAgent76",
        "system/system/etc/permissions/privapp-permissions-com.samsung.android.dqagent.xml",
        "system/system/etc/permissions/privapp-permissions-com.sec.android.diagmonagent.xml",
        "system/system/etc/permissions/privapp-permissions-com.sec.android.soagent.xml",
        "system/system/bin/ssud",
        "system/system/etc/init/ssu.rc",
        "system/system/lib64/libssu_keystore2.so",
        "system/system/lib64/android.security.securekeygeneration-ndk.so",
        "system/system/priv-app/SsuService",
        "system/system/priv-app/OMCAgent5",
        "system/system/priv-app/MyGalaxyService",
        "system/system/etc/permissions/privapp-permissions-com.samsung.android.app.omcagent.xml",
        "system/system/priv-app/IntelligentDynamicFpsService",
        "system/system/priv-app/EsimKeyString",
        "system/system/priv-app/EuiccService",
        "system/system/etc/permissions/privapp-permissions-com.samsung.android.app.esimkeystring.xml",
        "system/system/etc/permissions/privapp-permissions-com.samsung.euicc.xml",
        "system/system/etc/sysconfig/preinstalled-packages-com.samsung.android.app.esimkeystring.xml",
        "system/system/etc/sysconfig/preinstalled-packages-com.samsung.euicc.xml",
        "system/system/app/LiveTranscribe",
        "system/system/etc/sysconfig/feature-a11y-preload.xml",
        "system/system/app/VoiceAccess",
        "system/system/etc/sysconfig/feature-a11y-preload-voacc.xml",
        "product/app/YouTube",
        "product/app/Maps",
        "product/app/Gmail2",
        "product/app/Duo",
        "product/app/DuoStub",
        "product/app/BardShell",
        "product/app/AssistantShell",
        "product/app/SpeechRecognitionAndSynthesisFromGoogle",
        "product/priv-app/SearchSelector",
        "product/overlay/GmsConfigOverlaySearchSelector.apk",
        "product/priv-app/FamilyLinkParentalControls",
        "product/priv-app/AndroidAutoStub",
        "product/priv-app/HotwordEnrollmentOKGoogleEx4HEXAGON",
        "product/priv-app/HotwordEnrollmentXGoogleEx4HEXAGON",
        "product/priv-app/HotwordEnrollmentXGoogleEx6_WIDEBAND_LARGE",
        "product/priv-app/HotwordEnrollmentYGoogleEx6_WIDEBAND_LARGE",
        "product/priv-app/AndroidGlassesCore",
        "product/priv-app/Messages",
        "product/app/GoogleLocationHistory",
        "vendor/etc/dpolicy",
        "vendor/recovery-from-boot.p",
        "vendor/bin/install-recovery.sh",
        "vendor/etc/init/vendor_flash_recovery.rc",
    ):
        p = work_dir / rel
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        elif p.exists() or p.is_symlink():
            p.unlink(missing_ok=True)

    # Trim non-English Samsung TTS voice packs (keep en_US/en_GB; extra languages downloadable in Galaxy Store)
    for tts in (work_dir / "system").rglob("*TTSVoice*"):
        if tts.is_dir() and "en_US" not in tts.name and "en_GB" not in tts.name:
            shutil.rmtree(tts, ignore_errors=True)

    vpl = work_dir / "system/system/etc/vpl_apks_count_list.txt"
    if vpl.exists():
        vpl.write_text("", encoding="utf-8")


def adapt_product_rro(work_dir: Path, tmp_dir: Path, tools_dir: Path | None) -> None:
    print("Adapting product RRO overlays for SM-M515F display/cutout/power...")
    cert, pk8, _ = ensure_platform_keys(work_dir.parent / "keys")
    overlay_dir = work_dir / "product/overlay"
    if not overlay_dir.is_dir():
        return

    fw_res = work_dir / "system/system/framework/framework-res.apk"
    if fw_res.exists():
        from smali_utils import get_apktool_cmd, run
        run(get_apktool_cmd(tools_dir) + ["if", str(fw_res)])

    src_id = "m3qxxx"
    dst_id = "m51nsxx"
    for rro in sorted(overlay_dir.glob(f"*{src_id}*.apk")):
        dec = tmp_dir / "rro_dec" / rro.stem
        decode_target(rro, dec, tools_dir=tools_dir, no_res=False)
        yml = dec / "apktool.yml"
        if yml.exists():
            yml.write_text(yml.read_text(encoding="utf-8").replace(src_id, dst_id), encoding="utf-8", newline="\n")
        man = dec / "AndroidManifest.xml"
        if man.exists():
            man.write_text(man.read_text(encoding="utf-8").replace(src_id, dst_id), encoding="utf-8", newline="\n")

        if rro.name.startswith("framework-res"):
            res_dst = dec / "res"
            shutil.rmtree(res_dst, ignore_errors=True)
            shutil.copytree(M51_RES_DIR / "overlay", res_dst)

        new_rro = overlay_dir / rro.name.replace(src_id, dst_id)
        build_target(dec, new_rro, tools_dir=tools_dir, api=36)
        aligned = new_rro.with_suffix(".aligned.apk")
        subprocess.run(["zipalign", "-f", "-p", "4", str(new_rro), str(aligned)], check=True)
        shutil.move(str(aligned), str(new_rro))
        sign_apk(new_rro, cert, pk8)
        rro.unlink()
        shutil.rmtree(dec, ignore_errors=True)
        print(f"  [+] Built & signed {new_rro.name}")


def adapt_all(
    layout_path: Path,
    work_dir: Path,
    tmp_dir: Path,
    tools_dir: Path | None = None,
    move_stage: bool = False,
) -> None:
    layout = json.loads(layout_path.read_text(encoding="utf-8"))
    m51_sys_dir = Path(layout["m51"]["system"])
    stage_work_dir(layout, work_dir, move_mode=move_stage)
    install_vndk_v30(work_dir, m51_sys_dir)
    install_m51_32bit_vendor_support(work_dir, m51_sys_dir, tmp_dir)
    install_m51_aidl_vibrator(work_dir)
    adapt_vintf(work_dir, m51_sys_dir)
    adapt_selinux(work_dir, layout["m51"])
    apply_dfe_erofs_fstab_and_init(work_dir, m51_sys_dir)
    apply_props_and_floating_features(work_dir)
    adapt_camera_audio_codecs_perf_and_perms(work_dir, m51_sys_dir)
    trim_dexpreopt_and_nonfeature_bloat(work_dir)
    adapt_product_rro(work_dir, tmp_dir, tools_dir)
    print("Vendor/VINTF/SELinux/DFE/HW adaptation complete.")


def main() -> int:
    ap = argparse.ArgumentParser(description="Adapt S26U+M51 work_dir for SM-M515F")
    ap.add_argument("--layout", type=Path, required=True, help="extracted_layout.json from extract_firmwares.py")
    ap.add_argument("--work-dir", type=Path, required=True, help="Output staged work_dir/")
    ap.add_argument("--tmp-dir", type=Path, required=True, help="Scratch temp dir")
    ap.add_argument("--tools-dir", type=Path, default=None, help="Optional tools dir containing apktool.jar")
    ap.add_argument("--move", action="store_true", help="Move extracted dirs instead of copying (saves CI disk)")
    args = ap.parse_args()
    adapt_all(args.layout, args.work_dir, args.tmp_dir, args.tools_dir, move_stage=args.move)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
