#!/usr/bin/env python3
"""Download strictly the two source firmwares (S26U Beta 2 + M51 stock) and LostPrime KSU kernel."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

from gofile import download_gofile


def download_s26u_firmware(cfg: dict, out_dir: Path) -> Path:
    s26u_dir = out_dir / "s26u"
    local_override = os.environ.get("LEVIATHAN_LOCAL_S26U_ZIP")
    if local_override and Path(local_override).is_file():
        print(f"Using local S26U zip: {local_override}")
        return Path(local_override)
    for existing in s26u_dir.glob("*.zip"):
        if existing.stat().st_size > 1_000_000_000:
            print(f"Using cached S26U zip: {existing}")
            return existing
    return download_gofile(
        cfg["sources"]["base_gofile_id"],
        s26u_dir,
        filename_match=r"\.zip$",
    )


def download_m51_stock(cfg: dict, out_dir: Path) -> Path:
    m51_dir = out_dir / "m51_stock"
    m51_dir.mkdir(parents=True, exist_ok=True)
    local_override = os.environ.get("LEVIATHAN_LOCAL_M51_ZIP")
    if local_override and Path(local_override).is_file():
        print(f"Using local M51 zip: {local_override}")
        return Path(local_override)
    cached = m51_dir / "firmware.zip"
    if cached.is_file() and cached.stat().st_size > 1_000_000_000:
        print(f"Using cached M51 stock zip: {cached}")
        return cached

    model = cfg["sources"]["stock_model"]
    csc = cfg["sources"]["stock_csc"]
    imei = cfg["sources"]["stock_imei"]
    samloader_bin = os.environ.get("SAMLOADER_BIN") or shutil.which("samloader") or "samloader"

    ver = subprocess.check_output(
        [samloader_bin, "-m", model, "-r", csc, "-i", imei, "checkupdate"],
        text=True,
    ).strip()
    print(f"Latest stock firmware for {model}/{csc}: {ver}")

    import time
    for attempt in range(1, 5):
        res = subprocess.run(
            [samloader_bin, "-m", model, "-r", csc, "-i", imei, "download", "-v", ver, "-O", str(m51_dir)],
        )
        if res.returncode == 0:
            break
        if attempt == 4:
            raise subprocess.CalledProcessError(res.returncode, res.args)
        wait_s = attempt * 15
        print(f"samloader download failed (attempt {attempt}/4, rc={res.returncode}); retrying in {wait_s}s...")
        time.sleep(wait_s)
    # Handle both forks: ananjaser1211/samloader decrypts .enc4 -> .zip automatically;
    # other forks leave .enc4/.enc2 requiring explicit decrypt.
    zips = sorted(m51_dir.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    if zips:
        zips[0].rename(cached)
        return cached

    enc_files = list(m51_dir.glob("*.enc4")) + list(m51_dir.glob("*.enc2"))
    if not enc_files:
        raise RuntimeError(f"Samloader completed but no .zip or .enc file found in {m51_dir}")
    enc = enc_files[0]
    ver_flag = "2" if enc.suffix == ".enc2" else "4"
    subprocess.run(
        [
            samloader_bin, "-m", model, "-r", csc, "-i", imei,
            "decrypt", "-v", ver, "-V", ver_flag, "-i", str(enc), "-o", str(cached),
        ],
        check=True,
    )
    enc.unlink(missing_ok=True)
    return cached


def download_lostprime_kernel(cfg: dict, out_dir: Path) -> Path:
    k_dir = out_dir / "kernel"
    k_dir.mkdir(parents=True, exist_ok=True)
    cached = k_dir / "lostprime-m51-ksu.zip"
    if cached.is_file() and cached.stat().st_size > 1_000_000:
        print(f"Using cached kernel zip: {cached}")
        return cached

    repo = cfg["sources"]["kernel_github_repo"]
    pattern = re.compile(cfg["sources"]["kernel_asset_match"], re.IGNORECASE)
    headers = {"User-Agent": "Project-Leviathan"}
    gh_tok = os.environ.get("GITHUB_TOKEN")
    if gh_tok:
        headers["Authorization"] = f"Bearer {gh_tok}"

    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases", headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        releases = json.loads(resp.read().decode("utf-8"))

    for rel in releases:
        for asset in rel.get("assets", []):
            if pattern.search(asset["name"]):
                url = asset["browser_download_url"]
                print(f"Downloading kernel {rel['tag_name']}: {asset['name']}")
                subprocess.run(["curl", "-fsSL", "--retry", "3", "-o", str(cached), url], check=True)
                return cached
    raise RuntimeError(f"No kernel asset matching {pattern.pattern} found in {repo}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Download firmwares and kernel for Project-Leviathan")
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--skip-s26u", action="store_true")
    ap.add_argument("--skip-m51", action="store_true")
    ap.add_argument("--skip-kernel", action="store_true")
    args = ap.parse_args()

    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    args.out_dir.mkdir(parents=True, exist_ok=True)

    manifest = {}
    if not args.skip_s26u:
        manifest["s26u_zip"] = str(download_s26u_firmware(cfg, args.out_dir))
    if not args.skip_m51:
        manifest["m51_zip"] = str(download_m51_stock(cfg, args.out_dir))
    if not args.skip_kernel:
        manifest["kernel_zip"] = str(download_lostprime_kernel(cfg, args.out_dir))

    manifest_path = args.out_dir / "sources.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Saved source manifest to {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
