"""Run with python3 -B scripts/test_workflow.py on macOS. No live apps or network."""
import argparse
import json
import os
from pathlib import Path
import plistlib
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

import bundles
import release
import upgrade


def app(path, version):
    contents = path / 'Contents'
    (contents / 'MacOS').mkdir(parents=True)
    (contents / 'Resources').mkdir()
    (contents / 'Info.plist').write_bytes(plistlib.dumps({'CFBundleIdentifier': 'com.stablyai.orca'}))
    exe = contents / 'MacOS/Orca'
    exe.write_text('#!/bin/sh\nexit 0\n')
    exe.chmod(0o755)
    (contents / 'Resources/app.asar').write_text(version)
    return bundles.identity(path)


def fake_build(root, output, tree, tests):
    path = output/'mac-arm64/Orca.app'
    return path, app(path, 'new')


class TestRelease(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name).resolve()
        self.home = home
        self.root = home / 'repo'
        self.root.mkdir()
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.root)
        self.installed = home / 'Applications/Orca.app'
        self.previous = app(self.installed, 'old')
        self.backup = self.root / 'backup.noindex/Orca-official.app'
        self.original = app(self.backup, 'official')
        self.gate_bases = []
        for ctx in (patch.dict(os.environ, HOME=str(home), GIT_CONFIG_NOSYSTEM='1',
                               GIT_ALLOW_PROTOCOL='file', GIT_CONFIG_GLOBAL='/dev/null'),
                    patch.object(bundles, 'APP', self.installed),
                    patch.object(bundles, 'official', bundles.identity),
                    patch.object(upgrade.build, 'build', fake_build),
                    patch.object(release, 'gate', lambda base: self.gate_bases.append(base))):
            ctx.start()
            self.addCleanup(ctx.stop)
        git = release.git
        git('init', '-q', '-b', release.BRANCH)
        git('config', 'user.name', 'Fixture')
        git('config', 'user.email', 'fixture@example.invalid')
        Path('.gitignore').write_text('dist/\nsrc/**/*.d.ts\n')
        Path('package.json').write_text(json.dumps({'version': '1.4.214'}))
        self.file = Path('example.txt')
        self.file.write_text('one')
        git('add', 'example.txt', '.gitignore', 'package.json')
        git('commit', '-qm', 'base')
        self.base = git('rev-parse', 'HEAD')
        git('init', '-q', '--bare', str(home/'remote'))
        git('remote', 'add', 'mine', str(home/'remote'))
        git('push', '-q', 'mine', 'HEAD')
        with self.assertRaises(ValueError):
            release.check_route()
        route = patch.object(release, 'check_route', lambda: 'mine')
        route.start()
        self.addCleanup(route.stop)
        self.reload().begin('新功能')
        self.file.write_text('two')
        self.reload().prepare(['example.txt'], [])
        self.token = self.flow.state['id']

    def reload(self):
        self.flow = upgrade.Workflow(self.root)
        self.flow.load()
        return self.flow

    def _seed_upstream(self, upstream_changes):
        """Create an upstream bare repo branched from self.base with commits, fetched as origin/main."""
        git = release.git
        up_work = self.home / 'upstream-work'
        up_bare = self.home / 'upstream.git'
        git('init', '-q', '--bare', str(up_bare))
        git('clone', '-q', str(self.root), str(up_work))
        subprocess.run(['git', '-C', str(up_work), 'checkout', '-q', '-b', 'main', self.base], check=True)
        subprocess.run(['git', '-C', str(up_work), 'config', 'user.name', 'Upstream'], check=True)
        subprocess.run(['git', '-C', str(up_work), 'config', 'user.email', 'up@example.invalid'], check=True)
        for msg, files in upstream_changes:
            for rel, content in files.items():
                p = up_work / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(content)
                subprocess.run(['git', '-C', str(up_work), 'add', '-f', rel], check=True)
            subprocess.run(['git', '-C', str(up_work), 'commit', '-qm', msg], check=True)
        subprocess.run(['git', '-C', str(up_work), 'push', '-q', str(up_bare), 'main:refs/heads/main'], check=True)
        if 'origin' not in git('remote').splitlines():
            git('remote', 'add', 'origin', str(up_bare))
        git('fetch', '-q', 'origin', 'main')
        return git('rev-parse', 'origin/main')

    def test_approval_and_tampering(self):
        with self.assertRaises(ValueError):
            self.reload().resume()
        with self.assertRaises(ValueError):
            self.reload().approve('stale')
        self.file.write_text('three')
        with self.assertRaises(ValueError):
            self.reload().approve(self.token)
        self.reload().prepare(['example.txt'], [])
        self.assertNotEqual(self.flow.state['id'], self.token)
        (self.flow.app()/'Contents/Resources/app.asar').write_text('tampered')
        with self.assertRaises(ValueError):
            self.flow.approve(self.flow.state['id'])
        self.assertEqual(release.remote_head('mine'), self.base)
        self.assertEqual(bundles.identity(self.installed), self.previous)

    def test_resume_after_lost_push_acknowledgement(self):
        git = release.git

        def interrupted(*args, **kwargs):
            result = git(*args, **kwargs)
            if args[0] == 'push':
                raise ConnectionError('lost response')
            return result

        with patch.object(release, 'git', interrupted), self.assertRaises(ConnectionError):
            self.reload().approve(self.token)
        self.assertEqual(self.reload().state['phase'], 'committed')
        self.assertEqual(bundles.identity(self.installed), self.previous)
        self.reload().resume()
        self.reload().resume()
        self.assertEqual(self.flow.state['phase'], 'installed')
        self.assertEqual(release.remote_head('mine'), git('rev-parse', 'HEAD'))
        self.assertEqual(git('rev-list', '--count', 'HEAD'), '2')
        self.assertEqual(bundles.identity(self.installed), self.flow.state['digest'])
        self.assertFalse(self.flow.app().exists())
        self.assertEqual(bundles.identity(self.backup), self.original)

    def test_cancel_then_resume_with_already_staged_deletion(self):
        self.reload().discard(cancel=True)
        self.assertEqual(self.file.read_text(), 'two')
        self.file.unlink()
        release.git('add', '-u')
        self.reload().prepare(['example.txt'], [])
        self.flow.approve(self.flow.state['id'])
        self.assertEqual(release.git('ls-tree', 'HEAD', 'example.txt'), '')
        self.assertEqual(self.flow.state['phase'], 'installed')

    def test_commit_hook_change_needs_new_acceptance(self):
        hook = Path('.git/hooks/pre-commit')
        hook.write_text('#!/bin/sh\necho formatted > example.txt\ngit add example.txt\n')
        hook.chmod(0o755)
        with self.assertRaises(ValueError):
            self.reload().approve(self.token)
        self.assertEqual(release.remote_head('mine'), self.base)
        self.reload().prepare(['example.txt'], [])
        with self.assertRaises(ValueError):
            self.reload().approve(self.token)
        self.flow.approve(self.flow.state['id'])
        self.assertEqual(release.git('rev-list', '--count', 'HEAD'), '2')
        self.assertEqual(self.flow.state['phase'], 'installed')

    def test_partial_cleanup_can_finish(self):
        def fail_after_removing_plist(path):
            (path/'Contents/Info.plist').unlink()
            raise OSError('interrupted cleanup')

        fail_after_removing_plist.avoids_symlink_attacks = True
        with patch.object(bundles.shutil, 'rmtree', fail_after_removing_plist):
            with self.assertRaises(OSError):
                bundles.install(self.root, self.flow.app(), self.flow.state)
        bundles.install(self.root, self.flow.app(), self.flow.state)
        self.assertFalse(self.flow.app().with_name('.retired').exists())
        self.assertEqual(bundles.identity(self.backup), self.original)

    def test_postpone_and_recover_after_swap(self):
        with patch.object(bundles, 'processes', lambda _: [123]), patch.object(upgrade, 'submit'):
            self.reload().approve(self.token)
        self.assertEqual(self.reload().state['phase'], 'waiting_exit')
        self.assertEqual(bundles.identity(self.installed), self.previous)
        bundles.rename(self.flow.app(), self.installed, 2)
        self.reload().resume(worker=True)
        self.assertFalse(self.flow.app().exists())
        self.assertEqual(bundles.identity(self.installed), self.flow.state['digest'])
        self.assertEqual(bundles.identity(self.backup), self.original)

    def test_sync_check_and_merge_release(self):
        git = release.git
        self.reload().approve(self.token)
        custom_head = git('rev-parse', 'HEAD')
        upstream_head = self._seed_upstream([
            ('feat: upstream feature A', {
                'upstream_a.txt': 'a\n',
                'src/types/upstream-ignored.d.ts': 'export {}\n',
            }),
            ('chore: bump version', {'package.json': json.dumps({'version': '1.4.325'})}),
        ])
        with patch.object(release, 'check_upstream_route', lambda: 'origin'):
            info = release.upstream_info()
            self.assertEqual(info['old_base'], self.base)
            self.assertEqual(info['new_base'], upstream_head)
            self.assertEqual(info['count'], 2)
            self.assertTrue(info['dry_run_clean'])
            self.assertEqual(info['overlapping_files'], [])
            expected_title = (
                f"同步官方底座至 v1.4.325@{upstream_head[:8]}"
                f"（较原底座 {self.base[:8]} 新增 2 处更新）"
            )
            self.assertEqual(info['suggested_title'], expected_title)

            self.reload().begin_sync()
            self.assertEqual(self.flow.state['mode'], 'sync')
            self.assertEqual(self.flow.state['title'], expected_title)

            with self.assertRaises(ValueError):
                self.reload().prepare([], [])
            subprocess.run(['git', 'merge', '--no-commit', '--no-ff', upstream_head], check=True)
            with self.assertRaises(ValueError):
                self.reload().prepare(['upstream_a.txt'], [])

            self.gate_bases.clear()
            self.reload().prepare([], [])
            sync_token = self.flow.state['id']
            self.reload().approve(sync_token)

        self.assertEqual(self.flow.state['phase'], 'installed')
        self.assertEqual(git('log', '-1', '--format=%P'), f'{custom_head} {upstream_head}')
        self.assertEqual(git('log', '-1', '--format=%s'), expected_title)
        self.assertEqual(self.gate_bases, [upstream_head])
        self.assertEqual(release.remote_head('mine'), git('rev-parse', 'HEAD'))
        self.assertEqual(Path('example.txt').read_text(), 'two')
        self.assertEqual(Path('upstream_a.txt').read_text(), 'a\n')
        self.assertEqual(Path('src/types/upstream-ignored.d.ts').read_text(), 'export {}\n')
        self.assertTrue(git('ls-tree', 'HEAD', 'src/types/upstream-ignored.d.ts'))
        self.assertEqual(bundles.identity(self.installed), self.flow.state['digest'])

    def test_sync_rejects_conflicts_and_tampering_and_allows_unpushed_ancestor(self):
        git = release.git
        self.reload().approve(self.token)
        # Simulate an unpushed local skill commit ahead of mine/custom-fork-nav
        Path('.codex/skills/orca-upgrade').mkdir(parents=True, exist_ok=True)
        Path('.codex/skills/orca-upgrade/note.txt').write_text('updated skill\n')
        git('add', '.codex/skills/orca-upgrade/note.txt')
        git('commit', '-qm', '更新技能')
        local_head = git('rev-parse', 'HEAD')
        upstream_head = self._seed_upstream([
            ('feat: conflicting edit', {'example.txt': 'upstream-conflict\n'}),
        ])
        with patch.object(release, 'check_upstream_route', lambda: 'origin'):
            info = release.upstream_info()
            self.assertFalse(info['dry_run_clean'])
            self.assertEqual(info['overlapping_files'], ['example.txt'])
            self.assertEqual(info['dry_run_conflicts'], ['example.txt'])

            self.reload().begin_sync()
            res = subprocess.run(['git', 'merge', '--no-commit', '--no-ff', upstream_head],
                                 capture_output=True, text=True)
            self.assertNotEqual(res.returncode, 0)
            with self.assertRaises(ValueError):
                self.reload().prepare([], [])
            # Resolve conflict cleanly
            self.file.write_text('resolved-both\n')
            git('add', 'example.txt')
            self.reload().prepare([], [])
            sync_token = self.flow.state['id']
            # Tamper after prepare must fail approve
            self.file.write_text('tampered\n')
            with self.assertRaises(ValueError):
                self.reload().approve(sync_token)
            # Re-prepare and approve succeeds, pushing both local_head and merge commit cleanly
            self.file.write_text('resolved-both\n')
            self.reload().prepare([], [])
            self.reload().approve(self.flow.state['id'])

        self.assertEqual(self.flow.state['phase'], 'installed')
        self.assertEqual(git('log', '-1', '--format=%P'), f'{local_head} {upstream_head}')
        self.assertEqual(release.remote_head('mine'), git('rev-parse', 'HEAD'))

    def test_process_classification_and_zombie_filtering(self):
        fake_ps = '\n'.join([
            f'  101 S    {self.installed}/Contents/MacOS/Orca',
            f'  102 S    {self.installed}/Contents/Resources/bin/orca-terminal-host',
            f'  103 S    {self.installed}/Contents/Frameworks/Electron Framework.framework/Helpers/chrome_crashpad_handler',
            f'  104 Z+   {self.installed}/Contents/Frameworks/Orca Helper.app/Contents/MacOS/Orca Helper',
            f'  105 S    {self.installed}.bak/Contents/MacOS/Orca',
        ]) + '\n'
        with patch.object(bundles.subprocess, 'check_output', return_value=fake_ps):
            self.assertEqual(bundles.main_processes(self.installed), [101])
            self.assertEqual(bundles.background_processes(self.installed), [102, 103])
            self.assertEqual(bundles.processes(self.installed), [101, 102, 103])

    def test_stop_background_respects_running_main_and_escalates(self):
        candidate = self.flow.app()
        # Main GUI running on candidate must prevent killing lingering daemon on installed app.
        rows = {
            self.installed: [(201, f'{self.installed}/Contents/Resources/bin/orca-terminal-host')],
            candidate: [(301, f'{candidate}/Contents/MacOS/Orca')],
        }
        sent = []

        def fake_rows(app_path):
            return list(rows.get(app_path, []))

        def fake_kill(pid, sig):
            sent.append((pid, sig))
            if pid == 201 and sig == signal.SIGTERM:
                rows[self.installed] = [(p, c) for p, c in rows[self.installed] if p != 201]
            elif pid == 202 and sig == signal.SIGKILL:
                rows[self.installed] = [(p, c) for p, c in rows[self.installed] if p != 202]

        with patch.object(bundles, '_process_rows', side_effect=fake_rows), \
                patch.object(bundles.os, 'kill', side_effect=fake_kill):
            self.assertFalse(bundles.stop_background([self.installed, candidate], grace=0.02, poll=0.01))
            self.assertEqual(sent, [])

            # Once main GUI exits, SIGTERM stops normal daemon (201) and SIGKILL stops stubborn daemon (202).
            rows[candidate] = []
            rows[self.installed].append((202, f'{self.installed}/Contents/Frameworks/Electron Framework.framework/Helpers/chrome_crashpad_handler'))
            self.assertTrue(
                bundles.stop_background(
                    [self.installed, candidate],
                    grace=0.02,
                    term_timeout=0.05,
                    kill_timeout=0.05,
                    poll=0.01,
                )
            )
            self.assertEqual(sent, [(201, signal.SIGTERM), (202, signal.SIGTERM), (202, signal.SIGKILL)])

    def test_on_quit_waits_for_main_then_stops_lingering_daemons(self):
        candidate = self.flow.app()
        rows = {
            self.installed: [(401, f'{self.installed}/Contents/Resources/bin/orca-terminal-host')],
            candidate: [
                (501, f'{candidate}/Contents/MacOS/Orca'),
                (502, f'{candidate}/Contents/Frameworks/Orca Helper.app/Contents/MacOS/Orca Helper'),
            ],
        }
        sent = []
        polls = {'count': 0}

        def fake_rows(app_path):
            return list(rows.get(app_path, []))

        def fake_kill(pid, sig):
            sent.append((pid, sig))
            for key in list(rows):
                rows[key] = [(p, c) for p, c in rows[key] if p != pid]

        real_sleep = time.sleep
        real_stop = bundles.stop_background

        def fake_sleep(seconds):
            if seconds >= 1:
                polls['count'] += 1
                if polls['count'] == 2:
                    # Simulate user pressing Cmd+Q: main GUI exits, background daemons linger.
                    rows[candidate] = [(p, c) for p, c in rows[candidate] if p != 501]
            else:
                real_sleep(seconds)

        with patch.object(bundles, '_process_rows', side_effect=fake_rows), \
                patch.object(bundles.os, 'kill', side_effect=fake_kill), \
                patch.object(upgrade, 'submit'):
            self.reload().approve(self.token)
            self.assertEqual(self.reload().state['phase'], 'waiting_exit')
            self.assertEqual(sent, [])

        with patch.object(bundles, '_process_rows', side_effect=fake_rows), \
                patch.object(bundles.os, 'kill', side_effect=fake_kill), \
                patch.object(
                    bundles,
                    'stop_background',
                    lambda apps: real_stop(apps, grace=0.02, term_timeout=0.05, kill_timeout=0.05, poll=0.01),
                ), \
                patch.object(upgrade.time, 'sleep', side_effect=fake_sleep):
            self.reload().dispatch(argparse.Namespace(command='_on_quit', id=self.token))

        self.assertEqual(self.reload().state['phase'], 'installed')
        self.assertEqual(sent, [(401, signal.SIGTERM), (502, signal.SIGTERM)])
        self.assertEqual(bundles.identity(self.installed), self.flow.state['digest'])
        self.assertFalse(candidate.exists())

    def test_discard_stops_lingering_candidate_daemon_but_protects_running_main(self):
        candidate = self.flow.app()
        rows = {
            candidate: [
                (601, f'{candidate}/Contents/MacOS/Orca'),
                (602, f'{candidate}/Contents/Frameworks/Orca Helper.app/Contents/MacOS/Orca Helper'),
            ]
        }
        sent = []

        def fake_rows(app_path):
            return list(rows.get(app_path, []))

        def fake_kill(pid, sig):
            sent.append((pid, sig))
            rows[candidate] = [(p, c) for p, c in rows[candidate] if p != pid]

        real_stop = bundles.stop_background
        with patch.object(bundles, '_process_rows', side_effect=fake_rows), \
                patch.object(bundles.os, 'kill', side_effect=fake_kill), \
                patch.object(
                    bundles,
                    'stop_background',
                    lambda apps: real_stop(apps, grace=0.02, term_timeout=0.05, kill_timeout=0.05, poll=0.01),
                ):
            # Main GUI still running -> refuse to delete candidate and send no signals.
            with self.assertRaises(ValueError):
                self.reload().discard(cancel=True)
            self.assertEqual(sent, [])
            self.assertTrue(candidate.exists())

            # Main GUI exits, lingering daemon stays -> discard stops daemon and deletes candidate.
            rows[candidate] = [(602, f'{candidate}/Contents/Frameworks/Orca Helper.app/Contents/MacOS/Orca Helper')]
            self.reload().discard(cancel=True)
            self.assertEqual(sent, [(602, signal.SIGTERM)])
            self.assertFalse(candidate.exists())
            self.assertEqual(self.reload().state['phase'], 'cancelled')

    def test_real_lingering_daemons_terminated_and_installed(self):
        if shutil.which('cc') is None:
            self.skipTest('cc unavailable for live subprocess test')
        # Add real Mach-O helper binaries (one normal, one ignoring SIGTERM) to installed app.
        helper_dir = self.installed / 'Contents/Resources/bin'
        helper_dir.mkdir(parents=True, exist_ok=True)
        normal_bin = helper_dir / 'orca-terminal-host'
        stubborn_bin = helper_dir / 'chrome_crashpad_handler'
        subprocess.run(
            ['cc', '-x', 'c', '-', '-o', str(normal_bin)],
            input='#include <unistd.h>\nint main(){pause();return 0;}\n',
            text=True,
            check=True,
        )
        subprocess.run(
            ['cc', '-x', 'c', '-', '-o', str(stubborn_bin)],
            input='#include <signal.h>\n#include <unistd.h>\nint main(){signal(SIGTERM,SIG_IGN);while(1)pause();}\n',
            text=True,
            check=True,
        )
        # Re-prepare so state['previous'] reflects the updated installed bundle hash.
        self.reload().prepare(['example.txt'], [])
        live_token = self.flow.state['id']
        p_normal = subprocess.Popen([str(normal_bin)])
        p_stubborn = subprocess.Popen([str(stubborn_bin)])
        self.addCleanup(lambda: (p_normal.kill() if p_normal.poll() is None else None, p_normal.wait()))
        self.addCleanup(lambda: (p_stubborn.kill() if p_stubborn.poll() is None else None, p_stubborn.wait()))
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            found = set(bundles.background_processes(self.installed))
            if {p_normal.pid, p_stubborn.pid}.issubset(found):
                break
            time.sleep(0.05)
        self.assertEqual(bundles.main_processes(self.installed), [])
        self.assertTrue({p_normal.pid, p_stubborn.pid}.issubset(set(bundles.background_processes(self.installed))))

        real_stop = bundles.stop_background
        with patch.object(
            bundles,
            'stop_background',
            lambda apps: real_stop(apps, grace=0.1, term_timeout=0.4, kill_timeout=1.0, poll=0.05),
        ):
            self.reload().approve(live_token)

        self.assertEqual(self.reload().state['phase'], 'installed')
        self.assertIsNotNone(p_normal.wait(timeout=2))
        self.assertIsNotNone(p_stubborn.wait(timeout=2))
        self.assertEqual(bundles.processes(self.installed), [])
        self.assertEqual(bundles.identity(self.installed), self.flow.state['digest'])
        self.assertFalse(self.flow.app().exists())


if __name__ == '__main__':
    unittest.main()
