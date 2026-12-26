"""Bind Git publication to the reviewed tree on the user's fork."""
import os
import subprocess
import tempfile
from pathlib import Path

from bundles import require

FORK = 'gaoshisi11-sketch/orca'
BRANCH = 'custom-fork-nav'


def git(*args, env=None):
    return subprocess.check_output(['git', *args], env=env, text=True).rstrip('\n')


def check_route():
    require(git('branch', '--show-current') == BRANCH, f'请切回 {BRANCH}')
    for remote in ('mine', 'origin'):
        if remote not in git('remote').splitlines():
            continue
        urls = [git('remote', 'get-url', *opts, '--all', remote)
                for opts in ([], ['--push'])]
        valid = {prefix + FORK + suffix for prefix in ('https://github.com/', 'git@github.com:')
                 for suffix in ('', '.git')}
        if all(url in valid for url in urls):
            return remote
    raise ValueError('找不到配置为个人 Orca 仓库的 mine 或 origin，拒绝推送')


def remote_head(remote):
    line = git('ls-remote', '--exit-code', remote, f'refs/heads/{BRANCH}')
    return line.split()[0]


def changes():
    tracked = git('diff', '--no-renames', '--name-only', '-z', 'HEAD')
    staged = git('diff', '--cached', '--no-renames', '--name-only', '-z', 'HEAD')
    other = git('ls-files', '--others', '--exclude-standard', '-z', '--', '.', ':!backup.noindex')
    return sorted(set((tracked + staged + other).split('\0')) - {''})


def snapshot(base, files):
    if git('rev-parse', 'HEAD') != base:
        # A commit hook may have formatted this iteration after approval.
        require(git('log', '-1', '--format=%P') == base and not changes(), '基线已变化')
        committed = git('diff', '--no-renames', '--name-only', '-z', base, 'HEAD')
        require(files and sorted(committed.rstrip('\0').split('\0')) == sorted(files),
                '实际提交路径与本次验收不符')
        return git('rev-parse', 'HEAD^{tree}')
    require(files and changes() == sorted(files), '改动列表不匹配，请检查 git status 后按文件列出')
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(tmp)/'index'))
        git('read-tree', base, env=env)
        git('--literal-pathspecs', 'add', '--', *files, env=env)
        git('diff', '--cached', '--check', env=env)
        tree = git('write-tree', env=env)
        require(tree != git('rev-parse', 'HEAD^{tree}'), '没有可提交的源码变化')
        return tree


def gate(base):
    # Exclude the local official rollback bundle without changing global Git settings.
    with tempfile.TemporaryDirectory() as tmp:
        ignore = Path(tmp) / 'ignore'
        old = subprocess.run(['git', 'config', '--path', '--get', 'core.excludesFile'],
                             capture_output=True, text=True).stdout.strip()
        previous = Path(old) if old else Path(os.getenv('XDG_CONFIG_HOME', Path.home()/'.config'))/'git/ignore'
        ignore.write_bytes((previous.read_bytes() if previous.is_file() else b'') + b'\n/backup.noindex/\n')
        env = os.environ.copy()
        n = int(env.get('GIT_CONFIG_COUNT', 0))
        env.update({'GIT_CONFIG_COUNT': str(n + 1), f'GIT_CONFIG_KEY_{n}': 'core.excludesFile',
                    f'GIT_CONFIG_VALUE_{n}': str(ignore)})
        subprocess.run(['pnpm', 'check:changed', '--base=' + base], check=True, env=env)


def publish(state, save):
    remote = check_route()
    base, tree = state['base'], state['tree']
    files = state['files']
    ref = f'refs/heads/{BRANCH}'
    if state['phase'] == 'approved':
        if git('rev-parse', 'HEAD') == base:
            require(remote_head(remote) == base, '远端已改变，禁止覆盖其他提交')
            require(snapshot(base, files) == tree, '验收后源码已改变，请重新构建和验收')
            gate(base)
            require(snapshot(base, files) == tree, '检查期间源码已改变')
            # git revert --no-commit may already have removed a path from the index.
            indexed = set(git('--literal-pathspecs', 'ls-files', '-z', '--', *files).split('\0'))
            to_stage = [p for p in files if p in indexed or os.path.lexists(p)]
            if to_stage:
                git('--literal-pathspecs', 'add', '--', *to_stage)
            require(git('write-tree') == tree, '暂存内容不匹配')
            git('commit', '-m', state['title'])
        # Recovery if the previous invocation stopped just after git commit.
        require(git('log', '-1', '--format=%P%n%T%n%s') == '\n'.join((base, tree, state['title'])),
                '本地提交与验收内容不一致，请先检查 Git 历史')
        save('committed', commit=git('rev-parse', 'HEAD'))
    commit = state['commit']
    require(git('rev-parse', 'HEAD') == commit and git('rev-parse', 'HEAD^{tree}') == tree,
            '本地版本发生变化')
    require(not changes(), '存在新改动，停止推送')
    head = remote_head(remote)
    if head != commit:
        require(head == base, '远端已变化，停止推送')
        git('push', remote, f'{commit}:{ref}')
    require(remote_head(remote) == commit, '远端未确认该提交，保留原安装')
    save('pushed')
