import json
from pathlib import Path
import tempfile
import unittest

from scripts import verify_phase1_samples as acceptance


class AcceptanceSampleTests(unittest.TestCase):
    def test_synthetic_expected_values(self):
        payload = json.loads(acceptance.FIXTURES.read_text())
        results = acceptance.verify_cases(payload)
        self.assertGreaterEqual(len(results), 20)
        self.assertTrue(all(item["passed"] for item in results), results)

    def test_restore_verifies_integrity_content_and_business_expectations(self):
        payload = json.loads(acceptance.FIXTURES.read_text())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "drill"
            result = acceptance.restore_drill(payload, path)
            self.assertTrue(result["passed"])
            self.assertEqual(result["integrity"], "ok")
            with self.assertRaises(ValueError):
                acceptance.restore_drill(payload, path)


if __name__ == "__main__":
    unittest.main()
