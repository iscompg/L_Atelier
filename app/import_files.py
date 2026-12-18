"""Bounded CSV and single-sheet Excel interchange for restaurant setup."""
import base64
import binascii
import csv
import io
from zipfile import ZipFile, BadZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.utils.cell import coordinate_to_tuple
from defusedxml import ElementTree

MAX_BYTES = 512 * 1024
MAX_ROWS = 500
MAX_HISTORY_ROWS = 5000  # past sales and order logs only
MAX_COLUMNS = 24


class FileValidationError(ValueError):
    pass


def spreadsheet(headers, fmt):
    if fmt == "csv":
        stream = io.StringIO()
        csv.writer(stream).writerow(headers)
        return stream.getvalue().encode()
    stream = io.BytesIO()
    book = Workbook()
    book.active.append(list(headers))
    book.save(stream)
    return stream.getvalue()


def excel_rows(data, limit=MAX_ROWS):
    # Bound expansion and XML structures before asking the workbook library to parse them.
    with ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if len(entries) > 80 or sum(e.file_size for e in entries) > 4_000_000:
            raise FileValidationError("Workbook is too large.")
        for entry in entries:
            if entry.filename.endswith((".xml",".rels")):
                root = ElementTree.fromstring(archive.read(entry), forbid_dtd=True)
                if entry.filename.startswith("xl/worksheets/") and entry.filename.endswith(".xml"):
                    for row in root.iter('{http://schemas.openxmlformats.org/spreadsheetml/2006/main}row'):
                        if not 1 <= int(row.attrib['r']) <= limit+1:
                            raise FileValidationError('Workbook exceeds sheet limits.')
                    for cell in root.iter("{http://schemas.openxmlformats.org/spreadsheetml/2006/main}c"):
                        r,c = coordinate_to_tuple(cell.attrib["r"])
                        if not (1 <= r <= limit+1 and 1 <= c <= MAX_COLUMNS):
                            raise FileValidationError("Workbook exceeds sheet limits.")
    book = load_workbook(io.BytesIO(data),read_only=True,keep_links=False)
    try:
        if len(book.sheetnames) != 1:
            raise FileValidationError("Use one worksheet.")
        sheet = book.active
        sheet.reset_dimensions()
        for number, line in enumerate(sheet.iter_rows(),1):
            if any(c.data_type in ("f","e") for c in line):
                raise FileValidationError(f"Row {number}: replace formulas and Excel errors with plain values.")
            yield [str(c.value) if c.value is not None else "" for c in line]
    finally:
        book.close()


def parse_upload(encoded, fmt, limit=MAX_ROWS):
    try:
        data = base64.b64decode(encoded,validate=True)
        if len(data)>MAX_BYTES:
            raise FileValidationError("File exceeds 512 KiB.")
        source = (csv.reader(io.StringIO(data.decode("utf-8-sig"),newline=""),strict=True)
                  if fmt=="csv" else excel_rows(data, limit))
        rows = []
        for line in source:
            if len(rows)>limit or len(line)>MAX_COLUMNS or any(len(v)>200 for v in line):
                raise FileValidationError(f"Limit files to {limit} data rows, 24 columns and 200 characters per cell.")
            rows.append([v.strip() for v in line])
        if not rows:
            raise FileValidationError("Missing header.")
        headers = rows.pop(0)
        if not headers or not all(headers) or len(set(headers))!=len(headers):
            raise FileValidationError("Column names must be non-empty and unique.")
        return {"headers":headers,"rows":rows}
    except (UnicodeError,csv.Error,BadZipFile,binascii.Error) as exc:
        raise FileValidationError("Invalid CSV or Excel file.") from exc
