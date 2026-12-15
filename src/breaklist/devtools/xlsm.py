"""Saving an openpyxl workbook as a real .xlsm file.

openpyxl writes the plain .xlsx content type unless the workbook carries a VBA project,
and Excel refuses to open a ``.xlsm`` whose content type says ``.xlsx``. A macro-enabled
workbook without macros is perfectly valid, so only the content type needs to change.
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from openpyxl import Workbook

XLSX_MAIN = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"
XLSM_MAIN = "application/vnd.ms-excel.sheet.macroEnabled.main+xml"
CONTENT_TYPES = "[Content_Types].xml"


def save_as_xlsm(workbook: Workbook, path: str | Path) -> Path:
    path = Path(path)
    buffer = io.BytesIO()
    workbook.save(buffer)
    buffer.seek(0)
    with (
        zipfile.ZipFile(buffer) as source,
        zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as target,
    ):
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == CONTENT_TYPES:
                data = data.replace(XLSX_MAIN.encode(), XLSM_MAIN.encode())
            target.writestr(item, data)
    return path
