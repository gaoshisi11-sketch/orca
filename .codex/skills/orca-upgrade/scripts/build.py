"""Produce one candidate. The exact tested app is also the release artifact."""
from datetime import datetime
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import time
import urllib.request

from bundles import require, identity
import release

SEMVER_RE = re.compile(r'^\d+\.\d+\.\d+$')
PLUGIN_SINCE_RE = re.compile(r"PLUGIN_[A-Z0-9_]+_SINCE\s*=\s*'(\d+\.\d+\.\d+)'")
RELEASE_TAG_RE = re.compile(r'^v(\d+\.\d+\.\d+)$')


def _semver_key(version):
    return tuple(int(part) for part in version.split('.'))


def _plugin_api_floor(root):
    docs = root / 'src/shared/plugins/manifest/plugin-schema-field-docs.ts'
    if not docs.is_file():
        return None
    found = PLUGIN_SINCE_RE.findall(docs.read_text(encoding='utf-8'))
    return max(found, key=_semver_key) if found else None


def _upstream_release_version(root):
    try:
        upstream = release.check_upstream_route()
        base = subprocess.check_output(
            ['git', 'merge-base', 'HEAD', f'{upstream}/{release.UPSTREAM_BRANCH}'],
            cwd=root, text=True, stderr=subprocess.DEVNULL
        ).strip()
        base_ts = int(subprocess.check_output(
            ['git', 'show', '-s', '--format=%ct', base],
            cwd=root, text=True, stderr=subprocess.DEVNULL
        ).strip())
        req = urllib.request.Request(
            f'https://api.github.com/repos/{release.UPSTREAM}/releases?per_page=40',
            headers={'Accept': 'application/vnd.github+json', 'User-Agent': 'orca-upgrade'},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            releases = json.loads(resp.read().decode('utf-8'))
    except Exception:
        return None
    candidates = []
    for item in releases if isinstance(releases, list) else []:
        if item.get('draft') or item.get('prerelease'):
            continue
        match = RELEASE_TAG_RE.match(str(item.get('tag_name') or ''))
        published = item.get('published_at')
        if not match or not published:
            continue
        try:
            pub_ts = datetime.fromisoformat(published.replace('Z', '+00:00')).timestamp()
        except ValueError:
            continue
        if pub_ts <= base_ts:
            candidates.append(match.group(1))
    return max(candidates, key=_semver_key) if candidates else None


def resolve_build_version(root):
    override = os.environ.get('ORCA_BUILD_BASE_VERSION', '').strip()
    if SEMVER_RE.match(override):
        return override
    pkg_version = json.loads((root / 'package.json').read_text())['version']
    candidates = [pkg_version] if SEMVER_RE.match(pkg_version) else []
    for extra in (_plugin_api_floor(root), _upstream_release_version(root)):
        if extra and SEMVER_RE.match(extra):
            candidates.append(extra)
    return max(candidates, key=_semver_key) if candidates else pkg_version


def build(root, output, tree, tests):
    require(platform.system() == 'Darwin', '仅支持 macOS')
    arch = {'arm64': 'arm64', 'x86_64': 'x64'}[platform.machine()]
    require(output.resolve() == output and not output.exists(), '构建目录已存在或包含链接')
    output.mkdir(parents=True)
    env = dict(os.environ, ORCA_BACKGROUND_LAUNCH='1', CSC_IDENTITY_AUTO_DISCOVERY='false')
    env.pop('ORCA_MAC_RELEASE', None)
    version = resolve_build_version(root)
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
