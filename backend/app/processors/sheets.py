"""Bounded, value-oriented XLS/XLSX conversions."""

from datetime import timedelta
from io import BytesIO
from zipfile import ZipFile

from openpyxl import Workbook, load_workbook

from .office import check_package

MAX_ROWS = 50000


def bounds(rows, cols):
    if rows > MAX_ROWS + 1 or cols > 256 or rows * cols > 500000:
        raise OverflowError


def workbook(source):
    check_package(source, "xl/workbook.xml")
    with source.open("rb") as stream:
        book = load_workbook(stream, keep_links=False)
    if not 1 <= len(book.worksheets) <= 50:
        raise OverflowError
    for sheet in book.worksheets:
        bounds(sheet.max_row, sheet.max_column)
        if any(cell.data_type == "f" for row in sheet for cell in row):
            raise SystemExit(12)
    return book


def append(sheet, values):
    from openpyxl.cell import Cell

    row = []
    for value in values:
        if isinstance(value, str) and value.startswith("="):
            value = Cell(sheet, value=value)
            value.data_type = "s"
        row.append(value)
    sheet.append(row)


def from_xls(source, output):
    import xlrd

    old = xlrd.open_workbook(str(source), formatting_info=True)
    if not 1 <= old.nsheets <= 50:
        raise OverflowError
    new = Workbook()
    new.remove(new.active)
    for tab in old.sheets():
        bounds(tab.nrows, tab.ncols)
        sheet = new.create_sheet(tab.name)
        for row in tab.get_rows():
            values = []
            for cell in row:
                value = cell.value
                if cell.ctype == xlrd.XL_CELL_DATE:
                    fmt = old.format_map[
                        old.xf_list[cell.xf_index].format_key
                    ].format_str.lower()
                    if any(
                        tag in fmt
                        for tag in ("[h]", "[hh]", "[m]", "[mm]", "[s]", "[ss]")
                    ):
                        value = timedelta(days=value)
                    else:
                        value = xlrd.xldate_as_datetime(value, old.datemode)
                elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                    value = bool(value)
                elif cell.ctype in (xlrd.XL_CELL_BLANK, xlrd.XL_CELL_EMPTY):
                    value = None
                values.append(value)
            append(sheet, values)
        for r1, r2, c1, c2 in tab.merged_cells:
            sheet.merge_cells(
                start_row=r1 + 1, end_row=r2, start_column=c1 + 1, end_column=c2
            )
    new.save(output)


def to_xls(book, output):
    import xlwt

    new = xlwt.Workbook()
    date = xlwt.easyxf(num_format_str="YYYY-MM-DD HH:MM:SS")
    duration = xlwt.easyxf(num_format_str="[h]:mm:ss")
    for sheet in book.worksheets:
        dest = new.add_sheet(sheet.title)
        for row in sheet:
            for cell in row:
                if isinstance(cell.value, timedelta):
                    dest.write(
                        cell.row - 1,
                        cell.column - 1,
                        cell.value.total_seconds() / 86400,
                        duration,
                    )
                elif cell.value is not None:
                    dest.write(
                        cell.row - 1,
                        cell.column - 1,
                        cell.value,
                        date if cell.is_date else xlwt.Style.default_style,
                    )
        for area in sheet.merged_cells.ranges:
            dest.merge(
                area.min_row - 1, area.max_row - 1, area.min_col - 1, area.max_col - 1
            )
    new.save(str(output))


def spreadsheet(tool, params, ext, inputs, output):
    if tool == "excel-convert":
        if ext == "xlsx":
            return from_xls(inputs[0], output)
        return to_xls(workbook(inputs[0]), output)
    if tool == "excel-split":
        with ZipFile(output, "x") as archive:
            for i, sheet in enumerate(workbook(inputs[0]).worksheets, 1):
                copy = Workbook()
                tab = copy.active
                tab.title = sheet.title
                for values in sheet.values:
                    append(tab, values)
                for area in sheet.merged_cells.ranges:
                    tab.merge_cells(str(area))
                buf = BytesIO()
                copy.save(buf)
                archive.writestr(f"sheet-{i:03}.xlsx", buf.getvalue())
        return
    out = Workbook()
    dest = out.active
    header = None
    count = 0
    for i, path in enumerate(inputs, 1):
        book = workbook(path)
        for sheet in (
            book.worksheets if params["sheets"] == "all" else book.worksheets[:1]
        ):
            rows = iter(sheet.values)
            first = next(rows, None)
            if not first or all(x is None for x in first):
                raise SystemExit(10)
            if header is None:
                header = first
                append(dest, header)
            if first != header:
                raise SystemExit(10)
            for values in rows:
                count += 1
                bounds(count + 1, len(header))
                append(dest, values)
        print(i, flush=True)
    out.save(output)
