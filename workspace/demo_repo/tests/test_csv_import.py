from datetime import date

from importer.csv_import import import_orders


def test_reads_dates():
    rows = import_orders("id,amount,order_date\n1,10.5,2026-01-31\n")
    assert rows[0]["order_date"] == date(2026, 1, 31)


def test_empty_date_becomes_none():
    rows = import_orders("id,amount,order_date\n2,5,\n")
    assert rows[0]["order_date"] is None
