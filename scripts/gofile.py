#!/usr/bin/env python3
"""GoFile download (with dynamic wt.obf.js X-Website-Token) and upload helper."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
LANG = "en-US"


def _http_json(url: str, *, data: bytes | None = None, headers: dict[str, str] | None = None, method: str | None = None) -> dict:
    hdrs = {"User-Agent": UA}
    if headers:
        hdrs.update(headers)
    if data is not None:
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt < 4:
                time.sleep(5 * (attempt + 1))
                continue
            raise


def create_guest_token(cache_path: Path | None = None) -> str:
    if cache_path and cache_path.exists():
        age = time.time() - cache_path.stat().st_mtime
        if age < 3600:
            tok = cache_path.read_text(encoding="utf-8").strip()
            if tok:
                return tok
    res = _http_json("https://api.gofile.io/accounts", data=b"{}", method="POST")
    if res.get("status") != "ok":
        raise RuntimeError(f"Failed to create GoFile guest account: {res}")
    token = res["data"]["token"]
    if cache_path:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(token, encoding="utf-8")
    return token


def compute_website_token(account_token: str) -> str:
    req = urllib.request.Request("https://gofile.io/js/wt.obf.js", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as resp:
        wt_js = resp.read().decode("utf-8")
    node_script = (
        f"Object.defineProperty(globalThis, 'navigator', {{"
        f"value: {{ userAgent: {json.dumps(UA)}, language: {json.dumps(LANG)} }}, "
        f"configurable: true }});\n"
        f"{wt_js}\n"
        f"console.log(generateWT({json.dumps(account_token)}));\n"
    )
    out = subprocess.check_output(["node", "-e", node_script], text=True).strip()
    wt = out.splitlines()[-1].strip()
    if not wt or len(wt) != 64:
        raise RuntimeError(f"Unexpected GoFile website token output: {out!r}")
    return wt


def resolve_gofile_folder(content_id: str, cache_dir: Path | None = None) -> tuple[str, list[dict]]:
    token_cache = (cache_dir / "gofile_guest_token.txt") if cache_dir else None
    token = create_guest_token(token_cache)
    wt = compute_website_token(token)
    url = f"https://api.gofile.io/contents/{content_id}?page=1&pageSize=100&sortField=name&sortDirection=1"
    res = _http_json(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "X-Website-Token": wt,
            "X-BL": LANG,
        },
    )
    if res.get("status") != "ok":
        raise RuntimeError(f"GoFile contents API failed for {content_id}: {res}")
    children = list((res.get("data") or {}).get("children", {}).values())
    if not children:
        raise RuntimeError(f"No files found in GoFile folder {content_id}")
    return token, children


def download_gofile(content_id: str, out_dir: Path, filename_match: str | None = None) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    token, children = resolve_gofile_folder(content_id, cache_dir=out_dir)
    selected = None
    for item in children:
        if item.get("type") != "file":
            continue
        if filename_match is None or re.search(filename_match, item.get("name", "")):
            selected = item
            break
    if not selected:
        names = [c.get("name") for c in children]
        raise RuntimeError(f"No matching file ({filename_match}) in GoFile {content_id}: {names}")

    name = selected["name"]
    expected_size = int(selected.get("size", 0))
    link = selected["link"]
    dest = out_dir / name

    if dest.exists() and expected_size > 0 and dest.stat().st_size == expected_size:
        print(f"Already downloaded: {dest} ({expected_size} bytes)")
        return dest

    print(f"Downloading {name} ({expected_size / (1024**3):.2f} GiB) from GoFile...")
    # Retry in Python with -C - so transient resets (curl exit 18/28/52/56) resume cleanly
    max_attempts = 8
    last_rc = 0
    for attempt in range(1, max_attempts + 1):
        cmd = [
            "curl",
            "-L",
            "--fail",
            "--connect-timeout", "30",
            "--speed-limit", "65536",
            "--speed-time", "30",
            "--retry", "3",
            "--retry-delay", "5",
            "-C", "-",
            "-H", f"Cookie: accountToken={token}",
            "-H", f"User-Agent: {UA}",
            "-o", str(dest),
            link,
        ]
        res = subprocess.run(cmd)
        if res.returncode == 0:
            break
        last_rc = res.returncode
        cur_sz = dest.stat().st_size if dest.exists() else 0
        if expected_size > 0 and cur_sz == expected_size:
            break
        if attempt == max_attempts:
            raise subprocess.CalledProcessError(last_rc, cmd)
        wait_s = min(30, 5 * attempt)
        print(f"GoFile curl exited {last_rc} at {cur_sz:,d} B (attempt {attempt}/{max_attempts}); resuming in {wait_s}s...", flush=True)
        time.sleep(wait_s)
    actual = dest.stat().st_size
    if expected_size > 0 and actual != expected_size:
        raise RuntimeError(f"Size mismatch for {dest}: expected {expected_size}, got {actual}")
    print(f"Downloaded {dest} ({actual} bytes)")
    return dest


def upload_gofile(file_path: Path, token: str | None = None, folder_id: str | None = None) -> str:
    if not file_path.is_file():
        raise FileNotFoundError(f"Upload file not found: {file_path}")
    srv_res = _http_json("https://api.gofile.io/servers")
    if srv_res.get("status") != "ok":
        raise RuntimeError(f"Failed to query GoFile servers: {srv_res}")
    servers = [s["name"] for s in srv_res["data"].get("servers", [])]
    if not servers:
        raise RuntimeError("No GoFile upload servers returned")

    last_err = None
    for srv in servers[:6]:
        upload_url = f"https://{srv}.gofile.io/contents/uploadfile"
        print(f"Uploading {file_path.name} to {upload_url}...", flush=True)
        cmd = [
            "curl", "-fsSL",
            "--connect-timeout", "20",
            "--speed-limit", "524288",
            "--speed-time", "45",
            "--max-time", "600",
            "--retry", "1",
            "-F", f"file=@{file_path}",
        ]
        if folder_id:
            cmd.extend(["-F", f"folderId={folder_id}"])
        if token:
            cmd.extend(["-H", f"Authorization: Bearer {token}"])
        cmd.append(upload_url)
        try:
            out = subprocess.check_output(cmd, text=True, stderr=subprocess.PIPE)
            res = json.loads(out)
            if res.get("status") == "ok":
                dl = res["data"]["downloadPage"]
                print(f"Uploaded successfully to GoFile: {dl}", flush=True)
                return dl
            last_err = res
            print(f"GoFile server {srv} returned non-ok: {res}", flush=True)
        except subprocess.CalledProcessError as exc:
            last_err = f"{exc} | stderr={(exc.stderr or '').strip()}"
            print(f"GoFile server {srv} failed, trying next: {last_err}", flush=True)
        except Exception as exc:
            last_err = exc
            print(f"GoFile server {srv} error, trying next: {exc}", flush=True)
    raise RuntimeError(f"All GoFile upload servers failed: {last_err}")


def main() -> int:
    ap = argparse.ArgumentParser(description="GoFile download/upload utility")
    sub = ap.add_subparsers(dest="cmd", required=True)

    dl = sub.add_parser("download")
    dl.add_argument("content_id")
    dl.add_argument("-o", "--out-dir", type=Path, required=True)
    dl.add_argument("-m", "--match", default=None)

    ul = sub.add_parser("upload")
    ul.add_argument("file", type=Path)
    ul.add_argument("--token", default=os.environ.get("GOFILE_TOKEN"))
    ul.add_argument("--folder-id", default=os.environ.get("GOFILE_FOLDER_ID"))

    args = ap.parse_args()
    if args.cmd == "download":
        p = download_gofile(args.content_id, args.out_dir, args.match)
        print(p)
    elif args.cmd == "upload":
        url = upload_gofile(args.file, args.token, args.folder_id)
        out_env = os.environ.get("GITHUB_OUTPUT")
        if out_env:
            with open(out_env, "a", encoding="utf-8") as f:
                f.write(f"gofile_url={url}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
