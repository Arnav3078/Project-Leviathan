#!/usr/bin/env python3
"""Adapt S26 Ultra Beta 2 system/system_ext APKs for Galaxy M51 (One UI 9.5 / Android 17).

Strict constraints:
- Keep ALL S26U features enabled (no debloating/disabling).
- Keep stock Samsung Settings and Software Update intact (no UN1CA Settings UI
  and no SoftwareUpdateUtils replacements).
- Only use SM-S948B (base) and SM-M515F (stock) assets.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from smali_utils import (
    build_target,
    decode_target,
    ensure_platform_keys,
    find_smali,
    find_smali_glob,
    get_apktool_cmd,
    patch_method_return_const,
    replace_method_body,
    sign_apk,
)


def _sub_required(
    pattern: str,
    replacement: str,
    text: str,
    desc: str,
    *,
    count: int = 0,
    flags: int = 0,
) -> str:
    new_text, n = re.subn(pattern, replacement, text, count=count, flags=flags)
    if n == 0:
        raise RuntimeError(f"Expected pattern not found while patching {desc}")
    return new_text


def _patch_in_method(
    code: str,
    sig_substr: str,
    fn,
    desc: str,
) -> str:
    idx = code.find(sig_substr)
    if idx == -1:
        raise RuntimeError(f"Method {sig_substr!r} not found for {desc}")
    m_start = code.rfind(".method ", 0, idx)
    m_end = code.find(".end method", idx)
    if m_start == -1 or m_end == -1:
        raise RuntimeError(f"Malformed method bounds for {sig_substr!r} in {desc}")
    m_end += len(".end method")
    old_block = code[m_start:m_end]
    new_block = fn(old_block)
    return code[:m_start] + new_block + code[m_end:]


def _zipalign(apk_path: Path, tools_dir: Path | None = None) -> None:
    za = None
    if tools_dir and (tools_dir / "zipalign").exists():
        za = str(tools_dir / "zipalign")
    else:
        za = shutil.which("zipalign")
    if not za:
        raise FileNotFoundError("zipalign not found in tools_dir or PATH")
    tmp = apk_path.with_suffix(".aligned.apk")
    subprocess.run([za, "-f", "-p", "4", str(apk_path), str(tmp)], check=True)
    shutil.move(tmp, apk_path)


def _find_stock_file(stock_dir: Path, rel_candidates: list[str]) -> Path:
    for rel in rel_candidates:
        p = stock_dir / rel
        if p.exists():
            return p
    raise FileNotFoundError(f"None of {rel_candidates} exist under {stock_dir}")


# ---------------------------------------------------------------------------
# 1. Side-mounted Fingerprint & BiometricSetting / SystemUI / SecSettings
# ---------------------------------------------------------------------------
def patch_biometric_setting(dec_dir: Path) -> None:
    print("Patching BiometricSetting.apk smali...")
    uc = find_smali(dec_dir, "com/samsung/android/biometrics/app/setting/Utils$Config.smali")
    txt = uc.read_text(encoding="utf-8")
    if "const/4 v2, 0x0" not in txt or "const/4 v3, 0x1" not in txt:
        raise RuntimeError("BiometricSetting Utils$Config <clinit> register constants changed")

    txt = txt.replace(
        "sput-boolean v3, Lcom/samsung/android/biometrics/app/setting/Utils$Config;->FP_FEATURE_SENSOR_IS_IN_DISPLAY_TYPE:Z",
        "sput-boolean v2, Lcom/samsung/android/biometrics/app/setting/Utils$Config;->FP_FEATURE_SENSOR_IS_IN_DISPLAY_TYPE:Z",
    )
    txt = txt.replace(
        "sput-boolean v3, Lcom/samsung/android/biometrics/app/setting/Utils$Config;->FP_FEATURE_SENSOR_IS_ULTRASONIC:Z",
        "sput-boolean v2, Lcom/samsung/android/biometrics/app/setting/Utils$Config;->FP_FEATURE_SENSOR_IS_ULTRASONIC:Z",
    )
    txt = _sub_required(
        r"sput-boolean\s+v\d+,\s+Lcom/samsung/android/biometrics/app/setting/Utils\$Config;->FEATURE_FINGERPRINT_JDM_HAL:Z",
        "sput-boolean v3, Lcom/samsung/android/biometrics/app/setting/Utils$Config;->FEATURE_FINGERPRINT_JDM_HAL:Z",
        txt,
        "BiometricSetting FEATURE_FINGERPRINT_JDM_HAL",
    )
    for needle in [
        "sput-boolean v2, Lcom/samsung/android/biometrics/app/setting/Utils$Config;->FP_FEATURE_SENSOR_IS_IN_DISPLAY_TYPE:Z",
        "sput-boolean v2, Lcom/samsung/android/biometrics/app/setting/Utils$Config;->FP_FEATURE_SENSOR_IS_ULTRASONIC:Z",
        "sput-boolean v3, Lcom/samsung/android/biometrics/app/setting/Utils$Config;->FEATURE_FINGERPRINT_JDM_HAL:Z",
    ]:
        if needle not in txt:
            raise RuntimeError(f"BiometricSetting verification failed: {needle}")
    uc.write_text(txt, encoding="utf-8", newline="\n")


def patch_systemui(dec_dir: Path) -> None:
    print("Patching SystemUI.apk smali...")
    ls = find_smali(dec_dir, "com/android/systemui/LsRune.smali")
    ltxt = ls.read_text(encoding="utf-8")
    if "const/4 v2, 0x0" not in ltxt or "const/4 v3, 0x1" not in ltxt:
        raise RuntimeError("SystemUI LsRune <clinit> register constants changed")
    ltxt = ltxt.replace(
        "sput-boolean v3, Lcom/android/systemui/LsRune;->SECURITY_FINGERPRINT_IN_DISPLAY:Z",
        "sput-boolean v2, Lcom/android/systemui/LsRune;->SECURITY_FINGERPRINT_IN_DISPLAY:Z",
    )
    if "sput-boolean v2, Lcom/android/systemui/LsRune;->SECURITY_FINGERPRINT_IN_DISPLAY:Z" not in ltxt:
        raise RuntimeError("SystemUI SECURITY_FINGERPRINT_IN_DISPLAY patch failed")
    ls.write_text(ltxt, encoding="utf-8", newline="\n")

    dt = find_smali(dec_dir, "com/android/systemui/util/DeviceType.smali")
    dtxt = dt.read_text(encoding="utf-8")
    dtxt = patch_method_return_const(dtxt, "isInDisplayFingerprintSupported()Z", "0x0")
    dtxt = patch_method_return_const(dtxt, "isSideFingerprintSupported()Z", "0x1")
    dt.write_text(dtxt, encoding="utf-8", newline="\n")

    for lmb in find_smali_glob(dec_dir, "com/android/systemui/keyguard/KeyguardViewMediatorHelperImpl*.smali"):
        t = lmb.read_text(encoding="utf-8")
        if '"1,60,120"' in t or '"60,120"' in t:
            t = t.replace('"1,60,120"', '"60"').replace('"60,120"', '"60"')
            lmb.write_text(t, encoding="utf-8", newline="\n")


def patch_sec_settings(dec_dir: Path) -> None:
    """Apply ONLY M51 hardware/display/FP fixes; keep stock Settings UI & OTA intact."""
    print("Patching SecSettings.apk smali (hardware-only, preserving stock UI/OTA)...")
    fsu = find_smali(dec_dir, "com/samsung/android/settings/biometrics/fingerprint/FingerprintSettingsUtils.smali")
    ft = fsu.read_text(encoding="utf-8")
    ft = ft.replace("google_touch_display_ultrasonic", "google_touch_side,settings=3,navi=1")
    fsu.write_text(ft, encoding="utf-8", newline="\n")

    sdu = find_smali(dec_dir, "com/samsung/android/settings/display/SecDisplayUtils.smali")
    st = sdu.read_text(encoding="utf-8")
    st = _patch_in_method(
        st,
        "getHighRefreshRateSeamlessType(I)I",
        lambda b: b.replace("const/4 p0, 0x4", "const/4 p0, 0x0"),
        "SecDisplayUtils.getHighRefreshRateSeamlessType",
    )
    st = st.replace('"1,60,120"', '"60"').replace('"60,120"', '"60"')
    sdu.write_text(st, encoding="utf-8", newline="\n")

    # Add Project Leviathan banner at the top of About phone -> Software information
    banner_src = Path(__file__).resolve().parent.parent / "resources" / "m51" / "settings" / "leviathan_banner.jpg"
    sw_xml = dec_dir / "res" / "xml" / "sec_software_info_settings.xml"
    if banner_src.exists() and sw_xml.exists():
        drawable_dst = dec_dir / "res" / "drawable-nodpi" / "leviathan_banner.jpg"
        drawable_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(banner_src, drawable_dst)

        layout_dst = dec_dir / "res" / "layout" / "leviathan_about_banner.xml"
        layout_dst.parent.mkdir(parents=True, exist_ok=True)
        layout_dst.write_text(
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<FrameLayout xmlns:android="http://schemas.android.com/apk/res/android"\n'
            '    android:layout_width="match_parent"\n'
            '    android:layout_height="wrap_content">\n'
            '    <androidx.appcompat.widget.AppCompatImageView\n'
            '        android:layout_width="match_parent"\n'
            '        android:layout_height="wrap_content"\n'
            '        android:adjustViewBounds="true"\n'
            '        android:scaleType="fitCenter"\n'
            '        android:src="@drawable/leviathan_banner" />\n'
            '</FrameLayout>\n',
            encoding="utf-8",
            newline="\n",
        )
        ET.parse(layout_dst)

        xt = sw_xml.read_text(encoding="utf-8")
        if 'android:key="leviathan_about_banner"' not in xt:
            banner_pref = (
                '\n    <com.android.settingslib.widget.LayoutPreference '
                'android:layout="@layout/leviathan_about_banner" '
                'android:selectable="false" '
                'android:key="leviathan_about_banner" />'
            )
            xt, n_ins = re.subn(r"(<PreferenceScreen\b[^>]*>)", r"\1" + banner_pref, xt, count=1)
            if n_ins != 1:
                raise RuntimeError("Opening <PreferenceScreen> tag not found in sec_software_info_settings.xml")
            sw_xml.write_text(xt, encoding="utf-8", newline="\n")
        ET.parse(sw_xml)
        print("  [+] Added Project Leviathan banner to sec_software_info_settings.xml")
    else:
        raise RuntimeError(f"Missing banner or sec_software_info_settings.xml (banner={banner_src.exists()}, xml={sw_xml.exists()})")

    # Add Galaxy M51 device photo natively inside sec_device_info_settings_header.xml (no separate card corners)
    m51_photo_src = Path(__file__).resolve().parent.parent / "resources" / "m51" / "settings" / "m51_device_photo.png"
    if m51_photo_src.exists():
        p_drawable = dec_dir / "res" / "drawable-nodpi" / "leviathan_m51_photo.png"
        p_drawable.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(m51_photo_src, p_drawable)
        hdr_xml = dec_dir / "res" / "layout" / "sec_device_info_settings_header.xml"
        if hdr_xml.exists():
            ht = hdr_xml.read_text(encoding="utf-8")
            if "leviathan_m51_photo" not in ht:
                img_view = (
                    '    <ImageView android:id="@+id/leviathan_m51_photo" '
                    'android:layout_width="0.0dp" android:layout_height="176.0dp" '
                    'android:layout_marginBottom="12.0dp" android:scaleType="fitCenter" '
                    'android:src="@drawable/leviathan_m51_photo" '
                    'app:layout_constraintEnd_toEndOf="parent" '
                    'app:layout_constraintStart_toStartOf="parent" '
                    'app:layout_constraintTop_toTopOf="parent" />\n'
                )
                id_anchor = 'android:id="@id/device_identity_container"'
                assert id_anchor in ht, "device_identity_container missing in sec_device_info_settings_header.xml"
                ht, n_c = re.subn(
                    r'(android:id="@id/device_identity_container"[^>]*?)app:layout_constraintTop_toTopOf="parent"',
                    r'\1app:layout_constraintTop_toBottomOf="@id/leviathan_m51_photo"',
                    ht,
                    count=1,
                )
                assert n_c == 1, "Failed to re-anchor device_identity_container below leviathan_m51_photo"
                ht, n_i = re.subn(
                    r'(<androidx\.constraintlayout\.widget\.ConstraintLayout[^>]*>\s*)',
                    r'\1' + img_view,
                    ht,
                    count=1,
                )
                assert n_i == 1, "Failed to insert leviathan_m51_photo into header"
                hdr_xml.write_text(ht, encoding="utf-8", newline="\n")
                ET.parse(hdr_xml)
                print("  [+] Embedded Galaxy M51 photo natively in sec_device_info_settings_header.xml")
        else:
            raise RuntimeError(f"Missing {hdr_xml}")


def patch_settings_provider(dec_dir: Path) -> None:
    print("Patching SettingsProvider.apk smali...")
    dbh = find_smali(dec_dir, "com/android/providers/settings/DatabaseHelper.smali")
    txt = dbh.read_text(encoding="utf-8")
    txt = _patch_in_method(
        txt,
        "loadRefreshRateMode(Landroid/database/sqlite/SQLiteStatement;Ljava/lang/String;)V",
        lambda b: b.replace('const-string v0, "4"', 'const-string v0, "0"'),
        "DatabaseHelper.loadRefreshRateMode",
    )
    dbh.write_text(txt, encoding="utf-8", newline="\n")


def patch_teleservice(dec_dir: Path) -> None:
    print("Patching TeleService.apk smali...")
    sfs = find_smali(dec_dir, "com/samsung/telephony/model/feature/SamsungFeatureSatellite.smali")
    txt = sfs.read_text(encoding="utf-8")
    txt = txt.replace("onebinary entitlement_sa", "onebinary embms_qc")
    sfs.write_text(txt, encoding="utf-8", newline="\n")


# ---------------------------------------------------------------------------
# 2. SDHMS (M51 SIOP & DVFS policy from M51 stock APK, unencrypted assets)
# ---------------------------------------------------------------------------
def patch_sdhms_smali(dec_dir: Path) -> None:
    print("Patching SDHMS smali...")
    j0 = find_smali(dec_dir, "o5/j0.smali")
    jtxt = j0.read_text(encoding="utf-8")
    jtxt = jtxt.replace('"siop_m3q_sm8850"', '"siop_m51_sm7150"')
    j0.write_text(jtxt, encoding="utf-8", newline="\n")

    dc = find_smali(dec_dir, "d4/c.smali")
    dtxt = dc.read_text(encoding="utf-8")
    dtxt = dtxt.replace('"SM6375"', '"SM7150"').replace('"dvfs_policy_default"', '"dvfs_policy_sm7150_xx"')
    dc.write_text(dtxt, encoding="utf-8", newline="\n")

    le = find_smali(dec_dir, "l4/e.smali")
    ltxt = le.read_text(encoding="utf-8")
    ltxt = ltxt.replace('"dvfs_policy_default"', '"dvfs_policy_sm7150_xx"')
    le.write_text(ltxt, encoding="utf-8", newline="\n")

    oht = find_smali(dec_dir, "com/sec/android/sdhms/thermal/overheatcontrol/overheatcomplex/OverheatComplexType.smali")
    body = (
        "    .locals 1\n\n"
        "    const-class v0, Lcom/sec/android/sdhms/thermal/overheatcontrol/overheatcomplex/OverheatComplexType;\n\n"
        "    :try_start_0\n"
        "    invoke-static {v0, p0}, Ljava/lang/Enum;->valueOf(Ljava/lang/Class;Ljava/lang/String;)Ljava/lang/Enum;\n\n"
        "    move-result-object p0\n\n"
        "    check-cast p0, Lcom/sec/android/sdhms/thermal/overheatcontrol/overheatcomplex/OverheatComplexType;\n"
        "    :try_end_0\n"
        "    .catch Ljava/lang/IllegalArgumentException; {:try_start_0 .. :try_end_0} :catch_0\n\n"
        "    return-object p0\n\n"
        "    :catch_0\n"
        "    sget-object p0, Lcom/sec/android/sdhms/thermal/overheatcontrol/overheatcomplex/OverheatComplexType;->h:Lcom/sec/android/sdhms/thermal/overheatcontrol/overheatcomplex/OverheatComplexType;\n\n"
        "    return-object p0"
    )
    otxt, _ = replace_method_body(
        oht.read_text(encoding="utf-8"),
        "valueOf(Ljava/lang/String;)Lcom/sec/android/sdhms/thermal/overheatcontrol/overheatcomplex/OverheatComplexType;",
        body,
    )
    oht.write_text(otxt, encoding="utf-8", newline="\n")


def patch_sdhms_zip_assets(apk_path: Path, stock_dir: Path) -> None:
    print("Injecting M51 stock SIOP/DVFS XMLs into SDHMS.apk assets & res/raw...")
    stock_sdhms = _find_stock_file(
        stock_dir,
        [
            "system/system/priv-app/SamsungDeviceHealthManagerService/SamsungDeviceHealthManagerService.apk",
            "system/priv-app/SamsungDeviceHealthManagerService/SamsungDeviceHealthManagerService.apk",
        ],
    )
    with zipfile.ZipFile(stock_sdhms, "r") as zs:
        siop_m51 = zs.read("res/raw/siop_m51_sm7150.xml")
        siop_def = zs.read("res/raw/siop_default.xml")
        ssrm_def = zs.read("res/raw/ssrm_default.xml")
        dvfs_7150 = zs.read("res/raw/dvfs_policy_sm7150_xx.xml")

    replacements = {
        "assets/siop_m51_sm7150.xml": (siop_m51, zipfile.ZIP_DEFLATED),
        "assets/siop_default.xml": (siop_def, zipfile.ZIP_DEFLATED),
        "assets/ssrm_default.xml": (ssrm_def, zipfile.ZIP_DEFLATED),
        "res/raw/dvfs_policy_sm7150_xx.xml": (dvfs_7150, zipfile.ZIP_DEFLATED),
    }
    remove_set = {"assets/siop_default", "assets/siop_model", "assets/ssrm_default"} | set(replacements.keys())

    tmp_apk = apk_path.with_suffix(".tmp.apk")
    with zipfile.ZipFile(apk_path, "r") as zin, zipfile.ZipFile(tmp_apk, "w") as zout:
        for info in zin.infolist():
            if info.filename in remove_set or info.filename.startswith("META-INF/"):
                continue
            data = zin.read(info.filename)
            zi = zipfile.ZipInfo(info.filename, date_time=(2009, 1, 1, 0, 0, 0))
            zi.compress_type = info.compress_type
            zi.external_attr = info.external_attr
            zout.writestr(zi, data)
        for name, (payload, ctype) in replacements.items():
            zi = zipfile.ZipInfo(name, date_time=(2009, 1, 1, 0, 0, 0))
            zi.compress_type = ctype
            zout.writestr(zi, payload)
    shutil.move(tmp_apk, apk_path)


# ---------------------------------------------------------------------------
# 3. Knox Matrix, Secure Folder, Settings Intelligence, Camera & Video Codecs
# ---------------------------------------------------------------------------
def patch_kmx(dec_dir: Path) -> None:
    print("Patching KmxService.apk smali...")
    pkgs = [
        "com/samsung/android/kmxservice/common/util",
        "com/samsung/android/kmxservice/fabrickeystore/keystore/cert",
        "com/samsung/android/kmxservice/sdk/trustchain/util",
    ]
    for pkg in pkgs:
        rot = find_smali(dec_dir, f"{pkg}/RootOfTrust.smali")
        rt = rot.read_text(encoding="utf-8")
        rt = patch_method_return_const(rt, "getVerifiedBootState()I", "0x0")
        rt = patch_method_return_const(rt, "isDeviceLocked()Z", "0x1")
        rot.write_text(rt, encoding="utf-8", newline="\n")

        ist = find_smali(dec_dir, f"{pkg}/IntegrityStatus.smali")
        it = ist.read_text(encoding="utf-8")
        if "getStatus()I" in it:
            it = patch_method_return_const(it, "getStatus()I", "0x0")
        it = patch_method_return_const(it, "isNormal()Z", "0x1")
        ist.write_text(it, encoding="utf-8", newline="\n")


def patch_secure_folder(dec_dir: Path) -> None:
    print("Patching SecureFolder.apk smali...")
    wvm = find_smali(dec_dir, "com/samsung/knox/securefolder/provisioning/setup/viewmodel/WelcomeViewModel.smali")
    txt = patch_method_return_const(wvm.read_text(encoding="utf-8"), "isCompromisedDevice()Z", "0x0")
    wvm.write_text(txt, encoding="utf-8", newline="\n")


def patch_settings_intelligence(dec_dir: Path) -> None:
    print("Patching SecSettingsIntelligence.apk smali...")
    rune = find_smali(dec_dir, "com/samsung/android/settings/intelligence/Rune.smali")
    txt = rune.read_text(encoding="utf-8")
    # Ensure getSemanticSearchVersion() >= 400 (S26U returns 0x1fe = 510; preserve >= 400)
    m = re.search(r"\.method public static getSemanticSearchVersion\(\)I.*?\n\.end method", txt, flags=re.DOTALL)
    if not m or ("0x1fe" not in m.group(0) and "0x190" not in m.group(0)):
        txt = patch_method_return_const(txt, "getSemanticSearchVersion()I", "0x1fe")
    txt = patch_method_return_const(txt, "getSupportSearchInAppAssist()Z", "0x1")
    rune.write_text(txt, encoding="utf-8", newline="\n")


def _patch_encoder_color_format(dec_dir: Path, rel_path: str, method_sig: str) -> None:
    sf = find_smali(dec_dir, rel_path)
    txt = sf.read_text(encoding="utf-8")
    txt = _patch_in_method(
        txt,
        method_sig,
        lambda b: re.sub(r"(const(?:/high16)?\s+[vp]\d+,\s*)0x7f420888\b", r"\g<1>0x7f000789", b),
        f"{rel_path}:{method_sig}",
    )
    sf.write_text(txt, encoding="utf-8", newline="\n")


def patch_samsung_camera(dec_dir: Path) -> None:
    print("Patching SamsungCamera.apk smali...")
    candidates = []
    for p in dec_dir.rglob("*.smali"):
        content = p.read_text(encoding="utf-8", errors="ignore")
        if "mOneUiVersionCode" in content and (
            "argument is invalid - " in content or ".field public static final enum V9_" in content
        ):
            candidates.append(p)
    if not candidates:
        raise RuntimeError("OneUI version enum class not found in SamsungCamera.apk")
    for tf in candidates:
        code = tf.read_text(encoding="utf-8")
        class_type = [l for l in code.splitlines() if l.startswith(".class ")][0].split()[-1]
        fallback = "V9_5" if "V9_5:" in code else ("V9_0" if "V9_0:" in code else "V8_0")
        body = (
            "    .locals 5\n\n"
            f"    invoke-static {{}}, {class_type}->values()[{class_type}\n\n"
            "    move-result-object v0\n\n"
            "    array-length v1, v0\n\n"
            "    const/4 v2, 0x0\n\n"
            "    :goto_0\n"
            "    if-ge v2, v1, :cond_1\n\n"
            "    aget-object v3, v0, v2\n\n"
            "    const/4 v4, -0x1\n\n"
            "    if-eq p0, v4, :cond_0\n\n"
            f"    iget v4, v3, {class_type}->mOneUiVersionCode:I\n\n"
            "    if-ne v4, p0, :cond_0\n\n"
            "    return-object v3\n\n"
            "    :cond_0\n"
            "    add-int/lit8 v2, v2, 0x1\n\n"
            "    goto :goto_0\n\n"
            "    :cond_1\n"
            f"    sget-object v0, {class_type}->{fallback}:{class_type}\n\n"
            "    return-object v0"
        )
        new_code, _ = replace_method_body(code, f"a(I){class_type}", body)
        tf.write_text(new_code, encoding="utf-8", newline="\n")

    # Guard KeyCommandIdMap.getCommandId against M51 Slow Motion values absent in S26U
    # (BACK_CAMCORDER_SLOW_MOTION_RESOLUTION value=8, FRONT_CAMCORDER_SLOW_MOTION_RESOLUTION value=13).
    slowmo_map_patched = 0
    for sm in dec_dir.rglob("*.smali"):
        sc = sm.read_text(encoding="utf-8", errors="ignore")
        if "getCommandId: KeyCommandIdMap not contain key = " not in sc:
            continue
        sc_new, n_sm = re.subn(
            r"(:cond_0\s+)(new-instance v0, Ljava/lang/IllegalArgumentException;)",
            (
                r"\1sget-object v0, Lcb/h0;->BACK_CAMCORDER_SLOW_MOTION_RESOLUTION:Lcb/h0;\n\n"
                r"    if-ne p0, v0, :cond_not_back_sm\n\n"
                r"    sget-object v0, Lcb/n0;->BACK_SLOW_MOTION_RESOLUTION_FHD_120:Lcb/n0;\n\n"
                r"    return-object v0\n\n"
                r"    :cond_not_back_sm\n"
                r"    sget-object v0, Lcb/h0;->FRONT_CAMCORDER_SLOW_MOTION_RESOLUTION:Lcb/h0;\n\n"
                r"    if-ne p0, v0, :cond_not_front_sm\n\n"
                r"    sget-object v0, Lcb/n0;->FRONT_SLOW_MOTION_RESOLUTION_FHD_120:Lcb/n0;\n\n"
                r"    return-object v0\n\n"
                r"    :cond_not_front_sm\n"
                r"    \2"
            ),
            sc,
            count=1,
        )
        if n_sm == 1:
            sm.write_text(sc_new, encoding="utf-8", newline="\n")
            slowmo_map_patched += 1
            print(f"  [+] Guarded KeyCommandIdMap.getCommandId in {sm.name} for Slow Motion resolutions")
            break
    if slowmo_map_patched != 1:
        raise RuntimeError(f"KeyCommandIdMap.getCommandId Slow Motion guard not applied (n={slowmo_map_patched})")

    # Guard resolution-ID lookup helper (e.g. Ltg/d;->j1(I)Z) against invalid/negative IDs
    # when a sensor resolution is absent from S26U's cb/n2 enum.
    res_enum_type = None
    res_lookup_sig = None
    for sm in dec_dir.rglob("*.smali"):
        sc = sm.read_text(encoding="utf-8", errors="ignore")
        if "getResolution : argument is invalid - " in sc:
            m_cls = re.search(r"^\.class .* (L[^;]+;)", sc, re.M)
            m_mtd = re.search(r"\.method public static (\w+)\(I\)(L[^;]+;)", sc)
            if m_cls and m_mtd and m_mtd.group(2) == m_cls.group(1):
                res_enum_type = m_cls.group(1)
                res_lookup_sig = f"{res_enum_type}->{m_mtd.group(1)}(I){res_enum_type}"
                break
    if res_lookup_sig:
        guarded = 0
        for sm in dec_dir.rglob("*.smali"):
            sc = sm.read_text(encoding="utf-8", errors="ignore")
            if f"invoke-static {{p0}}, {res_lookup_sig}" not in sc:
                continue
            for m in re.finditer(r"(\.method public static (\w+)\(I\)Z.*?\.end method)", sc, re.S):
                blk = m.group(1)
                if f"invoke-static {{p0}}, {res_lookup_sig}" in blk:
                    m2 = re.search(rf"invoke-static \{{p0\}}, (L[^;]+;->\w+\({re.escape(res_enum_type)}\)Z)", blk)
                    if m2:
                        next_call = m2.group(1)
                        body = (
                            "    .registers 2\n\n"
                            "    if-gez p0, :cond_check\n\n"
                            "    const/4 v0, 0x0\n\n"
                            "    return v0\n\n"
                            "    :cond_check\n"
                            "    :try_start_0\n"
                            f"    invoke-static {{p0}}, {res_lookup_sig}\n\n"
                            "    move-result-object v0\n\n"
                            f"    invoke-static {{v0}}, {next_call}\n\n"
                            "    move-result v0\n"
                            "    :try_end_0\n"
                            "    .catch Ljava/lang/IllegalArgumentException; {:try_start_0 .. :try_end_0} :catch_0\n\n"
                            "    return v0\n\n"
                            "    :catch_0\n"
                            "    const/4 v0, 0x0\n\n"
                            "    return v0"
                        )
                        new_sc, _ = replace_method_body(sc, f"{m.group(2)}(I)Z", body)
                        sm.write_text(new_sc, encoding="utf-8", newline="\n")
                        print(f"  [+] Guarded {sm.name}:{m.group(2)}(I)Z against invalid resolution ID")
                        guarded += 1
                        break
            if guarded:
                break
        if not guarded:
            print("  [!] Note: resolution guard caller not matched; camera-feature.xml fixes still apply")
    else:
        print("  [!] Note: resolution enum lookup not matched; camera-feature.xml fixes still apply")

    # Guard capability lookup (e.g. Laa/h;->c(Ljava/lang/String;)Loa/c0;) against missing camera IDs (e.g. "56")
    cap_found = False
    for sm in dec_dir.rglob("*.smali"):
        sc = sm.read_text(encoding="utf-8", errors="ignore")
        if "There is no capability for : " not in sc:
            continue
        cap_found = True
        m_cap = re.search(
            r"(\.method public c\(Ljava/lang/String;\)(L[^;]+;)\s+\.(registers|locals)\s+(\d+))(.*?)(:catch_\w+\s+new-instance [vp]\d+, Ljava/lang/IllegalArgumentException;.*?throw [vp]\d+)(.*?\.end method)",
            sc,
            re.S,
        )
        if not m_cap:
            raise RuntimeError(f"Found 'There is no capability for : ' in {sm} but capability regex failed to match")
        m_cls = re.search(r"^\.class .* (L[^;]+;)", sc, re.M)
        cls_t = m_cls.group(1)
        ret_t = m_cap.group(2)
        dir_kind = m_cap.group(3)
        orig_n = int(m_cap.group(4))
        # Save `this` (p0) into a fresh local register before :try_start overwrites p0;
        # using p0 inside :catch causes VerifyError (v6 type=Conflict).
        new_n = orig_n + 1
        this_reg = f"v{orig_n - 2}" if dir_kind == "registers" else f"v{orig_n}"
        header = f".method public c(Ljava/lang/String;){ret_t}\n    .{dir_kind} {new_n}\n\n    move-object/from16 {this_reg}, p0"
        catch_lbl = m_cap.group(6).splitlines()[0].strip()
        fallback = (
            f"{catch_lbl}\n"
            '    const-string v0, "0"\n\n'
            "    invoke-virtual {v0, p1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z\n\n"
            "    move-result v1\n\n"
            "    if-nez v1, :cond_cap_throw\n\n"
            f"    invoke-virtual {{{this_reg}, v0}}, {cls_t}->c(Ljava/lang/String;){ret_t}\n\n"
            "    move-result-object v0\n\n"
            "    return-object v0\n\n"
            "    :cond_cap_throw\n"
            "    new-instance v0, Ljava/lang/IllegalArgumentException;\n\n"
            '    const-string v1, "There is no capability for : 0"\n\n'
            "    invoke-direct {v0, v1}, Ljava/lang/IllegalArgumentException;-><init>(Ljava/lang/String;)V\n\n"
            "    throw v0"
        )
        new_sc = sc[:m_cap.start(1)] + header + m_cap.group(5) + fallback + m_cap.group(7) + sc[m_cap.end(7):]
        sm.write_text(new_sc, encoding="utf-8", newline="\n")
        print(f"  [+] Guarded {sm.name}:c(String) (saved this in {this_reg}, .{dir_kind} {new_n}) to fall back to camera 0")
        break
    if not cap_found:
        print("  [!] Note: 'There is no capability for : ' not found in SamsungCamera.apk")

    # Guard FrontCameraIdList lookup (e.g. tg/l0.b) against missing mode IDs (e.g. 28)
    for sm in dec_dir.rglob("*.smali"):
        sc = sm.read_text(encoding="utf-8", errors="ignore")
        if "There is no matched FrontCameraIdList with : " not in sc:
            continue
        m_fl = re.search(
            r"(\.method public final b\(IZ\)Lcb/y;.*?)(invoke-static \{([vp]\d+), [vp]\d+\}, Ljava/util/Objects;->requireNonNull\(Ljava/lang/Object;Ljava/lang/String;\)Ljava/lang/Object;)(.*?\.end method)",
            sc,
            re.S,
        )
        if m_fl:
            reg = m_fl.group(3)
            guard_fl = (
                f"if-nez {reg}, :cond_front_id_ok\n\n"
                "    sget-object p0, Lcb/y;->FRONT:Lcb/y;\n\n"
                "    return-object p0\n\n"
                "    :cond_front_id_ok\n"
                f"    {m_fl.group(2)}"
            )
            sc = sc[:m_fl.start(2)] + guard_fl + sc[m_fl.end(2):]
            sm.write_text(sc, encoding="utf-8", newline="\n")
            print(f"  [+] Guarded {sm.name}:b(IZ) FrontCameraIdList lookup to fall back to FRONT")
        break

    # Guard null cb.d0 listener in ue/j.smali:S(Lcb/h0;Lcb/d0;)V (Portrait mode crash)
    for sm in dec_dir.rglob("j.smali"):
        if sm.parent.name != "ue":
            continue
        sc = sm.read_text(encoding="utf-8", errors="ignore")
        pat_d0 = r"(invoke-interface \{([vp]\d+), ([vp]\d+), \3, ([vp]\d+)\}, Lcb/d0;->c0\(IILcb/h0;\)V)"
        m_d0 = re.search(pat_d0, sc)
        if m_d0 and ":cond_d0_null" not in sc:
            reg_d0 = m_d0.group(2)
            rep_d0 = (
                f"if-eqz {reg_d0}, :cond_d0_null\n\n"
                f"    {m_d0.group(1)}\n\n"
                "    :cond_d0_null\n"
            )
            sc = sc[:m_d0.start(1)] + rep_d0 + sc[m_d0.end(1):]
            sm.write_text(sc, encoding="utf-8", newline="\n")
            print(f"  [+] Guarded {sm.name}:S() against null cb.d0 listener (Portrait crash)")
        break

    # Fix Portrait mode (DualBokehPhotoMaker) NPE freeze on M51:
    # Device 0 lacks feature 15 so CamCapability.K("0", 0) returns
    # availableTetraPictureStreamConfigurations ([4624x3468, 4624x2604, 3472x3472, 4624x2084]).
    # With camera-feature.xml set to 4000x3000/4000x2252/4000x1800,
    # SizeUtils.getLimitedMaximumSizeByRatio() returns null and Objects.requireNonNull()
    # throws NullPointerException(null) in ConnectMakerRequest, shutting down Camera 21.
    db_path = find_smali(dec_dir, "com/samsung/android/camera/core2/maker/DualBokehPhotoMaker.smali")
    db_txt = db_path.read_text(encoding="utf-8")
    pat_bokeh = (
        r"(invoke-static \{([vp]\d+), ([vp]\d+)\}, "
        r"Lcom/samsung/android/camera/core2/util/SizeUtils;->"
        r"getLimitedMaximumSizeByRatio\(Landroid/util/Size;Ljava/util/Collection;\)"
        r"Landroid/util/Size;\s+(?:\.line \d+\s+)*move-result-object ([vp]\d+))"
    )
    m_bokeh = re.search(pat_bokeh, db_txt)
    if not m_bokeh:
        raise RuntimeError("getLimitedMaximumSizeByRatio call not found in DualBokehPhotoMaker.smali")
    if ":cond_bokeh_size_ok" not in db_txt:
        r_size, r_list, r_out = m_bokeh.group(2), m_bokeh.group(3), m_bokeh.group(4)
        fallback = (
            f"{m_bokeh.group(1)}\n\n"
            f"    if-nez {r_out}, :cond_bokeh_size_ok\n\n"
            f"    invoke-static {{{r_size}, {r_list}}}, "
            "Lcom/samsung/android/camera/core2/util/SizeUtils;->"
            "getMaximumSizeByRatio(Landroid/util/Size;Ljava/util/Collection;)"
            "Landroid/util/Size;\n\n"
            f"    move-result-object {r_out}\n\n"
            f"    if-nez {r_out}, :cond_bokeh_size_ok\n\n"
            f"    move-object {r_out}, {r_size}\n\n"
            "    :cond_bokeh_size_ok"
        )
        db_txt = db_txt[:m_bokeh.start(1)] + fallback + db_txt[m_bokeh.end(1):]
        db_path.write_text(db_txt, encoding="utf-8", newline="\n")
        print("  [+] Added DualBokehPhotoMaker.prepareFirstPicStreamConfig null-size fallback (Portrait freeze fix)")

    # Fix post-capture crash (e.g. MfHdrDummyNode IllegalStateException on PostProcessThread):
    # Dummy nodes already return input buffers unchanged and log a warning in dummyInitialize().
    # Throwing IllegalStateException crashes Camera whenever VENDOR_LIB_INFO lacks an optional node.
    node_path = find_smali(dec_dir, "com/samsung/android/camera/core2/node/Node.smali")
    node_txt = node_path.read_text(encoding="utf-8")
    m_di = re.search(
        r"(\.method public dummyInitialize\(\)V.*?)(throw [vp]\d+)(\s+\.end method)",
        node_txt,
        re.S,
    )
    if not m_di:
        raise RuntimeError("dummyInitialize() throw not found in Node.smali")
    node_txt = node_txt[:m_di.start(2)] + "return-void" + node_txt[m_di.end(2):]
    node_path.write_text(node_txt, encoding="utf-8", newline="\n")
    print("  [+] Patched Node.dummyInitialize() to return-void instead of crashing on missing VENDOR_LIB_INFO nodes")

    _patch_encoder_color_format(
        dec_dir,
        "com/samsung/vcore/sum/core/filter/EncoderFilter.smali",
        "configCodec(Lcom/samsung/vcore/sum/core/message/Message;)V",
    )


def patch_fota_agent(dec_dir: Path) -> None:
    """Add 'Local update' to Software Update (FotaAgent.apk) 3-dot menu.

    Opens the system ZIP picker, resolves storage path, confirms via dialog,
    writes /cache/recovery/openrecoveryscript (install <zip> + reboot system),
    and reboots directly into TWRP recovery.
    """
    print("Patching FotaAgent.apk smali (Local update in 3-dot menu)...")
    payload_dir = Path(__file__).resolve().parent / "smali_payloads" / "fotaagent" / "com" / "leviathan" / "fota"
    fmp = find_smali(dec_dir, "com/idm/fotaagent/enabler/ui/common/FotaMenuProvider.smali")
    # Put our helper classes into the same smali* root as FotaMenuProvider
    smali_root = fmp
    while smali_root.parent != dec_dir:
        smali_root = smali_root.parent
    out_pkg = smali_root / "com" / "leviathan" / "fota"
    out_pkg.mkdir(parents=True, exist_ok=True)
    for sf in payload_dir.glob("*.smali"):
        shutil.copy2(sf, out_pkg / sf.name)

    ft = fmp.read_text(encoding="utf-8")
    if "LocalUpdateFragment" in ft:
        return

    # 1. Add 'Local update' menu item in onCreateMenu(Landroid/view/Menu;Landroid/view/MenuInflater;)V
    m_cm = re.search(
        r"(\.method public onCreateMenu\(Landroid/view/Menu;Landroid/view/MenuInflater;\)V\s+\.(registers|locals)\s+(\d+))(.*?)(return-void)",
        ft,
        re.S,
    )
    if not m_cm:
        raise RuntimeError("onCreateMenu not found in FotaMenuProvider.smali")
    dir_kind = m_cm.group(2)
    orig_n = int(m_cm.group(3))
    new_n = max(orig_n, 6 if dir_kind == "registers" else 4)
    new_hdr = f".method public onCreateMenu(Landroid/view/Menu;Landroid/view/MenuInflater;)V\n    .{dir_kind} {new_n}"
    add_item = (
        "    const/4 v0, 0x0\n\n"
        "    const v1, 0x7f7f0001\n\n"
        "    const/16 v2, 0x63\n\n"
        '    const-string v3, "Local update"\n\n'
        "    invoke-interface {p1, v0, v1, v2, v3}, Landroid/view/Menu;->add(IIILjava/lang/CharSequence;)Landroid/view/MenuItem;\n\n"
        "    return-void"
    )
    ft = ft[:m_cm.start(1)] + new_hdr + m_cm.group(4) + add_item + ft[m_cm.end(5):]

    # 2. Handle 'Local update' click at top of onMenuItemSelected(Landroid/view/MenuItem;)Z
    m_sel = re.search(
        r"(\.method public onMenuItemSelected\(Landroid/view/MenuItem;\)Z\s+\.(registers|locals)\s+\d+\n)",
        ft,
    )
    if not m_sel:
        raise RuntimeError("onMenuItemSelected not found in FotaMenuProvider.smali")
    sel_hook = (
        m_sel.group(1)
        + "\n"
        + "    invoke-interface {p1}, Landroid/view/MenuItem;->getItemId()I\n\n"
        + "    move-result v0\n\n"
        + "    const v1, 0x7f7f0001\n\n"
        + "    if-ne v0, v1, :cond_not_local_update\n\n"
        + "    iget-object v0, p0, Lcom/idm/fotaagent/enabler/ui/common/FotaMenuProvider;->activity:Lh/r;\n\n"
        + "    invoke-static {v0}, Lcom/leviathan/fota/LocalUpdateFragment;->launch(Landroid/app/Activity;)V\n\n"
        + "    const/4 v0, 0x1\n\n"
        + "    return v0\n\n"
        + "    :cond_not_local_update\n"
    )
    ft = ft[:m_sel.start(1)] + sel_hook + ft[m_sel.end(1):]
    fmp.write_text(ft, encoding="utf-8", newline="\n")
    print("  [+] Added 'Local update' menu item & OpenRecoveryScript flasher to FotaAgent.apk")


def patch_smart_capture(dec_dir: Path) -> None:
    """Fix Screen Recorder saving on Galaxy M51 at full hardware 60fps.

    With libgui.so's H2BGraphicBufferProducer::V1_0::queueBuffer (+0x2d -> +0x2e) fixed,
    hardware OMX.qcom.video.encoder.avc works cleanly at 1080x2400@60fps (vs ~4.95fps on
    CPU software c2.android.avc.encoder). Keep SmartCapture on stock hardware video/avc
    and raise MP4Recorder's muxer timeout from 3000ms (0xbb8) -> 12000ms (0x2ee0) so
    media.codec's 5s ISehCodecSolution waitForService timeout never aborts recording.
    """
    print("Patching SmartCapture.apk smali (Screen Recorder HW 60fps + 12s muxer timeout)...")
    patched = 0
    for sm in dec_dir.rglob("MP4Recorder.smali"):
        sc = sm.read_text(encoding="utf-8", errors="ignore")
        new_sc, n_to = re.subn(
            r'(const-wide/16\s+([vp]\d+),\s*)0xbb8(\s+invoke-virtual\s+\{[^}]+,\s*\2\s*,\s*[vp]\d+\},\s*Landroid/os/Handler;->postDelayed\(Ljava/lang/Runnable;J\)Z.*?start muxer timeout checker)',
            r'\g<1>0x2ee0\3',
            sc,
            flags=re.S,
        )
        if n_to > 0:
            sm.write_text(new_sc, encoding="utf-8", newline="\n")
            patched += n_to
            print(f"  [+] Raised {sm.name} muxer timeout 3000ms -> 12000ms ({n_to} site(s))")
    if patched == 0:
        print("  [!] Note: SmartCapture MP4Recorder muxer timeout not matched")

def patch_motion_photo(dec_dir: Path) -> None:
    print("Patching MotionPhoto.apk smali...")
    _patch_encoder_color_format(
        dec_dir,
        "com/samsung/android/motionphoto/utils/v2/video/transcoding/VideoTrackTranscoder.smali",
        "getVideoEncodingFormat(",
    )
    _patch_encoder_color_format(
        dec_dir,
        "com/samsung/vcore/sum/core/filter/EncoderFilter.smali",
        "configCodec(Lcom/samsung/vcore/sum/core/message/Message;)V",
    )
    _patch_encoder_color_format(
        dec_dir,
        "com/samsung/android/motionphoto/utils/v2/video/transition/renderer/TransitionEncoder.smali",
        "createEncoder()Landroid/media/MediaCodec;",
    )


def patch_global_postproc(dec_dir: Path) -> None:
    print("Patching GlobalPostProcMgr.apk smali...")
    _patch_encoder_color_format(
        dec_dir,
        "com/samsung/android/sum/core/filter/EncoderFilter.smali",
        "configCodec(Lcom/samsung/android/sum/core/message/Message;)V",
    )


# ---------------------------------------------------------------------------
# 4. SpriteWallpaper & wallpaper-res.apk (1080p @ 60fps for SM7150 VPU & space)
# ---------------------------------------------------------------------------
def patch_sprite_wallpaper(dec_dir: Path, fps_scale: float = 60.0 / 90.0) -> None:
    print("Patching SpriteWallpaper.apk smali...")
    c_sm = find_smali(dec_dir, "com/samsung/android/wallpaper/live/infinity/c.smali")
    txt = c_sm.read_text(encoding="utf-8")

    # Replace the SEM_FIRST_SDK_INT branch with scaled 60fps transitions
    t_str = (
        "AOD AOD 0 300 1200 0.17 0.17 0.1 1\\n"
        "AOD LOCK 0 700 1000 0.33 0 0.1 1\\n"
        "AOD HOME 0 2040 2500 0.33 0 0.1 1\\n"
        "LOCK HOME 700 2040 1500 0.17 0.17 0.1 1\\n"
        "LOCK TOUCH 700 1750 1500 0.17 0.17 0.1 1"
    )

    def _scale_tfi(s: str) -> str:
        out_lines = []
        for line in s.split("\\n"):
            parts = line.split(" ")
            if len(parts) >= 4:
                parts[2] = str(round(int(parts[2]) * fps_scale))
                parts[3] = str(round(int(parts[3]) * fps_scale))
            out_lines.append(" ".join(parts))
        return "\\n".join(out_lines)

    scaled = _scale_tfi(t_str)
    clinit_body = (
        "    .locals 1\n\n"
        f'    const-string v0, "{scaled}"\n\n'
        "    sput-object v0, Lcom/samsung/android/wallpaper/live/infinity/c;->t:Ljava/lang/String;\n\n"
        "    return-void"
    )
    txt, _ = replace_method_body(txt, "static constructor <clinit>()V", clinit_body)
    c_sm.write_text(txt, encoding="utf-8", newline="\n")

    # Raise InfinityWallpaper seekTo timeout (200ms -> 2000ms) and retry threshold (1 -> 3)
    # so software c2.android.avc.decoder completes frame 0 instead of looping black forever.
    inf_sm = find_smali(dec_dir, "com/samsung/android/wallpaper/live/infinity/InfinityWallpaper$InfinityWallpaperEngine.smali")
    itxt = inf_sm.read_text(encoding="utf-8")
    itxt = itxt.replace(
        ".field private static final SEEK_TIMEOUT_MS:J = 0xc8L",
        ".field private static final SEEK_TIMEOUT_MS:J = 0x7d0L",
    )
    itxt, n_wait = re.subn(r"const-wide/16 (v\d+), 0xc8\b", r"const-wide/16 \1, 0x7d0", itxt)
    if n_wait == 0:
        raise RuntimeError("InfinityWallpaper 200ms seek timeout constant not found")
    def _bump_timeout_count(blk: str) -> str:
        blk2, n = re.subn(
            r"(iget v2, p0, [^\n]+->mSeekTimeoutCount:I\s+)if-lt v2, v0, (:cond_\w+)",
            r"\1const/4 v3, 0x3\n\n    if-lt v2, v3, \2",
            blk,
            count=1,
        )
        if n == 0:
            raise RuntimeError("handleSeekTimeout threshold not matched")
        return blk2
    itxt = _patch_in_method(itxt, "handleSeekTimeout()V", _bump_timeout_count, "InfinityWallpaper.handleSeekTimeout")
    inf_sm.write_text(itxt, encoding="utf-8", newline="\n")
    print(f"  [+] Patched InfinityWallpaper seek timeout: 200ms -> 2000ms (sites={n_wait}), reset threshold 1 -> 3")


def _probe_fps(video_path: Path) -> float:
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=r_frame_rate",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ],
        text=True,
    ).strip()
    if "/" in out:
        num, den = out.split("/", 1)
        return float(num) / float(den)
    return float(out)


def _scale_transition_info(tfi: str, ratio: float) -> str:
    lines = []
    for line in tfi.split("\n"):
        parts = line.split()
        if len(parts) >= 4 and parts[2].isdigit() and parts[3].isdigit():
            parts[2] = str(round(int(parts[2]) * ratio))
            parts[3] = str(round(int(parts[3]) * ratio))
        lines.append(" ".join(parts))
    return "\n".join(lines)


def patch_wallpaper_res(
    apk_path: Path,
    tmp_dir: Path,
    cert_pem: Path,
    pk8: Path,
    tools_dir: Path | None = None,
) -> float:
    """Transcode wallpaper-res.apk 90/120fps videos -> 1080p@60fps and resize WEBPs."""
    print(f"Optimizing {apk_path.name} (1080p@60fps MP4 + 2400px WEBP)...")
    work = tmp_dir / "wallpaper_res_work"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True, exist_ok=True)

    ratios: dict[str, float] = {}
    replaced: dict[str, tuple[Path, int]] = {}
    json_updates: dict[str, bytes] = {}

    with zipfile.ZipFile(apk_path, "r") as zin:
        for info in zin.infolist():
            name = info.filename
            if re.match(r"res/raw/video_\d+\.mp4$", name):
                src = Path(zin.extract(name, work))
                src_fps = _probe_fps(src)
                target_fps = 60.0
                ratio = target_fps / src_fps if src_fps > 0 else 1.0
                ratios[Path(name).name] = ratio
                dst = src.with_suffix(".60fps.mp4")
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-v",
                        "error",
                        "-i",
                        str(src),
                        "-c:v",
                        "libx264",
                        "-c:a",
                        "copy",
                        "-pix_fmt",
                        "yuv420p",
                        "-crf",
                        "26",
                        "-g",
                        "1",
                        "-preset",
                        "veryfast",
                        "-tune",
                        "zerolatency",
                        "-movflags",
                        "use_metadata_tags",
                        "-map_metadata",
                        "0",
                        "-vf",
                        "fps=60,scale=1080:-2,setsar=1:1",
                        "-video_track_timescale",
                        "360000",
                        "-movie_timescale",
                        "90000",
                        str(dst),
                    ],
                    check=True,
                )
                replaced[name] = (dst, zipfile.ZIP_STORED)
                print(f"  {Path(name).name}: {src_fps:.0f}fps -> 60fps, {src.stat().st_size // (1024*1024)}MB -> {dst.stat().st_size // (1024*1024)}MB")
            elif re.match(r"res/drawable-nodpi[^/]*/(?:dex_)?wallpaper_\d+\.webp$", name):
                src = Path(zin.extract(name, work))
                dst = src.with_suffix(".2400.webp")
                subprocess.run(
                    ["cwebp", "-quiet", "-q", "95", "-resize", "2400", "2400", str(src), "-o", str(dst)],
                    check=True,
                )
                replaced[name] = (dst, zipfile.ZIP_STORED)

        default_ratio = next(iter(ratios.values()), 60.0 / 90.0)
        if "res/raw/resources_info.json" in zin.namelist():
            data = json.loads(zin.read("res/raw/resources_info.json").decode("utf-8"))
            for item in data.get("phone", []):
                ss = item.get("type_params", {}).get("service_settings")
                if not isinstance(ss, dict) or "transition_frame_info" not in ss:
                    continue
                fname = ss.get("filename", item.get("filename", ""))
                r = ratios.get(fname, default_ratio)
                for k in ("thumbnail_system_frame_no", "thumbnail_lock_frame_no", "thumbnail_frame_no"):
                    if k in ss and isinstance(ss[k], int):
                        ss[k] = round(ss[k] * r)
                if "frame_no" in item and isinstance(item["frame_no"], int):
                    item["frame_no"] = round(item["frame_no"] * r)
                ss["transition_frame_info"] = _scale_transition_info(ss["transition_frame_info"], r)
            json_updates["res/raw/resources_info.json"] = json.dumps(data, indent=2).encode("utf-8")

    tmp_apk = apk_path.with_suffix(".tmp.apk")
    with zipfile.ZipFile(apk_path, "r") as zin, zipfile.ZipFile(tmp_apk, "w") as zout:
        for info in zin.infolist():
            fn = info.filename
            if fn.startswith("META-INF/"):
                continue
            zi = zipfile.ZipInfo(fn, date_time=(2009, 1, 1, 0, 0, 0))
            zi.external_attr = info.external_attr
            if fn in replaced:
                fpath, ctype = replaced[fn]
                zi.compress_type = ctype
                zout.writestr(zi, fpath.read_bytes())
            elif fn in json_updates:
                zi.compress_type = info.compress_type
                zout.writestr(zi, json_updates[fn])
            else:
                zi.compress_type = info.compress_type
                zout.writestr(zi, zin.read(fn))
    shutil.move(tmp_apk, apk_path)
    _zipalign(apk_path, tools_dir=tools_dir)
    sign_apk(apk_path, cert_pem, pk8)
    shutil.rmtree(work, ignore_errors=True)
    return default_ratio


def patch_photo_editor_ai(
    apk_path: Path,
    cert_pem: Path,
    pk8: Path,
    tools_dir: Path | None = None,
) -> None:
    """Fix PhotoEditor_AIFull native crashes on M51:

    1. SIGABRT (St12out_of_range: basic_string) in libPetDetector_v1.camera.samsung.so:
       At 0x3c9b4, find_last_of('.') uses `csinv x2, x8, xzr, ne` which passes npos (-1)
       to std::string(other, pos, npos) when no '.' is found. Change to `csel x2, x8, xzr, ne`.
    2. SIGSEGV (__memset_aarch64) in libsrib_CNNInterface.camera.samsung.so via
       LVMUtilityInterface.IsHumanSeg([BII)Z after AI Eraser / Move object selection:
       IsHumanSeg reads /system/cameradata/portrait_data/single_bokeh_feature.json and tries
       to open 02-21_Portrait_Segmentation_v0.1.3_sm8850.dlc on SNAP NPU (COMPUTE_DSP),
       fails with openSnap error = 1 (binder 0x0), then memsets unallocated buffers.
       Force IsHumanSeg([BII)Z to return false cleanly.
    """
    print(f"Patching {apk_path.name} (libPetDetector_v1 guard + LVMUtilityInterface.IsHumanSeg)...")
    target_entry = "lib/arm64-v8a/libPetDetector_v1.camera.samsung.so"
    old_sig = bytes.fromhex("eb0309aa680108cb7f0109eb02119fda")
    new_sig = bytes.fromhex("eb0309aa680108cb7f0109eb02119f9a")

    # Find and patch the single DEX containing LVMUtilityInterface.IsHumanSeg([BII)Z
    # Wrap just the target DEX in a minimal jar so apktool.jar (always available in CI)
    # handles baksmali/smali without needing standalone baksmali/smali binaries in PATH.
    apktool_cmd = get_apktool_cmd(tools_dir)
    patched_dex_name: str | None = None
    patched_dex_bytes: bytes | None = None
    with tempfile.TemporaryDirectory(prefix="pe_lvm_") as td_s:
        td = Path(td_s)
        with zipfile.ZipFile(apk_path, "r") as zin:
            for n in sorted(zin.namelist()):
                if not re.fullmatch(r"classes\d*\.dex", n):
                    continue
                d = zin.read(n)
                if b"LVMUtilityInterface" in d and b"IsHumanSeg" in d:
                    mini_in = td / f"in_{n}.jar"
                    mini_out = td / f"out_{n}.jar"
                    sm_dir = td / f"sm_{n}"
                    with zipfile.ZipFile(mini_in, "w") as zm:
                        zm.writestr("classes.dex", d)
                    subprocess.run(apktool_cmd + ["d", "-f", "-r", "-o", str(sm_dir), str(mini_in)], check=True)
                    lvm_sm = sm_dir / "smali/com/samsung/android/visual/lvmutility/LVMUtilityInterface.smali"
                    if not lvm_sm.exists():
                        continue
                    txt = lvm_sm.read_text(encoding="utf-8")
                    if "IsHumanSeg([BII)Z" not in txt:
                        continue
                    txt, replaced = replace_method_body(
                        txt,
                        "IsHumanSeg([BII)Z",
                        "    .registers 4\n\n    const/4 v0, 0x0\n\n    return v0",
                    )
                    if not replaced:
                        raise RuntimeError("Failed to patch LVMUtilityInterface.IsHumanSeg([BII)Z")
                    lvm_sm.write_text(txt, encoding="utf-8", newline="\n")
                    subprocess.run(apktool_cmd + ["b", "-f", str(sm_dir), "-o", str(mini_out)], check=True)
                    with zipfile.ZipFile(mini_out, "r") as zo:
                        patched_dex_bytes = zo.read("classes.dex")
                    patched_dex_name = n
                    break
    if not patched_dex_name or patched_dex_bytes is None:
        raise RuntimeError(f"LVMUtilityInterface.IsHumanSeg([BII)Z not found in {apk_path}")

    # 3. SPE_InvisibleWatermarkUtil (b1.a): when UniCore IPP_AAR reports invisible watermark
    #    unavailable on M51 (missing S26U config), Save copy throws a1 and aborts the save.
    #    Return new z0(p1) cleanly so the edited image (and visible Galaxy AI watermark) saves.
    wm_dex_name: str | None = None
    wm_dex_bytes: bytes | None = None
    with tempfile.TemporaryDirectory(prefix="pe_wm_") as td_s:
        td = Path(td_s)
        with zipfile.ZipFile(apk_path, "r") as zin:
            for n in sorted(zin.namelist()):
                if not re.fullmatch(r"classes\d*\.dex", n):
                    continue
                d = zin.read(n)
                if b"Invisible watermark is not available" in d and b"SPE_InvisibleWatermarkUtil" in d:
                    mini_in = td / f"in_{n}.jar"
                    mini_out = td / f"out_{n}.jar"
                    sm_dir = td / f"sm_{n}"
                    with zipfile.ZipFile(mini_in, "w") as zm:
                        zm.writestr("classes.dex", d)
                    subprocess.run(apktool_cmd + ["d", "-f", "-r", "-o", str(sm_dir), str(mini_in)], check=True)
                    wm_sm = sm_dir / "smali/com/sec/android/mimage/photoretouching/spe/util/b1.smali"
                    if not wm_sm.exists():
                        continue
                    wtxt = wm_sm.read_text(encoding="utf-8")
                    # Keep catch_10 / catch_11 from clobbering p1 (source Bitmap) before falling back
                    wtxt, n_c = re.subn(
                        r"(:catch_10\s+move-exception )p1((?:\s+\.line \d+)*\s+goto :goto_c(?:\s+\.line \d+)*\s+:catch_11\s+move-exception )p1((?:\s+\.line \d+)*\s+goto :goto_d)",
                        r"\1v3\2v3\3",
                        wtxt,
                        count=1,
                    )
                    if n_c != 1:
                        raise RuntimeError(f"SPE_InvisibleWatermarkUtil catch_10/11 not matched (n={n_c})")
                    wtxt, n_9 = re.subn(
                        r"(:cond_9(?:\s+\.line \d+)*\s+const-string p1, \"Invisible watermark is not available\"(?:\s+\.line \d+)*\s+invoke-static \{p0, p1, v2\}, Lcom/sec/android/mimage/photoretouching/spe/util/b1;->c\(Landroid/content/Context;Ljava/lang/String;Ljava/lang/Throwable;\)V(?:\s+\.line \d+)*\s+throw v2)",
                        (
                            ":cond_9\n"
                            "    const-string v0, \"SPE_InvisibleWatermarkUtil\"\n\n"
                            "    const-string v2, \"Invisible watermark unavailable; saving without invisible watermark\"\n\n"
                            "    invoke-static {v0, v2}, Landroid/util/Log;->w(Ljava/lang/String;Ljava/lang/String;)I\n\n"
                            "    new-instance v0, Lcom/sec/android/mimage/photoretouching/spe/util/z0;\n\n"
                            "    invoke-direct {v0, p1}, Lcom/sec/android/mimage/photoretouching/spe/util/z0;-><init>(Landroid/graphics/Bitmap;)V\n\n"
                            "    monitor-exit v1\n\n"
                            "    return-object v0"
                        ),
                        wtxt,
                        count=1,
                    )
                    if n_9 != 1:
                        raise RuntimeError(f"SPE_InvisibleWatermarkUtil :cond_9 not matched (n={n_9})")
                    wtxt, n_gc = re.subn(
                        r"(:goto_c(?:\s+\.line \d+)*\s+const-string v0, \"Failed to load the invisible watermark framework\"(?:\s+\.line \d+)*\s+invoke-static \{p0, v0, p1\}, Lcom/sec/android/mimage/photoretouching/spe/util/b1;->c\(Landroid/content/Context;Ljava/lang/String;Ljava/lang/Throwable;\)V(?:\s+\.line \d+)*\s+throw v2)",
                        ":goto_c\n    goto :cond_9",
                        wtxt,
                        count=1,
                    )
                    wtxt, n_gd = re.subn(
                        r"(:goto_d(?:\s+\.line \d+)*\s+const-string v0, \"Failed to check invisible watermark availability\"(?:\s+\.line \d+)*\s+invoke-static \{p0, v0, p1\}, Lcom/sec/android/mimage/photoretouching/spe/util/b1;->c\(Landroid/content/Context;Ljava/lang/String;Ljava/lang/Throwable;\)V(?:\s+\.line \d+)*\s+throw v2)",
                        ":goto_d\n    goto :cond_9",
                        wtxt,
                        count=1,
                    )
                    if n_gc != 1 or n_gd != 1:
                        raise RuntimeError(f"SPE_InvisibleWatermarkUtil goto_c/d not matched (c={n_gc}, d={n_gd})")
                    wm_sm.write_text(wtxt, encoding="utf-8", newline="\n")
                    subprocess.run(apktool_cmd + ["b", "-f", str(sm_dir), "-o", str(mini_out)], check=True)
                    with zipfile.ZipFile(mini_out, "r") as zo:
                        wm_dex_bytes = zo.read("classes.dex")
                    wm_dex_name = n
                    break
    if not wm_dex_name or wm_dex_bytes is None:
        raise RuntimeError(f"SPE_InvisibleWatermarkUtil b1.a() not found in {apk_path}")

    tmp_out = apk_path.with_suffix(".petpatch.apk")
    patched = False
    with zipfile.ZipFile(apk_path, "r") as zin, zipfile.ZipFile(tmp_out, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == target_entry:
                hits = data.count(old_sig)
                if hits != 1:
                    raise RuntimeError(f"Expected 1 hit for libPetDetector_v1 signature, got {hits}")
                data = data.replace(old_sig, new_sig, 1)
                patched = True
            elif info.filename == patched_dex_name:
                data = patched_dex_bytes
            elif info.filename == wm_dex_name:
                data = wm_dex_bytes
            zinfo = zipfile.ZipInfo(info.filename, date_time=info.date_time)
            zinfo.compress_type = info.compress_type
            zinfo.external_attr = info.external_attr
            zout.writestr(zinfo, data)
    if not patched:
        tmp_out.unlink(missing_ok=True)
        raise RuntimeError(f"{target_entry} not found in {apk_path}")
    shutil.move(str(tmp_out), str(apk_path))
    _zipalign(apk_path, tools_dir=tools_dir)
    sign_apk(apk_path, cert_pem, pk8)
    print(f"  [+] Patched {target_entry} + {patched_dex_name} IsHumanSeg()->false + {wm_dex_name} InvisibleWatermark fallback and re-signed {apk_path.name}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description="Patch S26U Beta 2 APKs for Galaxy M51")
    ap.add_argument("--work-dir", type=Path, required=True, help="Root holding s26u system/system_ext/product")
    ap.add_argument("--stock-dir", type=Path, required=True, help="Root holding M51 stock system/vendor/odm")
    ap.add_argument("--tmp-dir", type=Path, required=True, help="Scratch dir for apktool & keys")
    ap.add_argument("--tools-dir", type=Path, default=None)
    args = ap.parse_args()

    keys_dir = args.work_dir.parent / "keys"
    cert_pem, pk8, sig_hex = ensure_platform_keys(keys_dir)

    sys_dir = args.work_dir / "system" / "system"
    ext_dir = args.work_dir / "system_ext"
    if not (ext_dir / "priv-app").exists():
        ext_dir = sys_dir / "system_ext"

    plat_mac = sys_dir / "etc" / "selinux" / "plat_mac_permissions.xml"
    if plat_mac.exists():
        mac_txt = plat_mac.read_text(encoding="utf-8")
        if sig_hex not in mac_txt:
            signer_xml = f'    <signer signature="{sig_hex}">\n        <seinfo value="platform"/>\n    </signer>\n'
            if "</policy>" not in mac_txt:
                raise RuntimeError(f"Malformed {plat_mac}: missing </policy>")
            mac_txt = mac_txt.replace("</policy>", f"{signer_xml}</policy>", 1)
            plat_mac.write_text(mac_txt, encoding="utf-8", newline="\n")
            print("  [+] Registered Leviathan platform certificate in plat_mac_permissions.xml")

    wallpaper_res = sys_dir / "priv-app" / "wallpaper-res" / "wallpaper-res.apk"
    fps_ratio = 60.0 / 90.0
    if wallpaper_res.exists():
        fps_ratio = patch_wallpaper_res(wallpaper_res, args.tmp_dir, cert_pem, pk8, tools_dir=args.tools_dir)

    photo_editor_ai = sys_dir / "priv-app" / "PhotoEditor_AIFull" / "PhotoEditor_AIFull.apk"
    if photo_editor_ai.exists():
        patch_photo_editor_ai(photo_editor_ai, cert_pem, pk8, tools_dir=args.tools_dir)

    targets: list[tuple[str, Path, object, object]] = [
        ("BiometricSetting.apk", sys_dir / "priv-app/BiometricSetting/BiometricSetting.apk", patch_biometric_setting, None),
        ("SystemUI.apk", ext_dir / "priv-app/SystemUI/SystemUI.apk", patch_systemui, None),
        ("SecSettings.apk", sys_dir / "priv-app/SecSettings/SecSettings.apk", patch_sec_settings, None),
        ("SettingsProvider.apk", sys_dir / "priv-app/SettingsProvider/SettingsProvider.apk", patch_settings_provider, None),
        ("TeleService.apk", sys_dir / "priv-app/TeleService/TeleService.apk", patch_teleservice, None),
        (
            "SamsungDeviceHealthManagerService.apk",
            sys_dir / "priv-app/SamsungDeviceHealthManagerService/SamsungDeviceHealthManagerService.apk",
            patch_sdhms_smali,
            lambda p: patch_sdhms_zip_assets(p, args.stock_dir),
        ),
        ("KmxService.apk", sys_dir / "priv-app/KmxService/KmxService.apk", patch_kmx, None),
        ("SecureFolder.apk", sys_dir / "priv-app/SecureFolder/SecureFolder.apk", patch_secure_folder, None),
        ("SecSettingsIntelligence.apk", sys_dir / "priv-app/SecSettingsIntelligence/SecSettingsIntelligence.apk", patch_settings_intelligence, None),
        ("SamsungCamera.apk", sys_dir / "priv-app/SamsungCamera/SamsungCamera.apk", patch_samsung_camera, None),
        ("MotionPhoto.apk", sys_dir / "app/MotionPhoto/MotionPhoto.apk", patch_motion_photo, None),
        ("GlobalPostProcMgr.apk", sys_dir / "priv-app/GlobalPostProcMgr/GlobalPostProcMgr.apk", patch_global_postproc, None),
        ("SmartCapture.apk", sys_dir / "app/SmartCapture/SmartCapture.apk", patch_smart_capture, None),
        ("FotaAgent.apk", sys_dir / "priv-app/FotaAgent/FotaAgent.apk", patch_fota_agent, None),
        ("SpriteWallpaper.apk", sys_dir / "priv-app/SpriteWallpaper/SpriteWallpaper.apk", lambda d: patch_sprite_wallpaper(d, fps_ratio), None),
    ]

    for name, apk_path, smali_fn, post_zip_fn in targets:
        if not apk_path.exists():
            if name == "KmxService.apk":
                print(f"  [~] Skipping removed {name}")
                continue
            raise FileNotFoundError(f"Missing target APK: {apk_path}")
        dec = args.tmp_dir / "dec_apps" / name
        use_no_res = name != "SecSettings.apk"
        if not use_no_res:
            fw_res = sys_dir / "framework" / "framework-res.apk"
            if fw_res.exists():
                jar = (args.tools_dir / "apktool.jar") if (args.tools_dir and (args.tools_dir / "apktool.jar").exists()) else Path("apktool.jar")
                subprocess.run(["java", "-Xmx2g", "-jar", str(jar), "if", str(fw_res)], check=True)
        decode_target(apk_path, dec, tools_dir=args.tools_dir, no_res=use_no_res)
        smali_fn(dec)
        build_target(dec, apk_path, tools_dir=args.tools_dir, api=36)
        if post_zip_fn is not None:
            post_zip_fn(apk_path)
        _zipalign(apk_path, tools_dir=args.tools_dir)
        sign_apk(apk_path, cert_pem, pk8)
        shutil.rmtree(dec, ignore_errors=True)
        print(f"[OK] Rebuilt & signed {apk_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
