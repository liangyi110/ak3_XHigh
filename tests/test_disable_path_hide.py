"""Regression tests for the FinaSU source rewrite used by all three builds."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/finasu_compat/disable_path_hide.py"
ARM64 = "#if defined(__aarch64__)"
SUS_PATH = "#if defined(__aarch64__) && !defined(CONFIG_KSU_SUSFS_SUS_PATH)"
OPENAT2 = "#if defined(__aarch64__) && defined(__NR_openat2) && !defined(CONFIG_KSU_SUSFS_SUS_PATH)"
BODY = """
#ifdef MODULE
#error standalone backend selected
#endif
#else
int ksu_path_hide_handle(struct ksu_path_hide_cmd *cmd) {
    cmd->supported = 0;
    return -EOPNOTSUPP;
}
int ksu_path_hide_init(void) { return 0; }
void ksu_path_hide_exit(void) {}
#endif
"""


class DisablePathHideTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.source = self.root / "KernelSU/kernel/feature/path_hide.c"
        self.source.parent.mkdir(parents=True)

    def rewrite(self):
        return subprocess.run([sys.executable, SCRIPT], cwd=self.root, capture_output=True)

    def test_known_guards_select_the_same_fallback_idempotently(self):
        for guard in (ARM64, SUS_PATH, OPENAT2):
            with self.subTest(guard=guard):
                self.source.write_text(guard + BODY, encoding="utf-8")
                for _ in range(2):
                    result = self.rewrite()
                    self.assertEqual(result.returncode, 0, result.stderr)
                    directive, body = self.source.read_text(encoding="utf-8").split("\n", 1)
                    self.assertEqual(directive.split("/*")[0].strip(), "#if 0")
                    self.assertEqual("\n" + body, BODY)

    def test_unrecognized_or_ambiguous_source_is_left_intact(self):
        cases = {
            "unknown guard": ARM64 + " && OTHER" + BODY,
            "unknown syscall": OPENAT2.replace("__NR_openat2", "__NR_other") + BODY,
            "two guards": ARM64 + BODY + SUS_PATH + BODY,
            "mixed guards": SUS_PATH + BODY + OPENAT2 + BODY,
            "missing else": ARM64 + BODY.replace("#else\n", ""),
            "missing endif": SUS_PATH + BODY.removesuffix("#endif\n"),
            "missing status stub": OPENAT2 + BODY.replace("supported = 0", "supported = 1"),
        }
        for name, source in cases.items():
            with self.subTest(case=name):
                self.source.write_bytes(source.encode())
                self.assertNotEqual(self.rewrite().returncode, 0)
                self.assertEqual(self.source.read_bytes(), source.encode())

    def test_no_feature_in_older_releases(self):
        self.assertEqual(self.rewrite().returncode, 0)
        self.assertFalse(self.source.exists())


if __name__ == "__main__":
    unittest.main()
