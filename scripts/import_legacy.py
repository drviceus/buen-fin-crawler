"""Import local crawler/compare reports as dated provisional evidence."""
import argparse
import json
from pathlib import Path
import catalog


def import_report(report, conn):
    rows = report.get("results", report.get("offers", []))
    accepted = 0
    skipped = 0
    for row in rows:
        fields = {"titulo":"title", "marca":"brand", "modelo":"model", "moneda":"currency", "vendedor":"seller",
                  "condicion":"condition", "precio":"price", "envio":"shipping", "impuestos":"extraTaxes"}
        offer = {k:row[v] for k,v in fields.items() if row.get(v) is not None}
        stock = row.get("stock")
        offer["stock"] = {True:"disponible", False:"agotado","in":"disponible","out":"agotado"}.get(stock,"desconocido")
        seen = row.get("checked_at") or report.get("checked_at") or report.get("observedAt")
        if isinstance(seen,str) and len(seen)==10:
            seen += "T00:00:00Z"
        if seen:
            offer["observado"] = seen
        offer["url"] = row.get("url")
        try:
            catalog.record(conn, offer, "informe_previo")
        except (TypeError, ValueError):
            skipped += 1
        else:
            accepted += 1
    return {"aceptadas":accepted, "omitidas":skipped}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("report",type=Path)
    args = p.parse_args()
    with catalog.database() as db:
        print(json.dumps(import_report(json.loads(args.report.read_text()), db)))
