import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "ingest_approved.py"
spec = importlib.util.spec_from_file_location("ingest_approved", SCRIPT)
module = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(module)


def git(root, *args, check=True):
    result = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True, text=True,
    )
    if check and result.returncode != 0:
        raise AssertionError(result.stderr or result.stdout)
    return (result.stdout or "").strip()


def init_repo(path):
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    git(path, "config", "user.name", "test")
    git(path, "config", "user.email", "test@example.com")
    return path


def init_bare(path):
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "--bare", "--initial-branch=main", str(path)], check=True)
    return path


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def commit(path, message):
    git(path, "add", ".")
    git(path, "commit", "-q", "-m", message)


class IngestSyncTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.origin = init_bare(self.root / "origin.git")
        self.work = init_repo(self.root / "work")
        write(self.work / "entries" / "method" / "entries.jsonl", '{"id":"base"}\n')
        commit(self.work, "base")
        git(self.work, "remote", "add", "origin", str(self.origin))
        git(self.work, "push", "-q", "-u", "origin", "main")

    def tearDown(self):
        self.temp.cleanup()

    def test_sync_main_fast_forwards_before_ingest(self):
        other = init_repo(self.root / "other")
        git(other, "remote", "add", "origin", str(self.origin))
        git(other, "fetch", "-q", "origin", "main")
        git(other, "checkout", "-q", "-B", "main", "origin/main")
        write(other / "docs" / "remote.md", "remote\n")
        commit(other, "remote change")
        git(other, "push", "-q", "origin", "main")

        module.sync_main(self.work)

        self.assertEqual(git(self.work, "rev-parse", "main"), git(self.work, "rev-parse", "origin/main"))
        self.assertTrue((self.work / "docs" / "remote.md").exists())

    def test_sync_main_rebases_local_divergence_and_preserves_both(self):
        write(self.work / "docs" / "local.md", "local\n")
        commit(self.work, "local change")

        other = init_repo(self.root / "other")
        git(other, "remote", "add", "origin", str(self.origin))
        git(other, "fetch", "-q", "origin", "main")
        git(other, "checkout", "-q", "-B", "main", "origin/main")
        write(other / "docs" / "remote.md", "remote\n")
        commit(other, "remote change")
        git(other, "push", "-q", "origin", "main")

        module.sync_main(self.work)

        module.git(self.work, "merge-base", "--is-ancestor", "origin/main", "main")
        self.assertTrue((self.work / "docs" / "local.md").exists())
        self.assertTrue((self.work / "docs" / "remote.md").exists())


if __name__ == "__main__":
    unittest.main()
