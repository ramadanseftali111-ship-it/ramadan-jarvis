import platform
import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from routers import machine


class WindowsVersionDetectionTests(unittest.TestCase):
    def test_reports_real_windows_version(self) -> None:
        name = machine._os_name()
        if platform.system() == "Windows":
            build = int(platform.version().split(".")[-1])
            expected = f"Windows {'11' if build >= 22000 else '10'} (build {build})"
            self.assertEqual(name, expected)
            self.assertNotEqual(name, "Windows 10")  # the old, imprecise value
        else:
            self.assertTrue(name)


if __name__ == "__main__":
    unittest.main()
