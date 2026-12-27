#!/usr/bin/env python3
"""One pending macOS release per checkout. Run with Python 3.9+."""
import sys
sys.dont_write_bytecode = True

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import time

import build
import bundles
from bundles import require
import release


def submit(root, folder, token, job='_on_quit'):
    label = 'local.orca.upgrade.' + job.strip('_') + '.' + token
    domain = f'gui/{os.getuid()}/{label}'
    if subprocess.run(['launchctl', 'print', domain], capture_output=True).returncode == 0:
        return
    log = str(folder / ('build.log' if job == '_build' else 'install.log'))
    # launchd survives closing the Orca window that hosts this session.
    subprocess.run(['/bin/launchctl', 'submit', '-l', label, '-o', log, '-e', log, '--',
                    '/bin/sh', '-c', '"$@"; exec /bin/launchctl remove "$0"', label,
                    sys.executable, '-B', str(Path(__file__).resolve()), '--repo', str(root),
                    job, token], check=True)


class Workflow:
    def __init__(self, root):
        self.root = root
        key = hashlib.sha256(os.fsencode(root)).hexdigest()[:16]
        self.folder = Path.home()/'Library/Application Support/OrcaUpgrade'/key
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.file = self.folder / 'state.json'
        self.state = {}

    def load(self):
        self.state = json.loads(self.file.read_text()) if self.file.exists() else {'phase': 'idle'}
        return self.state['phase']

    def save(self, phase, **fields):
        self.state.update(phase=phase, **fields)
        self.state['updated'] = time.strftime('%Y-%m-%d %H:%M:%S')
        tmp = self.file.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.state, ensure_ascii=False, indent=2))
        tmp.replace(self.file)

    def output(self):
        token = self.state['id']
        require(re.fullmatch('[0-9a-f]{16}', token), '无效迭代编号')
        path = self.root / 'dist/orca-upgrade' / token
        require(path.resolve() == path, '构建目录不能为软链接')
        return path

    def app(self):
        path = self.output() / self.state['arch'] / 'Orca.app'
        require(path.parent.parent == self.output() and path.resolve() == path, '异常候选包路径')
        return path

    def _expected_parents(self):
        if self.state.get('mode') == 'sync':
            return f"{self.state['base']} {self.state['merge_parent']}"
        return self.state['base']

    def begin(self, title, request=''):
        require(self.state['phase'] in ('idle', 'installed', 'cancelled'), '请先完成或取消已有迭代')
        require(title.strip() and title == title.strip() and len(title.splitlines()) == 1,
                '请提供单行提交标题')
        remote = release.check_route()
        require(not release.changes() and not release.merge_head(), '开始前已有改动或未完成的合并，保留现场，请先核对归属')
        base = release.git('rev-parse', 'HEAD')
        rhead = release.remote_head(remote)
        require(release.is_ancestor(rhead, base), '远端有未合并的新提交，请先同步个人分支')
        self.state = {}
        self.save('editing', mode='feature', title=title, request=request or title,
                  base=base, remote_base=rhead)

    def begin_sync(self, ref=None, title='', request=''):
        require(self.state['phase'] in ('idle', 'installed', 'cancelled'), '请先完成或取消已有迭代')
        remote = release.check_route()
        require(not release.changes() and not release.merge_head(), '开始同步前已有改动或未完成的合并，请先核对归属')
        info = release.upstream_info(ref)
        require(info['count'] > 0, '当前已同步至该官方提交，无需重复合并')
        final_title = title or info['suggested_title']
        require(final_title.strip() and final_title == final_title.strip() and len(final_title.splitlines()) == 1,
                '请提供单行提交标题')
        base = release.git('rev-parse', 'HEAD')
        rhead = release.remote_head(remote)
        require(release.is_ancestor(rhead, base), '远端有未合并的新提交，请先同步个人分支')
        self.state = {}
        self.save('editing', mode='sync', title=final_title, request=request or final_title,
                  base=base, remote_base=rhead, merge_parent=info['new_base'],
                  old_upstream=info['old_base'], upstream_count=info['count'],
                  upstream_version=info['upstream_version'])

    def discard(self, cancel=False):
        phase = self.state['phase']
        require(phase in ('editing', 'queued', 'failed', 'building', 'ready', 'approved', 'cancelled'), '不能丢弃已提交的版本')
        if release.git('rev-parse', 'HEAD') != self.state['base']:
            require(not cancel and release.git('log', '-1', '--format=%P%n%s') ==
                    self._expected_parents() + '\n' + self.state['title'], '提交已改变')
        if phase in ('ready', 'approved') and os.path.lexists(self.app()):
            bundles.remove_bundle(self.app(), self.state['digest'])
        if phase in ('building', 'failed') and self.output().exists():
            # Only an incomplete run's private, randomly named output goes to Trash.
            path = self.output()
            require(not bundles.processes(path), '未完成的构建仍在运行')
            subprocess.run(['/usr/bin/trash', str(path)], check=True)
        self.save('cancelled' if cancel else 'editing')

    def prepare(self, files, tests, background=False):
        remote = release.check_route()
        require(self.state['phase'] not in ('idle', 'installed'), '请先开始新迭代')
        is_sync = self.state.get('mode') == 'sync'
        base = self.state['base']
        remote_base = self.state.get('remote_base', base)
        if is_sync:
            require(not files, '上游同步模式自动快照合并树，无需手动传入文件列表')
            tree = release.snapshot_sync(base, self.state['merge_parent'])
        else:
            require(bool(files), '请按相对路径列出本次改动文件')
            tree = release.snapshot(base, files)
        recheck = release.git('rev-parse', 'HEAD') != base
        if recheck:
            require(self.state['phase'] == 'approved' or self.state.get('recheck'), '存在未识别的提交')
            require(release.remote_head(remote) == remote_base, '远端已变化')
            release.gate(self.state['merge_parent'] if is_sync else base)
        for test in tests:
            require(not test.startswith('-') and Path(test).is_file()
                    and self.root in Path(test).resolve().parents, '请指定仓库内实际存在的测试文件')
        if self.state['phase'] != 'editing':
            self.discard()
        kept = dict(
            mode='sync' if is_sync else 'feature',
            title=self.state['title'],
            request=self.state['request'],
            base=base,
            remote_base=remote_base,
            recheck=recheck,
        )
        if is_sync:
            for key in ('merge_parent', 'old_upstream', 'upstream_count', 'upstream_version'):
                kept[key] = self.state[key]
        self.state = kept
        self.save('queued', id=secrets.token_hex(8), files=files, tree=tree, tests=tests)
        if background:
            submit(self.root, self.folder, self.state['id'], '_build')
        else:
            self.build_candidate()

    def build_candidate(self):
        tree = self.state['tree']
        self.save('building', pid=os.getpid())
        try:
            require(release.snapshot_state(self.state) == tree, '排队时源码已改变')
            app, digest = build.build(self.root, self.output(), tree, self.state['tests'])
            require(release.snapshot_state(self.state) == tree, '打包期间代码已改变，请重新构建')
            previous = bundles.identity(bundles.APP) if os.path.lexists(bundles.APP) else None
            self.save('ready', arch=app.parent.name, digest=digest, previous=previous,
                      backup=bundles.backup(self.root), candidate=str(app), pid=None)
        except Exception as exc:
            self.save('failed', error=str(exc), pid=None)
            raise

    def approve(self, token):
        require(self.state['phase'] == 'ready' and token == self.state['id'], '验收编号不匹配')
        require(bundles.identity(self.app()) == self.state['digest'], '候选包已变化')
        require(release.snapshot_state(self.state) == self.state['tree'], '源码变化，需要重新验收')
        self.save('approved')
        self.resume()

    def resume(self, worker=False):
        phase = self.state['phase']
        if phase == 'installed':
            return
        if phase in ('approved', 'committed') and not worker:
            require(bundles.identity(self.app()) == self.state['digest'], '验收包已变化')
            release.publish(self.state, self.save)
        require(self.state['phase'] in ('pushed', 'waiting_exit'), '未验收或尚未完成推送')
        targets = (bundles.APP, self.app())
        if any(bundles.processes(app) for app in targets):
            if not any(bundles.main_processes(app) for app in targets):
                bundles.stop_background(targets)
            if any(bundles.processes(app) for app in targets):
                require(not worker, '检测到应用再次启动，请稍后恢复')
                self.save('waiting_exit')
                submit(self.root, self.folder, self.state['id'])
                return
        bundles.install(self.root, self.app(), self.state)
        self.save('installed', installed=str(bundles.APP))

    def show(self):
        self.load()
        print(json.dumps(self.state, ensure_ascii=False, indent=2))
        print('进度目录', self.folder)

    def dispatch(self, args):
        if args.command == 'status':
            self.show()
            return
        if args.command == 'sync-check':
            release.check_route()
            ref = release.fetch_upstream(args.ref) if args.fetch else args.ref
            print(json.dumps(release.upstream_info(ref), ensure_ascii=False, indent=2))
            return
        if args.command == '_on_quit':
            time.sleep(1)
            while self.load() == 'waiting_exit' and self.state['id'] == args.id:
                targets = (bundles.APP, self.app())
                if not any(bundles.processes(app) for app in targets):
                    break
                if not any(bundles.main_processes(app) for app in targets):
                    if bundles.stop_background(targets) and not any(bundles.processes(app) for app in targets):
                        break
                time.sleep(3)
        with (self.folder/'lock').open('a') as lock:
            flags = 0 if args.command.startswith('_') else fcntl.LOCK_NB
            fcntl.flock(lock, fcntl.LOCK_EX | flags)
            phase = self.load()
            if args.command == 'begin':
                self.begin(args.title, args.request)
            elif args.command == 'begin-sync':
                self.begin_sync(args.ref, args.title, args.request)
            elif args.command == 'prepare':
                self.prepare(args.files, args.test, args.background)
            elif args.command == '_build':
                if phase == 'queued' and self.state['id'] == args.id:
                    self.build_candidate()
            elif args.command == 'approve':
                self.approve(args.id)
            elif args.command == 'cancel':
                self.discard(cancel=True)
            elif args.command == 'resume':
                self.resume()
            elif phase == 'waiting_exit' and self.state['id'] == args.id:
                self.resume(worker=True)
            self.show()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=Path.home()/'orca-custom')
    actions = parser.add_subparsers(dest='command', required=True)
    begin = actions.add_parser('begin')
    begin.add_argument('title')
    begin.add_argument('--request', default='')
    sync_check = actions.add_parser('sync-check')
    sync_check.add_argument('--ref', default=None)
    sync_check.add_argument('--fetch', action='store_true')
    begin_sync = actions.add_parser('begin-sync')
    begin_sync.add_argument('--ref', default=None)
    begin_sync.add_argument('--title', default='')
    begin_sync.add_argument('--request', default='')
    prepare = actions.add_parser('prepare')
    prepare.add_argument('--test', action='append', default=[])
    prepare.add_argument('--background', action='store_true')
    prepare.add_argument('files', nargs='*')
    for name in ('approve', '_on_quit', '_build'):
        actions.add_parser(name).add_argument('id')
    for name in ('status', 'resume', 'cancel'):
        actions.add_parser(name)
    args = parser.parse_args()
    require(sys.platform == 'darwin', '此部署流程只用于 macOS')
    os.environ['ORCA_BACKGROUND_LAUNCH'] = '1'
    os.environ['COREPACK_ENABLE_DOWNLOAD_PROMPT'] = '0'
    os.environ['GIT_TERMINAL_PROMPT'] = '0'
    os.environ['PATH'] = os.pathsep.join([str(Path.home()/'.cargo/bin'), str(Path.home()/'.local/bin'),
                                         '/opt/homebrew/bin', '/usr/local/bin', os.environ['PATH']])
    os.chdir(args.repo)
    root = Path.cwd()
    require(Path(release.git('rev-parse', '--show-toplevel')) == root, '请指定源码仓库根目录')
    Workflow(root).dispatch(args)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError, KeyError) as exc:
        sys.exit(f'操作停止，已保留进度。{exc}')
