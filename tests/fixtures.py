"""Local test data (not in the repo). Override with environment variables."""
import os
from pathlib import Path

from dis_render.core.config import load_config, package_path


def _path(env: str, default: str) -> Path:
    return Path(os.environ.get(env, default))


# shipped with the extension (D17): relative config paths are inside the add-on folder
TEMPLATE = _path("DIS_TEST_TEMPLATE", str(package_path(load_config()["paths"]["template"])))
STEP_931 = _path(
    "DIS_TEST_STEP_931",
    "D:/Marketing/931_Faraday_Cups/931-S7-09-00026_B-01_FaradayCup_30mm/Objekt-Files/"
    "931-S7-09-00026-B-01 - Faraday Cup, 30mm.step",
)
STEP_922 = _path(
    "DIS_TEST_STEP_922",
    "D:/Marketing/922_Electrostatic_Deflectors/922-S7-09-00003_B-01_Deflector_ISO-F100/Objekt-Files/"
    "922-S7-09-00003-B-01 - Deflector Assembly ISO-F100.STEP",
)
# a STEP file without any colours: the parts arrive without material slots (DESIGN §7)
STEP_NO_COLOURS = _path(
    "DIS_TEST_STEP_NO_COLOURS",
    "D:/Marketing/931_Faraday_Cups/931-S7-09-00009_C-01_FaradayCup_CF63_AirCooled_30W/Objekt-Files/"
    "931-S7-09-00009-C-01 - Faraday Cup, CF63 Air cooled (30W).STEP",
)

# rendering folder with real projects (the add-on ships without one)
DATA_ROOT = _path("DIS_TEST_ROOT", "D:/Marketing")

# product catalog (DESIGN §9): the local copy, not in the repo
CATALOG = _path("DIS_TEST_CATALOG", "D:/Marketing/Checklist Product Catalog Copy.xlsx")
