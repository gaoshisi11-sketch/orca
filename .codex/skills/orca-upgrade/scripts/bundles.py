"""macOS bundle checks and an interruption-safe installation."""
import ctypes
import hashlib
import os
import plistlib
import shutil
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

APP = Path('/Applications/Orca.app')
OFFICIAL_TEAM = '6CX3WHS9HZ'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _process_rows(app):
    prefix = str(app) + '/'
    listing = subprocess.check_output(['/bin/ps', '-axo', 'pid=,stat=,comm='], text=True, errors='replace')
    rows = []
    for line in listing.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and 'Z' not in parts[1] and parts[2].startswith(prefix):
            rows.append((int(parts[0]), parts[2]))
    return rows


def processes(app):
    return [pid for pid, _ in _process_rows(app)]


def main_processes(app):
    main = str(app) + '/Contents/MacOS/Orca'
    return [pid for pid, comm in _process_rows(app) if comm == main]


def background_processes(app):
    main = str(app) + '/Contents/MacOS/Orca'
    return [pid for pid, comm in _process_rows(app) if comm != main]


def _signal_pids(pids, sig):
    for pid in pids:
        try:
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError):
            pass


def _wait_until(predicate, timeout, poll):
    deadline = time.monotonic() + timeout
    while True:
        done = predicate()
        if done is not None:
            return done
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        time.sleep(min(poll, remaining))


def stop_background(apps, grace=2.0, term_timeout=5.0, kill_timeout=3.0, poll=0.25):
    targets = [apps] if isinstance(apps, (str, os.PathLike)) else list(apps)

    def any_main():
        return any(main_processes(app) for app in targets)

    def remaining():
        pids = []
        for app in targets:
            pids.extend(pid for pid in background_processes(app) if pid != os.getpid())
        return sorted(set(pids))

    def check():
        if any_main():
            return False
        if not remaining():
            return True
        return None

    status = check()
    if status is not None:
        return status

    # Give Electron helpers a brief window to exit on their own after the main GUI closes.
    status = _wait_until(check, grace, poll)
    if status is not None:
        return status

    pids = remaining()
    if any_main():
        return False
    if pids:
        ts = time.strftime('%Y-%m-%d %H:%M:%S')
        print(f'[{ts}] 主程序已退出，正在结束残留后台进程：{pids}', file=sys.stderr, flush=True)
        _signal_pids(pids, signal.SIGTERM)
        status = _wait_until(check, term_timeout, poll)
        if status is not None:
            return status

    pids = remaining()
    if any_main():
        return False
    if pids:
        ts = time.strftime('%Y-%m-%d %H:%M:%S')
        print(f'[{ts}] 残留后台进程未响应 SIGTERM，发送 SIGKILL：{pids}', file=sys.stderr, flush=True)
        _signal_pids(pids, signal.SIGKILL)
        status = _wait_until(check, kill_timeout, poll)
        if status is not None:
            return status

    return not any_main() and not remaining()


def identity(app):
    require(app.resolve() == app and app.is_dir(), f'安装包路径无效或含软链接 {app}')
    contents = app / 'Contents'
    info = plistlib.loads((contents / 'Info.plist').read_bytes())
    require(info.get('CFBundleIdentifier') == 'com.stablyai.orca', '应用标识不匹配')
    require(os.access(contents / 'MacOS/Orca', os.X_OK), 'Orca 主程序不可执行')
    require((contents / 'Resources/app.asar').is_file(), '缺少 app.asar')
    # macOS can change Finder icons and metadata when launching the candidate.
    require(all(p.name in ('Contents', 'Icon\r', '.DS_Store') for p in app.iterdir()),
            f'包内有非标准文件，停止自动替换 {app}')
    digest = hashlib.sha256()
    for file in sorted([contents, *contents.rglob('*')]):
        meta = file.lstat()
        digest.update(os.fsencode(file.relative_to(app)) + b'\0')
        digest.update(f'{meta.st_mode}:'.encode())
        if stat.S_ISLNK(meta.st_mode):
            require(contents in file.resolve().parents and file.exists(), f'异常链接 {file}')
            digest.update(os.fsencode(os.readlink(file)) + b'\0')
        elif stat.S_ISREG(meta.st_mode):
            digest.update(f'{meta.st_size}:'.encode())
            with file.open('rb') as stream:
                for data in iter(lambda: stream.read(1048576), b''):
                    digest.update(data)
        else:
            require(stat.S_ISDIR(meta.st_mode), f'未知文件类型 {file}')
    return digest.hexdigest()


def official(app):
    subprocess.run(['/usr/bin/codesign', '--verify', '--deep',
                    '-R=anchor apple generic and certificate leaf[subject.OU] = "' + OFFICIAL_TEAM + '"',
                    str(app)], check=True)
    return identity(app)


def backup(root):
    target = root / 'backup.noindex/Orca-official.app'
    if not os.path.lexists(target):
        source = official(APP)
        target.parent.mkdir(exist_ok=True)
        require(target.parent.resolve() == target.parent, '备份目录不能为链接')
        tmp = target.with_name('Orca-official.pending.app')
        require(not os.path.lexists(tmp), '发现未完成的官方备份，请先检查')
        subprocess.run(['/usr/bin/ditto', str(APP), str(tmp)], check=True)
        require(official(tmp) == source, '官方备份校验失败')
        rename(tmp, target, 4)  # RENAME_EXCL
    return official(target)


def rename(a, b, flags):
    swap = ctypes.CDLL(None, use_errno=True).renamex_np
    if swap(os.fsencode(a), os.fsencode(b), flags):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def remove_bundle(path, expected):
    if processes(path) and not main_processes(path):
        stop_background([path])
    require(identity(path) == expected and not processes(path), f'文件已变化或仍在使用 {path}')
    require(shutil.rmtree.avoids_symlink_attacks, '当前 Python 缺少安全目录删除支持')
    shutil.rmtree(path)


def install(root, candidate, state):
    require(official(root / 'backup.noindex/Orca-official.app') == state['backup'],
            '官方备份有变化，保留现有应用')
    new, old = state['digest'], state['previous']
    current = identity(APP) if os.path.lexists(APP) else None
    if current != new:
        require(current == old and identity(candidate) == new, '安装目标或验收包已变化')
        require(not processes(APP) and not processes(candidate), '请先退出正在使用的 Orca')
        rename(candidate, APP, 2 if old else 4)  # RENAME_SWAP or RENAME_EXCL
        try:
            require(identity(APP) == new, '安装后校验失败')
        except BaseException:
            rename(APP, candidate, 2 if old else 4)
            raise
    # A restart after the swap can repeat just this final cleanup.
    retired = candidate.with_name('.retired')
    marker = candidate.with_name('.retired-inode')
    if os.path.lexists(candidate):
        found = identity(candidate)
        require(found in (new, old) and not processes(candidate), '旧包不匹配或仍在运行')
        require(not marker.is_symlink(), '清理标记异常')
        marker.write_text(str(candidate.stat().st_ino))
        rename(candidate, retired, 4)
    if os.path.lexists(retired):
        require(retired.resolve() == retired and retired.is_dir() and not processes(retired)
                and marker.read_text() == str(retired.stat().st_ino)
                and shutil.rmtree.avoids_symlink_attacks, '请核对中断的清理目录')
        shutil.rmtree(retired)
    marker.unlink(missing_ok=True)
