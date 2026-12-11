import tempfile
import unittest
import zipfile
from pathlib import Path

from dependencies import _validate_wheel, normalize_requirements


class DependencyTests(unittest.TestCase):
    def test_requirements_accept_pep508_lists_and_strings(self):
        self.assertEqual(normalize_requirements(["TinyDB>=4.8,<5", "mpmath"]),
            ["TinyDB<5,>=4.8", "mpmath"])
        self.assertEqual(normalize_requirements("tinydb==4.8.2, mpmath"),
            ["tinydb==4.8.2", "mpmath"])

    def test_string_requirements_preserve_version_ranges_extras_and_markers(self):
        self.assertEqual(normalize_requirements("tinydb>=4.8,<5, mpmath"),
            ["tinydb<5,>=4.8", "mpmath"])
        self.assertEqual(normalize_requirements(
            "demo[fast,secure]>=2,<4; python_version < '3.12', mpmath"),
            ['demo[fast,secure]<4,>=2; python_version < "3.12"', "mpmath"])

    def test_requirements_reject_direct_urls_and_malformed_values(self):
        with self.assertRaisesRegex(ValueError, "Direct URL"):
            normalize_requirements(["demo @ https://example.invalid/demo.whl"])
        with self.assertRaisesRegex(ValueError, "Invalid plugin requirement"):
            normalize_requirements(["not a valid requirement !!!"])

    def test_wheel_validation_accepts_universal_pure_python_wheel(self):
        with tempfile.TemporaryDirectory() as directory:
            wheel = Path(directory) / "tinydb-4.8.2-py3-none-any.whl"
            with zipfile.ZipFile(wheel, "w") as archive:
                archive.writestr("tinydb/__init__.py", "class TinyDB: pass\n")
                archive.writestr("tinydb-4.8.2.dist-info/WHEEL",
                    "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
            self.assertGreater(_validate_wheel(wheel), 0)

    def test_wheel_validation_rejects_platform_specific_wheels(self):
        with tempfile.TemporaryDirectory() as directory:
            wheel = Path(directory) / "demo-1.0-cp311-cp311-win_amd64.whl"
            with zipfile.ZipFile(wheel, "w"):
                pass
            with self.assertRaisesRegex(ValueError, "Only universal pure-Python"):
                _validate_wheel(wheel)

    def test_wheel_validation_rejects_binary_extensions_inside_universal_wheels(self):
        with tempfile.TemporaryDirectory() as directory:
            wheel = Path(directory) / "demo-1.0-py3-none-any.whl"
            with zipfile.ZipFile(wheel, "w") as archive:
                archive.writestr("demo/native.pyd", b"not actually executable")
                archive.writestr("demo-1.0.dist-info/WHEEL",
                    "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
            with self.assertRaisesRegex(ValueError, "Binary extension"):
                _validate_wheel(wheel)


if __name__ == "__main__":
    unittest.main()
