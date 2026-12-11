import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tgptuner import core  # noqa: E402
from tgptuner.nvml import decode_reasons  # noqa: E402

STOCK = {"power_max_w": 175.0, "power_default_w": 95.0, "notebook_base_tgp_w": 150.0}


def gpu(stored_sha=None, pci="10de:2c18"):
    ov = {"vbios": {"size": 934400, "sha256": stored_sha}} if stored_sha else {"vbios": None}
    return {"index": 0, "pci_id": pci, "family": core.FAMILY, "override": ov}


class PlanTests(unittest.TestCase):
    def test_keeps_stock_gaps(self):
        self.assertEqual(core.plan(STOCK, 213), {"power_max_w": 213, "power_default_w": 133, "notebook_base_tgp_w": 188})
        self.assertEqual(core.plan(STOCK, 185), {"power_max_w": 185, "power_default_w": 105, "notebook_base_tgp_w": 160})

    def test_cap_is_relative(self):
        self.assertEqual(core.target_cap(175), 219)   # +44 W (25 %)
        self.assertEqual(core.target_cap(115), 144)   # smaller parts get a smaller margin
        self.assertEqual(core.target_cap(200), 245)   # never more than +45 W
        self.assertEqual(core.target_cap(175, 10), 185)

    def test_check_target(self):
        stock = {"fields": STOCK}
        core.check_target(stock, 213, {})
        for bad in (175, 170, 230):
            with self.assertRaises(core.TunerError):
                core.check_target(stock, bad, {})


class RomTests(unittest.TestCase):
    info = {"family": core.FAMILY, "missing_fields": [], "pci_device": "10de:2c18", "versions": ["98.03.5C.00.72"]}

    def test_match(self):
        self.assertEqual(core.check_rom_matches_gpu(self.info, gpu(), "98.03.5c.00.72"), [])

    def test_mismatches(self):
        self.assertTrue(core.check_rom_matches_gpu(self.info, gpu(pci="10de:2c59"), None))
        self.assertTrue(core.check_rom_matches_gpu(self.info, gpu(), "98.03.5C.00.F2"))
        self.assertTrue(core.check_rom_matches_gpu(self.info | {"family": "ada"}, gpu(), None))
        self.assertTrue(core.check_rom_matches_gpu(self.info | {"missing_fields": ["notebook_base_tgp_w"]}, gpu(), None))


class EvaluateTests(unittest.TestCase):
    boot = 1000.0

    def ev(self, g, vstate, state):
        return core.evaluate(g, {"state": vstate, "message": "m"}, state, self.boot)[0]

    def test_states(self):
        applied = {"action": "apply", "target": 213, "override_sha256": "aa", "time": 2000}
        old_apply = applied | {"time": 500}
        self.assertEqual(self.ev(gpu(), "no-override", {}), "stock")
        self.assertEqual(self.ev(gpu("aa"), "override-active", old_apply), "active")
        self.assertEqual(self.ev(gpu("aa"), "override-not-active", applied), "pending-restart")
        self.assertEqual(self.ev(gpu("aa"), "override-not-active", old_apply), "not-active")
        self.assertEqual(self.ev(gpu("bb"), "override-active", old_apply), "foreign")
        self.assertEqual(self.ev(gpu(), "no-override", old_apply), "missing")
        self.assertEqual(self.ev(gpu(), "no-override", {"action": "unload", "time": 2000}), "removal-pending")
        self.assertEqual(self.ev(gpu(), "no-override", {"action": "unload", "time": 500}), "stock")


class ReasonTests(unittest.TestCase):
    def test_decode(self):
        self.assertEqual(decode_reasons(0x4), "power cap")
        self.assertEqual(decode_reasons(0), "none")
        self.assertEqual(decode_reasons(0x1000), "0x1000")


if __name__ == "__main__":
    unittest.main()
