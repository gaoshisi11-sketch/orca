"""Produce one candidate. The exact tested app is also the release artifact."""
import json
import os
from pathlib import Path
import platform
import subprocess
import time

from bundles import require, identity


def build(root, output, tree, tests):
    require(platform.system() == 'Darwin', '仅支持 macOS')
    arch = {'arm64': 'arm64', 'x86_64': 'x64'}[platform.machine()]
    require(output.resolve() == output and not output.exists(), '构建目录已存在或包含链接')
    output.mkdir(parents=True)
    env = dict(os.environ, ORCA_BACKGROUND_LAUNCH='1', CSC_IDENTITY_AUTO_DISCOVERY='false')
    env.pop('ORCA_MAC_RELEASE', None)
    version = json.loads((root / 'package.json').read_text())['version']
    env['ORCA_LOCAL_BUILD_VERSION'] = f'{version}-local.{int(time.time()*1000)}.{tree[:12]}'

    def pnpm(*args):
        subprocess.run(['pnpm', *args], env=env, cwd=root, check=True)

    if tests:
        pnpm('test', *tests, '--maxWorkers=2')
    pnpm('run', 'build')
    pnpm('run', 'ensure:electron-runtime')
    config = Path(__file__).resolve().with_name('package.cjs')
    pnpm('exec', 'electron-builder', '--config', str(config), '--mac', '--' + arch, '--dir',
         '--config.directories.output=' + str(output))
    app = output / ('mac-arm64' if arch == 'arm64' else 'mac') / 'Orca.app'
    resources = app / 'Contents/Resources'
    with (resources / 'app.asar').open('rb') as archive:
        archive.seek(12)
        size = int.from_bytes(archive.read(4), 'little')
        require(0 < size <= 64 * 1024 ** 2, 'app.asar 清单长度异常')
        files = json.loads(archive.read(size))['files']
        require(not any(k.startswith(('dist', 'backup.noindex')) for k in files),
                '安装包包含旧构建或官方备份')
    require((resources / 'app.asar.unpacked/out/renderer/index.html').is_file(), '缺少渲染入口')
    return app, identity(app)
