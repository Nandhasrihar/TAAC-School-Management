"""CSV and Excel exports."""
import io

import pandas as pd

HIDDEN = ["planted_case_label", "route_anomaly_planted"]


def clean(df):
    """Drop demo labels and neutralise spreadsheet formula injection from uploaded text."""
    out = df.drop(columns=[c for c in HIDDEN if c in df.columns]).copy()
    for col in out.select_dtypes(include=["object", "string"]).columns:
        out[col] = out[col].map(lambda v: "'" + v if isinstance(v, str) and v[:1] in "=+-@" else v)
    return out


def to_csv(df):
    return clean(df).to_csv(index=False).encode("utf-8-sig")


def to_excel(sheets):
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as writer:
        for name, df in sheets.items():
            clean(df).to_excel(writer, sheet_name=name[:31], index=False)
            ws = writer.sheets[name[:31]]
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions
            for cells in ws.columns:
                width = max(len(str(c.value or "")) for c in cells[:100])
                ws.column_dimensions[cells[0].column_letter].width = min(width + 2, 60)
    return buf.getvalue()
