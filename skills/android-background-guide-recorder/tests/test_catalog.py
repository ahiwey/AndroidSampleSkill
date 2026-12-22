import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import catalog


class CatalogTests(unittest.TestCase):
    def test_exact_names_and_no_collisions(self):
        expected = {
            "galaxy10": ["start", "lock"],
            "huawei": ["start", "lock"],
            "xiaomi": ["start", "lock", "Battery"],
            "oppo": ["Battery", "lock"],
            "vivo": ["start", "lock", "Battery"],
        }
        rows = list(catalog.active())
        self.assertCountEqual(rows, [(d, key) for d, keys in expected.items() for key in keys])
        names = []
        for device, feature in rows:
            name = catalog.filename(device, feature)
            self.assertEqual(name, f"QRingPro_{device}_{feature}_zh.mp4")
            self.assertEqual(catalog.reference(device, feature).split("/")[-1],
                             name.replace("QRingPro_", "QRing_", 1))
            names.append(name.casefold())
        self.assertEqual(len(set(names)), 12)

    def test_oppo_start_uses_battery(self):
        self.assertEqual(catalog.filename("oppo", "start"), "QRingPro_oppo_Battery_zh.mp4")
        self.assertEqual(catalog.reference("oppo", "Battery"), catalog.reference("oppo", "start"))

    def test_language_fallback_only_applies_to_references(self):
        for lang in ("de", "fr", "ja", "es", "it"):
            self.assertTrue(catalog.reference("xiaomi", "lock", lang).endswith("_lock_en.mp4"))
            actual = lang if lang in ("fr", "ja") else "en"
            self.assertTrue(catalog.reference("oppo", "start", lang).endswith(f"_Battery_{actual}.mp4"))
        with self.assertRaises(ValueError):
            catalog.filename("xiaomi", "lock", "de")

    def test_legacy_keys_remain_read_only(self):
        for feature in ("start", "lock", "Battery"):
            self.assertTrue(catalog.reference("galaxy", feature).endswith(f"_galaxy_{feature}_zh.mp4"))
            with self.assertRaises(ValueError):
                catalog.filename("galaxy", feature)

    def test_unmapped_pairs_rejected(self):
        for pair in (("samsung", "lock"), ("galaxy10", "Battery"), ("oppo", "battery"),
                     ("xiaomi", "../test"), ("huawei", "start", "unknown")):
            with self.subTest(pair=pair), self.assertRaises(ValueError):
                catalog.filename(*pair)

    def test_detect_inconsistent_source(self):
        item = catalog.DEVICES["galaxy10"]["items"]["lock"]
        with patch.dict(item, source="QRing_galaxy_lock_zh.mp4"), self.assertRaises(ValueError):
            catalog.filename("galaxy10", "lock")

    def test_webpack_script_and_style_hashes_are_distinct(self):
        index = ('"static/js/"+{"chunk-a":"ab12"}[e]+".js"'
                 '"static/css/"+{"chunk-a":"cd34"}[e]+".css"')
        self.assertEqual(catalog._js_hashes(index), {"chunk-a": "ab12"})

    def test_wrong_h5_slot_rejected_even_if_url_exists(self):
        with patch.dict(catalog.DEVICES, clear=True, galaxy10=catalog.DEVICES["galaxy10"]):
            prefix = catalog.DATA["reference_base"]
            table = ('m:function(e,n){e.exports={message:{},samsung11:{'
                     f'r3:"{prefix}QRing_galaxy10_start_zh.mp4",'
                     f'rs4:"{prefix}QRing_galaxy10_lock_zh.mp4"' + '},other:{}}}')
            catalog._language_bindings(table, "zh", "m")
            with self.assertRaises(ValueError):
                catalog._language_bindings(table.replace("rs4:", "r3:"), "zh", "m")

    def test_doc_duplicate_check(self):
        with self.assertRaises(ValueError):
            catalog.compare("document", ["a", "b"], ["a", "a", "b"])


if __name__ == "__main__":
    unittest.main()
