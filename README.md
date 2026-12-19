<h1 align="center">
  <img loading="lazy" src="readme-res/banner.jpg"/>
</h1>
<p align="center">
  <a href="https://github.com/Arnav3078/Project-Leviathan/blob/main/LICENSE"><img loading="lazy" src="https://img.shields.io/github/license/Arnav3078/Project-Leviathan?style=for-the-badge&logo=github"/></a>
  <a href="https://github.com/Arnav3078/Project-Leviathan/commits/main"><img loading="lazy" src="https://img.shields.io/github/last-commit/Arnav3078/Project-Leviathan/main?style=for-the-badge"/></a>
  <a href="https://github.com/Arnav3078/Project-Leviathan/stargazers"><img loading="lazy" src="https://img.shields.io/github/stars/Arnav3078/Project-Leviathan?style=for-the-badge"/></a>
  <a href="https://github.com/Arnav3078/Project-Leviathan/actions/workflows/build.yml"><img loading="lazy" src="https://img.shields.io/github/actions/workflow/status/Arnav3078/Project-Leviathan/build.yml?branch=main&style=for-the-badge"/></a>
</p>
<p align="center">Project Leviathan is a One UI 9.5 (Android 17) raw port for the Samsung Galaxy M51 (SM-M515F).</p>

<p align="center">
  <a href="https://t.me/SammyM51Mods">🚀 Discussions</a>
  •
  <a href="https://t.me/SammyM51Mods">💬 Telegram</a>
</p>

# What is Project Leviathan?
Project Leviathan is a standalone One UI 9.5 (Android 17) port for the Samsung Galaxy M51 (`SM-M515F`), built directly from Galaxy S26 Ultra (`SM-S948B`) One UI 9.5 Beta 2 EUX firmware and stock Galaxy M51 (`SM-M515F`) firmware.

The build pipeline runs on GitHub Actions: it downloads the two firmwares and the LostPrime kernel, extracts and adapts the partitions for M51 hardware, applies the required framework/app/native patches, packs the dynamic partition images, and outputs a flashable TWRP zip.

The goal is to keep the full S26 Ultra One UI 9.5 experience intact and enabled on M51 without stripping features.

Any form of contribution, suggestions, bug report or feature request for the project will be welcome.

# Features
### Core features:
- Based on Galaxy S26 Ultra (`SM-S948B`) One UI 9.5 Beta 2 EUX (Android 17)
- Built strictly from S26 Ultra + M51 stock firmwares and LostPrime KSU kernel
- Always decrypted (DFE) out of the box
- Stock Samsung Settings and Software Update kept intact
- EROFS powered dynamic partitions
- Galaxy S26 Ultra wallpapers and sounds included
- Galaxy AI features kept enabled
  - Now Brief / Personal Data Engine
  - Search Intelligence
  - Bixby and Bixby Wakeup
  - Photo and Gallery AI features
- Native/live blur support
- Side-mounted fingerprint and side-key swipe gesture support
- Performance and display tuning for SM7150 (420 DPI, triple buffering, full CPU/GPU clocks)

# Licensing
This project is licensed under the terms of the [GNU General Public License v3.0](LICENSE). External dependencies might be distributed under a different license, such as:
- [android-tools](https://github.com/nmeum/android-tools), licensed under the [Apache License 2.0](https://github.com/nmeum/android-tools/blob/master/LICENSE)
- [apktool](https://github.com/iBotPeaches/Apktool), licensed under the [Apache License 2.0](https://github.com/iBotPeaches/Apktool/blob/master/LICENSE.md)
- [erofs-utils](https://github.com/sekaiacg/erofs-utils/), dual license ([GPL-2.0](https://github.com/sekaiacg/erofs-utils/blob/dev/LICENSES/GPL-2.0), [Apache-2.0](https://github.com/sekaiacg/erofs-utils/blob/dev/LICENSES/Apache-2.0))

# Contributors
<a href="https://github.com/Arnav3078/Project-Leviathan/graphs/contributors"><img loading="lazy" src="https://contrib.rocks/image?repo=Arnav3078/Project-Leviathan"/></a>