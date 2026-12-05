import tempfile
import unittest
from pathlib import Path
from theme_files import apply_to_index, remove_from_index

class ThemeFilesTest(unittest.TestCase):
    def test_apply_and_remove_preserve_fnos_page(self):
        original='<!doctype html><html><head><title>fnOS</title></head><body><div id="root"></div></body></html>'
        patched=apply_to_index(original)
        self.assertIn('/fnos-login-theme/inject.js', patched)
        self.assertEqual(patched, apply_to_index(patched))
        self.assertEqual(original, remove_from_index(patched))

    def test_refuses_unrecognized_page(self):
        with self.assertRaises(ValueError): apply_to_index('<html><head></head></html>')

class EarlyThemeTest(unittest.TestCase):
    def test_css_honors_saved_image_and_layout(self):
        from theme_files import early_css
        css=early_css({'enabled':True,'color':'#112233','fit':'contain','x':25,'y':65,'opacity':10,'blur':7,'logoMode':'custom','background':'a'*64+'.jpg'})
        self.assertIn('#112233',css)
        self.assertIn('background-size:contain',css)
        self.assertIn('25%',css)
        self.assertIn('65%',css)
        self.assertIn('a'*64+'.jpg',css)
        self.assertIn('visibility:hidden',css)
    def test_injection_migrates_old_hook_without_duplicates(self):
        from theme_files import HOOK
        old='<html><head>'+HOOK+'</head><body><div id="root"></div></body></html>'
        output=apply_to_index(old)
        self.assertEqual(output.count('/fnos-login-theme/inject.js'),1)
        self.assertIn('/fnos-login-theme/early.css',output)
        self.assertEqual(remove_from_index(output),old.replace(HOOK,''))
    def test_invalid_background_is_not_injected(self):
        from theme_files import early_css
        with self.assertRaises(ValueError):early_css({'enabled':True,'color':'red;}', 'fit':'cover','x':50,'y':50,'opacity':10,'blur':20,'logoMode':'original'})

class OrientationTest(unittest.TestCase):
    def test_portrait_css_uses_separate_coordinates(self):
        from theme_files import early_css
        css=early_css({'enabled':True,'color':'#112233','fit':'cover','x':20,'y':70,'portraitX':50,'portraitY':40,'opacity':10,'blur':7,'logoMode':'original'})
        self.assertIn('@media (orientation: portrait)',css)
        portrait=css.split('@media (orientation: portrait)',1)[1]
        self.assertIn('50%',portrait)
        self.assertIn('40%',portrait)
    def test_old_settings_default_to_centered_portrait(self):
        from theme_files import early_css
        css=early_css({'enabled':True,'color':'#112233','fit':'cover','x':20,'y':70,'opacity':10,'blur':7,'logoMode':'original'})
        self.assertIn('50%',css.split('@media (orientation: portrait)',1)[1])
