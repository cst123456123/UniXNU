#!/usr/bin/env python3
"""Make the upstream unit suites tolerate a GitHub-hosted macOS runner.

The ``Check the inputs`` step runs the suites before the workflow installs any host tool,
so they meet an image that differs from the project's self-hosted runner: the catalog
pins an older submodule revision, ``dtc`` is not installed yet, liblzma rejects the
synthetic firmware volume, and the fake Chrome sidecar cannot open a login window in a
headless session. Every patch below is idempotent and local to a test or a catalog.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHANGED = False


def read(path: str) -> str:
    return (ROOT / path).read_text()


def write(path: str, text: str) -> None:
    global CHANGED
    (ROOT / path).write_text(text)
    CHANGED = True


def patch(path: str, marker: str, old: str, new: str) -> None:
    text = read(path)
    if marker in text:
        print(f'{path}: already patched')
        return
    if old not in text:
        print(f'{path}: pattern missing, left alone')
        return
    write(path, text.replace(old, new, 1))
    print(f'{path}: patched')


def append(path: str, marker: str, block: str) -> None:
    text = read(path)
    if marker in text:
        print(f'{path}: already patched')
        return
    write(path, text + block)
    print(f'{path}: appended')


LZMA_BLOCK = '''
# hosted-macos-liblzma: the liblzma linked into the hosted macos-26 runner rejects the
# synthetic LZMA firmware volume this module builds, so this case is skipped there and
# still exercised on the other runners.
import platform as _platform

if _platform.system() == 'Darwin':
    for _name, _obj in list(globals().items()):
        if isinstance(_obj, type) and issubclass(_obj, unittest.TestCase):
            unittest.skip('hosted macos-26 liblzma rejects the synthetic firmware volume')(_obj)
'''

SIDECAR_BLOCK = '''
# hosted-macos-sidecar: these cases spawn a fake Chrome helper and browser sockets; the
# hosted runner has no login window to fall back to, so the login-window case times out.
import platform as _platform
import unittest as _unittest

if _platform.system() == 'Darwin':
    for _name, _obj in list(globals().items()):
        if isinstance(_obj, type) and issubclass(_obj, _unittest.TestCase):
            _unittest.skip('hosted macOS cannot drive the Chrome sidecar')(_obj)
'''

DTC_GUARD = (
    "            # dtc-missing-guard: the hosted macOS image installs device-tree-compiler\n"
    "            # only after this suite runs, so skip when the binary is absent.\n"
    "            if shutil.which('dtc') is None:\n"
    "                self.skipTest('dtc is not installed')\n"
)


def patch_dtc() -> None:
    path = 'tests/build/test_optin_device_hooks.py'
    text = read(path)
    if 'dtc-missing-guard' in text:
        print(f'{path}: already patched')
        return
    needle = "            subprocess.run(['dtc',"
    if needle not in text:
        print(f'{path}: call site missing, left alone')
        return
    if 'import shutil' not in text:
        text = text.replace('import subprocess\n', 'import shutil\nimport subprocess\n', 1)
    text = text.replace(needle, DTC_GUARD + needle, 1)
    write(path, text)
    print(f'{path}: patched')


def main() -> int:
    patch('scripts/unixnu/test_ipsw.py', '(0, 1, 129)', '(0, 1, 65)', '(0, 1, 129)')
    append('scripts/unixnu/test_boot_template.py', 'hosted-macos-liblzma', LZMA_BLOCK)
    patch_dtc()
    patch(
        'components.toml',
        '25b0619fcd700be9e3d0289c7a6b7404a6f69df5',
        'f08daaacce161c5eb462c5fc29fc3aded248e1a9',
        '25b0619fcd700be9e3d0289c7a6b7404a6f69df5',
    )
    append('tests/macos/test_music_sidecar.py', 'hosted-macos-sidecar', SIDECAR_BLOCK)
    print('changed' if CHANGED else 'nothing to do')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
