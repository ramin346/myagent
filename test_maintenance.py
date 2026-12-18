import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import maintenance

class MaintenanceTests(unittest.TestCase):
    def test_backup_consistent_and_excludes_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            path=folder/"live.sqlite3"
            with sqlite3.connect(path) as c:
                c.execute("CREATE TABLE sample(value TEXT)")
                c.execute("INSERT INTO sample VALUES ('preserved')")
            (folder/".env").write_text("SECRET=do-not-export")
            store=SimpleNamespace(path=str(path))
            archive=maintenance.backup(store)
            self.assertEqual(archive.stat().st_mode & 0o777,0o600)
            with zipfile.ZipFile(archive) as z:
                self.assertEqual(set(z.namelist()),{"live.sqlite3","README.txt"})
                z.extract("live.sqlite3",folder/"restored")
            with sqlite3.connect(folder/"restored/live.sqlite3") as c:
                self.assertEqual(c.execute("SELECT value FROM sample").fetchone()[0],"preserved")
            self.assertEqual(maintenance.backups(store),[archive])

    def test_release_check_validates_commit(self):
        with patch("maintenance.git",side_effect=["a"*40,"b"*40+"\trefs/heads/main"]):
            self.assertEqual(maintenance.candidate(),("a"*40,"b"*40))
        with patch("maintenance.git",side_effect=["a"*40,"not-a-sha\trefs/heads/main"]):
            with self.assertRaises(RuntimeError):maintenance.candidate()

if __name__=="__main__":unittest.main()
