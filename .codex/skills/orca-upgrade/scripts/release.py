"""Bind Git publication to the reviewed tree on the user's fork."""
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from bundles import require

FORK = 'gaoshisi11-sketch/orca'
BRANCH = 'custom-fork-nav'
UPSTREAM = 'stablyai/orca'
UPSTREAM_BRANCH = 'main'


def git(*args, env=None):
    return subprocess.check_output(['git', *args], env=env, text=True).rstrip('\n')


def _remote_matches(remote, repo_slug, include_push=True):
    url_sets = ([], ['--push']) if include_push else ([],)
    urls = [git('remote', 'get-url', *opts, '--all', remote) for opts in url_sets]
    valid = {prefix + repo_slug + suffix for prefix in ('https://github.com/', 'git@github.com:')
             for suffix in ('', '.git')}
    return all(url in valid for url in urls)


def check_route():
    require(git('branch', '--show-current') == BRANCH, f'请切回 {BRANCH}')
    remotes = git('remote').splitlines()
    for remote in ('mine', 'origin'):
        if remote in remotes and _remote_matches(remote, FORK, include_push=True):
            return remote
    raise ValueError('找不到配置为个人 Orca 仓库的 mine 或 origin，拒绝推送')


def check_upstream_route():
    remotes = git('remote').splitlines()
    for remote in ('upstream', 'origin'):
        if remote in remotes and _remote_matches(remote, UPSTREAM, include_push=False):
            return remote
    raise ValueError(f'找不到配置为官方仓库 {UPSTREAM} 的 upstream 或 origin')


def remote_head(remote):
    line = git('ls-remote', '--exit-code', remote, f'refs/heads/{BRANCH}')
    return line.split()[0]


def is_ancestor(old, new):
    return subprocess.run(['git', 'merge-base', '--is-ancestor', old, new],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def merge_head():
    res = subprocess.run(['git', 'rev-parse', '--verify', '--quiet', 'MERGE_HEAD'],
                         capture_output=True, text=True)
    return res.stdout.strip() if res.returncode == 0 else None


def changes():
    tracked = git('diff', '--no-renames', '--name-only', '-z', 'HEAD')
    staged = git('diff', '--cached', '--no-renames', '--name-only', '-z', 'HEAD')
    other = git('ls-files', '--others', '--exclude-standard', '-z', '--', '.', ':!backup.noindex')
    return sorted(set((tracked + staged + other).split('\0')) - {''})


def fetch_upstream(ref=None):
    remote = ref.split('/', 1)[0] if ref and '/' in ref else check_upstream_route()
    branch = ref.split('/', 1)[1] if ref and '/' in ref else UPSTREAM_BRANCH
    target_ref = f'{remote}/{branch}'
    subprocess.run(['git', 'fetch', remote, branch, '--depth=50'], check=True)
    for depth in (250, 1000, 3000):
        res = subprocess.run(['git', 'merge-base', 'HEAD', target_ref],
                             capture_output=True, text=True)
        if res.returncode == 0:
            return target_ref
        subprocess.run(['git', 'fetch', remote, branch, f'--depth={depth}'], check=True)
    res = subprocess.run(['git', 'merge-base', 'HEAD', target_ref], capture_output=True, text=True)
    if res.returncode != 0:
        subprocess.run(['git', 'fetch', remote, branch, '--unshallow'], check=True)
    return target_ref


def upstream_info(ref=None):
    target_ref = ref or f'{check_upstream_route()}/{UPSTREAM_BRANCH}'
    new_base = git('rev-parse', '--verify', f'{target_ref}^{{commit}}')
    mb = subprocess.run(['git', 'merge-base', 'HEAD', new_base], capture_output=True, text=True)
    require(mb.returncode == 0 and mb.stdout.strip(),
            f'找不到 HEAD 与 {target_ref} 的公共祖先，请先执行 sync-check --fetch 补齐浅克隆历史')
    old_base = mb.stdout.strip()
    count = int(git('rev-list', '--count', f'{old_base}..{new_base}'))
    version = 'unknown'
    pkg = subprocess.run(['git', 'show', f'{new_base}:package.json'], capture_output=True, text=True)
    if pkg.returncode == 0:
        version = json.loads(pkg.stdout).get('version', 'unknown')
    title = f'同步官方底座至 v{version}@{new_base[:8]}（较原底座 {old_base[:8]} 新增 {count} 处更新）'
    custom_commits = [line for line in git('log', '--first-parent', '--format=%h %s',
                                           f'{old_base}..HEAD').splitlines() if line]
    custom_files = sorted(
        f for f in git('diff', '--no-renames', '--name-only', '-z', old_base, 'HEAD').split('\0')
        if f and not f.startswith('.codex/skills/')
    )
    upstream_files = sorted(
        f for f in git('diff', '--no-renames', '--name-only', '-z', old_base, new_base).split('\0') if f
    )
    overlapping = sorted(set(custom_files) & set(upstream_files))
    overlap_commits = []
    if overlapping:
        overlap_commits = [
            line for line in git('log', '--oneline', '-n', '50',
                                 f'{old_base}..{new_base}', '--', *overlapping).splitlines() if line
        ]
    dry = subprocess.run(['git', 'merge-tree', '--write-tree', '--name-only', '--no-messages',
                          'HEAD', new_base], capture_output=True, text=True)
    dry_lines = [line for line in dry.stdout.splitlines() if line]
    conflicts = dry_lines[1:] if dry.returncode != 0 and len(dry_lines) > 1 else []
    return {
        'ref': target_ref,
        'old_base': old_base,
        'new_base': new_base,
        'upstream_version': version,
        'count': count,
        'suggested_title': title,
        'custom_commits': custom_commits,
        'custom_files_count': len(custom_files),
        'upstream_files_count': len(upstream_files),
        'overlapping_files': overlapping,
        'overlap_commits': overlap_commits,
        'dry_run_clean': dry.returncode == 0,
        'dry_run_conflicts': conflicts,
    }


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


def snapshot_sync(base, merge_parent):
    expected_parents = f'{base} {merge_parent}'
    if git('rev-parse', 'HEAD') != base:
        require(git('log', '-1', '--format=%P') == expected_parents and not changes(), '合并基线已变化')
        return git('rev-parse', 'HEAD^{tree}')
    require(merge_head() == merge_parent, '未处于预期的官方合并状态，请先执行 git merge --no-commit --no-ff')
    require(not git('ls-files', '--unmerged'), '存在未解决的合并冲突，请先处理冲突')
    with tempfile.TemporaryDirectory() as tmp:
        tmp_index = Path(tmp) / 'index'
        # Copy the real merge index so upstream force-added files matching .gitignore stay tracked.
        shutil.copy2(Path(git('rev-parse', '--git-path', 'index')), tmp_index)
        env = dict(os.environ, GIT_INDEX_FILE=str(tmp_index))
        git('add', '-A', '--', '.', ':!backup.noindex', env=env)
        tree = git('write-tree', env=env)
        require(tree != git('rev-parse', 'HEAD^{tree}'), '合并后没有源码变化')
        return tree


def snapshot_state(state):
    if state.get('mode') == 'sync':
        return snapshot_sync(state['base'], state['merge_parent'])
    return snapshot(state['base'], state['files'])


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
    is_sync = state.get('mode') == 'sync'
    base, tree = state['base'], state['tree']
    remote_base = state.get('remote_base', base)
    expected_parents = f"{base} {state['merge_parent']}" if is_sync else base
    ref = f'refs/heads/{BRANCH}'
    if state['phase'] == 'approved':
        if git('rev-parse', 'HEAD') == base:
            require(is_ancestor(remote_base, base), '本地基线未包含远端提交，禁止强推')
            require(remote_head(remote) == remote_base, '远端已改变，禁止覆盖其他提交')
            require(snapshot_state(state) == tree, '验收后源码已改变，请重新构建和验收')
            if is_sync:
                git('add', '-A', '--', '.', ':!backup.noindex')
                require(git('write-tree') == tree, '暂存内容不匹配')
                git('commit', '-m', state['title'])
                require(git('log', '-1', '--format=%P%n%T%n%s') == '\n'.join((expected_parents, tree, state['title'])),
                        '本地合并提交与验收内容不一致，请先检查 Git 历史')
                gate(state['merge_parent'])
            else:
                files = state['files']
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
        require(git('log', '-1', '--format=%P%n%T%n%s') == '\n'.join((expected_parents, tree, state['title'])),
                '本地提交与验收内容不一致，请先检查 Git 历史')
        save('committed', commit=git('rev-parse', 'HEAD'))
    commit = state['commit']
    require(git('rev-parse', 'HEAD') == commit and git('rev-parse', 'HEAD^{tree}') == tree,
            '本地版本发生变化')
    require(not changes(), '存在新改动，停止推送')
    head = remote_head(remote)
    if head != commit:
        require(head == remote_base and is_ancestor(remote_base, commit), '远端已变化，停止推送')
        git('push', remote, f'{commit}:{ref}')
    require(remote_head(remote) == commit, '远端未确认该提交，保留原安装')
    save('pushed')
