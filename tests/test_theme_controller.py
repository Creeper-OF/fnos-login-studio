import json
import tempfile
import unittest
from pathlib import Path
from theme_controller import ThemeController

class ThemeControllerTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); root=Path(self.tmp.name)
        self.web=root/'www'; self.web.mkdir()
        self.public=root/'public';self.public.mkdir()
        self.static=root/'static';self.static.mkdir()
        self.index=self.web/'index.html'
        self.original='<html><head></head><body><div id="root"></div></body></html>'
        self.index.write_text(self.original)
        (self.public/'config.json').write_text(json.dumps({'enabled':True,'color':'#344d72','fit':'cover','x':50,'y':50,'opacity':10,'blur':20,'logoMode':'original'}))
        (self.static/'inject.js').write_text('console.log("theme")')
        self.signals=[]
        self.controller=ThemeController(self.web,self.public,self.static,lambda: 123,self.signals.append)
    def tearDown(self): self.tmp.cleanup()
    def test_apply_and_restore_keep_config_and_original_page(self):
        self.controller.apply()
        self.assertEqual(self.signals,['pause'])
        self.assertIn('fnos-login-theme/inject.js',self.index.read_text())
        self.assertTrue((self.web/'fnos-login-theme').is_symlink())
        self.controller.restore()
        self.assertEqual(self.signals,['pause','resume'])
        self.assertEqual(self.index.read_text(),self.original)
        self.assertFalse((self.web/'fnos-login-theme').exists())
        self.assertTrue((self.public/'config.json').exists())
    def test_rejects_unexpected_theme_directory_without_deleting_it(self):
        target=self.web/'fnos-login-theme';target.mkdir();(target/'keep').write_text('keep')
        with self.assertRaises(ValueError):self.controller.apply()
        self.assertEqual((target/'keep').read_text(),'keep')
        self.assertEqual(self.signals,['pause','resume'])

class BackupTest(ThemeControllerTest):
    def test_apply_preserves_preexisting_page_once(self):
        self.index.write_text(self.original.replace('<title>', '<title>'))
        expected=self.index.read_bytes()
        self.controller.apply()
        backup=self.public.parent/'backups'/'before-theme.html'
        self.assertEqual(backup.read_bytes(), expected)
        self.controller.apply()
        self.assertEqual(backup.read_bytes(), expected)
    def test_restore_backup_rejects_tampered_backup(self):
        self.controller.apply()
        backup=self.public.parent/'backups'/'before-theme.html'
        backup.write_text('changed')
        with self.assertRaises(ValueError): self.controller.restore_backup()

class VersionCompatibilityTest(ThemeControllerTest):
    def test_rejects_backup_from_different_frontend_version(self):
        self.index.write_text(self.original.replace('</head>','<script src="/assets/index-old.js"></script></head>'))
        self.controller.apply()
        self.index.write_text(self.index.read_text().replace('index-old.js','index-new.js'))
        with self.assertRaisesRegex(ValueError,'版本已变化'):
            self.controller.restore_backup()
        self.assertIn('index-new.js',self.index.read_text())

class BackupRestoreRuntimeTest(ThemeControllerTest):
    def test_restores_existing_custom_page_and_preserves_assets(self):
        from unittest.mock import patch
        from theme_runtime import ThemeRuntime
        self.index.write_text(self.original.replace('<head>', '<head><!-- user modification -->'))
        expected=self.index.read_text()
        runtime=ThemeRuntime(self.web,self.public,self.static)
        runtime.pid=lambda:123
        runtime.watch_signal=self.signals.append
        runtime.controller.nginx_pid=runtime.pid
        runtime.controller.signal_watch=runtime.watch_signal
        runtime.controller.apply()
        with patch('theme_runtime.time.sleep',lambda _:None):runtime.restore_before_theme()
        self.assertEqual(self.index.read_text(),expected)
        self.assertEqual(self.signals,['pause','pause','resume'])
        self.assertFalse(json.loads((self.public/'config.json').read_text())['enabled'])
        self.assertFalse((self.web/'fnos-login-theme').exists())
