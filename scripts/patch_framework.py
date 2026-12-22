#!/usr/bin/env python3
"""Resilient smali/AST patcher for S26U Beta 2 framework JARs on Galaxy M51."""

from __future__ import annotations

import argparse
import glob
import os
import re
from pathlib import Path

from smali_utils import (
    build_target,
    decode_target,
    ensure_platform_keys,
    find_smali,
    find_smali_glob,
    inject_smali_file,
    patch_method_return_const,
    replace_in_method,
    replace_method_body,
)

PAYLOAD_DIR = Path(__file__).resolve().parent / "smali_payloads"

# ---------------------------------------------------------------------------
# Side Fingerprint Gesture Manager classes (One UI 9.5)
# ---------------------------------------------------------------------------
SEM_FP_GESTURE_MANAGER_SMALI = """.class public Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;
.super Ljava/lang/Object;
.source "SemFpGestureManager.java"

# interfaces
.implements Lcom/android/server/biometrics/sensors/fingerprint/SemFpEventListener;


# static fields
.field static final ACTION_FINGERPRINT_GESTURE_SAMSUNG_PAY:Ljava/lang/String; = "com.samsung.android.spay.gesture.fingerprint"

.field static final ACTION_SCREEN_OFF_BY_PROXIMITY:Ljava/lang/String; = "android.intent.action.ACTION_SCREEN_OFF_BY_PROXIMITY"

.field static final ACTION_SCREEN_ON_BY_PROXIMITY:Ljava/lang/String; = "android.intent.action.ACTION_SCREEN_ON_BY_PROXIMITY"

.field static final PERMISSION_SAMSUNG_PAY_SIMPLE_PAY:Ljava/lang/String; = "com.samsung.android.spay.permission.SIMPLE_PAY"


# instance fields
.field mBroadCastReceiver:Landroid/content/BroadcastReceiver;

.field mContentObserver:Landroid/database/ContentObserver;

.field public final mContext:Landroid/content/Context;

.field public final mH:Landroid/os/Handler;

.field public final mInjector:Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager$Injector;

.field public mIsEnabledGestureForSamsungPay:Z

.field public mIsEnabledGestureForStatusBar:Z

.field public mIsEnabledGestureMainSetting:Z

.field public final mServiceProvider:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintProvider;


# direct methods
.method public constructor <init>(Landroid/content/Context;Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintProvider;Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager$Injector;)V
    .registers 4

    invoke-direct {p0}, Ljava/lang/Object;-><init>()V

    iput-object p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mContext:Landroid/content/Context;

    iput-object p2, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mServiceProvider:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintProvider;

    iput-object p3, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mInjector:Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager$Injector;

    sget-object p1, Lcom/android/server/biometrics/BiometricHandlerProvider;->sBiometricHandlerProvider:Lcom/android/server/biometrics/BiometricHandlerProvider;

    invoke-virtual {p1}, Lcom/android/server/biometrics/BiometricHandlerProvider;->getFingerprintHandler()Landroid/os/Handler;

    move-result-object p1

    iput-object p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mH:Landroid/os/Handler;

    return-void
.end method


# virtual methods
.method public final getFirstSensorId()I
    .registers 2

    iget-object p0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mServiceProvider:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintProvider;

    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintProvider;->getSensorProperties()Ljava/util/List;

    move-result-object p0

    if-eqz p0, :cond_18

    invoke-interface {p0}, Ljava/util/List;->isEmpty()Z

    move-result v0

    if-nez v0, :cond_18

    const/4 v0, 0x0

    invoke-interface {p0, v0}, Ljava/util/List;->get(I)Ljava/lang/Object;

    move-result-object p0

    check-cast p0, Landroid/hardware/fingerprint/FingerprintSensorPropertiesInternal;

    iget p0, p0, Landroid/hardware/fingerprint/FingerprintSensorPropertiesInternal;->sensorId:I

    return p0

    :cond_18
    const/4 p0, -0x1

    return p0
.end method

.method public final handleSwipeDownEvent()V
    .registers 2

    iget-boolean v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mIsEnabledGestureForStatusBar:Z

    if-nez v0, :cond_5

    return-void

    :cond_5
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mContext:Landroid/content/Context;

    const-class p0, Landroid/app/SemStatusBarManager;

    invoke-virtual {v0, p0}, Landroid/content/Context;->getSystemService(Ljava/lang/Class;)Ljava/lang/Object;

    move-result-object p0

    check-cast p0, Landroid/app/SemStatusBarManager;

    if-nez p0, :cond_12

    return-void

    :cond_12
    invoke-virtual {p0}, Landroid/app/SemStatusBarManager;->isPanelExpanded()Z

    move-result v0

    if-eqz v0, :cond_1c

    invoke-virtual {p0}, Landroid/app/SemStatusBarManager;->expandQuickSettingsPanel()V

    return-void

    :cond_1c
    invoke-virtual {p0}, Landroid/app/SemStatusBarManager;->expandNotificationsPanel()V

    return-void
.end method

.method public final handleSwipeUpEvent()V
    .registers 4

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mContext:Landroid/content/Context;

    const-class v1, Landroid/app/SemStatusBarManager;

    invoke-virtual {v0, v1}, Landroid/content/Context;->getSystemService(Ljava/lang/Class;)Ljava/lang/Object;

    move-result-object v0

    check-cast v0, Landroid/app/SemStatusBarManager;

    iget-boolean v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mIsEnabledGestureForStatusBar:Z

    if-eqz v1, :cond_1a

    if-eqz v0, :cond_1a

    invoke-virtual {v0}, Landroid/app/SemStatusBarManager;->isPanelExpanded()Z

    move-result v1

    if-eqz v1, :cond_1a

    invoke-virtual {v0}, Landroid/app/SemStatusBarManager;->collapsePanels()V

    return-void

    :cond_1a
    iget-boolean v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mIsEnabledGestureForSamsungPay:Z

    if-eqz v0, :cond_36

    new-instance v0, Landroid/content/Intent;

    invoke-direct {v0}, Landroid/content/Intent;-><init>()V

    const-string v1, "com.samsung.android.spay.gesture.fingerprint"

    invoke-virtual {v0, v1}, Landroid/content/Intent;->setAction(Ljava/lang/String;)Landroid/content/Intent;

    const/16 v1, 0x20

    invoke-virtual {v0, v1}, Landroid/content/Intent;->addFlags(I)Landroid/content/Intent;

    iget-object p0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mContext:Landroid/content/Context;

    sget-object v1, Landroid/os/UserHandle;->CURRENT:Landroid/os/UserHandle;

    const-string v2, "com.samsung.android.spay.permission.SIMPLE_PAY"

    invoke-virtual {p0, v0, v1, v2}, Landroid/content/Context;->sendBroadcastAsUser(Landroid/content/Intent;Landroid/os/UserHandle;Ljava/lang/String;)V

    :cond_36
    return-void
.end method

.method public final onGestureEvent(I)V
    .registers 9

    iget-boolean v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mIsEnabledGestureMainSetting:Z

    if-nez v0, :cond_5

    goto/16 :goto_6c

    :cond_5
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mContext:Landroid/content/Context;

    const-class v1, Landroid/os/PowerManager;

    invoke-virtual {v0, v1}, Landroid/content/Context;->getSystemService(Ljava/lang/Class;)Ljava/lang/Object;

    move-result-object v0

    check-cast v0, Landroid/os/PowerManager;

    invoke-virtual {v0}, Landroid/os/PowerManager;->isInteractive()Z

    move-result v0

    const-string v1, "FingerprintService.Gesture"

    if-nez v0, :cond_1e

    const-string p0, "handleGestureAction: SKIP gesture action because of interactive status"

    invoke-static {v1, p0}, Landroid/util/Slog;->d(Ljava/lang/String;Ljava/lang/String;)I

    return-void

    :cond_1e
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mContext:Landroid/content/Context;

    const-class v2, Landroid/hardware/display/DisplayManager;

    invoke-virtual {v0, v2}, Landroid/content/Context;->getSystemService(Ljava/lang/Class;)Ljava/lang/Object;

    move-result-object v0

    check-cast v0, Landroid/hardware/display/DisplayManager;

    const/4 v2, 0x0

    if-eqz v0, :cond_43

    invoke-virtual {v0}, Landroid/hardware/display/DisplayManager;->getDisplays()[Landroid/view/Display;

    move-result-object v0

    array-length v3, v0

    move v4, v2

    :goto_31
    if-ge v4, v3, :cond_43

    aget-object v5, v0, v4

    invoke-virtual {v5}, Landroid/view/Display;->getFlags()I

    move-result v5

    const/high16 v6, 0x20000

    and-int/2addr v5, v6

    if-eqz v5, :cond_40

    return-void

    :cond_40
    add-int/lit8 v4, v4, 0x1

    goto :goto_31

    :cond_43
    :try_start_43
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mContext:Landroid/content/Context;

    const-class v3, Landroid/os/PowerManager;

    invoke-virtual {v0, v3}, Landroid/content/Context;->getSystemService(Ljava/lang/Class;)Ljava/lang/Object;

    move-result-object v0

    check-cast v0, Landroid/os/PowerManager;

    invoke-static {}, Landroid/os/SystemClock;->uptimeMillis()J

    move-result-wide v3

    const/4 v5, 0x2

    invoke-virtual {v0, v3, v4, v5, v2}, Landroid/os/PowerManager;->userActivity(JII)V

    const/16 v0, 0x4e21

    if-eq p1, v0, :cond_65

    const/16 v0, 0x4e22

    if-eq p1, v0, :cond_61

    goto :goto_6c

    :cond_61
    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->handleSwipeDownEvent()V

    return-void

    :cond_65
    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->handleSwipeUpEvent()V
    :try_end_68
    .catch Ljava/lang/RuntimeException; {:try_start_43 .. :try_end_68} :catch_69

    return-void

    :catch_69
    move-exception p0

    const-string p1, "onGestureEvent failed"

    invoke-static {v1, p1, p0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    :goto_6c
    return-void
.end method

.method public final onHalStarted()V
    .registers 2

    iget-boolean v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mIsEnabledGestureMainSetting:Z

    if-eqz v0, :cond_7

    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->turnOnGestureMode()V

    :cond_7
    return-void
.end method

.method public final start()V
    .registers 6

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mServiceProvider:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintProvider;

    invoke-virtual {v0, p0}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintProvider;->semAddEventListener(Lcom/android/server/biometrics/sensors/fingerprint/SemFpEventListener;)V

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mContentObserver:Landroid/database/ContentObserver;

    if-nez v0, :cond_30

    new-instance v0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager$2;

    iget-object v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mH:Landroid/os/Handler;

    invoke-direct {v0, p0, v1}, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager$2;-><init>(Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;Landroid/os/Handler;)V

    iput-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mContentObserver:Landroid/database/ContentObserver;

    :try_start_12
    iget-object v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mContext:Landroid/content/Context;

    invoke-virtual {v1}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;

    move-result-object v1

    const-string v2, "fingerprint_gesture_quick"

    invoke-static {v2}, Landroid/provider/Settings$System;->getUriFor(Ljava/lang/String;)Landroid/net/Uri;

    move-result-object v2

    const/4 v3, 0x0

    const/4 v4, -0x1

    invoke-virtual {v1, v2, v3, v0, v4}, Landroid/content/ContentResolver;->registerContentObserver(Landroid/net/Uri;ZLandroid/database/ContentObserver;I)V

    const-string v2, "fingerprint_gesture_spay"

    invoke-static {v2}, Landroid/provider/Settings$System;->getUriFor(Ljava/lang/String;)Landroid/net/Uri;

    move-result-object v2

    invoke-virtual {v1, v2, v3, v0, v4}, Landroid/content/ContentResolver;->registerContentObserver(Landroid/net/Uri;ZLandroid/database/ContentObserver;I)V
    :try_end_2c
    .catch Ljava/lang/RuntimeException; {:try_start_12 .. :try_end_2c} :catch_2d

    goto :goto_30

    :catch_2d
    move-exception v0

    const-string v1, "FingerprintService.Gesture"

    const-string v2, "registerContentObserver failed"

    invoke-static {v1, v2, v0}, Landroid/util/Slog;->w(Ljava/lang/String;Ljava/lang/String;Ljava/lang/Throwable;)I

    :cond_30
    :goto_30
    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->updateGestureSettingValue()V

    iget-boolean v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mIsEnabledGestureMainSetting:Z

    if-eqz v0, :cond_3a

    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->turnOnGestureMode()V

    :cond_3a
    return-void
.end method

.method public final turnOffGestureMode()V
    .registers 7

    sget-boolean v0, Lcom/android/server/biometrics/SemBiometricFeature;->FEATURE_FINGERPRINT_JDM_HAL:Z

    if-eqz v0, :cond_5

    return-void

    :cond_5
    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->getFirstSensorId()I

    move-result v1

    if-ltz v1, :cond_16

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mServiceProvider:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintProvider;

    const/16 v2, 0x10

    const/4 v3, 0x0

    const/4 v4, 0x0

    const/4 v5, 0x0

    invoke-virtual/range {v0 .. v5}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintProvider;->semRequest(III[B[B)I

    :cond_16
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mBroadCastReceiver:Landroid/content/BroadcastReceiver;

    if-nez v0, :cond_1b

    return-void

    :cond_1b
    iget-object v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mContext:Landroid/content/Context;

    invoke-static {v1, v0}, Lcom/android/server/biometrics/SemUtils;->unregisterBroadcast(Landroid/content/Context;Landroid/content/BroadcastReceiver;)V

    const/4 v0, 0x0

    iput-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mBroadCastReceiver:Landroid/content/BroadcastReceiver;

    return-void
.end method

.method public final turnOnGestureMode()V
    .registers 9

    sget-boolean v0, Lcom/android/server/biometrics/SemBiometricFeature;->FEATURE_FINGERPRINT_JDM_HAL:Z

    if-eqz v0, :cond_5

    return-void

    :cond_5
    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->getFirstSensorId()I

    move-result v1

    if-ltz v1, :cond_16

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mServiceProvider:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintProvider;

    const/16 v2, 0xf

    const/4 v3, 0x0

    const/4 v4, 0x0

    const/4 v5, 0x0

    invoke-virtual/range {v0 .. v5}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintProvider;->semRequest(III[B[B)I

    :cond_16
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mBroadCastReceiver:Landroid/content/BroadcastReceiver;

    if-eqz v0, :cond_1b

    return-void

    :cond_1b
    new-instance v2, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager$4;

    invoke-direct {v2, p0}, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager$4;-><init>(Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;)V

    iput-object v2, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mBroadCastReceiver:Landroid/content/BroadcastReceiver;

    new-instance v3, Landroid/content/IntentFilter;

    invoke-direct {v3}, Landroid/content/IntentFilter;-><init>()V

    const-string v0, "android.intent.action.SCREEN_ON"

    invoke-virtual {v3, v0}, Landroid/content/IntentFilter;->addAction(Ljava/lang/String;)V

    const-string v0, "android.intent.action.SCREEN_OFF"

    invoke-virtual {v3, v0}, Landroid/content/IntentFilter;->addAction(Ljava/lang/String;)V

    const-string v0, "android.intent.action.ACTION_SCREEN_ON_BY_PROXIMITY"

    invoke-virtual {v3, v0}, Landroid/content/IntentFilter;->addAction(Ljava/lang/String;)V

    const-string v0, "android.intent.action.ACTION_SCREEN_OFF_BY_PROXIMITY"

    invoke-virtual {v3, v0}, Landroid/content/IntentFilter;->addAction(Ljava/lang/String;)V

    iget-object v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mContext:Landroid/content/Context;

    sget-object v4, Landroid/os/UserHandle;->ALL:Landroid/os/UserHandle;

    const/4 v5, 0x0

    iget-object v6, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mH:Landroid/os/Handler;

    const/4 v7, 0x0

    invoke-static/range {v1 .. v7}, Lcom/android/server/biometrics/SemUtils;->registerBroadcastAsUser(Landroid/content/Context;Landroid/content/BroadcastReceiver;Landroid/content/IntentFilter;Landroid/os/UserHandle;Ljava/lang/String;Landroid/os/Handler;I)V

    return-void
.end method

.method public final updateGestureSettingValue()V
    .registers 6

    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mContext:Landroid/content/Context;

    invoke-virtual {v0}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;

    move-result-object v0

    const-string v1, "fingerprint_gesture_quick"

    const/4 v2, 0x0

    const/4 v3, -0x2

    invoke-static {v0, v1, v2, v3}, Landroid/provider/Settings$System;->getIntForUser(Landroid/content/ContentResolver;Ljava/lang/String;II)I

    move-result v1

    const/4 v4, 0x1

    if-ne v1, v4, :cond_13

    move v1, v4

    goto :goto_14

    :cond_13
    move v1, v2

    :goto_14
    iput-boolean v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mIsEnabledGestureForStatusBar:Z

    const-string v1, "fingerprint_gesture_spay"

    invoke-static {v0, v1, v2, v3}, Landroid/provider/Settings$System;->getIntForUser(Landroid/content/ContentResolver;Ljava/lang/String;II)I

    move-result v0

    if-ne v0, v4, :cond_20

    move v0, v4

    goto :goto_21

    :cond_20
    move v0, v2

    :goto_21
    iput-boolean v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mIsEnabledGestureForSamsungPay:Z

    iget-boolean v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mIsEnabledGestureForStatusBar:Z

    if-nez v1, :cond_29

    if-eqz v0, :cond_2a

    :cond_29
    move v2, v4

    :cond_2a
    iput-boolean v2, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mIsEnabledGestureMainSetting:Z

    new-instance v0, Ljava/lang/StringBuilder;

    const-string v1, "updateGestureSettingValue: quick="

    invoke-direct {v0, v1}, Ljava/lang/StringBuilder;-><init>(Ljava/lang/String;)V

    iget-boolean v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mIsEnabledGestureForStatusBar:Z

    invoke-virtual {v0, v1}, Ljava/lang/StringBuilder;->append(Z)Ljava/lang/StringBuilder;

    const-string v1, ", spay="

    invoke-virtual {v0, v1}, Ljava/lang/StringBuilder;->append(Ljava/lang/String;)Ljava/lang/StringBuilder;

    iget-boolean p0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mIsEnabledGestureForSamsungPay:Z

    invoke-virtual {v0, p0}, Ljava/lang/StringBuilder;->append(Z)Ljava/lang/StringBuilder;

    invoke-virtual {v0}, Ljava/lang/StringBuilder;->toString()Ljava/lang/String;

    move-result-object p0

    const-string v0, "FingerprintService.Gesture"

    invoke-static {v0, p0}, Landroid/util/Slog;->i(Ljava/lang/String;Ljava/lang/String;)I

    return-void
.end method
"""

SEM_FP_GESTURE_MANAGER_2_SMALI = """.class public final Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager$2;
.super Landroid/database/ContentObserver;
.source "SemFpGestureManager.java"


# instance fields
.field public final synthetic this$0:Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;


# direct methods
.method public constructor <init>(Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;Landroid/os/Handler;)V
    .registers 3

    iput-object p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager$2;->this$0:Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;

    invoke-direct {p0, p2}, Landroid/database/ContentObserver;-><init>(Landroid/os/Handler;)V

    return-void
.end method


# virtual methods
.method public final onChange(Z)V
    .registers 2

    iget-object p0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager$2;->this$0:Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;

    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->updateGestureSettingValue()V

    iget-boolean p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mIsEnabledGestureMainSetting:Z

    if-eqz p1, :cond_d

    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->turnOnGestureMode()V

    return-void

    :cond_d
    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->turnOffGestureMode()V

    return-void
.end method
"""

SEM_FP_GESTURE_MANAGER_4_SMALI = """.class public final Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager$4;
.super Landroid/content/BroadcastReceiver;
.source "SemFpGestureManager.java"


# instance fields
.field public final synthetic this$0:Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;


# direct methods
.method public constructor <init>(Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;)V
    .registers 2

    iput-object p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager$4;->this$0:Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;

    invoke-direct {p0}, Landroid/content/BroadcastReceiver;-><init>()V

    return-void
.end method


# virtual methods
.method public final onReceive(Landroid/content/Context;Landroid/content/Intent;)V
    .registers 10

    invoke-virtual {p2}, Landroid/content/Intent;->getAction()Ljava/lang/String;

    move-result-object p1

    const-string p2, "android.intent.action.SCREEN_OFF"

    invoke-virtual {p2, p1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result p2

    const/4 v0, 0x0

    if-nez p2, :cond_4d

    const-string p2, "android.intent.action.ACTION_SCREEN_OFF_BY_PROXIMITY"

    invoke-virtual {p2, p1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result p2

    if-eqz p2, :cond_16

    goto :goto_4d

    :cond_16
    const-string p2, "android.intent.action.SCREEN_ON"

    invoke-virtual {p2, p1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result p2

    if-nez p2, :cond_27

    const-string p2, "android.intent.action.ACTION_SCREEN_ON_BY_PROXIMITY"

    invoke-virtual {p2, p1}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result p1

    if-eqz p1, :cond_86

    :cond_27
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager$4;->this$0:Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;

    iget-boolean p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mIsEnabledGestureMainSetting:Z

    if-nez p1, :cond_2e

    goto :goto_86

    :cond_2e
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mContext:Landroid/content/Context;

    const-class p2, Landroid/os/PowerManager;

    invoke-virtual {p1, p2}, Landroid/content/Context;->getSystemService(Ljava/lang/Class;)Ljava/lang/Object;

    move-result-object p1

    check-cast p1, Landroid/os/PowerManager;

    invoke-virtual {p1}, Landroid/os/PowerManager;->isInteractive()Z

    move-result p1

    if-eqz p1, :cond_86

    const-class p1, Landroid/os/PowerManagerInternal;

    invoke-static {p1}, Lcom/android/server/LocalServices;->getService(Ljava/lang/Class;)Ljava/lang/Object;

    move-result-object p1

    check-cast p1, Landroid/os/PowerManagerInternal;

    invoke-virtual {p1}, Landroid/os/PowerManagerInternal;->isProximityPositive()Z

    move-result p1

    if-nez p1, :cond_86

    goto :goto_70

    :cond_4d
    :goto_4d
    iget-object p0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager$4;->this$0:Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;

    iget-boolean p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mIsEnabledGestureMainSetting:Z

    if-nez p1, :cond_54

    goto :goto_86

    :cond_54
    iget-object p1, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mContext:Landroid/content/Context;

    const-class p2, Landroid/os/PowerManager;

    invoke-virtual {p1, p2}, Landroid/content/Context;->getSystemService(Ljava/lang/Class;)Ljava/lang/Object;

    move-result-object p1

    check-cast p1, Landroid/os/PowerManager;

    invoke-virtual {p1}, Landroid/os/PowerManager;->isInteractive()Z

    move-result p1

    if-eqz p1, :cond_77

    const-class p1, Landroid/os/PowerManagerInternal;

    invoke-static {p1}, Lcom/android/server/LocalServices;->getService(Ljava/lang/Class;)Ljava/lang/Object;

    move-result-object p1

    check-cast p1, Landroid/os/PowerManagerInternal;

    invoke-virtual {p1}, Landroid/os/PowerManagerInternal;->isProximityPositive()Z

    move-result p1

    if-eqz p1, :cond_86

    goto :goto_77

    :goto_70
    const/4 v4, 0x1

    :goto_71
    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->getFirstSensorId()I

    move-result v2

    if-ltz v2, :cond_79

    goto :goto_86

    :cond_77
    :goto_77
    const/4 v4, 0x0

    goto :goto_71

    :cond_79
    :goto_79
    iget-object v1, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->mServiceProvider:Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintProvider;

    const/16 v3, 0x11

    const/4 v5, 0x0

    const/4 v6, 0x0

    invoke-virtual/range {v1 .. v6}, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintProvider;->semRequest(III[B[B)I

    :cond_86
    :goto_86
    return-void
.end method
"""


def _sub_required(pattern: str, repl: str, text: str, label: str, *, flags: int = 0) -> str:
    new_text, count = re.subn(pattern, repl, text, count=1, flags=flags)
    if count != 1:
        raise RuntimeError(f"[{label}] expected 1 match, got {count}")
    return new_text


def _install_payloads(dec_dir: Path, group: str) -> None:
    pdir = PAYLOAD_DIR / group
    if not pdir.is_dir():
        return
    for smali_file in sorted(pdir.rglob("*.smali")):
        rel = smali_file.relative_to(pdir).as_posix()
        txt = smali_file.read_text(encoding="utf-8")
        # Auto-hide dev status & HMA apps in Secure Folder / work profiles (userId >= 100)
        if rel.endswith("HideDeveloperStatusUtils.smali") and "if-lt v1, v2" not in txt:
            txt = txt.replace(
                'sget-object v1, Lio/mesalabs/unica/HideDeveloperStatusUtils;->settingsToHide:Ljava/util/Set;',
                'invoke-virtual {p0}, Landroid/content/ContentResolver;->getUserId()I\n\n    move-result v1\n\n    const/16 v2, 0x64\n\n    if-lt v1, v2, :cond_sf_hide\n\n    const/4 v0, 0x1\n\n    return v0\n\n    :cond_sf_hide\n    sget-object v1, Lio/mesalabs/unica/HideDeveloperStatusUtils;->settingsToHide:Ljava/util/Set;',
                1,
            )
        if rel.endswith("HideAppListUtils.smali") and "if-lt v1, v2" not in txt:
            txt = txt.replace(
                'const-string v1, "unica_hma"',
                'invoke-virtual {p0}, Landroid/content/ContentResolver;->getUserId()I\n\n    move-result v1\n\n    const/16 v2, 0x64\n\n    if-lt v1, v2, :cond_sf_hma\n\n    invoke-static {p0}, Lio/mesalabs/unica/HideAppListUtils;->getApps(Landroid/content/ContentResolver;)Ljava/util/Set;\n\n    move-result-object p0\n\n    invoke-interface {p0, p1}, Ljava/util/Set;->contains(Ljava/lang/Object;)Z\n\n    move-result p0\n\n    return p0\n\n    :cond_sf_hma\n    const-string v1, "unica_hma"',
                1,
            )
        inject_smali_file(dec_dir, rel, txt)


def _patch_icd_attest_specs(dec_dir: Path) -> None:
    """Bypass Samsung ICD / mVerifiableIntegrity checks in framework/services/keystoreutils."""
    for rel in (
        "com/samsung/android/security/keystore/AttestParameterSpec.smali",
    ):
        for p in find_smali_glob(dec_dir, rel):
            txt = p.read_text(encoding="utf-8")
            if "isVerifiableIntegrity()Z" in txt:
                p.write_text(patch_method_return_const(txt, "isVerifiableIntegrity()Z", "true"), encoding="utf-8", newline="\n")

    for p in find_smali_glob(dec_dir, "com/android/server/knox/dar/DarManagerService.smali"):
        txt = p.read_text(encoding="utf-8")
        txt = patch_method_return_const(txt, "checkDeviceIntegrity([Ljava/security/cert/Certificate;)Z", "true")
        txt = patch_method_return_const(txt, "isDeviceRootKeyInstalled()Z", "true")
        p.write_text(txt, encoding="utf-8", newline="\n")

    for p in find_smali_glob(dec_dir, "com/samsung/android/security/keystore/AttestationUtils.smali"):
        txt = p.read_text(encoding="utf-8")
        if "mVerifiableIntegrity:Z" in txt:
            txt = re.sub(
                r"iget-boolean (v\d+), p1, Lcom/samsung/android/security/keystore/AttestParameterSpec;->mVerifiableIntegrity:Z",
                r"const/4 \1, 0x0",
                txt,
            )
            p.write_text(txt, encoding="utf-8", newline="\n")

    for p in find_smali_glob(dec_dir, "com/samsung/android/ssdid/SemSsdidManagerService.smali"):
        txt = p.read_text(encoding="utf-8")
        txt = re.sub(
            r"^\s*iput-boolean [vp]\d+, [vp]\d+, Lcom/samsung/android/security/keystore/AttestParameterSpec;->mVerifiableIntegrity:Z\n",
            "",
            txt,
            flags=re.MULTILINE,
        )
        p.write_text(txt, encoding="utf-8", newline="\n")



def _patch_face_hidl_session_wrapper(srv_dir: Path) -> None:
    """Guard Samsung AIDL ISessionWrapper casts against HidlToAidlSessionAdapter.

    On M51's HIDL face HAL, AidlSession.mSession is HidlToAidlSessionAdapter, not
    Samsung's AIDL ISessionWrapper. Unchecked casts crash system_server (soft reboot)
    when opening Face Unlock in Settings.
    """
    ISW = "Lcom/android/server/biometrics/sensors/face/aidl/ISessionWrapper;"
    AIDL_S = "Lcom/android/server/biometrics/sensors/face/aidl/AidlSession;"
    patched = 0

    def _guard_getter(rel: str, sig: str) -> None:
        nonlocal patched
        p = find_smali(srv_dir, rel)
        code = p.read_text(encoding="utf-8")
        new_body = (
            "    .registers 2\n\n"
            "    iget-object p0, p0, Lcom/android/server/biometrics/sensors/HalClientMonitor;->mLazyDaemon:Ljava/util/function/Supplier;\n\n"
            "    invoke-interface {p0}, Ljava/util/function/Supplier;->get()Ljava/lang/Object;\n\n"
            "    move-result-object p0\n\n"
            f"    check-cast p0, {AIDL_S}\n\n"
            "    if-eqz p0, :cond_null\n\n"
            f"    iget-object p0, p0, {AIDL_S}->mSession:Landroid/hardware/biometrics/face/ISession;\n\n"
            f"    instance-of v0, p0, {ISW}\n\n"
            "    if-eqz v0, :cond_null\n\n"
            f"    check-cast p0, {ISW}\n\n"
            "    return-object p0\n\n"
            "    :cond_null\n"
            "    const/4 p0, 0x0\n\n"
            "    return-object p0"
        )
        m = re.search(rf"(\.method [^\n]*{re.escape(sig)}.*?\.end method)", code, re.S)
        if not m:
            raise RuntimeError(f"Face getter {sig} not found in {rel}")
        header = m.group(1).splitlines()[0]
        code = code[:m.start()] + f"{header}\n{new_body}\n.end method" + code[m.end():]
        p.write_text(code, encoding="utf-8", newline="\n")
        patched += 1

    _guard_getter("com/android/server/biometrics/sensors/face/aidl/SemFaceEnrollClient.smali", "getISessionWrapper()Lcom/android/server/biometrics/sensors/face/aidl/ISessionWrapper;")
    _guard_getter("com/android/server/biometrics/sensors/face/aidl/SemFaceAuthenticationClient.smali", "getISessionWrapper$1()Lcom/android/server/biometrics/sensors/face/aidl/ISessionWrapper;")

    # SemFaceEnrollClient.doEnroll: guard mISehSession and mIsTestHal accesses
    ec = find_smali(srv_dir, "com/android/server/biometrics/sensors/face/aidl/SemFaceEnrollClient.smali")
    et = ec.read_text(encoding="utf-8")
    pat_seh = re.compile(
        rf"(iget-object v3, v2, {re.escape(AIDL_S)}->mSession:Landroid/hardware/biometrics/face/ISession;\s+)"
        rf"check-cast v3, {re.escape(ISW)}\s+"
        rf"iget-object v3, v3, {re.escape(ISW)}->mISehSession:Lvendor/samsung/hardware/biometrics/face/ISehSession;",
    )
    et, n_seh = pat_seh.subn(
        lambda m: (
            m.group(1)
            + f"instance-of v5, v3, {ISW}\n\n"
            + "    if-eqz v5, :cond_no_seh\n\n"
            + f"    check-cast v3, {ISW}\n\n"
            + f"    iget-object v3, v3, {ISW}->mISehSession:Lvendor/samsung/hardware/biometrics/face/ISehSession;\n\n"
            + "    goto :goto_seh_done\n\n"
            + "    :cond_no_seh\n"
            + "    const/4 v3, 0x0\n\n"
            + "    :goto_seh_done"
        ),
        et,
        count=1,
    )
    if n_seh != 1:
        raise RuntimeError(f"SemFaceEnrollClient.doEnroll mISehSession cast not matched (n={n_seh})")

    pat_test = re.compile(
        rf"(iget-object v1, v2, {re.escape(AIDL_S)}->mSession:Landroid/hardware/biometrics/face/ISession;\s+)"
        rf"check-cast v1, {re.escape(ISW)}\s+"
        rf"iget-boolean v1, v1, {re.escape(ISW)}->mIsTestHal:Z",
    )
    et, n_test = pat_test.subn(
        lambda m: (
            m.group(1)
            + f"instance-of v3, v1, {ISW}\n\n"
            + "    if-eqz v3, :cond_not_testhal\n\n"
            + f"    check-cast v1, {ISW}\n\n"
            + f"    iget-boolean v1, v1, {ISW}->mIsTestHal:Z\n\n"
            + "    goto :goto_testhal_done\n\n"
            + "    :cond_not_testhal\n"
            + "    const/4 v1, 0x0\n\n"
            + "    :goto_testhal_done"
        ),
        et,
        count=1,
    )
    if n_test != 1:
        raise RuntimeError(f"SemFaceEnrollClient.doEnroll mIsTestHal cast not matched (n={n_test})")
    ec.write_text(et, encoding="utf-8", newline="\n")
    patched += 2

    # SemFaceTALoadClient / SemFaceTAUnloadClient: skip loadTA/unloadTA if not ISessionWrapper
    for rel, mtd in (
        ("com/android/server/biometrics/sensors/face/aidl/SemFaceTALoadClient.smali", "loadTA()I"),
        ("com/android/server/biometrics/sensors/face/aidl/SemFaceTAUnloadClient.smali", "unloadTA()I"),
    ):
        tp = find_smali(srv_dir, rel)
        tt = tp.read_text(encoding="utf-8")
        pat_ta = re.compile(
            rf"(iget-object v0, v0, {re.escape(AIDL_S)}->mSession:Landroid/hardware/biometrics/face/ISession;\s+)"
            rf"check-cast v0, {re.escape(ISW)}\s+"
            rf"invoke-virtual \{{v0\}}, {re.escape(ISW)}->{re.escape(mtd)}\s+"
            rf"move-result v0\s+if-nez v0, (:cond_\w+)",
        )
        tt, n_ta = pat_ta.subn(
            lambda m: (
                m.group(1)
                + f"instance-of v1, v0, {ISW}\n\n"
                + "    if-nez v1, :cond_ta_check\n\n"
                + "    const/4 v1, 0x0\n\n"
                + "    goto " + m.group(2) + "\n\n"
                + "    :cond_ta_check\n"
                + "    const/4 v1, 0x0\n\n"
                + f"    check-cast v0, {ISW}\n\n"
                + f"    invoke-virtual {{v0}}, {ISW}->{mtd}\n\n"
                + "    move-result v0\n\n"
                + "    if-nez v0, " + m.group(2)
            ),
            tt,
            count=1,
        )
        if n_ta != 1:
            raise RuntimeError(f"{rel} TA cast not matched")
        tp.write_text(tt, encoding="utf-8", newline="\n")
        patched += 1

    # FaceProvider$$ExternalSyntheticLambda6: guard close() cast
    fp = find_smali(srv_dir, "com/android/server/biometrics/sensors/face/aidl/FaceProvider$$ExternalSyntheticLambda6.smali")
    ft = fp.read_text(encoding="utf-8")
    pat_cl = re.compile(
        rf"(iget-object v1, v1, {re.escape(AIDL_S)}->mSession:Landroid/hardware/biometrics/face/ISession;\s+)"
        rf"check-cast v1, {re.escape(ISW)}\s+"
        rf"invoke-virtual \{{v1\}}, {re.escape(ISW)}->close\(\)V",
    )
    ft, n_cl = pat_cl.subn(
        lambda m: (
            m.group(1)
            + f"instance-of v3, v1, {ISW}\n\n"
            + "    if-eqz v3, :cond_skip_close\n\n"
            + f"    check-cast v1, {ISW}\n\n"
            + f"    invoke-virtual {{v1}}, {ISW}->close()V\n\n"
            + "    :cond_skip_close"
        ),
        ft,
        count=1,
    )
    if n_cl != 1:
        raise RuntimeError(f"FaceProvider lambda6 close() cast not matched (n={n_cl})")
    fp.write_text(ft, encoding="utf-8", newline="\n")
    patched += 1
    # HidlToAidlSessionAdapter.resetLockout: FaceResetLockoutClient passes null
    # HardwareAuthToken on user unlock/post-enroll, crashing system_server with NPE in
    # HardwareAuthTokenUtils.toByteArray(null). Return early when p1 is null;
    # FaceResetLockoutClient calls onClientFinished(this, true) synchronously afterward.
    ha = find_smali(srv_dir, "com/android/server/biometrics/sensors/face/hidl/HidlToAidlSessionAdapter.smali")
    hat = ha.read_text(encoding="utf-8")
    hat_new, n_rl = re.subn(
        r"(\.method public final resetLockout\(Landroid/hardware/keymaster/HardwareAuthToken;\)V\s+\.(?:locals|registers) \d+\n)",
        r"\1\n    if-nez p1, :cond_hat_ok\n\n    return-void\n\n    :cond_hat_ok\n",
        hat,
        count=1,
    )
    if n_rl != 1:
        raise RuntimeError(f"HidlToAidlSessionAdapter.resetLockout() not matched (n={n_rl})")
    hat_new, n_sf = re.subn(
        r"(\.method public final setFeature\(Landroid/hardware/keymaster/HardwareAuthToken;BZ\)V\s+\.(?:locals|registers) \d+\n)",
        r"\1\n    if-nez p1, :cond_sf_hat_ok\n\n    return-void\n\n    :cond_sf_hat_ok\n",
        hat_new,
        count=1,
    )
    if n_sf != 1:
        raise RuntimeError(f"HidlToAidlSessionAdapter.setFeature() not matched (n={n_sf})")
    ha.write_text(hat_new, encoding="utf-8", newline="\n")
    patched += 2

    # SemFaceAuthenticationClient.doAuthenticate$1(): when getISessionWrapper$1() returns null
    # (M51 HIDL face HAL uses HidlToAidlSessionAdapter, not AIDL ISessionWrapper), :cond_25 threw
    # RemoteException("session is null") on every lock screen wake (782x in logcat).
    # Delegate to super FaceAuthenticationClient.doAuthenticate$1() which calls
    # AidlSession.mSession.authenticate(mOperationId) directly (same as when mISehSession == null).
    sac = find_smali(srv_dir, "com/android/server/biometrics/sensors/face/aidl/SemFaceAuthenticationClient.smali")
    sat = sac.read_text(encoding="utf-8")
    sat_new, n_sa = re.subn(
        r"(:cond_25\s+const-string/jumbo v0, \"session is null\"\s+invoke-static \{v0\}, Lcom/android/server/pm/InitAppsHelper\$\$ExternalSyntheticBUOutline0;->m\(Ljava/lang/String;\)V\s+return-void)",
        (
            ":cond_25\n"
            "    invoke-super {v1}, Lcom/android/server/biometrics/sensors/face/aidl/FaceAuthenticationClient;->doAuthenticate$1()V\n\n"
            "    return-void"
        ),
        sat,
        count=1,
    )
    if n_sa != 1:
        raise RuntimeError(f"SemFaceAuthenticationClient.doAuthenticate$1 :cond_25 not matched (n={n_sa})")
    sac.write_text(sat_new, encoding="utf-8", newline="\n")
    patched += 1

    # HidlToAidlCallbackConverter.onTransact(): M51's weak (SL:2) face@3.0 HAL sends a 0-byte
    # HardwareAuthToken on match (sendonAuthenticated out size=0). Calling toHardwareAuthToken(byte[0])
    # throws ArrayIndexOutOfBoundsException: length=0; index=1 in hwbinder, silently dropping
    # onAuthenticationSucceeded and leaving the phone locked even after "Matched faceId is (1)".
    hcc = find_smali(srv_dir, "com/android/server/biometrics/sensors/face/hidl/HidlToAidlCallbackConverter.smali")
    hcct = hcc.read_text(encoding="utf-8")
    pat_hat = re.compile(
        r"(if-eqz p3, :cond_\w+\s+)"
        r"(invoke-static \{p4\}, Lcom/android/server/biometrics/HardwareAuthTokenUtils;->toHardwareAuthToken\(\[B\)Landroid/hardware/keymaster/HardwareAuthToken;\s+"
        r"move-result-object p2\s+"
        r"invoke-virtual \{p0, p1, p2\}, Lcom/android/server/biometrics/sensors/face/aidl/SemFaceAidlResponseHandler;->onAuthenticationSucceeded\(ILandroid/hardware/keymaster/HardwareAuthToken;\)V)"
    )
    hcct_new, n_hat = pat_hat.subn(
        (
            r"\1"
            "array-length v0, p4\n\n"
            "    const/16 v1, 0x45\n\n"
            "    if-ge v0, v1, :cond_hat_len_ok\n\n"
            "    new-array p4, v1, [B\n\n"
            "    :cond_hat_len_ok\n"
            r"    \2"
        ),
        hcct,
        count=1,
    )
    if n_hat != 1:
        raise RuntimeError(f"HidlToAidlCallbackConverter.onTransact() toHardwareAuthToken not matched (n={n_hat})")
    hcc.write_text(hcct_new, encoding="utf-8", newline="\n")
    patched += 1
    print(f"  [+] Guarded {patched} Face AIDL/HIDL compat sites (incl. auth HIDL fallback, empty HAT & resetLockout/setFeature null HAT)")


def patch_services(srv_dir: Path, sig_hex: str) -> None:
    print("Patching services.jar smali...")
    _install_payloads(srv_dir, "services")
    _patch_icd_attest_specs(srv_dir)
    _patch_face_hidl_session_wrapper(srv_dir)
    _patch_software_privacy_display(srv_dir)

    # 1. unlockCeStorage GateKeeperHAT bypass (first_api_level=29 kernel 4.14 compatibility)
    lss = find_smali(srv_dir, "com/android/server/locksettings/LockSettingsService.smali")
    txt = lss.read_text(encoding="utf-8")
    pat_uce = re.compile(
        r"(move-result-object p2\s+)"
        r"iget [vp]\d+, p0, Lcom/android/server/locksettings/LockSettingsService;->mFirstApiLevel:I\s+"
        r".*?Empty payload verifying a credential we just set.*?throw [vp]\d+\s+:\w+\s+"
        r"(iget-object p0, p0, Lcom/android/server/locksettings/LockSettingsService;->mStorageManagerInternal:[^\n]+\s+"
        r"const/4 [vp]\d+, 0x0\s+"
        r"invoke-virtual \{[^\}]+\}, Lcom/android/server/StorageManagerService\$StorageManagerInternalImpl;->unlockCeStorage\(I\[B\[B\)V)",
        re.DOTALL,
    )
    m = pat_uce.search(txt)
    if not m:
        raise RuntimeError("unlockCeStorage pattern not found in LockSettingsService.smali")
    txt = txt[:m.start()] + m.group(1) + m.group(2) + txt[m.end():]
    lss.write_text(txt, encoding="utf-8", newline="\n")

    # 2. FakeSoundTriggerHal (Bixby + Bixby Wakeup without DSP NPE crash)
    st_life = find_smali(srv_dir, "com/android/server/soundtrigger_middleware/SoundTriggerMiddlewareService$Lifecycle.smali")
    txt = st_life.read_text(encoding="utf-8")
    txt = _sub_required(
        r"filled-new-array \{v0, v2\}, \[Lcom/android/server/soundtrigger_middleware/HalFactory;\s+move-result-object v2",
        "filled-new-array {v2}, [Lcom/android/server/soundtrigger_middleware/HalFactory;\n\n    move-result-object v2",
        txt,
        "SoundTrigger HalFactory array",
    )
    txt = _sub_required(
        r"new-instance v10, Ljava/util/ArrayList;\s+const/4 v11, 0x2",
        "new-instance v10, Ljava/util/ArrayList;\n\n    const/4 v11, 0x1",
        txt,
        "SoundTrigger HalFactory count",
    )
    st_life.write_text(txt, encoding="utf-8", newline="\n")

    st_fake = find_smali(srv_dir, "com/android/server/soundtrigger_middleware/FakeHalFactory.smali")
    txt = st_fake.read_text(encoding="utf-8")
    txt = _sub_required(
        r'"00000001-0002-0003-0004-deadbeefabcd"',
        '"00000002-0002-0003-0004-deadbeefabcd"',
        txt,
        "FakeHalFactory UUID",
    )
    st_fake.write_text(txt, encoding="utf-8", newline="\n")

    # 3. IcccManagerService stub + SystemServer registration disable
    iccc = find_smali(srv_dir, "com/android/server/IcccManagerService.smali")
    iccc_txt = iccc.read_text(encoding="utf-8")
    native_methods = "\n\n".join(re.findall(r"(\.method[^\n]*\bnative\b[^\n]*\n\.end method)", iccc_txt))
    stub = (
        ".class public Lcom/android/server/IcccManagerService;\n"
        ".super Landroid/os/Binder;\n"
        ".source \"IcccManagerService.java\"\n\n\n"
        "# direct methods\n"
        ".method public constructor <init>()V\n"
        "    .locals 0\n\n"
        "    invoke-direct {p0}, Landroid/os/Binder;-><init>()V\n\n"
        "    return-void\n"
        ".end method\n"
    )
    if native_methods:
        stub += "\n" + native_methods + "\n"
    iccc.write_text(stub, encoding="utf-8", newline="\n")
    for inner in find_smali_glob(srv_dir, "com/android/server/IcccManagerService$*.smali"):
        inner.unlink(missing_ok=True)
    for ss_inner in find_smali_glob(srv_dir, "com/android/server/SystemServer$*.smali"):
        st = ss_inner.read_text(encoding="utf-8")
        if "Lcom/android/server/IcccManagerService;" in st:
            st = re.sub(
                r"(:pswitch_[0-9a-f]+\n)\s*new-instance [vp]\d+, Lcom/android/server/IcccManagerService;.*?return-object [vp]\d+",
                r'\1    const-string p0, "IcccManagerService"\n\n    const-string p1, "IcccManagerService is disabled"\n\n    invoke-static {p0, p1}, Landroid/util/Log;->d(Ljava/lang/String;Ljava/lang/String;)I\n\n    const/4 p0, 0x0\n\n    return-object p0',
                st,
                flags=re.DOTALL,
            )
            ss_inner.write_text(st, encoding="utf-8", newline="\n")

    # 4. Disable KnoxGuardSeService & KnoxGuard30Service cleanly
    for kg_rel in (
        "com/samsung/android/knoxguard/service/KnoxGuardSeService.smali",
        "com/samsung/android/knoxguard30/service/KnoxGuard30Service.smali",
    ):
        for p in find_smali_glob(srv_dir, kg_rel):
            kt = p.read_text(encoding="utf-8")
            stub_ctor = (
                "    .locals 1\n\n"
                "    invoke-direct {p0}, Lcom/samsung/android/knoxguard/IKnoxGuardManager$Stub;-><init>()V\n\n"
                "    new-instance v0, Ljava/lang/UnsupportedOperationException;\n\n"
                '    const-string p0, "KnoxGuard is disabled"\n\n'
                "    invoke-direct {v0, p0}, Ljava/lang/UnsupportedOperationException;-><init>(Ljava/lang/String;)V\n\n"
                "    throw v0"
            )
            kt, ok = replace_method_body(kt, "<init>(Landroid/content/Context;)V", stub_ctor, allow_missing=True)
            if ok:
                p.write_text(kt, encoding="utf-8", newline="\n")

    # 5. Side-mounted Fingerprint + Gesture Manager
    sbf = find_smali(srv_dir, "com/android/server/biometrics/SemBiometricFeature.smali")
    txt = sbf.read_text(encoding="utf-8")
    if "FP_FEATURE_GESTURE_MODE:Z" not in txt:
        txt = txt.replace(
            "# direct methods",
            ".field public static final FP_FEATURE_GESTURE_MODE:Z\n\n# direct methods",
            1,
        )
    if ".field public static final FP_FEATURE_GESTURE_MODE:Z" not in txt:
        raise RuntimeError("Failed to inject FP_FEATURE_GESTURE_MODE field in SemBiometricFeature.smali")
    txt = _sub_required(
        r"sput-boolean\s+v\d+,\s+Lcom/android/server/biometrics/SemBiometricFeature;->FP_FEATURE_SENSOR_IS_IN_DISPLAY_TYPE:Z",
        "sput-boolean v3, Lcom/android/server/biometrics/SemBiometricFeature;->FP_FEATURE_SENSOR_IS_IN_DISPLAY_TYPE:Z",
        txt,
        "SemBiometricFeature IN_DISPLAY",
    )
    txt = _sub_required(
        r"sput-boolean\s+v\d+,\s+Lcom/android/server/biometrics/SemBiometricFeature;->FP_FEATURE_SENSOR_IS_ULTRASONIC:Z",
        "sput-boolean v3, Lcom/android/server/biometrics/SemBiometricFeature;->FP_FEATURE_SENSOR_IS_ULTRASONIC:Z",
        txt,
        "SemBiometricFeature ULTRASONIC",
    )
    txt = _sub_required(
        r"(sput-boolean\s+(v\d+),\s+Lcom/android/server/biometrics/SemBiometricFeature;->FP_FEATURE_SENSOR_IS_SIDE:Z)",
        r"const/4 \2, 0x1\n\n    \1\n\n    sput-boolean \2, Lcom/android/server/biometrics/SemBiometricFeature;->FP_FEATURE_GESTURE_MODE:Z",
        txt,
        "SemBiometricFeature IS_SIDE + GESTURE_MODE",
    )
    sbf.write_text(txt, encoding="utf-8", newline="\n")

    pmu = find_smali(srv_dir, "com/android/server/power/PowerManagerUtil.smali")
    txt = pmu.read_text(encoding="utf-8")
    txt = _sub_required(
        r"sput-boolean\s+v\d+,\s+Lcom/android/server/power/PowerManagerUtil;->SECURITY_FINGERPRINT_IN_DISPLAY:Z",
        "const/4 v0, 0x0\n\n    sput-boolean v0, Lcom/android/server/power/PowerManagerUtil;->SECURITY_FINGERPRINT_IN_DISPLAY:Z",
        txt,
        "PowerManagerUtil SECURITY_FINGERPRINT_IN_DISPLAY",
    )
    pmu.write_text(txt, encoding="utf-8", newline="\n")

    fp_dir_rel = "com/android/server/biometrics/sensors/fingerprint"
    ext_impl = find_smali(srv_dir, f"{fp_dir_rel}/SemFingerprintServiceExtImpl.smali")
    fp_smali_root = ext_impl.parent
    (fp_smali_root / "SemFpGestureManager.smali").write_text(SEM_FP_GESTURE_MANAGER_SMALI, encoding="utf-8", newline="\n")
    (fp_smali_root / "SemFpGestureManager$2.smali").write_text(SEM_FP_GESTURE_MANAGER_2_SMALI, encoding="utf-8", newline="\n")
    (fp_smali_root / "SemFpGestureManager$4.smali").write_text(SEM_FP_GESTURE_MANAGER_4_SMALI, encoding="utf-8", newline="\n")

    fp1 = find_smali(srv_dir, f"{fp_dir_rel}/FingerprintService$1.smali")
    txt = fp1.read_text(encoding="utf-8")
    sem_has_feat_body = (
        "    .locals 1\n\n"
        "    iget-object p0, p0, Lcom/android/server/biometrics/sensors/fingerprint/FingerprintService$1;->this$0:Lcom/android/server/biometrics/sensors/fingerprint/FingerprintService;\n\n"
        "    iget-object p0, p0, Lcom/android/server/biometrics/sensors/fingerprint/FingerprintService;->mServiceExtImpl:Lcom/android/server/biometrics/sensors/fingerprint/SemFingerprintServiceExtImpl;\n\n"
        "    invoke-virtual {p0}, Ljava/lang/Object;->getClass()Ljava/lang/Class;\n\n"
        "    const/4 p0, 0x1\n\n"
        "    if-ne p1, p0, :cond_d\n\n"
        "    sget-boolean p0, Lcom/android/server/biometrics/SemBiometricFeature;->FP_FEATURE_GESTURE_MODE:Z\n\n"
        "    return p0\n\n"
        "    :cond_d\n"
        "    const/4 p0, 0x0\n\n"
        "    return p0"
    )
    txt, _ = replace_method_body(txt, "semHasFeature(I)Z", sem_has_feat_body)
    fp1.write_text(txt, encoding="utf-8", newline="\n")

    txt = ext_impl.read_text(encoding="utf-8")
    if "mGestureManager:" not in txt:
        txt = txt.replace(
            ".field public mFpProtectiveFilmGuide:",
            ".field public mGestureManager:Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;\n\n.field public mFpProtectiveFilmGuide:",
            1,
        )
    if ".field public mGestureManager:" not in txt:
        raise RuntimeError("Failed to inject mGestureManager field in SemFingerprintServiceExtImpl.smali")
    on_hal_body = (
        "    .locals 0\n\n"
        "    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/fingerprint/SemFingerprintServiceExtImpl;->initGestureManager()V\n\n"
        "    iget-object p0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFingerprintServiceExtImpl;->mGestureManager:Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;\n\n"
        "    if-eqz p0, :cond_a\n\n"
        "    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->onHalStarted()V\n\n"
        "    :cond_a\n"
        "    return-void"
    )
    txt, _ = replace_method_body(txt, "onHalStarted(Lcom/android/server/biometrics/sensors/fingerprint/ServiceProvider;)V", on_hal_body)
    if ".method public final initGestureManager()V" not in txt:
        txt += """

.method public final initGestureManager()V
    .locals 4

    sget-boolean v0, Lcom/android/server/biometrics/SemBiometricFeature;->FP_FEATURE_GESTURE_MODE:Z

    if-nez v0, :cond_5

    return-void

    :cond_5
    iget-object v0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFingerprintServiceExtImpl;->mGestureManager:Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;

    if-nez v0, :cond_27

    invoke-virtual {p0}, Lcom/android/server/biometrics/sensors/fingerprint/SemFingerprintServiceExtImpl;->getServiceProvider()Lcom/android/server/biometrics/sensors/fingerprint/ServiceProvider;

    move-result-object v0

    instance-of v1, v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintProvider;

    if-eqz v1, :cond_27

    check-cast v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintProvider;

    new-instance v1, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager$Injector;

    invoke-direct {v1}, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager$Injector;-><init>()V

    new-instance v2, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;

    iget-object v3, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFingerprintServiceExtImpl;->mContext:Landroid/content/Context;

    invoke-direct {v2, v3, v0, v1}, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;-><init>(Landroid/content/Context;Lcom/android/server/biometrics/sensors/fingerprint/aidl/FingerprintProvider;Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager$Injector;)V

    iput-object v2, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFingerprintServiceExtImpl;->mGestureManager:Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;

    invoke-virtual {v2}, Lcom/android/server/biometrics/sensors/fingerprint/SemFpGestureManager;->start()V

    :cond_27
    return-void
.end method
"""
    ext_impl.write_text(txt, encoding="utf-8", newline="\n")

    # Inject initGestureManager() in FingerprintService$$ExternalSyntheticLambda*
    boot_lambdas = [
        p for p in find_smali_glob(srv_dir, f"{fp_dir_rel}/FingerprintService$$ExternalSyntheticLambda*.smali")
        if "FEATURE_LOGGING_MODE" in p.read_text(encoding="utf-8")
    ]
    if not boot_lambdas:
        raise RuntimeError("FingerprintService lambda with FEATURE_LOGGING_MODE not found")
    for bl in boot_lambdas:
        bt = bl.read_text(encoding="utf-8")
        if "initGestureManager()V" not in bt:
            bt = _sub_required(
                r"(check-cast v0, Lcom/android/server/biometrics/sensors/fingerprint/ServiceProvider;\s+)"
                r"(sget-boolean v0, Lcom/android/server/biometrics/SemBiometricFeature;->FEATURE_LOGGING_MODE:Z)",
                r"\1invoke-virtual {v3}, Lcom/android/server/biometrics/sensors/fingerprint/SemFingerprintServiceExtImpl;->initGestureManager()V\n\n    \2",
                bt,
                "FingerprintService initGestureManager hook",
            )
            bl.write_text(bt, encoding="utf-8", newline="\n")

    # Inject onGestureEvent dispatch in SemFpAidlResponseHandler$$ExternalSyntheticLambda*
    resp_lambdas = [
        p for p in find_smali_glob(srv_dir, f"{fp_dir_rel}/aidl/SemFpAidlResponseHandler$$ExternalSyntheticLambda*.smali")
        if "0x4e21" in p.read_text(encoding="utf-8") and "SemFpEventListener" in p.read_text(encoding="utf-8")
    ]
    if not resp_lambdas:
        raise RuntimeError("SemFpAidlResponseHandler lambda with 0x4e21 not found")
    for rl in resp_lambdas:
        rt = rl.read_text(encoding="utf-8")
        if "SemFpEventListener;->onGestureEvent(I)V" not in rt:
            # Match either the exact UN1CA branch labels OR S26U's :cond_5 / :goto_2 / v1 getClass()
            gesture_loop = re.compile(
                r"(:cond_[0-9a-f]+\s+)"
                r"iget-object p0, v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/SemFpAidlResponseHandler;->mHalCallbackEx:Lcom/android/server/biometrics/sensors/fingerprint/SemFpCallbackDispatcher;\s+"
                r"iget-object p0, p0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpCallbackDispatcher;->mEventListeners:Ljava/util/List;\s+"
                r"check-cast p0, Ljava/util/ArrayList;\s+"
                r"invoke-virtual \{p0\}, Ljava/util/ArrayList;->size\(\)I\s+"
                r"move-result v0\s+"
                r"(:goto_[0-9a-f]+\s+)"
                r"if-ge v3, v0, (:cond_[0-9a-f]+)\s+"
                r"invoke-virtual \{p0, v3\}, Ljava/util/ArrayList;->get\(I\)Ljava/lang/Object;\s+"
                r"move-result-object v1\s+"
                r"add-int/lit8 v3, v3, 0x1\s+"
                r"check-cast v1, Lcom/android/server/biometrics/sensors/fingerprint/SemFpEventListener;\s+"
                r"invoke-virtual \{v1\}, Ljava/lang/Object;->getClass\(\)Ljava/lang/Class;\s+"
                r"goto :goto_[0-9a-f]+"
            )
            rt = _sub_required(
                gesture_loop.pattern,
                r"\1iget-object v0, v0, Lcom/android/server/biometrics/sensors/fingerprint/aidl/SemFpAidlResponseHandler;->mHalCallbackEx:Lcom/android/server/biometrics/sensors/fingerprint/SemFpCallbackDispatcher;\n\n"
                r"    iget-object v0, v0, Lcom/android/server/biometrics/sensors/fingerprint/SemFpCallbackDispatcher;->mEventListeners:Ljava/util/List;\n\n"
                r"    check-cast v0, Ljava/util/ArrayList;\n\n"
                r"    invoke-virtual {v0}, Ljava/util/ArrayList;->size()I\n\n"
                r"    move-result v1\n\n"
                r"    \2:goto_gest_loop\n"
                r"    if-ge v3, v1, \3\n\n"
                r"    invoke-virtual {v0, v3}, Ljava/util/ArrayList;->get(I)Ljava/lang/Object;\n\n"
                r"    move-result-object v2\n\n"
                r"    add-int/lit8 v3, v3, 0x1\n\n"
                r"    check-cast v2, Lcom/android/server/biometrics/sensors/fingerprint/SemFpEventListener;\n\n"
                r"    invoke-interface {v2, p0}, Lcom/android/server/biometrics/sensors/fingerprint/SemFpEventListener;->onGestureEvent(I)V\n\n"
                r"    goto :goto_gest_loop",
                rt,
                "SemFpAidlResponseHandler onGestureEvent loop",
            )
            rl.write_text(rt, encoding="utf-8", newline="\n")

    # 6. SecRescueParty, FreecessController, UsbHostRestrictor (kernel 4.14), BattFeatures (eco)
    srp = find_smali(srv_dir, "com/android/server/SecRescueParty.smali")
    txt = srp.read_text(encoding="utf-8")
    txt = patch_method_return_const(txt, "getSecRescueLevel(Ljava/lang/String;)I", "0")
    txt = patch_method_return_const(txt, "secRescuePartyRegisterHealthObserver(Landroid/content/Context;)V", "void")
    srp.write_text(txt, encoding="utf-8", newline="\n")

    freecess = find_smali(srv_dir, "com/android/server/am/FreecessController.smali")
    freecess.write_text(
        freecess.read_text(encoding="utf-8").replace('"ro.product.model"', '"ro.product.vendor.model"'),
        encoding="utf-8",
        newline="\n",
    )

    for p in find_smali_glob(srv_dir, "com/android/server/usb/Usb*.smali"):
        ut = p.read_text(encoding="utf-8")
        changed = False
        for old_s, new_s in [
            ('"RAINY_RESTRICT_MODE"', '"2"'),
            ('"CLOUDY_WORK_MODE"', '"1"'),
            ('"SUNNY_WORK_MODE"', '"0"'),
        ]:
            if old_s in ut:
                ut = ut.replace(old_s, new_s)
                changed = True
        if changed:
            p.write_text(ut, encoding="utf-8", newline="\n")

    batt = find_smali(srv_dir, "com/android/server/battery/BattFeatures.smali")
    bt = batt.read_text(encoding="utf-8")
    if "SEC_FLOATING_FEATURE_BATTERY_DISABLE_ECO_BATTERY_FEATURE" in bt:
        bt = bt.replace(
            "SEC_FLOATING_FEATURE_BATTERY_DISABLE_ECO_BATTERY_FEATURE",
            "SEC_FLOATING_FEATURE_BATTERY_DISABLE_ECO_BATTERY",
        )
        batt.write_text(bt, encoding="utf-8", newline="\n")

    # 7. Custom platform signature (allows signing modified platform APKs safely without clobbering IPH registers)
    iph = find_smali(srv_dir, "com/android/server/pm/InstallPackageHelper.smali")
    itxt = iph.read_text(encoding="utf-8")
    if "initCustomPlatformSignatures" not in itxt:
        itxt = _sub_required(
            r"(iput-object p1, p0, Lcom/android/server/pm/InstallPackageHelper;->mInstallingPackages:Ljava/util/Set;\s+)",
            rf'\1const-string p1, "{sig_hex}"\n\n    invoke-static {{p1}}, Lcom/android/server/pm/ScanPackageUtils;->initCustomPlatformSignatures(Ljava/lang/String;)V\n\n',
            itxt,
            "InstallPackageHelper init custom sigs",
        )
        itxt = _sub_required(
            r"(invoke-static/range \{[^\}]+\}, Lcom/android/server/pm/ScanPackageUtils;->collectCertificatesLI\(Lcom/android/server/pm/PackageSetting;Lcom/android/internal/pm/parsing/pkg/ParsedPackage;Lcom/android/server/pm/Settings\$VersionInfo;ZZLcom/android/server/pm/InstallPackageHelper\$\$ExternalSyntheticLambda7;ZLandroid/util/apk/InitAppScanMetrics;\)V\s+:try_end_\d+\s+\.catch [^\n]+\s+\.catchall [^\n]+\s+move-object v14, v7\s+:try_start_\d+\s+)",
            r"\1iget-object v2, v15, Lcom/android/server/pm/InstallPackageHelper;->mPm:Lcom/android/server/pm/PackageManagerService;\n\n"
            r"    iget-object v2, v2, Lcom/android/server/pm/PackageManagerService;->mPlatformPackage:Lcom/android/server/pm/pkg/AndroidPackage;\n\n"
            r"    invoke-static {v1, v2}, Lcom/android/server/pm/ScanPackageUtils;->setCustomSignatures(Lcom/android/internal/pm/parsing/pkg/ParsedPackage;Lcom/android/server/pm/pkg/AndroidPackage;)V\n\n    ",
            itxt,
            "InstallPackageHelper collectCertificatesLI custom sigs",
        )
        itxt = _sub_required(
            r"(if-nez v0, :cond_18\s+invoke-interface \{v9\}, Lcom/android/internal/pm/parsing/pkg/ParsedPackage;->getTargetSdkVersion\(\)I)",
            "if-nez v0, :cond_18\n\n"
            "    iget-object v0, v1, Lcom/android/server/pm/InstallPackageHelper;->mContext:Landroid/content/Context;\n\n"
            "    invoke-virtual {v0}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;\n\n"
            "    move-result-object v0\n\n"
            '    const-string/jumbo v15, "unica_allow_sdkbypass"\n\n'
            "    const/4 v14, 0x0\n\n"
            "    invoke-static {v0, v15, v14}, Landroid/provider/Settings$System;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I\n\n"
            "    move-result v0\n\n"
            "    if-nez v0, :cond_18\n\n"
            "    invoke-interface {v9}, Lcom/android/internal/pm/parsing/pkg/ParsedPackage;->getTargetSdkVersion()I",
            itxt,
            "InstallPackageHelper unica_allow_sdkbypass",
        )
        iph.write_text(itxt, encoding="utf-8", newline="\n")

    pmsu = find_smali(srv_dir, "com/android/server/pm/PackageManagerServiceUtils.smali")
    pt = pmsu.read_text(encoding="utf-8")
    if "compareSignaturesActual" not in pt:
        pt = _sub_required(
            r"(\.method public static compareSignatures\([^\n]+\n.*?\n\.end method)",
            r"\1\n\n.method public static compareSignaturesActual([Landroid/content/pm/Signature;[Landroid/content/pm/Signature;)I\n"
            r"    .locals 0\n\n"
            r"    invoke-static {p0, p1}, Lcom/android/server/pm/PackageManagerServiceUtils;->compareSignatureArrays([Landroid/content/pm/Signature;[Landroid/content/pm/Signature;)I\n\n"
            r"    move-result p0\n\n"
            r"    return p0\n"
            r".end method",
            pt,
            "PackageManagerServiceUtils compareSignaturesActual",
            flags=re.DOTALL,
        )
        pmsu.write_text(pt, encoding="utf-8", newline="\n")

    spu = find_smali(srv_dir, "com/android/server/pm/ScanPackageUtils.smali")
    st = spu.read_text(encoding="utf-8")
    if ".field public static sCustomPlatformSignatures:" not in st:
        if "# static fields\n" in st:
            st = st.replace(
                "# static fields\n",
                "# static fields\n.field public static sCustomPlatformSignatures:[Landroid/content/pm/Signature;\n\n",
                1,
            )
        else:
            st = _sub_required(
                r"(\n# (?:instance fields|direct methods|virtual methods)\n)",
                "\n# static fields\n.field public static sCustomPlatformSignatures:[Landroid/content/pm/Signature;\n\n\\1",
                st,
                "ScanPackageUtils static field sCustomPlatformSignatures",
            )
    if ".field public static sCustomPlatformSignatures:[Landroid/content/pm/Signature;" not in st:
        raise RuntimeError("Failed to inject sCustomPlatformSignatures field in ScanPackageUtils.smali")
    if "signedWithCustomSignatures" not in st:
        st = _sub_required(
            r"(:cond_c\s+invoke-interface \{p0, v1\}, Lcom/android/internal/pm/parsing/pkg/ParsedPackage;->setSignedWithPlatformKey\(Z\)Lcom/android/internal/pm/parsing/pkg/ParsedPackage;)",
            ":cond_c\n"
            "    if-nez v1, :cond_custom_done\n\n"
            "    sget-object p1, Lcom/android/server/pm/ScanPackageUtils;->sCustomPlatformSignatures:[Landroid/content/pm/Signature;\n\n"
            "    if-eqz p1, :cond_custom_done\n\n"
            "    invoke-interface {p0}, Lcom/android/internal/pm/parsing/pkg/ParsedPackage;->getSigningDetails()Landroid/content/pm/SigningDetails;\n\n"
            "    move-result-object p2\n\n"
            "    invoke-virtual {p2}, Landroid/content/pm/SigningDetails;->getSignatures()[Landroid/content/pm/Signature;\n\n"
            "    move-result-object p2\n\n"
            "    invoke-static {p1, p2}, Lcom/android/server/pm/ScanPackageUtils;->signedWithCustomSignatures([Landroid/content/pm/Signature;[Landroid/content/pm/Signature;)Z\n\n"
            "    move-result v1\n\n"
            "    :cond_custom_done\n"
            "    invoke-interface {p0, v1}, Lcom/android/internal/pm/parsing/pkg/ParsedPackage;->setSignedWithPlatformKey(Z)Lcom/android/internal/pm/parsing/pkg/ParsedPackage;",
            st,
            "ScanPackageUtils applyPolicy custom sig check",
        )
        st += """
.method public static initCustomPlatformSignatures(Ljava/lang/String;)V
    .locals 2

    new-instance v0, Landroid/content/pm/Signature;

    invoke-direct {v0, p0}, Landroid/content/pm/Signature;-><init>(Ljava/lang/String;)V

    const/4 v1, 0x1

    new-array v1, v1, [Landroid/content/pm/Signature;

    const/4 p0, 0x0

    aput-object v0, v1, p0

    sput-object v1, Lcom/android/server/pm/ScanPackageUtils;->sCustomPlatformSignatures:[Landroid/content/pm/Signature;

    return-void
.end method

.method public static setCustomSignatures(Lcom/android/internal/pm/parsing/pkg/ParsedPackage;Lcom/android/server/pm/pkg/AndroidPackage;)V
    .locals 2

    sget-object v0, Lcom/android/server/pm/ScanPackageUtils;->sCustomPlatformSignatures:[Landroid/content/pm/Signature;

    if-nez v0, :cond_0

    return-void

    :cond_0
    invoke-interface {p0}, Lcom/android/internal/pm/parsing/pkg/ParsedPackage;->getSigningDetails()Landroid/content/pm/SigningDetails;

    move-result-object v1

    invoke-virtual {v1}, Landroid/content/pm/SigningDetails;->getSignatures()[Landroid/content/pm/Signature;

    move-result-object v1

    invoke-static {v0, v1}, Lcom/android/server/pm/ScanPackageUtils;->signedWithCustomSignatures([Landroid/content/pm/Signature;[Landroid/content/pm/Signature;)Z

    move-result v0

    if-eqz v0, :cond_1

    if-eqz p1, :cond_1

    invoke-interface {p1}, Lcom/android/server/pm/pkg/AndroidPackage;->getSigningDetails()Landroid/content/pm/SigningDetails;

    move-result-object p1

    invoke-interface {p0, p1}, Lcom/android/internal/pm/parsing/pkg/ParsedPackage;->setSigningDetails(Landroid/content/pm/SigningDetails;)Lcom/android/internal/pm/parsing/pkg/ParsedPackage;

    const/4 p1, 0x1

    invoke-interface {p0, p1}, Lcom/android/internal/pm/parsing/pkg/ParsedPackage;->setSignedWithPlatformKey(Z)Lcom/android/internal/pm/parsing/pkg/ParsedPackage;

    :cond_1
    return-void
.end method

.method public static signedWithCustomSignatures([Landroid/content/pm/Signature;[Landroid/content/pm/Signature;)Z
    .locals 0

    if-eqz p0, :cond_0

    if-eqz p1, :cond_0

    invoke-static {p0, p1}, Lcom/android/server/pm/PackageManagerServiceUtils;->compareSignaturesActual([Landroid/content/pm/Signature;[Landroid/content/pm/Signature;)I

    move-result p0

    if-nez p0, :cond_0

    const/4 p0, 0x1

    return p0

    :cond_0
    const/4 p0, 0x0

    return p0
.end method
"""
        spu.write_text(st, encoding="utf-8", newline="\n")

    # 8. ASKS toggle + SecureWindow toggle
    asks = find_smali(srv_dir, "com/android/server/asks/ASKSManagerService.smali")
    atxt = asks.read_text(encoding="utf-8")
    atxt = atxt.replace('"ro.build.official.release"', '"persist.sys.unica.asks"')
    asks.write_text(atxt, encoding="utf-8", newline="\n")

    wm_obs = find_smali(srv_dir, "com/android/server/wm/WindowManagerService$SettingsObserver.smali")
    wtxt = wm_obs.read_text(encoding="utf-8")
    wtxt = wtxt.replace('"disable_secure_windows"', '"unica_secure_ss"')
    wm_obs.write_text(wtxt, encoding="utf-8", newline="\n")

    # 9. PlayIntegrityHooks task-permission bypass in ActivityTaskManagerService
    atms = find_smali(srv_dir, "com/android/server/wm/ActivityTaskManagerService.smali")
    atxt = atms.read_text(encoding="utf-8")
    for m_sig, anchor in [
        ("getFocusedRootTaskInfo()Landroid/app/ActivityTaskManager$RootTaskInfo;", 'const-string/jumbo v0, "getFocusedRootTaskInfo()"'),
        ("registerTaskStackListener(Landroid/app/ITaskStackListener;)V", 'const-string/jumbo v0, "registerTaskStackListener()"'),
    ]:
        if f"PlayIntegrityHooks;->shouldBypassTaskPermission" in atxt.split(m_sig)[1].split(".end method")[0]:
            continue
        lbl = f":cond_pih_{m_sig[:8]}"
        atxt = atxt.replace(
            anchor,
            "iget-object v0, p0, Lcom/android/server/wm/ActivityTaskManagerService;->mContext:Landroid/content/Context;\n\n"
            "    invoke-static {v0}, Lio/mesalabs/unica/PlayIntegrityHooks;->shouldBypassTaskPermission(Landroid/content/Context;)Z\n\n"
            "    move-result v0\n\n"
            f"    if-nez v0, {lbl}\n\n"
            f"    {anchor}\n\n"
            "    invoke-static {v0}, Lcom/android/server/wm/ActivityTaskManagerService;->enforceTaskPermission(Ljava/lang/String;)V\n\n"
            f"    {lbl}",
            1,
        )
        # Remove duplicate enforceTaskPermission line directly below original anchor
        atxt = re.sub(
            rf"({re.escape(lbl)}\s+)\n\s*invoke-static \{{v0\}}, Lcom/android/server/wm/ActivityTaskManagerService;->enforceTaskPermission\(Ljava/lang/String;\)V",
            lbl,
            atxt,
            count=1,
        )
    atms.write_text(atxt, encoding="utf-8", newline="\n")

    # 10. Allow app downgrade (unica_allow_downgrade in PackageManagerService)
    # Note: R8 reuses p0 in verifyReplacingVersionCode as an int flag before isDowngradePermitted;
    # v2 reliably holds InstallPackageHelper at both check sites, so delegate via a helper taking v2.
    pms = find_smali(srv_dir, "com/android/server/pm/PackageManagerService.smali")
    ptxt = pms.read_text(encoding="utf-8")
    if "isUnicaAllowDowngrade(" not in ptxt:
        for try_tag, label in [("try_end_4", "PMS downgrade #1"), ("try_end_8", "PMS downgrade #2")]:
            ptxt = replace_in_method(
                ptxt,
                "verifyReplacingVersionCode(Landroid/content/pm/PackageInfoLite;JI)Landroid/util/Pair;",
                rf"(invoke-static \{{v3, v0\}}, Lcom/android/server/pm/PackageManagerServiceUtils;->isDowngradePermitted\(IZ\)Z\s+"
                rf"move-result v0\s+:{try_tag}\s+\.catchall \{{:try_start_\d+ \.\. :{try_tag}\}} :catchall_\d+\s+"
                rf"if-nez v0, (:cond_[0-9a-f]+))",
                r"\1\n\n    invoke-static {v2}, Lcom/android/server/pm/PackageManagerService;->isUnicaAllowDowngrade(Lcom/android/server/pm/InstallPackageHelper;)Z\n\n"
                r"    move-result v0\n\n"
                r"    if-nez v0, \2",
                label,
            )
        ptxt += """

.method public static isUnicaAllowDowngrade(Lcom/android/server/pm/InstallPackageHelper;)Z
    .registers 4

    iget-object v0, p0, Lcom/android/server/pm/InstallPackageHelper;->mPm:Lcom/android/server/pm/PackageManagerService;

    iget-object v0, v0, Lcom/android/server/pm/PackageManagerService;->mContext:Landroid/content/Context;

    invoke-virtual {v0}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;

    move-result-object v0

    const-string/jumbo v1, "unica_allow_downgrade"

    const/4 v2, 0x0

    invoke-static {v0, v1, v2}, Landroid/provider/Settings$System;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I

    move-result v0

    if-eqz v0, :cond_0

    const/4 v0, 0x1

    return v0

    :cond_0
    const/4 v0, 0x0

    return v0
.end method
"""
        pms.write_text(ptxt, encoding="utf-8", newline="\n")

    # 11. Screen capture detection toggle (unica_ss_detection)
    srcc = find_smali(srv_dir, "com/android/server/wm/ScreenRecordingCallbackController.smali")
    stxt = srcc.read_text(encoding="utf-8")
    if "unica_ss_detection" not in stxt:
        stxt = _sub_required(
            r"(\.method public final dispatchCallbacks\(Landroid/util/ArraySet;Z\)V\n\s+\.locals \d+\n\s+)",
            r"\1iget-object v0, p0, Lcom/android/server/wm/ScreenRecordingCallbackController;->mWms:Lcom/android/server/wm/WindowManagerService;\n\n"
            r"    iget-object v0, v0, Lcom/android/server/wm/WindowManagerService;->mContext:Landroid/content/Context;\n\n"
            r"    invoke-virtual {v0}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;\n\n"
            r"    move-result-object v0\n\n"
            r'    const-string/jumbo v1, "unica_ss_detection"\n\n'
            r"    const/4 v2, 0x0\n\n"
            r"    invoke-static {v0, v1, v2}, Landroid/provider/Settings$System;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I\n\n"
            r"    move-result v0\n\n"
            r"    if-eqz v0, :cond_ss_det\n\n"
            r"    const/4 p2, 0x0\n\n"
            r"    :cond_ss_det\n    ",
            stxt,
            "ScreenRecordingCallbackController unica_ss_detection",
        )
        srcc.write_text(stxt, encoding="utf-8", newline="\n")

    wms = find_smali(srv_dir, "com/android/server/wm/WindowManagerService.smali")
    wtxt = wms.read_text(encoding="utf-8")
    if "unica_ss_detection" not in wtxt:
        wtxt = replace_in_method(
            wtxt,
            "notifyScreenshotListeners(I)Ljava/util/List;",
            r"(invoke-virtual \{p0, v0, v1, v2\}, Lcom/android/server/wm/WindowManagerService;->checkCallingPermission\$1\(Ljava/lang/String;Ljava/lang/String;Z\)Z\s+"
            r"move-result v0\s+if-eqz v0, (:cond_[0-9a-f]+))",
            r"\1\n\n    iget-object v0, p0, Lcom/android/server/wm/WindowManagerService;->mContext:Landroid/content/Context;\n\n"
            r"    invoke-virtual {v0}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;\n\n"
            r"    move-result-object v0\n\n"
            r'    const-string/jumbo v1, "unica_ss_detection"\n\n'
            r"    const/4 v3, 0x0\n\n"
            r"    invoke-static {v0, v1, v3}, Landroid/provider/Settings$System;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I\n\n"
            r"    move-result v0\n\n"
            r"    if-eqz v0, :cond_ss_wms0\n\n"
            r"    invoke-static {}, Ljava/util/Collections;->emptyList()Ljava/util/List;\n\n"
            r"    move-result-object p0\n\n"
            r"    return-object p0\n\n"
            r"    :cond_ss_wms0",
            "WindowManagerService notifyScreenshotListeners",
        )
        wtxt = _sub_required(
            r"(\.method public final registerScreenRecordingCallback\(Landroid/window/IScreenRecordingCallback;\)Z\n\s+\.locals \d+\n\s+"
            r"invoke-virtual \{p0\}, Landroid/view/IWindowManager\$Stub;->registerScreenRecordingCallback_enforcePermission\(\)V)",
            r"\1\n\n"
            r"    iget-object v2, p0, Lcom/android/server/wm/WindowManagerService;->mContext:Landroid/content/Context;\n\n"
            r"    invoke-virtual {v2}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;\n\n"
            r"    move-result-object v2\n\n"
            r'    const-string/jumbo v3, "unica_ss_detection"\n\n'
            r"    const/4 v1, 0x0\n\n"
            r"    invoke-static {v2, v3, v1}, Landroid/provider/Settings$System;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I\n\n"
            r"    move-result v2\n\n"
            r"    if-eqz v2, :cond_ss_wms1\n\n"
            r"    return v1\n\n"
            r"    :cond_ss_wms1",
            wtxt,
            "WindowManagerService registerScreenRecordingCallback",
        )
        wms.write_text(wtxt, encoding="utf-8", newline="\n")

    # 12. HideAppListUtils wiring in ComputerEngine + ActivityStarter
    ce = find_smali(srv_dir, "com/android/server/pm/ComputerEngine.smali")
    ct = ce.read_text(encoding="utf-8")
    if "shouldFilterApplicationCustom" not in ct:
        ct = replace_in_method(
            ct,
            "getApplicationInfoInternal(IIJLjava/lang/String;)Landroid/content/pm/ApplicationInfo;",
            r"(invoke-static \{\}, Landroid/os/Binder;->getCallingUid\(\)I\s+move-result p2\s+"
            r"invoke-virtual \{p0, v4, p2, p5\}, Lcom/android/server/pm/ComputerEngine;->shouldForwardToOwnerSa)",
            "invoke-static {}, Landroid/os/Binder;->getCallingUid()I\n\n"
            "    move-result p2\n\n"
            "    invoke-virtual {p0, p2, p5}, Lcom/android/server/pm/ComputerEngine;->canHideApp(ILjava/lang/String;)Z\n\n"
            "    move-result v0\n\n"
            "    if-eqz v0, :cond_hma_ai\n\n"
            "    iget-object v0, p0, Lcom/android/server/pm/ComputerEngine;->mContext:Landroid/content/Context;\n\n"
            "    invoke-static {v0, p5}, Lio/mesalabs/unica/HideAppListUtils;->shouldHideAppList(Landroid/content/Context;Ljava/lang/String;)Z\n\n"
            "    move-result v0\n\n"
            "    if-eqz v0, :cond_hma_ai\n\n"
            "    const/4 p0, 0x0\n\n"
            "    return-object p0\n\n"
            "    :cond_hma_ai\n"
            "    invoke-virtual {p0, v4, p2, p5}, Lcom/android/server/pm/ComputerEngine;->shouldForwardToOwnerSa",
            "ComputerEngine getApplicationInfoInternal HMA",
        )
        ct = replace_in_method(
            ct,
            "getPackageInfoInternal(IILjava/lang/String;JJ)Landroid/content/pm/PackageInfo;",
            r"(invoke-static \{\}, Landroid/os/Binder;->getCallingUid\(\)I\s+move-result v4\s+"
            r"invoke-virtual \{p0, p2, v4, p3\}, Lcom/android/server/pm/ComputerEngine;->shouldForwardToOwnerSa)",
            "invoke-static {}, Landroid/os/Binder;->getCallingUid()I\n\n"
            "    move-result v4\n\n"
            "    invoke-virtual {p0, v4, p3}, Lcom/android/server/pm/ComputerEngine;->canHideApp(ILjava/lang/String;)Z\n\n"
            "    move-result v5\n\n"
            "    if-eqz v5, :cond_hma_pi\n\n"
            "    iget-object v5, p0, Lcom/android/server/pm/ComputerEngine;->mContext:Landroid/content/Context;\n\n"
            "    invoke-static {v5, p3}, Lio/mesalabs/unica/HideAppListUtils;->shouldHideAppList(Landroid/content/Context;Ljava/lang/String;)Z\n\n"
            "    move-result v5\n\n"
            "    if-eqz v5, :cond_hma_pi\n\n"
            "    const/4 p0, 0x0\n\n"
            "    return-object p0\n\n"
            "    :cond_hma_pi\n"
            "    invoke-virtual {p0, p2, v4, p3}, Lcom/android/server/pm/ComputerEngine;->shouldForwardToOwnerSa",
            "ComputerEngine getPackageInfoInternal HMA",
        )
        ct = replace_in_method(
            ct,
            "getInstalledApplications(IIJZ)Ljava/util/List;",
            r"(iget-object v0, v0, Landroid/content/pm/PackageInfo;->applicationInfo:Landroid/content/pm/ApplicationInfo;\s+"
            r"invoke-static \{v0\}, Ljava/util/Collections;->singletonList\(Ljava/lang/Object;\)Ljava/util/List;\s+"
            r"move-result-object v0\s+return-object v0)",
            "iget-object v0, v0, Landroid/content/pm/PackageInfo;->applicationInfo:Landroid/content/pm/ApplicationInfo;\n\n"
            "    invoke-static {v0}, Ljava/util/Collections;->singletonList(Ljava/lang/Object;)Ljava/util/List;\n\n"
            "    move-result-object v0\n\n"
            "    move-object/from16 v4, p0\n\n"
            "    iget-object v1, v4, Lcom/android/server/pm/ComputerEngine;->mContext:Landroid/content/Context;\n\n"
            "    move/from16 v2, p2\n\n"
            "    move/from16 v3, p1\n\n"
            "    invoke-virtual {v4, v2, v1, v3, v0}, Lcom/android/server/pm/ComputerEngine;->recreateApplicationList(ILandroid/content/Context;ILjava/util/List;)Ljava/util/List;\n\n"
            "    move-result-object v0\n\n"
            "    return-object v0",
            "ComputerEngine getInstalledApplications singleton HMA",
        )
        ct = replace_in_method(
            ct,
            "getInstalledApplications(IIJZ)Ljava/util/List;",
            r"(:cond_1b\s+return-object v7)",
            ":cond_1b\n"
            "    iget-object v0, v9, Lcom/android/server/pm/ComputerEngine;->mContext:Landroid/content/Context;\n\n"
            "    invoke-virtual {v9, v8, v0, v2, v7}, Lcom/android/server/pm/ComputerEngine;->recreateApplicationList(ILandroid/content/Context;ILjava/util/List;)Ljava/util/List;\n\n"
            "    move-result-object v7\n\n"
            "    return-object v7",
            "ComputerEngine getInstalledApplications list HMA",
        )
        ct = replace_in_method(
            ct,
            "getInstalledPackages(JI)Landroid/content/pm/PackageInfoList;",
            r"(:cond_1a\s+new-instance v0, Landroid/content/pm/PackageInfoList;\s+invoke-direct \{v0, v6\}, Landroid/content/pm/PackageInfoList;-><init>\(Ljava/util/List;\)V\s+return-object v0)",
            ":cond_1a\n"
            "    invoke-static {}, Landroid/os/Binder;->getCallingUid()I\n\n"
            "    move-result v1\n\n"
            "    move-object/from16 v0, p0\n\n"
            "    iget-object v2, v0, Lcom/android/server/pm/ComputerEngine;->mContext:Landroid/content/Context;\n\n"
            "    move/from16 v3, p3\n\n"
            "    invoke-virtual {v0, v1, v2, v3, v6}, Lcom/android/server/pm/ComputerEngine;->recreatePackageList(ILandroid/content/Context;ILjava/util/List;)Ljava/util/List;\n\n"
            "    move-result-object v6\n\n"
            "    new-instance v0, Landroid/content/pm/PackageInfoList;\n\n"
            "    invoke-direct {v0, v6}, Landroid/content/pm/PackageInfoList;-><init>(Ljava/util/List;)V\n\n"
            "    return-object v0",
            "ComputerEngine getInstalledPackages HMA",
        )
        ct = replace_in_method(
            ct,
            "shouldFilterApplication(Lcom/android/server/pm/pkg/PackageStateInternal;ILandroid/content/ComponentName;IIZZ)Z",
            r"(:goto_1\s+)(if-eqz p1, :cond_d\s+if-eqz p6, :cond_4)",
            r"\1invoke-virtual {p0, p1, v4, p5}, Lcom/android/server/pm/ComputerEngine;->shouldFilterApplicationCustom(Lcom/android/server/pm/pkg/PackageStateInternal;II)Z\n\n"
            r"    move-result v3\n\n"
            r"    if-eqz v3, :cond_hma_sfa\n\n"
            r"    return v0\n\n"
            r"    :cond_hma_sfa\n"
            r"    \2",
            "ComputerEngine shouldFilterApplication HMA",
        )
        ct += """

.method public static isBootCompleted()Z
    .locals 2

    const-string/jumbo v0, "sys.boot_completed"

    const/4 v1, 0x0

    invoke-static {v0, v1}, Landroid/os/SystemProperties;->getBoolean(Ljava/lang/String;Z)Z

    move-result v0

    return v0
.end method

.method public final canHideApp(ILjava/lang/String;)Z
    .locals 4

    invoke-static {}, Lcom/android/server/pm/ComputerEngine;->isBootCompleted()Z

    move-result v0

    const/4 v1, 0x0

    if-eqz v0, :cond_6

    iget-object v0, p0, Lcom/android/server/pm/ComputerEngine;->mContext:Landroid/content/Context;

    if-eqz v0, :cond_6

    invoke-virtual {v0}, Landroid/content/Context;->getPackageManager()Landroid/content/pm/PackageManager;

    move-result-object v0

    if-nez v0, :cond_0

    goto :goto_0

    :cond_0
    iget-object v0, p0, Lcom/android/server/pm/ComputerEngine;->mContext:Landroid/content/Context;

    invoke-virtual {v0}, Landroid/content/Context;->getPackageManager()Landroid/content/pm/PackageManager;

    move-result-object v0

    invoke-virtual {v0, p1}, Landroid/content/pm/PackageManager;->getNameForUid(I)Ljava/lang/String;

    move-result-object v0

    if-eqz v0, :cond_6

    invoke-static {v0}, Landroid/text/TextUtils;->isEmpty(Ljava/lang/CharSequence;)Z

    move-result v2

    if-eqz v2, :cond_1

    goto :goto_0

    :cond_1
    const-string v2, "com.android.vending"

    invoke-virtual {v0, v2}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z

    move-result v2

    const/4 v3, 0x1

    if-eqz v2, :cond_2

    return v3

    :cond_2
    if-eqz p2, :cond_6

    invoke-static {p2}, Landroid/text/TextUtils;->isEmpty(Ljava/lang/CharSequence;)Z

    move-result v2

    if-eqz v2, :cond_3

    goto :goto_0

    :cond_3
    invoke-virtual {v0, p2}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z

    move-result v0

    if-eqz v0, :cond_4

    return v1

    :cond_4
    const-string/jumbo v0, "youtube"

    invoke-virtual {p2, v0}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z

    move-result v0

    if-nez v0, :cond_6

    const-string/jumbo v0, "microg"

    invoke-virtual {p2, v0}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z

    move-result v0

    if-nez v0, :cond_6

    const-string/jumbo v0, "revanced"

    invoke-virtual {p2, v0}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z

    move-result v0

    if-nez v0, :cond_6

    const-string v0, "gms"

    invoke-virtual {p2, v0}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z

    move-result p2

    if-eqz p2, :cond_5

    goto :goto_0

    :cond_5
    invoke-virtual {p0, p1}, Lcom/android/server/pm/ComputerEngine;->isCallerSystem(I)Z

    move-result p0

    if-nez p0, :cond_6

    invoke-static {p1}, Landroid/os/Process;->isIsolated(I)Z

    move-result p0

    if-nez p0, :cond_6

    invoke-static {p1}, Landroid/os/Process;->isSdkSandboxUid(I)Z

    move-result p0

    if-nez p0, :cond_6

    return v3

    :cond_6
    :goto_0
    return v1
.end method

.method public final isCallerHome(II)Z
    .locals 1

    iget-object v0, p0, Lcom/android/server/pm/ComputerEngine;->mDefaultAppProvider:Lcom/android/server/pm/DefaultAppProvider;

    invoke-virtual {v0, p2}, Lcom/android/server/pm/DefaultAppProvider;->getDefaultHome(I)Ljava/lang/String;

    move-result-object p2

    if-nez p2, :cond_0

    const/4 p0, 0x0

    return p0

    :cond_0
    invoke-virtual {p0, p1, p2}, Lcom/android/server/pm/ComputerEngine;->isCallerSameApp(ILjava/lang/String;)Z

    move-result p0

    return p0
.end method

.method public final isCallerSystem(I)Z
    .locals 2

    invoke-static {p1}, Lcom/android/server/pm/PackageManagerServiceUtils;->isSystemOrRootOrShell(I)Z

    move-result v0

    const/4 v1, 0x1

    if-eqz v0, :cond_0

    return v1

    :cond_0
    iget-object p0, p0, Lcom/android/server/pm/ComputerEngine;->mSettings:Lcom/android/server/pm/ComputerEngine$Settings;

    invoke-static {p1}, Landroid/os/UserHandle;->getAppId(I)I

    move-result p1

    iget-object p0, p0, Lcom/android/server/pm/ComputerEngine$Settings;->mSettings:Lcom/android/server/pm/Settings;

    invoke-virtual {p0, p1}, Lcom/android/server/pm/Settings;->getSettingLPr(I)Lcom/android/server/pm/SettingBase;

    move-result-object p0

    const/4 p1, 0x0

    if-nez p0, :cond_1

    return p1

    :cond_1
    invoke-virtual {p0}, Lcom/android/server/pm/SettingBase;->getFlags()I

    move-result p0

    and-int/lit8 v0, p0, 0x1

    if-eq v0, v1, :cond_3

    const/16 v0, 0x80

    and-int/2addr p0, v0

    if-ne p0, v0, :cond_2

    goto :goto_0

    :cond_2
    return p1

    :cond_3
    :goto_0
    return v1
.end method

.method public recreateApplicationList(ILandroid/content/Context;ILjava/util/List;)Ljava/util/List;
    .locals 1

    new-instance p3, Ljava/util/ArrayList;

    invoke-direct {p3, p4}, Ljava/util/ArrayList;-><init>(Ljava/util/Collection;)V

    const/4 p4, 0x0

    invoke-virtual {p0, p1, p4}, Lcom/android/server/pm/ComputerEngine;->canHideApp(ILjava/lang/String;)Z

    move-result p0

    if-nez p0, :cond_0

    return-object p3

    :cond_0
    invoke-static {p2}, Lio/mesalabs/unica/HideAppListUtils;->getApps(Landroid/content/Context;)Ljava/util/Set;

    move-result-object p0

    new-instance p1, Lcom/android/server/pm/ComputerEngine$$ExternalSyntheticLambda0;

    const/4 v0, 0x0

    invoke-direct {p1, p0, v0}, Lcom/android/server/pm/ComputerEngine$$ExternalSyntheticLambda0;-><init>(Ljava/util/Set;I)V

    invoke-interface {p3, p1}, Ljava/util/List;->removeIf(Ljava/util/function/Predicate;)Z

    return-object p3
.end method

.method public recreatePackageList(ILandroid/content/Context;ILjava/util/List;)Ljava/util/List;
    .locals 1

    new-instance p3, Ljava/util/ArrayList;

    invoke-direct {p3, p4}, Ljava/util/ArrayList;-><init>(Ljava/util/Collection;)V

    const/4 p4, 0x0

    invoke-virtual {p0, p1, p4}, Lcom/android/server/pm/ComputerEngine;->canHideApp(ILjava/lang/String;)Z

    move-result p0

    if-nez p0, :cond_0

    return-object p3

    :cond_0
    invoke-static {p2}, Lio/mesalabs/unica/HideAppListUtils;->getApps(Landroid/content/Context;)Ljava/util/Set;

    move-result-object p0

    new-instance p1, Lcom/android/server/pm/ComputerEngine$$ExternalSyntheticLambda0;

    const/4 p2, 0x1

    invoke-direct {p1, p0, p2}, Lcom/android/server/pm/ComputerEngine$$ExternalSyntheticLambda0;-><init>(Ljava/util/Set;I)V

    invoke-interface {p3, p1}, Ljava/util/List;->removeIf(Ljava/util/function/Predicate;)Z

    return-object p3
.end method

.method public final shouldFilterApplicationCustom(Lcom/android/server/pm/pkg/PackageStateInternal;II)Z
    .locals 2

    invoke-static {}, Lcom/android/server/pm/ComputerEngine;->isBootCompleted()Z

    move-result v0

    const/4 v1, 0x0

    if-nez v0, :cond_0

    return v1

    :cond_0
    if-nez p1, :cond_1

    return v1

    :cond_1
    invoke-interface {p1}, Lcom/android/server/pm/pkg/PackageState;->getPackageName()Ljava/lang/String;

    move-result-object p1

    if-nez p1, :cond_2

    return v1

    :cond_2
    invoke-virtual {p0, p2, p1}, Lcom/android/server/pm/ComputerEngine;->isCallerSameApp(ILjava/lang/String;)Z

    move-result v0

    if-nez v0, :cond_4

    invoke-virtual {p0, p2}, Lcom/android/server/pm/ComputerEngine;->isCallerSystem(I)Z

    move-result v0

    if-nez v0, :cond_4

    invoke-virtual {p0, p2, p3}, Lcom/android/server/pm/ComputerEngine;->isCallerHome(II)Z

    move-result p2

    if-eqz p2, :cond_3

    goto :goto_0

    :cond_3
    invoke-static {}, Landroid/os/Binder;->getCallingUid()I

    move-result p2

    invoke-virtual {p0, p2, p1}, Lcom/android/server/pm/ComputerEngine;->canHideApp(ILjava/lang/String;)Z

    move-result p2

    if-eqz p2, :cond_4

    iget-object p0, p0, Lcom/android/server/pm/ComputerEngine;->mContext:Landroid/content/Context;

    invoke-static {p0, p1}, Lio/mesalabs/unica/HideAppListUtils;->shouldHideAppList(Landroid/content/Context;Ljava/lang/String;)Z

    move-result p0

    if-eqz p0, :cond_4

    const/4 p0, 0x1

    return p0

    :cond_4
    :goto_0
    return v1
.end method
"""
        ce.write_text(ct, encoding="utf-8", newline="\n")

    ast = find_smali(srv_dir, "com/android/server/wm/ActivityStarter.smali")
    at = ast.read_text(encoding="utf-8")
    if "canHideApp(ILandroid/content/pm/ActivityInfo;)Z" not in at:
        at = _sub_required(
            r"(:goto_13\s+const-string v11, \"Failure checking voice capabilities\")",
            ":goto_13\n"
            "    if-nez v0, :cond_hma_ast\n\n"
            "    if-eqz v24, :cond_hma_ast\n\n"
            "    iget v11, v9, Lcom/android/server/wm/ActivityStarter$Request;->callingUid:I\n\n"
            "    move-object/from16 v13, v24\n\n"
            "    invoke-virtual {v2, v11, v13}, Lcom/android/server/wm/ActivityStarter;->canHideApp(ILandroid/content/pm/ActivityInfo;)Z\n\n"
            "    move-result v11\n\n"
            "    if-eqz v11, :cond_hma_ast\n\n"
            "    iget-object v11, v2, Lcom/android/server/wm/ActivityStarter;->mService:Lcom/android/server/wm/ActivityTaskManagerService;\n\n"
            "    iget-object v11, v11, Lcom/android/server/wm/ActivityTaskManagerService;->mContext:Landroid/content/Context;\n\n"
            "    iget-object v13, v13, Landroid/content/pm/ActivityInfo;->packageName:Ljava/lang/String;\n\n"
            "    invoke-static {v11, v13}, Lio/mesalabs/unica/HideAppListUtils;->shouldHideAppList(Landroid/content/Context;Ljava/lang/String;)Z\n\n"
            "    move-result v11\n\n"
            "    if-eqz v11, :cond_hma_ast\n\n"
            "    const/16 v0, -0x5c\n\n"
            "    :cond_hma_ast\n"
            '    const-string v11, "Failure checking voice capabilities"',
            at,
            "ActivityStarter executeRequest HMA",
        )
        at += """

.method public final canHideApp(ILandroid/content/pm/ActivityInfo;)Z
    .locals 4

    const-string v0, "sys.boot_completed"

    const/4 v1, 0x0

    invoke-static {v0, v1}, Landroid/os/SystemProperties;->getBoolean(Ljava/lang/String;Z)Z

    move-result v0

    if-nez v0, :cond_0

    return v1

    :cond_0
    iget-object p0, p0, Lcom/android/server/wm/ActivityStarter;->mService:Lcom/android/server/wm/ActivityTaskManagerService;

    iget-object p0, p0, Lcom/android/server/wm/ActivityTaskManagerService;->mContext:Landroid/content/Context;

    if-nez p0, :cond_1

    return v1

    :cond_1
    invoke-virtual {p0}, Landroid/content/Context;->getPackageManager()Landroid/content/pm/PackageManager;

    move-result-object p0

    if-nez p0, :cond_2

    return v1

    :cond_2
    invoke-virtual {p0, p1}, Landroid/content/pm/PackageManager;->getNameForUid(I)Ljava/lang/String;

    move-result-object v0

    invoke-static {v0}, Landroid/text/TextUtils;->isEmpty(Ljava/lang/CharSequence;)Z

    move-result v2

    if-eqz v2, :cond_3

    return v1

    :cond_3
    const-string v2, "com.android.vending"

    invoke-virtual {v0, v2}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z

    move-result v2

    const/4 v3, 0x1

    if-eqz v2, :cond_4

    return v3

    :cond_4
    if-nez p2, :cond_5

    return v1

    :cond_5
    iget-object p2, p2, Landroid/content/pm/ActivityInfo;->packageName:Ljava/lang/String;

    invoke-static {p2}, Landroid/text/TextUtils;->isEmpty(Ljava/lang/CharSequence;)Z

    move-result v2

    if-eqz v2, :cond_6

    return v1

    :cond_6
    invoke-virtual {v0, p2}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z

    move-result v2

    if-eqz v2, :cond_7

    return v1

    :cond_7
    const-string v2, "youtube"

    invoke-virtual {p2, v2}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z

    move-result v2

    if-nez v2, :cond_c

    const-string v2, "microg"

    invoke-virtual {p2, v2}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z

    move-result v2

    if-nez v2, :cond_c

    const-string v2, "revanced"

    invoke-virtual {p2, v2}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z

    move-result v2

    if-nez v2, :cond_c

    const-string v2, "gms"

    invoke-virtual {p2, v2}, Ljava/lang/String;->contains(Ljava/lang/CharSequence;)Z

    move-result p2

    if-eqz p2, :cond_8

    goto :goto_0

    :cond_8
    :try_start_0
    invoke-virtual {p0, v0, v1}, Landroid/content/pm/PackageManager;->getApplicationInfo(Ljava/lang/String;I)Landroid/content/pm/ApplicationInfo;

    move-result-object p2

    iget v0, p2, Landroid/content/pm/ApplicationInfo;->flags:I

    and-int/2addr v0, v3

    if-eq v0, v3, :cond_c

    iget p2, p2, Landroid/content/pm/ApplicationInfo;->flags:I
    :try_end_0
    .catch Ljava/lang/Exception; {:try_start_0 .. :try_end_0} :catch_0

    const/16 v0, 0x80

    and-int/2addr p2, v0

    if-ne p2, v0, :cond_9

    goto :goto_0

    :cond_9
    new-instance p2, Landroid/content/Intent;

    const-string v0, "android.intent.action.MAIN"

    invoke-direct {p2, v0}, Landroid/content/Intent;-><init>(Ljava/lang/String;)V

    const-string v0, "android.intent.category.HOME"

    invoke-virtual {p2, v0}, Landroid/content/Intent;->addCategory(Ljava/lang/String;)Landroid/content/Intent;

    const-string v0, "android.intent.category.DEFAULT"

    invoke-virtual {p2, v0}, Landroid/content/Intent;->addCategory(Ljava/lang/String;)Landroid/content/Intent;

    const/high16 v0, 0x10000

    invoke-virtual {p0, p2, v0}, Landroid/content/pm/PackageManager;->resolveActivity(Landroid/content/Intent;I)Landroid/content/pm/ResolveInfo;

    move-result-object p0

    if-eqz p0, :cond_a

    iget-object p2, p0, Landroid/content/pm/ResolveInfo;->activityInfo:Landroid/content/pm/ActivityInfo;

    if-eqz p2, :cond_a

    iget-object p2, p0, Landroid/content/pm/ResolveInfo;->activityInfo:Landroid/content/pm/ActivityInfo;

    iget-object p2, p2, Landroid/content/pm/ActivityInfo;->applicationInfo:Landroid/content/pm/ApplicationInfo;

    if-eqz p2, :cond_a

    iget-object p0, p0, Landroid/content/pm/ResolveInfo;->activityInfo:Landroid/content/pm/ActivityInfo;

    iget-object p0, p0, Landroid/content/pm/ActivityInfo;->applicationInfo:Landroid/content/pm/ApplicationInfo;

    iget p0, p0, Landroid/content/pm/ApplicationInfo;->uid:I

    if-ne p0, p1, :cond_a

    return v1

    :cond_a
    const/16 p0, 0x3e8

    if-eq p1, p0, :cond_c

    if-eqz p1, :cond_c

    const/16 p0, 0x7d0

    if-ne p1, p0, :cond_b

    goto :goto_0

    :cond_b
    invoke-static {p1}, Landroid/os/Process;->isIsolated(I)Z

    move-result p0

    if-nez p0, :cond_c

    invoke-static {p1}, Landroid/os/Process;->isSdkSandboxUid(I)Z

    move-result p0

    if-nez p0, :cond_c

    return v3

    :catch_0
    :cond_c
    :goto_0
    return v1
.end method
"""
        ast.write_text(at, encoding="utf-8", newline="\n")


def _patch_generated_policy_metadata(fw_dir: Path) -> None:
    """Eagerly initialize all android.app.admin.metadata.*Policies classes.

    AOSP's GeneratedPolicyMetadata expects boot-image-profile-extra pre-init to trigger <clinit>
    on *Policies classes so they call GeneratedPolicyMetadata.addPolicySupplier(...). Because we
    patch framework.jar (bypassing S26U's prebuilt boot-framework.art), any unreferenced grouping
    like CrossDevicePolicies (TASK_CONTINUITY_HANDOFF) would otherwise throw IllegalArgumentException
    in DevicePolicyManagerService.<init>.
    """
    gpm = find_smali(fw_dir, "android/app/admin/metadata/GeneratedPolicyMetadata.smali")
    registrars: list[str] = []
    for p in sorted(fw_dir.glob("smali*/android/app/admin/metadata/*.smali")):
        if p == gpm:
            continue
        ptxt = p.read_text(encoding="utf-8", errors="ignore")
        if "Landroid/app/admin/metadata/GeneratedPolicyMetadata;->addPolicySupplier(" in ptxt:
            parts = p.relative_to(fw_dir).parts[1:]  # strip smali*/
            cls_dot = ".".join(parts)[:-len(".smali")]
            registrars.append(cls_dot)

    if "android.app.admin.metadata.CrossDevicePolicies" not in registrars:
        raise RuntimeError(f"Expected CrossDevicePolicies supplier registrar in {fw_dir}, found: {registrars}")

    txt = gpm.read_text(encoding="utf-8")
    marker = "# Leviathan: bootstrap policy suppliers"
    if marker in txt:
        return

    calls = "\n".join(
        f'    const-string v0, "{cls_dot}"\n\n'
        f"    invoke-static {{v0}}, Ljava/lang/Class;->forName(Ljava/lang/String;)Ljava/lang/Class;\n"
        for cls_dot in sorted(set(registrars))
    )
    txt = _sub_required(
        r"(\.method static constructor blacklist <clinit>\(\)V\n.*?)(\n\s*return-void\n\.end method)",
        rf"\1\n    {marker}\n{calls}\2",
        txt,
        "GeneratedPolicyMetadata.<clinit> policy supplier bootstrap",
        flags=re.DOTALL,
    )
    gpm.write_text(txt, encoding="utf-8", newline="\n")
    print(f"  GeneratedPolicyMetadata: bootstrapped {len(registrars)} policy supplier classes")



def _patch_software_privacy_display(srv_dir: Path) -> None:
    """Emulate Privacy Display & Maximum Privacy Protection in software on M51.

    Hooks PrivacyDisplayController.requestApplyingPDState(IZZ)V so toggling Privacy
    Display or changing its level applies native SurfaceFlinger white-point reduction
    (reduce_bright_colors) and anti-glance desaturation (ColorDisplayManager.setSaturationLevel),
    saving and restoring the user's original Extra Dim values when turned off.
    """
    pdc = find_smali(srv_dir, "com/android/server/wm/PrivacyDisplayController.smali")
    if not pdc:
        print("  [!] Note: PrivacyDisplayController.smali not found; skipping software privacy display")
        return
    st = pdc.read_text(encoding="utf-8")
    if "applySoftwarePrivacyFilter(Landroid/content/Context;ZI)V" in st:
        return

    hook_target = (
        ".method public final requestApplyingPDState(IZZ)V\n"
        "    .registers 6\n"
    )
    if hook_target not in st:
        # Handle apktool `.locals 2` format too
        import re as _re
        m_hdr = _re.search(
            r"\.method public final requestApplyingPDState\(IZZ\)V\s+\.(registers|locals)\s+\d+\n",
            st,
        )
        if not m_hdr:
            raise RuntimeError("requestApplyingPDState(IZZ)V signature not found in PrivacyDisplayController.smali")
        hook_target = m_hdr.group(0)

    call_hook = (
        hook_target
        + "\n"
        + "    iget-object v0, p0, Lcom/android/server/wm/PrivacyDisplayController;->mContext:Landroid/content/Context;\n\n"
        + "    iget v1, p0, Lcom/android/server/wm/PrivacyDisplayController;->mPrivacyDisplayLevel:I\n\n"
        + "    invoke-static {v0, p2, v1}, Lcom/android/server/wm/PrivacyDisplayController;->applySoftwarePrivacyFilter(Landroid/content/Context;ZI)V\n"
    )
    st = st.replace(hook_target, call_hook, 1)

    static_method = """
.method public static applySoftwarePrivacyFilter(Landroid/content/Context;ZI)V
    .registers 9

    if-nez p0, :cond_pd_start

    return-void

    :cond_pd_start
    :try_start_pd
    invoke-virtual {p0}, Landroid/content/Context;->getContentResolver()Landroid/content/ContentResolver;

    move-result-object v0

    const-string/jumbo v1, "leviathan_pd_active"

    const/4 v2, 0x0

    invoke-static {v0, v1, v2}, Landroid/provider/Settings$Secure;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I

    move-result v3

    if-eqz p1, :cond_pd_off

    if-nez v3, :cond_pd_apply

    const-string/jumbo v4, "reduce_bright_colors_activated"

    invoke-static {v0, v4, v2}, Landroid/provider/Settings$Secure;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I

    move-result v4

    const-string/jumbo v5, "leviathan_pd_prev_rbc_on"

    invoke-static {v0, v5, v4}, Landroid/provider/Settings$Secure;->putInt(Landroid/content/ContentResolver;Ljava/lang/String;I)Z

    const-string/jumbo v4, "reduce_bright_colors_level"

    const/16 v5, 0x26

    invoke-static {v0, v4, v5}, Landroid/provider/Settings$Secure;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I

    move-result v4

    const-string/jumbo v5, "leviathan_pd_prev_rbc_lvl"

    invoke-static {v0, v5, v4}, Landroid/provider/Settings$Secure;->putInt(Landroid/content/ContentResolver;Ljava/lang/String;I)Z

    const/4 v4, 0x1

    invoke-static {v0, v1, v4}, Landroid/provider/Settings$Secure;->putInt(Landroid/content/ContentResolver;Ljava/lang/String;I)Z

    :cond_pd_apply
    if-lez p2, :cond_pd_std

    const/16 v3, 0x48

    const/16 v4, 0x26

    goto :cond_pd_set

    :cond_pd_std
    const/16 v3, 0x2d

    const/16 v4, 0x46

    :cond_pd_set
    const-string/jumbo v5, "reduce_bright_colors_level"

    invoke-static {v0, v5, v3}, Landroid/provider/Settings$Secure;->putInt(Landroid/content/ContentResolver;Ljava/lang/String;I)Z

    const-string/jumbo v5, "reduce_bright_colors_activated"

    const/4 v1, 0x1

    invoke-static {v0, v5, v1}, Landroid/provider/Settings$Secure;->putInt(Landroid/content/ContentResolver;Ljava/lang/String;I)Z

    const-class v5, Landroid/hardware/display/ColorDisplayManager;

    invoke-virtual {p0, v5}, Landroid/content/Context;->getSystemService(Ljava/lang/Class;)Ljava/lang/Object;

    move-result-object v5

    check-cast v5, Landroid/hardware/display/ColorDisplayManager;

    if-eqz v5, :cond_pd_done

    invoke-virtual {v5, v4}, Landroid/hardware/display/ColorDisplayManager;->setSaturationLevel(I)Z

    goto :cond_pd_done

    :cond_pd_off
    if-nez v3, :cond_pd_restore

    return-void

    :cond_pd_restore
    invoke-static {v0, v1, v2}, Landroid/provider/Settings$Secure;->putInt(Landroid/content/ContentResolver;Ljava/lang/String;I)Z

    const-string/jumbo v4, "leviathan_pd_prev_rbc_on"

    invoke-static {v0, v4, v2}, Landroid/provider/Settings$Secure;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I

    move-result v4

    const-string/jumbo v5, "leviathan_pd_prev_rbc_lvl"

    const/16 v1, 0x26

    invoke-static {v0, v5, v1}, Landroid/provider/Settings$Secure;->getInt(Landroid/content/ContentResolver;Ljava/lang/String;I)I

    move-result v5

    const-string/jumbo v1, "reduce_bright_colors_level"

    invoke-static {v0, v1, v5}, Landroid/provider/Settings$Secure;->putInt(Landroid/content/ContentResolver;Ljava/lang/String;I)Z

    const-string/jumbo v1, "reduce_bright_colors_activated"

    invoke-static {v0, v1, v4}, Landroid/provider/Settings$Secure;->putInt(Landroid/content/ContentResolver;Ljava/lang/String;I)Z

    const-class v5, Landroid/hardware/display/ColorDisplayManager;

    invoke-virtual {p0, v5}, Landroid/content/Context;->getSystemService(Ljava/lang/Class;)Ljava/lang/Object;

    move-result-object v5

    check-cast v5, Landroid/hardware/display/ColorDisplayManager;

    if-eqz v5, :cond_pd_done

    const/16 v4, 0x64

    invoke-virtual {v5, v4}, Landroid/hardware/display/ColorDisplayManager;->setSaturationLevel(I)Z
    :try_end_pd
    .catch Ljava/lang/Throwable; {:try_start_pd .. :try_end_pd} :catch_pd

    :cond_pd_done
    :catch_pd
    return-void
.end method
"""
    st = st.rstrip() + "\n" + static_method
    pdc.write_text(st, encoding="utf-8", newline="\n")
    print("  [+] Hooked PrivacyDisplayController for software Privacy Display (white-point + anti-glance saturation)")

def patch_framework(fw_dir: Path) -> None:
    print("Patching framework.jar smali...")
    from smali_utils import next_smali_dir
    _install_payloads(fw_dir, "framework")
    _patch_generated_policy_metadata(fw_dir)
    _patch_icd_attest_specs(fw_dir)
    # Prevent classes*.dex 65536 method-ID overflow when adding hooks in smali/ and smali_classes4/
    overflow_dir = next_smali_dir(fw_dir)
    for src_glob in (
        "smali/android/app/ApplicationPackageManager*.smali",
        "smali_classes4/android/security/KeyStore2*.smali",
        "smali_classes4/android/security/keystore2/KeymasterUtils*.smali",
        "smali_classes4/android/system/keystore2/IKeystore*Proxy.smali",
    ):
        for p in sorted(fw_dir.glob(src_glob)):
            rel_sub = p.relative_to(fw_dir / p.relative_to(fw_dir).parts[0])
            dest = overflow_dir / rel_sub
            dest.parent.mkdir(parents=True, exist_ok=True)
            p.rename(dest)

    # 1. Neutralize SystemServiceRegistry "iccc"
    for ssr in find_smali_glob(fw_dir, "android/app/SystemServiceRegistry$*.smali"):
        txt = ssr.read_text(encoding="utf-8")
        if '"iccc"' in txt and "IIntegrityControlCheckCenter" in txt:
            body = (
                "    .locals 1\n\n"
                '    const-string p0, "iccc"\n\n'
                '    const-string p1, "IIntegrityControlCheckCenter is disabled"\n\n'
                "    invoke-static {p0, p1}, Landroid/util/Log;->d(Ljava/lang/String;Ljava/lang/String;)I\n\n"
                "    const/4 p0, 0x0\n\n"
                "    return-object p0"
            )
            txt, ok = replace_method_body(txt, "createService(Landroid/app/ContextImpl;)Ljava/lang/Object;", body, allow_missing=True)
            if ok:
                ssr.write_text(txt, encoding="utf-8", newline="\n")

    # 2. Restore LockPatternUtils.getLockoutAttemptDeadline(I)J & LockPatternChecker$1 compat
    lpu = find_smali(fw_dir, "com/android/internal/widget/LockPatternUtils.smali")
    lt = lpu.read_text(encoding="utf-8")
    if "getLockoutAttemptDeadline(I)J" not in lt:
        lt += """

.method public blacklist getLockoutAttemptDeadline(I)J
    .locals 2

    invoke-virtual {p0, p1}, Lcom/android/internal/widget/LockPatternUtils;->getLockoutEndTime(I)Ljava/time/Duration;

    move-result-object v0

    if-eqz v0, :cond_0

    invoke-virtual {v0}, Ljava/time/Duration;->isZero()Z

    move-result v1

    if-nez v1, :cond_0

    invoke-virtual {v0}, Ljava/time/Duration;->toMillis()J

    move-result-wide v0

    return-wide v0

    :cond_0
    const-wide/16 v0, 0x0

    return-wide v0
.end method
"""
        lpu.write_text(lt, encoding="utf-8", newline="\n")

    lpc1 = find_smali(fw_dir, "com/android/internal/widget/LockPatternChecker$1.smali")
    pt = lpc1.read_text(encoding="utf-8")
    if "AbstractMethodError" not in pt:
        pt = _sub_required(
            r"(\.method protected blacklist onPostExecute\(Lcom/android/internal/widget/VerifyCredentialResponse;\)V\n\s+\.locals )\d+((?:\n\s+\.line \d+)?\n\s+iget-object v0, p0, Lcom/android/internal/widget/LockPatternChecker\$1;->val\$callback:Lcom/android/internal/widget/LockPatternChecker\$OnVerifyCallback;\s+)"
            r"(invoke-interface \{v0, p1\}, Lcom/android/internal/widget/LockPatternChecker\$OnVerifyCallback;->onVerified\(Lcom/android/internal/widget/VerifyCredentialResponse;\)V)",
            r"\g<1>6\2:try_start_0\n    \3\n    :try_end_0\n    .catch Ljava/lang/AbstractMethodError; {:try_start_0 .. :try_end_0} :catch_0\n\n    goto :goto_0\n\n    :catch_0\n    :try_start_1\n    invoke-virtual {v0}, Ljava/lang/Object;->getClass()Ljava/lang/Class;\n\n    move-result-object v1\n\n    const-string/jumbo v2, " + '"onVerified"' + r"\n\n    const/4 v3, 0x2\n\n    new-array v3, v3, [Ljava/lang/Class;\n\n    const-class v4, Lcom/android/internal/widget/VerifyCredentialResponse;\n\n    const/4 v5, 0x0\n\n    aput-object v4, v3, v5\n\n    sget-object v4, Ljava/lang/Integer;->TYPE:Ljava/lang/Class;\n\n    const/4 v5, 0x1\n\n    aput-object v4, v3, v5\n\n    invoke-virtual {v1, v2, v3}, Ljava/lang/Class;->getMethod(Ljava/lang/String;[Ljava/lang/Class;)Ljava/lang/reflect/Method;\n\n    move-result-object v1\n\n    invoke-virtual {v1, v5}, Ljava/lang/reflect/Method;->setAccessible(Z)V\n\n    const/4 v2, 0x2\n\n    new-array v2, v2, [Ljava/lang/Object;\n\n    const/4 v3, 0x0\n\n    aput-object p1, v2, v3\n\n    invoke-static {v3}, Ljava/lang/Integer;->valueOf(I)Ljava/lang/Integer;\n\n    move-result-object v3\n\n    aput-object v3, v2, v5\n\n    invoke-virtual {v1, v0, v2}, Ljava/lang/reflect/Method;->invoke(Ljava/lang/Object;[Ljava/lang/Object;)Ljava/lang/Object;\n    :try_end_1\n    .catch Ljava/lang/Throwable; {:try_start_1 .. :try_end_1} :catch_1\n\n    :catch_1\n    :goto_0",
            pt,
            "LockPatternChecker$1 OnVerifyCallback compat",
        )
        lpc1.write_text(pt, encoding="utf-8", newline="\n")

    # 3. Side-mounted Fingerprint in framework.jar
    # (S26U Beta 2 HidlFingerprintSensorConfig already maps semGetSensorPosition()==4 -> sensorType=4)
    fpm = find_smali(fw_dir, "android/hardware/fingerprint/FingerprintManager.smali")
    ft = patch_method_return_const(fpm.read_text(encoding="utf-8"), "semGetSensorPosition()I", "0x4")
    fpm.write_text(ft, encoding="utf-8", newline="\n")

    for spf in find_smali_glob(fw_dir, "com/samsung/android/bio/fingerprint/SemFingerprintManager*.smali"):
        st = spf.read_text(encoding="utf-8")
        changed = False
        if "google_touch_display_ultrasonic" in st:
            st = st.replace("google_touch_display_ultrasonic", "google_touch_side,settings=3,navi=1")
            changed = True
        if "getSensorType()I" in st:
            st = patch_method_return_const(st, "getSensorType()I", "0x1")
            changed = True
        if changed:
            spf.write_text(st, encoding="utf-8", newline="\n")

    inp = find_smali(fw_dir, "com/samsung/android/rune/InputRune.smali")
    it = inp.read_text(encoding="utf-8")
    it = it.replace(".field public static final blacklist PWM_FINGERPRINT_ON_DISPLAY:Z = true", ".field public static final blacklist PWM_FINGERPRINT_ON_DISPLAY:Z = false")
    it = _sub_required(
        r"sput-boolean\s+(v\d+),\s+Lcom/samsung/android/rune/InputRune;->PWM_FINGERPRINT_SIDE_TOUCH:Z",
        r"const/4 \1, 0x1\n\n    sput-boolean \1, Lcom/samsung/android/rune/InputRune;->PWM_FINGERPRINT_SIDE_TOUCH:Z",
        it,
        "InputRune PWM_FINGERPRINT_SIDE_TOUCH",
    )
    inp.write_text(it, encoding="utf-8", newline="\n")

    # 4. CoreRune real hardware device/model properties
    cr = find_smali(fw_dir, "com/samsung/android/rune/CoreRune.smali")
    ct = cr.read_text(encoding="utf-8")
    ct = ct.replace('"ro.product.model"', '"ro.product.vendor.model"').replace('"ro.product.device"', '"ro.product.vendor.device"')
    cr.write_text(ct, encoding="utf-8", newline="\n")

    # 5. Un-final Build fields for PIF / SamsungPropsHooks runtime spoofing on ART 17
    bld = find_smali(fw_dir, "android/os/Build.smali")
    bt = bld.read_text(encoding="utf-8")
    for fld in ["BRAND", "DEVICE", "FINGERPRINT", "ID", "MANUFACTURER", "MODEL", "PRODUCT", "TAGS", "TYPE"]:
        bt = re.sub(rf"^(\.field public static )final (.*?\b{fld}:)", r"\1\2", bt, flags=re.MULTILINE)
    bld.write_text(bt, encoding="utf-8", newline="\n")

    bldv = find_smali(fw_dir, "android/os/Build$VERSION.smali")
    bvt = bldv.read_text(encoding="utf-8")
    for fld in ["DEVICE_INITIAL_SDK_INT", "INCREMENTAL", "RELEASE", "SECURITY_PATCH", "SEM_FIRST_SDK_INT"]:
        bvt = re.sub(rf"^(\.field public static )final (.*?\b{fld}:)", r"\1\2", bvt, flags=re.MULTILINE)
    bldv.write_text(bvt, encoding="utf-8", newline="\n")

    # 6. Instrumentation hooks (PIF + SamsungPropsHooks)
    inst = find_smali(fw_dir, "android/app/Instrumentation.smali")
    itxt = inst.read_text(encoding="utf-8")
    # 3-arg newApplication
    if "PlayIntegrityHooks;->setProps" not in itxt:
        itxt = _sub_required(
            r"(invoke-virtual \{p0, p3\}, Landroid/app/Application;->attach\(Landroid/content/Context;\)V\s+return-object p0)",
            "invoke-virtual {p0, p3}, Landroid/app/Application;->attach(Landroid/content/Context;)V\n\n"
            "    invoke-static {p3}, Lio/mesalabs/unica/KnoxPatchHooks;->init(Landroid/content/Context;)V\n\n"
            "    invoke-static {p3}, Lio/mesalabs/unica/SamsungPropsHooks;->init(Landroid/content/Context;)V\n\n"
            "    invoke-static {p3}, Lio/mesalabs/unica/PlayIntegrityHooks;->setProps(Landroid/content/Context;)V\n\n"
            "    return-object p0",
            itxt,
            "Instrumentation newApplication(3-arg)",
        )
        # 2-arg newApplication
        itxt = _sub_required(
            r"(invoke-virtual \{p0, p1\}, Landroid/app/Application;->attach\(Landroid/content/Context;\)V\s+return-object p0)",
            "invoke-virtual {p0, p1}, Landroid/app/Application;->attach(Landroid/content/Context;)V\n\n"
            "    invoke-static {p1}, Lio/mesalabs/unica/KnoxPatchHooks;->init(Landroid/content/Context;)V\n\n"
            "    invoke-static {p1}, Lio/mesalabs/unica/SamsungPropsHooks;->init(Landroid/content/Context;)V\n\n"
            "    invoke-static {p1}, Lio/mesalabs/unica/PlayIntegrityHooks;->setProps(Landroid/content/Context;)V\n\n"
            "    return-object p0",
            itxt,
            "Instrumentation newApplication(2-arg)",
        )
        inst.write_text(itxt, encoding="utf-8", newline="\n")

    # 7. KnoxPatchHooks + SamsungPropsHooks on SystemProperties / SemSystemProperties
    sysp = find_smali(fw_dir, "android/os/SystemProperties.smali")
    stxt = sysp.read_text(encoding="utf-8")
    if "KnoxPatchHooks;->onSystemPropertiesGet" not in stxt:
        stxt = _sub_required(
            r"(\.method public static (?:whitelist|blacklist) get\(Ljava/lang/String;\)Ljava/lang/String;\n\s+\.locals )0(\n)",
            r'\g<1>1\2    invoke-static {p0}, Lio/mesalabs/unica/KnoxPatchHooks;->onSystemPropertiesGet(Ljava/lang/String;)Ljava/lang/String;\n\n    move-result-object v0\n\n    if-eqz v0, :cond_kph0\n\n    return-object v0\n\n    :cond_kph0\n',
            stxt,
            "SystemProperties.get(1)",
        )
        stxt = _sub_required(
            r"(\.method public static (?:whitelist|blacklist) get\(Ljava/lang/String;Ljava/lang/String;\)Ljava/lang/String;\n\s+\.locals )0(\n)",
            r'\g<1>1\2    invoke-static {p0}, Lio/mesalabs/unica/KnoxPatchHooks;->onSystemPropertiesGet(Ljava/lang/String;)Ljava/lang/String;\n\n    move-result-object v0\n\n    if-eqz v0, :cond_kph1\n\n    return-object v0\n\n    :cond_kph1\n',
            stxt,
            "SystemProperties.get(2)",
        )
        sysp.write_text(stxt, encoding="utf-8", newline="\n")

    semp = find_smali(fw_dir, "android/os/SemSystemProperties.smali")
    spt = semp.read_text(encoding="utf-8")
    if "SamsungPropsHooks;->onSystemPropertiesGet" not in spt:
        spt = _sub_required(
            r"(\.method public static whitelist get\(Ljava/lang/String;\)Ljava/lang/String;\n\s+\.locals )0(\n)",
            r'\g<1>1\2    invoke-static {p0}, Lio/mesalabs/unica/SamsungPropsHooks;->onSystemPropertiesGet(Ljava/lang/String;)Ljava/lang/String;\n\n    move-result-object v0\n\n    if-eqz v0, :cond_sph0\n\n    return-object v0\n\n    :cond_sph0\n',
            spt,
            "SemSystemProperties.get(1)",
        )
        semp.write_text(spt, encoding="utf-8", newline="\n")

    # 8. FloatingFeatureHooks on SemFloatingFeature
    sff = find_smali(fw_dir, "com/samsung/android/feature/SemFloatingFeature.smali")
    fft = sff.read_text(encoding="utf-8")
    if "FloatingFeatureHooks;->onGetBoolean" not in fft:
        for sig, hk, ret_type, unpack in [
            ("getBoolean(Ljava/lang/String;)Z", "onGetBoolean(Ljava/lang/String;)Ljava/lang/Boolean;", "v1", "invoke-virtual {v1}, Ljava/lang/Boolean;->booleanValue()Z\n\n    move-result p0\n\n    return p0"),
            ("getInt(Ljava/lang/String;)I", "onGetInt(Ljava/lang/String;)Ljava/lang/Integer;", "v1", "invoke-virtual {v1}, Ljava/lang/Integer;->intValue()I\n\n    move-result p0\n\n    return p0"),
            ("getString(Ljava/lang/String;)Ljava/lang/String;", "onGetString(Ljava/lang/String;)Ljava/lang/String;", "v1", "return-object v1"),
        ]:
            lbl = f":cond_ffh_{sig[:4]}"
            fft = _sub_required(
                rf"(\.method public whitelist {re.escape(sig)}\n\s+\.locals )1(\n.*?\n\s+)(iget-object p0, p0, Lcom/samsung/android/feature/SemFloatingFeature;->mFeatureList:Ljava/util/Hashtable;)",
                rf"\g<1>2\2invoke-static {{p1}}, Lio/mesalabs/unica/FloatingFeatureHooks;->{hk}\n\n    move-result-object {ret_type}\n\n    if-eqz {ret_type}, {lbl}\n\n    {unpack}\n\n    {lbl}\n    \3",
                fft,
                f"SemFloatingFeature.{sig}",
                flags=re.DOTALL,
            )
        sff.write_text(fft, encoding="utf-8", newline="\n")

    # 9. Unlimited Google Photos + HideDeveloperStatusUtils + PlayIntegrity KeyStore hook
    apm = find_smali(fw_dir, "android/app/ApplicationPackageManager.smali")
    apmt = apm.read_text(encoding="utf-8")
    if "FEATURES_NEXUS" not in apmt:
        if "# static fields\n" in apmt:
            apmt = apmt.replace(
                "# static fields\n",
                "# static fields\n.field private static final blacklist FEATURES_NEXUS:[Ljava/lang/String;\n\n",
                1,
            )
        else:
            apmt = _sub_required(
                r"(\n# (?:instance fields|direct methods|virtual methods)\n)",
                "\n# static fields\n.field private static final blacklist FEATURES_NEXUS:[Ljava/lang/String;\n\n\\1",
                apmt,
                "ApplicationPackageManager static field FEATURES_NEXUS",
            )
        if ".field private static final blacklist FEATURES_NEXUS:[Ljava/lang/String;" not in apmt:
            raise RuntimeError("Failed to inject FEATURES_NEXUS field in ApplicationPackageManager.smali")
        apmt = _sub_required(
            r"(\.method static constructor blacklist <clinit>\(\)V\n\s+\.locals \d+\n)",
            r'\1    const-string v0, "com.google.android.feature.GOOGLE_BUILD"\n\n'
            r'    const-string v1, "com.google.android.feature.GOOGLE_EXPERIENCE"\n\n'
            r'    const-string v2, "com.google.android.apps.photos.NEXUS_PRELOAD"\n\n'
            r'    const-string v3, "com.google.android.apps.photos.nexus_preload"\n\n'
            r'    const-string v4, "com.google.android.feature.PIXEL_EXPERIENCE"\n\n'
            r'    filled-new-array {v2, v3, v4, v0, v1}, [Ljava/lang/String;\n\n'
            r'    move-result-object v0\n\n'
            r'    sput-object v0, Landroid/app/ApplicationPackageManager;->FEATURES_NEXUS:[Ljava/lang/String;\n\n',
            apmt,
            "ApplicationPackageManager FEATURES_NEXUS clinit",
        )
        apmt = _sub_required(
            r"(\.method public whitelist hasSystemFeature\(Ljava/lang/String;I\)Z\n\s+\.locals )(\d+)(\n(?:\s+\.line \d+\n)?\s+)(invoke-static \{\}, Lcom/android/internal/hidden_from_bootclasspath/com/android/internal/camera/flags/Flags;->removeSingleCameraCompatTreatment\(\)Z)",
            r'\g<1>3\3invoke-static {}, Landroid/app/ActivityThread;->currentPackageName()Ljava/lang/String;\n\n'
            r'    move-result-object v0\n\n'
            r'    if-eqz v0, :cond_gp0\n\n'
            r'    const-string/jumbo v1, "persist.sys.unica.gphotos"\n\n'
            r'    const/4 v2, 0x1\n\n'
            r'    invoke-static {v1, v2}, Landroid/os/SemSystemProperties;->getBoolean(Ljava/lang/String;Z)Z\n\n'
            r'    move-result v1\n\n'
            r'    if-eqz v1, :cond_gp0\n\n'
            r'    const-string v1, "com.google.android.apps.photos"\n\n'
            r'    invoke-virtual {v0, v1}, Ljava/lang/Object;->equals(Ljava/lang/Object;)Z\n\n'
            r'    move-result v0\n\n'
            r'    if-eqz v0, :cond_gp0\n\n'
            r'    sget-object v0, Landroid/app/ApplicationPackageManager;->FEATURES_NEXUS:[Ljava/lang/String;\n\n'
            r'    invoke-static {v0}, Ljava/util/Arrays;->asList([Ljava/lang/Object;)Ljava/util/List;\n\n'
            r'    move-result-object v0\n\n'
            r'    invoke-interface {v0, p1}, Ljava/util/List;->contains(Ljava/lang/Object;)Z\n\n'
            r'    move-result v0\n\n'
            r'    if-eqz v0, :cond_gp0\n\n'
            r'    return v2\n\n'
            r'    :cond_gp0\n    \4',
            apmt,
            "ApplicationPackageManager hasSystemFeature GPhotos",
        )
        apm.write_text(apmt, encoding="utf-8", newline="\n")

    sg = find_smali(fw_dir, "android/provider/Settings$Global.smali")
    sgt = sg.read_text(encoding="utf-8")
    if "HideDeveloperStatusUtils" not in sgt:
        sgt = replace_in_method(
            sgt,
            "getStringForUser(Landroid/content/ContentResolver;Ljava/lang/String;I)Ljava/lang/String;",
            r"(:cond_1\s+sget-object v0, Landroid/provider/Settings\$Global;->sNameValueCache:Landroid/provider/Settings\$NameValueCache;)",
            ":cond_1\n"
            "    invoke-virtual {p0}, Landroid/content/ContentResolver;->getPackageName()Ljava/lang/String;\n\n"
            "    move-result-object v0\n\n"
            "    invoke-static {p0, v0, p1}, Lio/mesalabs/unica/HideDeveloperStatusUtils;->shouldHideDevStatus(Landroid/content/ContentResolver;Ljava/lang/String;Ljava/lang/String;)Z\n\n"
            "    move-result v0\n\n"
            "    if-eqz v0, :cond_hd0\n\n"
            '    const-string p0, "0"\n\n'
            "    return-object p0\n\n"
            "    :cond_hd0\n"
            "    sget-object v0, Landroid/provider/Settings$Global;->sNameValueCache:Landroid/provider/Settings$NameValueCache;",
            "Settings$Global HideDeveloperStatusUtils",
        )
        sg.write_text(sgt, encoding="utf-8", newline="\n")

    akss = find_smali(fw_dir, "android/security/keystore2/AndroidKeyStoreSpi.smali")
    akt = akss.read_text(encoding="utf-8")
    if "PlayIntegrityHooks;->onEngineGetCertificateChain" not in akt:
        akt = _sub_required(
            r"(\.method public whitelist test-api engineGetCertificateChain\(Ljava/lang/String;\)\[Ljava/security/cert/Certificate;\n\s+\.locals \d+\n)",
            r"\1\n    invoke-static {}, Lio/mesalabs/unica/PlayIntegrityHooks;->onEngineGetCertificateChain()V\n",
            akt,
            "AndroidKeyStoreSpi onEngineGetCertificateChain",
        )
        akss.write_text(akt, encoding="utf-8", newline="\n")

    # 10. KeyboxImitationHooks + Disable MGF digest param omit (KeymasterUtils)
    ks2 = find_smali(fw_dir, "android/security/KeyStore2.smali")
    k2t = ks2.read_text(encoding="utf-8")
    if "KeyboxImitationHooks;->setSecurityLevel" not in k2t:
        k2t = _sub_required(
            r"(\.method static synthetic blacklist lambda\$getSecurityLevel\$0\(ILandroid/system/keystore2/IKeystoreService;\)Landroid/security/KeyStoreSecurityLevel;\n\s+\.locals )1(\n.*?new-instance v0, Landroid/security/KeyStoreSecurityLevel;\s+.*?invoke-interface \{p1, p0\}, Landroid/system/keystore2/IKeystoreService;->getSecurityLevel\(I\)Landroid/system/keystore2/IKeystoreSecurityLevel;\s+)move-result-object p0\s+invoke-direct \{v0, p0\}, Landroid/security/KeyStoreSecurityLevel;-><init>\(Landroid/system/keystore2/IKeystoreSecurityLevel;\)V",
            r"\g<1>2\2move-result-object v1\n\n    invoke-direct {v0, v1}, Landroid/security/KeyStoreSecurityLevel;-><init>(Landroid/system/keystore2/IKeystoreSecurityLevel;)V\n\n    invoke-static {v1, p0}, Lio/mesalabs/unica/KeyboxImitationHooks;->setSecurityLevel(Landroid/system/keystore2/IKeystoreSecurityLevel;I)V",
            k2t,
            "KeyStore2 lambda$getSecurityLevel$0",
            flags=re.DOTALL,
        )
        ks2.write_text(k2t, encoding="utf-8", newline="\n")

    ksl = find_smali(fw_dir, "android/system/keystore2/IKeystoreSecurityLevel$Stub$Proxy.smali")
    kslt = ksl.read_text(encoding="utf-8")
    if "KeyboxImitationHooks" not in kslt:
        for sig, hook_call, lbl in [
            (
                "createOperation(Landroid/system/keystore2/KeyDescriptor;[Landroid/hardware/security/keymint/KeyParameter;Z)Landroid/system/keystore2/CreateOperationResponse;",
                "invoke-static {p1, p2}, Lio/mesalabs/unica/KeyboxImitationHooks;->onCreateOperation(Landroid/system/keystore2/KeyDescriptor;[Landroid/hardware/security/keymint/KeyParameter;)Landroid/system/keystore2/CreateOperationResponse;\n\n    move-result-object v0\n\n    if-eqz v0, :cond_kb_op\n\n    return-object v0\n\n    :cond_kb_op",
                "KSL createOperation",
            ),
            (
                "deleteKey(Landroid/system/keystore2/KeyDescriptor;)V",
                "invoke-static {p1}, Lio/mesalabs/unica/KeyboxImitationHooks;->onDeleteKey(Landroid/system/keystore2/KeyDescriptor;)Z\n\n    move-result v0\n\n    if-eqz v0, :cond_kb_del\n\n    return-void\n\n    :cond_kb_del",
                "KSL deleteKey",
            ),
            (
                "generateKey(Landroid/system/keystore2/KeyDescriptor;Landroid/system/keystore2/KeyDescriptor;[Landroid/hardware/security/keymint/KeyParameter;I[B)Landroid/system/keystore2/KeyMetadata;",
                "invoke-static {p1, p2, p3}, Lio/mesalabs/unica/KeyboxImitationHooks;->onGenerateKey(Landroid/system/keystore2/KeyDescriptor;Landroid/system/keystore2/KeyDescriptor;[Landroid/hardware/security/keymint/KeyParameter;)Landroid/system/keystore2/KeyMetadata;\n\n    move-result-object v0\n\n    if-eqz v0, :cond_kb_gen\n\n    return-object v0\n\n    :cond_kb_gen",
                "KSL generateKey",
            ),
            (
                "importKey(Landroid/system/keystore2/KeyDescriptor;Landroid/system/keystore2/KeyDescriptor;[Landroid/hardware/security/keymint/KeyParameter;I[B)Landroid/system/keystore2/KeyMetadata;",
                "invoke-static {p1, p3, p5}, Lio/mesalabs/unica/KeyboxImitationHooks;->onImportKey(Landroid/system/keystore2/KeyDescriptor;[Landroid/hardware/security/keymint/KeyParameter;[B)Landroid/system/keystore2/KeyMetadata;\n\n    move-result-object v0\n\n    if-eqz v0, :cond_kb_imp\n\n    return-object v0\n\n    :cond_kb_imp",
                "KSL importKey",
            ),
        ]:
            kslt = _sub_required(
                rf"(\.method public blacklist {re.escape(sig)}\n\s+\.locals \d+\n.*?)(invoke-virtual \{{p0\}}, Landroid/system/keystore2/IKeystoreSecurityLevel\$Stub\$Proxy;->asBinder\(\)Landroid/os/IBinder;)",
                rf"\1{hook_call}\n\n    \2",
                kslt,
                lbl,
                flags=re.DOTALL,
            )
        ksl.write_text(kslt, encoding="utf-8", newline="\n")

    kss = find_smali(fw_dir, "android/system/keystore2/IKeystoreService$Stub$Proxy.smali")
    ksst = kss.read_text(encoding="utf-8")
    if "KeyboxImitationHooks" not in ksst:
        for sig, hook_call, lbl in [
            (
                "deleteKey(Landroid/system/keystore2/KeyDescriptor;)V",
                "invoke-static {p1}, Lio/mesalabs/unica/KeyboxImitationHooks;->onDeleteKey(Landroid/system/keystore2/KeyDescriptor;)Z\n\n    move-result v0\n\n    if-eqz v0, :cond_kb_sdel\n\n    return-void\n\n    :cond_kb_sdel",
                "KSS deleteKey",
            ),
            (
                "getKeyEntry(Landroid/system/keystore2/KeyDescriptor;)Landroid/system/keystore2/KeyEntryResponse;",
                "invoke-static {p1}, Lio/mesalabs/unica/KeyboxImitationHooks;->onGetKeyEntry(Landroid/system/keystore2/KeyDescriptor;)Landroid/system/keystore2/KeyEntryResponse;\n\n    move-result-object v0\n\n    if-eqz v0, :cond_kb_sget\n\n    return-object v0\n\n    :cond_kb_sget",
                "KSS getKeyEntry",
            ),
            (
                "getNumberOfEntries(IJ)I",
                "invoke-static {p1}, Lio/mesalabs/unica/KeyboxImitationHooks;->onGetNumberOfEntries(I)Ljava/lang/Integer;\n\n    move-result-object v0\n\n    if-eqz v0, :cond_kb_snum\n\n    invoke-virtual {v0}, Ljava/lang/Integer;->intValue()I\n\n    move-result v0\n\n    return v0\n\n    :cond_kb_snum",
                "KSS getNumberOfEntries",
            ),
            (
                "grant(Landroid/system/keystore2/KeyDescriptor;II)Landroid/system/keystore2/KeyDescriptor;",
                "invoke-static {p1, p2, p3}, Lio/mesalabs/unica/KeyboxImitationHooks;->onGrant(Landroid/system/keystore2/KeyDescriptor;II)Landroid/system/keystore2/KeyDescriptor;\n\n    move-result-object v0\n\n    if-eqz v0, :cond_kb_sgr\n\n    return-object v0\n\n    :cond_kb_sgr",
                "KSS grant",
            ),
            (
                "listEntries(IJ)[Landroid/system/keystore2/KeyDescriptor;",
                "invoke-static {p1}, Lio/mesalabs/unica/KeyboxImitationHooks;->onListEntries(I)[Landroid/system/keystore2/KeyDescriptor;\n\n    move-result-object v0\n\n    if-eqz v0, :cond_kb_slst\n\n    return-object v0\n\n    :cond_kb_slst",
                "KSS listEntries",
            ),
            (
                "listEntriesBatched(IJLjava/lang/String;)[Landroid/system/keystore2/KeyDescriptor;",
                "invoke-static {p1, p4}, Lio/mesalabs/unica/KeyboxImitationHooks;->onListEntriesBatched(ILjava/lang/String;)[Landroid/system/keystore2/KeyDescriptor;\n\n    move-result-object v0\n\n    if-eqz v0, :cond_kb_slstb\n\n    return-object v0\n\n    :cond_kb_slstb",
                "KSS listEntriesBatched",
            ),
            (
                "ungrant(Landroid/system/keystore2/KeyDescriptor;I)V",
                "invoke-static {p1, p2}, Lio/mesalabs/unica/KeyboxImitationHooks;->onUngrant(Landroid/system/keystore2/KeyDescriptor;I)Z\n\n    move-result v0\n\n    if-eqz v0, :cond_kb_sugr\n\n    return-void\n\n    :cond_kb_sugr",
                "KSS ungrant",
            ),
            (
                "updateSubcomponent(Landroid/system/keystore2/KeyDescriptor;[B[B)V",
                "invoke-static {p1, p2, p3}, Lio/mesalabs/unica/KeyboxImitationHooks;->onUpdateSubcomponent(Landroid/system/keystore2/KeyDescriptor;[B[B)Z\n\n    move-result v0\n\n    if-eqz v0, :cond_kb_supd\n\n    return-void\n\n    :cond_kb_supd",
                "KSS updateSubcomponent",
            ),
        ]:
            ksst = _sub_required(
                rf"(\.method public blacklist {re.escape(sig)}\n\s+\.locals \d+\n.*?)(invoke-virtual \{{p0\}}, Landroid/system/keystore2/IKeystoreService\$Stub\$Proxy;->asBinder\(\)Landroid/os/IBinder;)",
                rf"\1{hook_call}\n\n    \2",
                ksst,
                lbl,
                flags=re.DOTALL,
            )
        kss.write_text(ksst, encoding="utf-8", newline="\n")

    ecm = find_smali(fw_dir, "com/android/internal/org/bouncycastle/jcajce/provider/asymmetric/EC$Mappings.smali")
    ec_body = (
        "    .locals 2\n\n"
        '    const-string v0, "KeyPairGenerator.EC"\n\n'
        '    const-string v1, "com.android.internal.org.bouncycastle.jcajce.provider.asymmetric.ec.KeyPairGeneratorSpi$EC"\n\n'
        "    invoke-interface {p1, v0, v1}, Lcom/android/internal/org/bouncycastle/jcajce/provider/config/ConfigurableProvider;->addAlgorithm(Ljava/lang/String;Ljava/lang/String;)V\n\n"
        '    const-string v0, "KeyPairGenerator.ECDSA"\n\n'
        '    const-string v1, "com.android.internal.org.bouncycastle.jcajce.provider.asymmetric.ec.KeyPairGeneratorSpi$ECDSA"\n\n'
        "    invoke-interface {p1, v0, v1}, Lcom/android/internal/org/bouncycastle/jcajce/provider/config/ConfigurableProvider;->addAlgorithm(Ljava/lang/String;Ljava/lang/String;)V\n\n"
        "    return-void"
    )
    ecm.write_text(replace_method_body(ecm.read_text(encoding="utf-8"), "configure(Lcom/android/internal/org/bouncycastle/jcajce/provider/config/ConfigurableProvider;)V", ec_body)[0], encoding="utf-8", newline="\n")

    kmu = find_smali(fw_dir, "android/security/keystore2/KeymasterUtils.smali")
    kmut = kmu.read_text(encoding="utf-8")
    if "persist.sys.unica.keybox" not in kmut:
        kmut = _sub_required(
            r"(\.method public static blacklist isKeyMintDevice\(I\)Z\n\s+\.locals \d+\n\s+)(const/16 v0, 0x64)",
            r'\1const-string v0, "persist.sys.unica.keybox"\n\n'
            r"    const/4 v1, 0x0\n\n"
            r"    invoke-static {v0, v1}, Landroid/os/SemSystemProperties;->getBoolean(Ljava/lang/String;Z)Z\n\n"
            r"    move-result v0\n\n"
            r"    if-eqz v0, :cond_kb_km\n\n"
            r"    const/4 v0, 0x1\n\n"
            r"    return v0\n\n"
            r"    :cond_kb_km\n"
            r"    \2",
            kmut,
            "KeymasterUtils persist.sys.unica.keybox",
        )
        kmu.write_text(kmut, encoding="utf-8", newline="\n")


def patch_telephony(tel_dir: Path) -> None:
    print("Patching telephony-common.jar smali...")
    uicc = find_smali(tel_dir, "com/android/internal/telephony/uicc/UiccController.smali")
    txt = uicc.read_text(encoding="utf-8")
    if 'const-string v4, "ro.vendor.api_level"' in txt:
        print("  UiccController already handles ro.vendor.api_level")

    # Prevent S26U-only CP-AI telemetry RIL requests (OEM_SET_CPAI_DATA_GATHERING /
    # OEM_SET_CPAI_DEV_APP_MESSAGE) from hanging M51 rild and triggering RilMonitor.restartProcess(),
    # which kills rild and drops epdgd/imsd VoLTE callbacks.
    sem_ril = find_smali(tel_dir, "com/android/internal/telephony/SemRIL.smali")
    srt = sem_ril.read_text(encoding="utf-8")
    cpai_patched = 0
    for sig in (
        "setCpaiDataGathering(IIIILandroid/os/Message;)V",
        "setCpaiDevAppMessage(II[BLandroid/os/Message;)V",
    ):
        if sig in srt:
            srt, n = replace_method_body(srt, sig, "    .locals 0\n\n    return-void")
            cpai_patched += n
    if cpai_patched:
        sem_ril.write_text(srt, encoding="utf-8", newline="\n")
        print(f"  [+] Stubbed {cpai_patched} SemRIL CPAI telemetry method(s) to prevent rild restarts")
    else:
        # Generic fallback: stub any setCpai*(...)V methods
        def _stub_cpai(m):
            nonlocal cpai_patched
            cpai_patched += 1
            hdr = m.group(1)
            return f"{hdr}\n    .locals 0\n\n    return-void\n.end method"
        srt, _ = re.subn(r"(\.method public (?:blacklist )?setCpai\w+\([^\n]+\)V).*?\.end method", _stub_cpai, srt, flags=re.S)
        if cpai_patched:
            sem_ril.write_text(srt, encoding="utf-8", newline="\n")
            print(f"  [+] Stubbed {cpai_patched} SemRIL CPAI telemetry method(s) via fallback")


def patch_keystoreutils(sku_dir: Path) -> None:
    print("Patching samsungkeystoreutils.jar smali...")
    _patch_icd_attest_specs(sku_dir)


def patch_knoxsdk(knox_dir: Path) -> None:
    print("Patching knoxsdk.jar smali...")
    edm = find_smali(knox_dir, "com/samsung/android/knox/EnterpriseDeviceManager.smali")
    body = (
        "    .locals 1\n\n"
        "    invoke-static {}, Lio/mesalabs/unica/KnoxPatchHooks;->onEDMGetAPILevel()I\n\n"
        "    move-result v0\n\n"
        "    return v0"
    )
    txt, _ = replace_method_body(edm.read_text(encoding="utf-8"), "getAPILevel()I", body)
    edm.write_text(txt, encoding="utf-8", newline="\n")


def main() -> int:
    ap = argparse.ArgumentParser(description="Patch framework JARs for Project-Leviathan (M51)")
    ap.add_argument("--work-dir", type=Path, required=True, help="Root holding s26u system/product")
    ap.add_argument("--tmp-dir", type=Path, required=True, help="Scratch dir for apktool & keys")
    ap.add_argument("--tools-dir", type=Path, default=None)
    args = ap.parse_args()

    sys_fw = args.work_dir / "system" / "system" / "framework"
    keys_dir = args.work_dir.parent / "keys"
    _, _, sig_hex = ensure_platform_keys(keys_dir)

    targets = [
        ("services.jar", sys_fw / "services.jar", lambda d: patch_services(d, sig_hex)),
        ("framework.jar", sys_fw / "framework.jar", patch_framework),
        ("telephony-common.jar", sys_fw / "telephony-common.jar", patch_telephony),
        ("samsungkeystoreutils.jar", sys_fw / "samsungkeystoreutils.jar", patch_keystoreutils),
        ("knoxsdk.jar", sys_fw / "knoxsdk.jar", patch_knoxsdk),
    ]
    for name, jar_path, fn in targets:
        if not jar_path.exists():
            raise FileNotFoundError(f"Missing target JAR: {jar_path}")
        dec = args.tmp_dir / "dec" / name
        decode_target(jar_path, dec, tools_dir=args.tools_dir, no_res=True)
        fn(dec)
        build_target(dec, jar_path, tools_dir=args.tools_dir, api=36)
        print(f"[OK] Rebuilt {jar_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
