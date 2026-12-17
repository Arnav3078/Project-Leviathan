#!/usr/bin/env python3
"""Shared smali manipulation, apktool wrapper, and AOSP platform cert signing helpers."""

from __future__ import annotations

import base64
import glob
import os
import re
import shutil
import subprocess
from pathlib import Path


def run(cmd: list[str], cwd: Path | None = None) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=cwd, check=True)


def get_apktool_cmd(tools_dir: Path | None = None) -> list[str]:
    jar = os.environ.get("APKTOOL_JAR")
    if not jar and tools_dir and (tools_dir / "apktool.jar").exists():
        jar = str(tools_dir / "apktool.jar")
    if not jar:
        for cand in [
            Path("/home/arnav/.cache/leviathan_inspect/tools/apktool.jar"),
            Path("/opt/apktool/apktool.jar"),
            Path("/usr/local/share/apktool/apktool.jar"),
        ]:
            if cand.exists():
                jar = str(cand)
                break
    if jar:
        return ["java", "-Xmx4g", "-jar", jar]
    apktool_bin = shutil.which("apktool")
    if not apktool_bin:
        raise RuntimeError("Neither APKTOOL_JAR nor apktool binary found")
    return [apktool_bin]


def decode_target(
    src_file: Path,
    out_dir: Path,
    tools_dir: Path | None = None,
    no_res: bool = False,
    frame_path: Path | None = None,
) -> Path:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    cmd = get_apktool_cmd(tools_dir) + ["d", "-f", "-j", str(os.cpu_count() or 4), "-o", str(out_dir)]
    if frame_path is not None:
        cmd.extend(["-p", str(frame_path)])
    if no_res or src_file.suffix == ".jar":
        cmd.append("-r")
    cmd.append(str(src_file))
    run(cmd)
    return out_dir


_METHOD_SIG_RE = re.compile(r"\(([^)]*)\)(V|\[+|L[^;\s]+;|[ZBCSIFJD])")
_INJECTED_FIELD_REF_RE = re.compile(
    r"^[is](?:get|put)(?:-[\w/]+)?\s+\S+,\s*(L[^;\s]+;)->(sCustomPlatformSignatures|FEATURES_NEXUS|FP_FEATURE_GESTURE_MODE|mGestureManager):([^\s]+)"
)
_INJECTED_METH_REF_RE = re.compile(
    r"^invoke-\w+(?:/range)?\s+\{[^}]*\},\s*(L[^;\s]+;)->([^\s(]+\([^\)]*\)[^\s]+)"
)


def validate_smali_dir(dec_dir: Path) -> None:
    """Verify return opcodes, branch labels, and injected field/method refs in smali files."""
    errors: list[str] = []
    class_decls: dict[str, tuple[str, str]] = {}
    injected_field_refs: list[tuple[str, str, str, str]] = []
    injected_meth_refs: list[tuple[str, str, str]] = []
    for smali_file in dec_dir.glob("smali*/**/*.smali"):
        txt = smali_file.read_text(encoding="utf-8", errors="replace")
        mc = re.search(r"^\.class\s+.*\s+(L[^;\s]+;)", txt, re.MULTILINE)
        if mc:
            ms = re.search(r"^\.super\s+(L[^;\s]+;)", txt, re.MULTILINE)
            class_decls[mc.group(1)] = (ms.group(1) if ms else "Ljava/lang/Object;", txt)
        for part in txt.split("\n.method ")[1:]:
            end_pos = part.find("\n.end method")
            mbody = part[:end_pos] if end_pos != -1 else part
            lines = mbody.splitlines()
            sig = lines[0]
            if " abstract " in f" {sig} " or " native " in f" {sig} ":
                continue
            m = _METHOD_SIG_RE.search(sig)
            if not m:
                continue
            ret_type = m.group(2)
            defined_labels: set[str] = set()
            used_labels: list[tuple[str, str]] = []
            for ln in lines[1:]:
                s = ln.strip()
                if not s or s.startswith("#") or s.startswith("."):
                    continue
                if s.startswith(":"):
                    defined_labels.add(s.split()[0])
                    continue
                op = s.split(None, 1)[0]
                if op == "return-void" and ret_type != "V":
                    errors.append(f"{smali_file.name}:{sig}: '{s}' in {ret_type} method")
                elif op == "return" and ret_type not in ("Z", "B", "C", "S", "I", "F"):
                    errors.append(f"{smali_file.name}:{sig}: '{s}' in {ret_type} method")
                elif op == "return-wide" and ret_type not in ("J", "D"):
                    errors.append(f"{smali_file.name}:{sig}: '{s}' in {ret_type} method")
                elif op == "return-object" and not (ret_type.startswith("L") or ret_type.startswith("[")):
                    errors.append(f"{smali_file.name}:{sig}: '{s}' in {ret_type} method")
                elif op.startswith(("if-", "goto")):
                    tok = (s.split(",")[-1] if "," in s else s.split()[-1]).strip()
                    if tok.startswith(":"):
                        used_labels.append((tok, s))
                elif op.startswith(("sget", "sput", "iget", "iput")):
                    mf = _INJECTED_FIELD_REF_RE.match(s)
                    if mf:
                        injected_field_refs.append((smali_file.name, mf.group(1), mf.group(2), mf.group(3)))
                elif op.startswith("invoke-") and any(
                    k in s for k in ("Lio/mesalabs/unica/", "SemFpGestureManager", "ScanPackageUtils", "compareSignaturesActual", "isUnicaAllowDowngrade", "HideAppListUtils", "canHideApp(")
                ):
                    mm = _INJECTED_METH_REF_RE.match(s)
                    if mm:
                        injected_meth_refs.append((smali_file.name, mm.group(1), mm.group(2)))
            for tok, s in used_labels:
                if tok not in defined_labels:
                    errors.append(f"{smali_file.name}:{sig}: missing label {tok} in '{s}'")
    for src_name, cls_desc, fname, ftype in injected_field_refs:
        entry = class_decls.get(cls_desc)
        if entry is None:
            errors.append(f"{src_name}: missing target class {cls_desc} for field {fname}:{ftype}")
        elif not re.search(rf"^\.field\s+[^\n]*\b{re.escape(fname)}:{re.escape(ftype)}(?=\s|$|=)", entry[1], re.MULTILINE):
            errors.append(f"{src_name}: missing field declaration {cls_desc}->{fname}:{ftype}")
    for src_name, cls_desc, msig in injected_meth_refs:
        cur = cls_desc
        found = False
        ext_super = False
        seen_cls: set[str] = set()
        while cur and cur not in seen_cls:
            seen_cls.add(cur)
            if cur == "Ljava/lang/Object;":
                break
            entry = class_decls.get(cur)
            if entry is None:
                ext_super = True
                break
            if re.search(rf"^\.method\s+[^\n]*\s{re.escape(msig)}(?=\s|$)", entry[1], re.MULTILINE):
                found = True
                break
            cur = entry[0]
        if cls_desc in class_decls and not found and not ext_super:
            errors.append(f"{src_name}: missing method declaration {cls_desc}->{msig}")
    if errors:
        preview = "\n  ".join(errors[:20])
        raise RuntimeError(f"Smali bytecode verification failed in {dec_dir} ({len(errors)} errors):\n  {preview}")


def build_target(
    dec_dir: Path,
    out_file: Path,
    tools_dir: Path | None = None,
    api: int = 36,
    frame_path: Path | None = None,
) -> Path:
    del api  # apktool 3.0.3 reads dex API from apktool.yml / original bytecode
    validate_smali_dir(dec_dir)
    dist_file = dec_dir / "dist" / out_file.name
    if dist_file.exists():
        dist_file.unlink()
    cmd = get_apktool_cmd(tools_dir) + [
        "b", "-f", "-j", str(os.cpu_count() or 4),
    ]
    if frame_path is not None:
        cmd.extend(["-p", str(frame_path)])
    cmd.extend([str(dec_dir), "-o", str(out_file)])
    run(cmd)
    return out_file


def ensure_platform_keys(keys_dir: Path) -> tuple[Path, Path, str]:
    """Generate deterministic RSA-2048 AOSP-style platform cert/key and return (cert_pem, pk8, sig_hex)."""
    keys_dir.mkdir(parents=True, exist_ok=True)
    cert_pem = keys_dir / "platform.x509.pem"
    pk8 = keys_dir / "platform.pk8"
    priv_pem = keys_dir / "platform.priv.pem"

    if not cert_pem.exists() or not pk8.exists():
        subj = "/C=US/ST=California/L=Mountain View/O=Project Leviathan/OU=Android/CN=Leviathan Platform"
        run([
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
            "-keyout", str(priv_pem),
            "-out", str(cert_pem),
            "-days", "10000",
            "-subj", subj,
        ])
        run([
            "openssl", "pkcs8", "-topk8", "-inform", "PEM", "-outform", "DER",
            "-in", str(priv_pem), "-out", str(pk8), "-nocrypt",
        ])
        priv_pem.unlink(missing_ok=True)

    b64 = "".join(
        line.strip()
        for line in cert_pem.read_text(encoding="utf-8").splitlines()
        if "CERTIFICATE" not in line
    )
    sig_hex = base64.b64decode(b64).hex()
    return cert_pem, pk8, sig_hex


def sign_apk(apk_path: Path, cert_pem: Path, pk8: Path) -> None:
    aligned = apk_path.with_suffix(".aligned.apk")
    signed = apk_path.with_suffix(".signed.apk")
    run(["zipalign", "-f", "-p", "4", str(apk_path), str(aligned)])
    apksigner = shutil.which("apksigner")
    if not apksigner:
        raise RuntimeError("apksigner not found in PATH")
    run([
        apksigner, "sign",
        "--cert", str(cert_pem),
        "--key", str(pk8),
        "--v1-signing-enabled", "true",
        "--v2-signing-enabled", "true",
        "--v3-signing-enabled", "true",
        "--out", str(signed),
        str(aligned),
    ])
    aligned.unlink(missing_ok=True)
    os.replace(signed, apk_path)
    apk_path.with_suffix(".signed.apk.idsig").unlink(missing_ok=True)


def find_smali(dec_dir: Path, rel_path: str) -> Path:
    hits = sorted(glob.glob(str(dec_dir / "smali*" / rel_path)))
    if not hits:
        raise FileNotFoundError(f"Smali not found: {rel_path} inside {dec_dir}")
    return Path(hits[0])


def find_smali_glob(dec_dir: Path, rel_glob: str) -> list[Path]:
    return [Path(p) for p in sorted(glob.glob(str(dec_dir / "smali*" / rel_glob)))]


def replace_method_body(code: str, sig_substr: str, new_body: str, *, allow_missing: bool = False) -> tuple[str, bool]:
    """Replace header+body of a .method matching sig_substr with new_body (without .method line unless included)."""
    pattern = re.compile(
        rf"(^\.method [^\n]*{re.escape(sig_substr)}\n)(.*?)(^\.end method)",
        re.DOTALL | re.MULTILINE,
    )
    matches = list(pattern.finditer(code))
    if not matches:
        if allow_missing:
            return code, False
        raise RuntimeError(f"Method matching {sig_substr!r} not found")
    if len(matches) != 1:
        raise RuntimeError(f"Expected 1 match for {sig_substr!r}, got {len(matches)}")
    m = matches[0]
    new_code = code[:m.start(2)] + new_body.strip("\n") + "\n" + code[m.start(3):]
    return new_code, True


def replace_in_method(
    code: str,
    sig_substr: str,
    pattern: str,
    repl: str,
    label: str,
    *,
    flags: int = 0,
) -> str:
    """Apply a regex replacement strictly within the single method matching sig_substr."""
    mpat = re.compile(
        rf"(^\.method [^\n]*{re.escape(sig_substr)}\n)(.*?)(^\.end method)",
        re.DOTALL | re.MULTILINE,
    )
    matches = list(mpat.finditer(code))
    if len(matches) != 1:
        raise RuntimeError(f"[{label}] Expected 1 method matching {sig_substr!r}, got {len(matches)}")
    m = matches[0]
    body = m.group(2)
    new_body, count = re.subn(pattern, repl, body, count=1, flags=flags)
    if count != 1:
        raise RuntimeError(f"[{label}] Expected 1 match inside {sig_substr!r}, matched {count}")
    return code[:m.start(2)] + new_body + code[m.start(3):]


def patch_method_return_const(code: str, sig_substr: str, const_val: str) -> str:
    """Replace a method body so it simply returns boolean/int constant ('true','false','0','1', etc.)."""
    if const_val == "true":
        body = "    .locals 1\n\n    const/4 v0, 0x1\n\n    return v0"
    elif const_val == "false" or const_val == "0":
        body = "    .locals 1\n\n    const/4 v0, 0x0\n\n    return v0"
    elif const_val == "void":
        body = "    .locals 0\n\n    return-void"
    else:
        body = f"    .locals 1\n\n    const/4 v0, {const_val}\n\n    return v0"
    out, _ = replace_method_body(code, sig_substr, body)
    return out


def next_smali_dir(dec_dir: Path) -> Path:
    idx = 2
    while True:
        cand = dec_dir / f"smali_classes{idx}"
        if not cand.exists() or not any(cand.rglob("*.smali")):
            cand.mkdir(parents=True, exist_ok=True)
            return cand
        idx += 1


def inject_smali_file(dec_dir: Path, rel_path: str, content: str) -> Path:
    # Remove any duplicate copy in existing smali* dirs first
    for existing in glob.glob(str(dec_dir / "smali*" / rel_path)):
        Path(existing).unlink(missing_ok=True)
    # Put into existing smali dir that holds sibling package files if <65k, else next clean smali_classesN
    target_dir = next_smali_dir(dec_dir)
    out = target_dir / rel_path
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding="utf-8", newline="\n")
    return out
