"""Run all tests inside Blender (there is no separate Python on the dev PC):

    blender -b --factory-startup --python-exit-code 1 --python tests/run_tests.py [-- -k <pattern>]

Tests needing local data (template, STEP files) are skipped if the files are missing;
paths can be overridden via environment variables (see tests/fixtures.py).
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
# bundled wheels (openpyxl): Blender installs them for the extension, tests import them directly
sys.path[:0] = [str(w) for w in sorted((ROOT / "dis_render" / "wheels").glob("*.whl"))]

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
loader = unittest.TestLoader()
if "-k" in argv:
    loader.testNamePatterns = [f"*{argv[argv.index('-k') + 1]}*"]

suite = loader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT / "tests"))
result = unittest.TextTestRunner(verbosity=2).run(suite)
if not result.wasSuccessful():
    # with --python-exit-code 1 an uncaught exception makes Blender exit with code 1
    raise RuntimeError("tests failed")
