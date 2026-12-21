"""Product catalog (docs/DESIGN.md §9): the products of the Excel list "Checklist Product
Catalog" for the "Neues Projekt" dialog. Read only. The original lies on the file server;
when it cannot be read, a local copy is used."""

# === imports ===
import re
from dataclasses import dataclass
from pathlib import Path


# === one product of the catalog ===
@dataclass
class Product:
    article: str            # e.g. 931-S7-09-00009
    revision: str           # e.g. C-01; "" if the catalog has none of the scheme
    description: str        # e.g. "Faraday Cup, CF63 air cooled"
    category: str           # sub category, e.g. "931 - Faraday Cups"


# === which catalog file: the first one that can be read ===
def find_file(candidates: list[str]) -> Path | None:
    """The first file of `candidates` (cfg["paths"]["catalog"]) that can be opened, or
    None. The original on the file server comes first; without access to it the local
    copy is used."""
    if isinstance(candidates, str):     # a single path typed without [ ] in the config
        candidates = [candidates]
    for candidate in candidates:
        try:
            with open(candidate, "rb"):
                return Path(candidate)
        except OSError:                 # missing, no permission, drive not connected
            continue
    return None


# === column of a header name ===
def _column(header_rows: list[tuple], name: str) -> int:
    """Index of the column whose header (in any of the header rows) is `name`."""
    for row in header_rows:
        for i, value in enumerate(row):
            if isinstance(value, str) and value.strip() == name:
                return i
    raise ValueError(f"Spalte „{name}“ fehlt in der Kopfzeile des Katalogs")


# === read the products ===
def read_products(path, cfg: dict) -> list[Product]:
    """Products of the catalog sheet with a valid article number, in catalog order.
    With cfg["catalog"]["relevant_value"] set, only rows with that value in the
    "relevant" column."""
    import openpyxl         # bundled wheel; imported here, so the rest works without it
    c, naming = cfg["catalog"], cfg["naming"]
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        rows = list(workbook[c["sheet"]].iter_rows(values_only=True))
    finally:
        workbook.close()

    head, body = rows[:c["header_rows"]], rows[c["header_rows"]:]
    columns = {key: _column(head, name) for key, name in c["columns"].items()}


    def text(row: tuple, key: str) -> str:
        i = columns[key]
        return str(row[i]).strip() if i < len(row) and row[i] is not None else ""


    products = []
    category = ""
    for row in body:
        category = text(row, "category") or category    # merged cells: first row only
        article = text(row, "article")
        if not re.fullmatch(naming["article_pattern"], article):
            continue                                    # empty rows, headings
        if c["relevant_value"] and text(row, "relevant").lower() != c["relevant_value"]:
            continue
        revision = text(row, "revision")
        if not re.fullmatch(naming["revision_pattern"], revision):
            revision = ""                               # e.g. "UE": type it in the dialog
        products.append(Product(article, revision, text(row, "description"), category))
    return products
