import tempfile,time,unittest
from pathlib import Path
from web_watch import WebWatch

class WebWatchTest(unittest.TestCase):
 def test_detects_changes_but_ignores_reads(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp); (root/'assets').mkdir(); target=root/'assets'/'page.js';target.write_text('v1')
   with WebWatch(root) as watch:
    target.read_text()
    self.assertFalse(watch.changed(.1))
    target.write_text('v2')
    self.assertTrue(watch.changed(1))
