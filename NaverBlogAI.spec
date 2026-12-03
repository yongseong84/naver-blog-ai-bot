# -*- mode: python ; coding: utf-8 -*-
"""
NaverBlogAI PyInstaller 스펙 (onedir, GUI 모드)

빌드:
    pyinstaller NaverBlogAI.spec --noconfirm

산출물:
    dist/NaverBlogAI/NaverBlogAI.exe
    dist/NaverBlogAI/_internal/...  (onedir 런타임 데이터)
"""

import os
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

# 프로젝트 루트 (spec 파일 위치 기준)
ROOT = os.path.abspath(SPECPATH)

# customtkinter 는 테마/폰트/아이콘 등 데이터 파일을 함께 번들해야 한다.
customtkinter_datas = collect_data_files("customtkinter")

# Playwright 드라이버(node.exe + driver package)는 PyInstaller 기본 훅이
# 일부만 수집하므로, 설치된 드라이버 디렉터리를 통째로 데이터로 포함한다.
try:
    from playwright.sync_api import sync_playwright  # noqa: F401  (설치 여부 확인용)
    import playwright as _pw
    _pw_pkg = os.path.dirname(os.path.abspath(_pw.__file__))
    playwright_driver = os.path.join(_pw_pkg, "driver")
except Exception:  # pragma: no cover - 드라이버가 없으면 기본 훅에 맡긴다
    playwright_driver = None

datas = list(customtkinter_datas)
if playwright_driver and os.path.isdir(playwright_driver):
    datas.append((playwright_driver, "playwright/driver"))

# .env 는 번들에 넣지 않는다(비밀키 노출 방지). 실행 시 프로젝트 폴더의 .env 를 읽는다.
hiddenimports = [
    "playwright.sync_api",
    "playwright._impl",
    "customtkinter",
    "customtkinter.windows",
    "customtkinter.windows.widgets",
    "dotenv",
]

a = Analysis(
    [os.path.join(ROOT, "gui.py")],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    [],
    [],
    name="NaverBlogAI",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="NaverBlogAI",
)
