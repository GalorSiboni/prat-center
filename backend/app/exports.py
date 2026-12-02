from io import BytesIO
from zoneinfo import ZoneInfo

from fastapi import Response
from xlsxwriter import Workbook

from .i18n import http_error, t

JERUSALEM = ZoneInfo("Asia/Jerusalem")


def date_params(start, end):
    if start and end and start > end:
        raise http_error(422, "errors.invalid_date_range")
    return {"start": start, "end": end}


def date_filter(column):
    return f"""
        (%(start)s::date IS NULL OR {column} >= (%(start)s::date::timestamp AT TIME ZONE 'Asia/Jerusalem'))
        AND (%(end)s::date IS NULL OR {column} < ((%(end)s::date::timestamp + interval '1 day') AT TIME ZONE 'Asia/Jerusalem'))
    """


def status_label(value):
    return t("status." + value) if value else ""


def dated(value):
    return value.astimezone(JERUSALEM).replace(tzinfo=None) if value else None


def excel(filename, headers, rows):
    output = BytesIO()
    with Workbook(output, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False,
                           "default_date_format": "dd/mm/yyyy hh:mm"}) as workbook:
        sheet = workbook.add_worksheet()
        sheet.right_to_left()
        sheet.freeze_panes(1, 0)
        sheet.set_column(0, len(headers) - 1, 24)
        sheet.write_row(0, 0, [t(key) for key in headers], workbook.add_format({"bold": True}))
        for index, row in enumerate(rows, 1):
            sheet.write_row(index, 0, row)
    return Response(output.getvalue(),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{filename}.xlsx"'})
