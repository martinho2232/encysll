# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all, collect_submodules

# Coletar TODOS os arquivos de cada pacote necessário
req_datas, req_binaries, req_hiddenimports = collect_all('requests')
urllib3_datas, urllib3_binaries, urllib3_hiddenimports = collect_all('urllib3')
certifi_datas, certifi_binaries, certifi_hiddenimports = collect_all('certifi')
charset_datas, charset_binaries, charset_hiddenimports = collect_all('charset_normalizer')
idna_datas, idna_binaries, idna_hiddenimports = collect_all('idna')
ws_datas, ws_binaries, ws_hiddenimports = collect_all('websockets')
crypto_datas, crypto_binaries, crypto_hiddenimports = collect_all('Cryptodome')
kb_datas, kb_binaries, kb_hiddenimports = collect_all('keyboard')
pil_datas, pil_binaries, pil_hiddenimports = collect_all('PIL')
mss_datas, mss_binaries, mss_hiddenimports = collect_all('mss')
psutil_datas, psutil_binaries, psutil_hiddenimports = collect_all('psutil')

all_datas = (
    req_datas + urllib3_datas + certifi_datas + charset_datas +
    idna_datas + ws_datas + crypto_datas + kb_datas + pil_datas +
    mss_datas + psutil_datas
)
all_binaries = (
    req_binaries + urllib3_binaries + certifi_binaries + charset_binaries +
    idna_binaries + ws_binaries + crypto_binaries + kb_binaries + pil_binaries +
    mss_binaries + psutil_binaries
)
all_hiddenimports = (
    req_hiddenimports + urllib3_hiddenimports + certifi_hiddenimports +
    charset_hiddenimports + idna_hiddenimports + ws_hiddenimports +
    crypto_hiddenimports + kb_hiddenimports + pil_hiddenimports +
    mss_hiddenimports + psutil_hiddenimports +
    collect_submodules('requests') + collect_submodules('urllib3') +
    collect_submodules('certifi') + collect_submodules('charset_normalizer') +
    collect_submodules('websockets') + collect_submodules('Cryptodome') +
    collect_submodules('keyboard') + collect_submodules('PIL') +
    collect_submodules('mss') + collect_submodules('psutil') +
    [
        'win32api', 'win32console', 'win32event', 'win32gui', 'win32clipboard',
        'winerror', 'win32con', 'pywintypes', 'win32security', 'win32process',
        'win32file', 'win32service', 'win32serviceutil', 'servicemanager',
        'smtplib', 'email', 'email.mime', 'email.mime.multipart',
        'email.mime.text', 'email.mime.base', 'email.encoders',
        'queue', 'ctypes', 'threading', 'json', 'base64', 'hashlib',
        'shutil', 'subprocess', 'zipfile', 'io', 'sqlite3', 'winreg',
        'encodings', 'encodings.utf_8', 'encodings.ascii',
        'encodings.latin_1', 'encodings.cp1252',
    ]
)

a = Analysis(
    ['start.py'],
    pathex=[],
    binaries=all_binaries,
    datas=all_datas,
    hiddenimports=all_hiddenimports,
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
    a.binaries,
    a.datas,
    [],
    name='WindowsSystem',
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
    icon='NONE',
)
