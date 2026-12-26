"""Run with python3 -B scripts/test_workflow.py on macOS. No live apps or network."""
import os
from pathlib import Path
import plistlib
import subprocess
import tempfile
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
        self.root = home / 'repo'
        self.root.mkdir()
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.root)
        self.installed = home / 'Applications/Orca.app'
        self.previous = app(self.installed, 'old')
        self.backup = self.root / 'backup.noindex/Orca-official.app'
        self.original = app(self.backup, 'official')
        for ctx in (patch.dict(os.environ, HOME=str(home), GIT_CONFIG_NOSYSTEM='1',
                               GIT_ALLOW_PROTOCOL='file', GIT_CONFIG_GLOBAL='/dev/null'),
                    patch.object(bundles, 'APP', self.installed),
                    patch.object(bundles, 'official', bundles.identity),
                    patch.object(upgrade.build, 'build', fake_build),
                    patch.object(release, 'gate', lambda base: None)):
            ctx.start()
            self.addCleanup(ctx.stop)
        git = release.git
        git('init', '-q', '-b', release.BRANCH)
        git('config', 'user.name', 'Fixture')
        git('config', 'user.email', 'fixture@example.invalid')
        Path('.gitignore').write_text('dist/\n')
        self.file = Path('example.txt')
        self.file.write_text('one')
        git('add', 'example.txt', '.gitignore')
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


if __name__ == '__main__':
    unittest.main()
