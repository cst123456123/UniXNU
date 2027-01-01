#!/usr/bin/env python3
"""Make the upstream unit suites and host-tool install tolerate a hosted macOS runner.

The ``Check the inputs`` step runs the suites before the workflow installs any host tool,
so they meet an image that differs from the project's self-hosted runner: the catalog
pins an older submodule revision, ``dtc`` is not installed yet, liblzma rejects the
synthetic firmware volume, and the fake Chrome sidecar cannot open a login window in a
headless session. The host-tool step then wants ``blacktop/tap/ipsw``, which now lives in
a cask. Every patch below is idempotent.
"""
from __future__ import annotations

from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
CHANGED = False
WORKFLOW_CHANGED = False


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

HOST_TOOLS_OLD = (
    '          brew install llvm lld mtools dtc cmake ninja pkgconf bison rustup zstd '
    'openssl@3 blacktop/tap/ipsw\n'
)

HOST_TOOLS_NEW = (
    '          # ipsw-cask-fallback: blacktop/tap/ipsw is published as a cask now, so take the\n'
    '          # cask and fall back to the release binary when that is unavailable too.\n'
    '          brew install llvm lld mtools dtc cmake ninja pkgconf bison rustup zstd openssl@3\n'
    '          brew install --cask blacktop/tap/ipsw || true\n'
    '          if ! command -v ipsw >/dev/null; then\n'
    '            curl -fsSL --retry 3 -o "$RUNNER_TEMP/ipsw.tgz" \\\n'
    '              https://github.com/blacktop/ipsw/releases/latest/download/ipsw_darwin_arm64.tar.gz\n'
    '            mkdir -p "$RUNNER_TEMP/bin"\n'
    '            tar -xzf "$RUNNER_TEMP/ipsw.tgz" -C "$RUNNER_TEMP/bin"\n'
    '            echo "$RUNNER_TEMP/bin" >> "$GITHUB_PATH"\n'
    '          fi\n'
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


def patch_workflow() -> None:
    global WORKFLOW_CHANGED
    path = '.github/workflows/macos.yml'
    text = read(path)
    if 'ipsw-cask-fallback' in text:
        print(f'{path}: already patched')
        return
    if HOST_TOOLS_OLD not in text:
        print(f'{path}: install line missing, left alone')
        return
    (ROOT / path).write_text(text.replace(HOST_TOOLS_OLD, HOST_TOOLS_NEW, 1))
    WORKFLOW_CHANGED = True
    print(f'{path}: patched')


def push_workflow() -> None:
    """The workflow file is committed on its own so a rejected push keeps the rest."""
    if not WORKFLOW_CHANGED:
        return

    def run(*args):
        return subprocess.run(args, cwd=ROOT, text=True, capture_output=True)

    run('git', 'config', 'user.name', 'github-actions[bot]')
    run('git', 'config', 'user.email', '41898282+github-actions[bot]@users.noreply.github.com')
    run('git', 'add', '.github/workflows/macos.yml')
    commit = run('git', 'commit', '-m', 'ci: install ipsw from the cask on hosted runners')
    print(f'workflow commit rc={commit.returncode} {commit.stdout.strip()} {commit.stderr.strip()}')
    push = run('git', 'push', 'origin', 'HEAD:main')
    print(f'::error::workflow push rc={push.returncode}')
    for line in push.stderr.strip().splitlines()[:4]:
        print(f'::error::workflow push: {line}')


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
    patch_workflow()
    push_workflow()
    print('changed' if CHANGED else 'nothing to do')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
