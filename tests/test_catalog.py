"""Product catalog (DESIGN §9): which file, which products. A small workbook built here
copies the layout of "Checklist Product Catalog.xlsx"; the real copy is checked if present."""
import os
import tempfile
import unittest
from pathlib import Path

import openpyxl

from dis_render.core import catalog, config
from fixtures import CATALOG

CFG = config.load_config()


def write_catalog(path, rows, sheet="Tabelle1", merges=()):
    workbook = openpyxl.Workbook()
    ws = workbook.active
    ws.title = sheet
    for row in rows:
        ws.append(row)
    for cells in merges:
        ws.merge_cells(cells)
    workbook.save(path)


HEAD = [("Main category", "Sub category", "relevant for Marketing/Sales", "Product", None, None,
         "Rendering yes/no?", "notes"),
        (None, None, None, "Number", "Revision", "Discription")]
BODY = [("900 - Facilities", "901 - Ion Irradiation Facility, low current"),            # heading only
        (None, "902 - Ion Irradiation Facility", None, "902-S7-09-00001", "B-01", "Type-M", "yes"),
        (None, None, "yes", "902-S7-09-00003", "C-01", "Type-M + Chamber"),
        (),
        ("930 - Beam analytics", "931 - Faraday Cups", "yes", "931-S7-09-00002", "UE", "Faraday Cup, CF100"),
        (None, None, " Yes ", "931-S7-09-00009", "C-01", "Faraday Cup, CF63 air cooled"),
        (None, None, "no", "931-S7-09-00012", "A-01", "Not for marketing"),
        (None, None, "yes", None, "UE", "EBIS-C2 without number"),
        (None, None, "yes", " 991-S7-10-00004 ", "C-01", "Motor control device, 4 axes")]


class TestFindFile(unittest.TestCase):
    def test_first_readable_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "copy.xlsx"
            copy.write_bytes(b"x")
            missing = str(Path(tmp) / "server" / "original.xlsx")
            self.assertEqual(catalog.find_file([missing, str(copy)]), copy)                  # fallback
            self.assertEqual(catalog.find_file([str(copy), missing]), copy)
            self.assertIsNone(catalog.find_file([missing]))
            self.assertIsNone(catalog.find_file([tmp]))                       # a folder is no file
            self.assertIsNone(catalog.find_file([]))
            self.assertEqual(catalog.find_file(str(copy)), copy)                 # one path without [ ]

    @unittest.skipUnless(os.path.isdir("Y:/"), "drive Y: not connected")
    def test_server_without_permission(self):
        """11.12.2026: read permission for the original requested, not granted yet."""
        original = ("Y:/Projects/Default/S7 POC/20-Update Product Catalog for website/Project Management/"
                    "Checklist Product Catalog.xlsx")
        found = catalog.find_file([original, str(CATALOG)])
        self.assertIn(found, (Path(original), CATALOG if CATALOG.is_file() else None))


class TestReadProducts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "catalog.xlsx"

    def tearDown(self):
        self.tmp.cleanup()

    def read(self, rows=None, cfg=CFG, **kwargs):
        write_catalog(self.path, rows or HEAD + BODY, **kwargs)
        return catalog.read_products(self.path, cfg)

    def test_relevant_products(self):
        products = self.read(merges=("A1:A2", "B1:B2", "D1:F1", "B4:B6", "B7:B11"))
        self.assertEqual([(p.article, p.revision) for p in products],
                         [("902-S7-09-00003", "C-01"), ("931-S7-09-00002", ""),       # "UE" -> ""
                          ("931-S7-09-00009", "C-01"), ("991-S7-10-00004", "C-01")])  # blanks stripped
        p = products[2]
        self.assertEqual((p.description, p.category), ("Faraday Cup, CF63 air cooled", "931 - Faraday Cups"))
        self.assertEqual(products[0].category, "902 - Ion Irradiation Facility")      # carried down

    def test_all_rows_without_relevance_filter(self):
        cfg = dict(CFG, catalog=dict(CFG["catalog"], relevant_value=""))
        articles = [p.article for p in self.read(cfg=cfg)]
        self.assertEqual(len(articles), 6)
        self.assertIn("931-S7-09-00012", articles)                                   # "no" too

    def test_columns_by_header_text(self):
        """Another column order: columns are found by name, not by position."""
        order = [5, 4, 3, 2, 1, 0, 6, 7]
        rows = [tuple(row[i] if i < len(row) else None for i in order) for row in HEAD + BODY]
        self.assertEqual(len(self.read(rows)), 4)

    def test_missing_column(self):
        rows = [HEAD[0], (None, None, None, "Number", "Rev.", "Discription")] + BODY
        with self.assertRaisesRegex(ValueError, "'Revision'"):
            self.read(rows)

    def test_missing_sheet(self):
        with self.assertRaises(KeyError):
            self.read(sheet="Sheet1")


@unittest.skipUnless(CATALOG.is_file(), f"catalog copy not found: {CATALOG}")
class TestRealCatalog(unittest.TestCase):
    """The copy of 11.12.2026: 30 products marked relevant for marketing, 3 of them with "UE"."""

    def test_products(self):
        products = catalog.read_products(CATALOG, CFG)
        self.assertGreaterEqual(len(products), 30)
        by_article = {p.article: p for p in products}
        p = by_article["931-S7-09-00009"]
        self.assertEqual((p.revision, p.description, p.category),
                         ("C-01", "Faraday Cup, CF63 air cooled", "931 - Faraday Cups"))
        self.assertEqual(by_article["931-S7-09-00002"].revision, "")                 # "UE"
        self.assertNotIn("942-S7-09-00001", by_article)                              # "no"
        self.assertNotIn("902-S7-09-00001", by_article)                              # empty = not relevant
