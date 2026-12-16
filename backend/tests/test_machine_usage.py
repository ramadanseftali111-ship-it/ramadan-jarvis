import asyncio
import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from routers import machine


class MachineUsageTests(unittest.TestCase):
    def test_usage_returns_sane_values(self) -> None:
        info = asyncio.run(machine.usage(user={"id": "x", "role": "operator"}))
        self.assertGreaterEqual(info["cpu_percent"], 0.0)
        self.assertLessEqual(info["cpu_percent"], 100.0)
        self.assertGreater(info["ram_total"], 0)
        self.assertGreater(info["ram_used"], 0)
        self.assertLessEqual(info["ram_used"], info["ram_total"])
        self.assertGreaterEqual(info["ram_percent"], 0.0)
        self.assertLessEqual(info["ram_percent"], 100.0)
        self.assertIn("read_at", info)

    def test_usage_is_cheap_no_disk_or_gpu(self) -> None:
        # only the cpu/ram keys are returned - the indicator never pays for disk/GPU probing
        info = asyncio.run(machine.usage(user={"id": "x"}))
        self.assertEqual(set(info), {"cpu_percent", "ram_percent", "ram_used", "ram_total", "read_at"})


if __name__ == "__main__":
    unittest.main()
