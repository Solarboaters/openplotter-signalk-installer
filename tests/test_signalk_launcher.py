"""Exercise real signalkPostInstall.main and execute its generated shell wrapper.

See tests/LAUNCHER_VALIDATION.md for the disposable offline container command.
npm/apt/systemctl/chown/chmod are boundary doubles; no packages are installed.
OpenPlotter configuration is a fixture. File generation and shell execution are real.
The tiny executable installed by the npm double reports which installation ran.
"""
import builtins
import contextlib
import importlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch


settings = types.ModuleType('openplotterSettings')
settings.conf = types.SimpleNamespace(Conf=None)
settings.language = types.SimpleNamespace(Language=None)
settings.platform = types.SimpleNamespace(Platform=None)
with patch.dict(sys.modules, {'openplotterSettings': settings}):
    installer = importlib.import_module('openplotterSignalkInstaller.signalkPostInstall')


class LauncherTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / 'home/pi'
        self.home.mkdir(parents=True)
        self.sk = self.home / '.signalk'
        self.prefix = self.root / 'usr/local'
        self.marker = 'first-install'
        self.calls = []
        self.config = types.SimpleNamespace(
            home=str(self.home), user='pi', get=lambda *args: 'en',
            set=lambda *args: None)
        self.platform = types.SimpleNamespace(skDir='')
        self.addCleanup(patch.stopall)
        patch.object(installer, 'conf', types.SimpleNamespace(Conf=lambda: self.config)).start()
        patch.object(installer, 'language', types.SimpleNamespace(Language=lambda *args: None)).start()
        patch.object(installer, 'platform', types.SimpleNamespace(Platform=lambda: self.platform)).start()
        patch.object(installer, '_', lambda text: text, create=True).start()
        patch.object(installer, 'open', self.file_open, create=True).start()
        patch.object(installer, 'os', types.SimpleNamespace(
            path=os.path, mkdir=os.mkdir, system=self.system)).start()
        patch.object(installer, 'subprocess', types.SimpleNamespace(
            call=self.call, check_output=self.check_output)).start()
        patch.object(sys, 'argv', ['signalkPostInstall']).start()

    def file_open(self, name, *args, **kwargs):
        path = Path(name)
        system_files = {
            '/etc/systemd/system/check-signalk-security.service',
            '/etc/systemd/system/signalk.socket',
            '/etc/systemd/system/signalk.service',
            '/usr/share/applications/openplotter-signalk.desktop',
        }
        if str(path) in system_files:
            path = self.root / 'system-files' / str(path).lstrip('/')
            path.parent.mkdir(parents=True, exist_ok=True)
        elif not path.is_relative_to(self.root):
            raise AssertionError('Unexpected file access: ' + str(path))
        return builtins.open(path, *args, **kwargs)

    def check_output(self, command, **kwargs):
        self.calls.append(command)
        if command == 'apt-cache policy':
            return b'https://deb.nodesource.com/node_22.x nodistro'
        if command == ['npm', 'config', 'get', 'prefix']:
            return (str(self.prefix) + '\n').encode()
        raise AssertionError('Unexpected subprocess: ' + repr(command))

    def system(self, command):
        self.assertEqual(command, 'npm install -g npm@latest')
        self.calls.append(command)
        return 0

    def binary(self, prefix):
        return prefix / 'lib/node_modules/signalk-server/bin/signalk-server'

    def call(self, command):
        self.calls.append(command)
        if command == ['npm', 'install', '--verbose', '-g', 'signalk-server']:
            target = self.binary(self.prefix)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('#!/bin/sh\nprintf \'%s\\n\' ' + self.marker + ' "$@"\n')
            target.chmod(0o755)
        elif command[:2] == ['chmod', '775']:
            self.assertEqual(command[2], str(self.sk / 'signalk-server'))
            Path(command[2]).chmod(0o775)
        elif command == ['chown', '-R', 'pi:pi', str(self.sk)]:
            pass
        elif command in [
            ['systemctl', action, unit]
            for action, unit in [
                ('stop', 'signalk.service'), ('stop', 'signalk.socket'),
                ('enable', 'check-signalk-security.service'),
                ('enable', 'signalk.service'), ('enable', 'signalk.socket'),
                ('restart', 'signalk.socket'), ('restart', 'signalk.service')]]:
            pass
        elif command == ['systemctl', 'daemon-reload']:
            pass
        else:
            raise AssertionError('Unexpected subprocess: ' + repr(command))
        return 0

    def install(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            installer.main()
        self.assertNotIn('FAILED:', output.getvalue(), output.getvalue())
        unit = self.root / 'system-files/etc/systemd/system/signalk.service'
        self.assertIn('ExecStart=' + str(self.sk / 'signalk-server') + '\n', unit.read_text())
        self.assertIn(['systemctl', 'restart', 'signalk.service'], self.calls)

    def launch(self, marker):
        wrapper = self.sk / 'signalk-server'
        self.assertTrue(wrapper.is_file(), 'Installer did not create its service launcher')
        result = subprocess.run(['/bin/sh', str(wrapper), '--demo'],
                                text=True, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [marker, '-c', str(self.sk), '--demo'])

    def preserve_user_config(self):
        values = {
            'settings.json': '{"pipedProviders":[{"id":"boat"}]}\n',
            'security.json': '{"users":[{"id":"owner"}]}\n',
            'package.json': '{"dependencies":{"boat-plugin":"1.0.0"}}\n',
        }
        for name, content in values.items():
            (self.sk / name).write_text(content)
        return values

    def assert_config(self, values):
        for name, content in values.items():
            self.assertEqual((self.sk / name).read_text(), content, name)

    def test_fresh_install_local_prefix(self):
        self.install()
        self.launch('first-install')

    def test_fresh_install_usr_prefix(self):
        self.prefix = self.root / 'usr'
        self.install()
        self.launch('first-install')

    def test_removed_local_install_is_replaced_by_usr_install(self):
        # #10 reports a missing /usr/local launcher and a working /usr copy.
        # A prefix change is a reproducing scenario, not a proven cause on the Pi.
        self.install()
        saved = self.preserve_user_config()
        shutil.rmtree(self.prefix / 'lib/node_modules/signalk-server')
        self.prefix = self.root / 'usr'
        self.marker = 'updated-install'
        self.install()
        self.assert_config(saved)
        self.launch('updated-install')

    def test_old_usr_install_does_not_run_after_local_update(self):
        # #6: old binary remains, so a stale wrapper silently runs the wrong version.
        self.prefix = self.root / 'usr'
        self.install()
        saved = self.preserve_user_config()
        self.prefix = self.root / 'usr/local'
        self.marker = 'updated-install'
        self.install()
        self.assert_config(saved)
        self.launch('updated-install')

    def test_update_with_unchanged_prefix_preserves_configuration(self):
        self.install()
        saved = self.preserve_user_config()
        self.marker = 'updated-install'
        self.install()
        self.assert_config(saved)
        self.launch('updated-install')

    def test_existing_settings_without_wrapper_get_a_launcher(self):
        self.sk.mkdir()
        saved = self.preserve_user_config()
        self.install()
        self.assert_config(saved)
        self.launch('first-install')

    def test_prefix_change_uses_configured_data_directory(self):
        self.sk = self.root / 'boat-data'
        self.platform.skDir = str(self.sk)
        self.install()
        saved = self.preserve_user_config()
        shutil.rmtree(self.prefix / 'lib/node_modules/signalk-server')
        self.prefix = self.root / 'usr'
        self.marker = 'updated-install'
        self.install()
        self.assert_config(saved)
        self.launch('updated-install')


if __name__ == '__main__':
    unittest.main(argv=['test_launcher.py'], verbosity=2)
