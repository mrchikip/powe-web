# -*- coding: utf-8 -*-
"""
POWE Core - v11.0 (web-ready)
-----------------------------
Lógica de extracción de Purchase Orders de Whole Foods, sin dependencias de UI.
Este módulo es el corazón de POWE y puede ser llamado desde:
  - Una API web (FastAPI/Flask)
  - Un script CLI
  - Tests automatizados
  - La app de escritorio original

Funciones públicas:
  - procesar_pdf_bytes(pdf_bytes) -> pandas.DataFrame | None
  - dataframe_a_xlsx_bytes(df)    -> bytes (contenido .xlsx)
  - procesar_pdf_a_xlsx(pdf_bytes) -> bytes (pipeline completo)
"""

import io
import re
from datetime import datetime, timedelta

import fitz                  # PyMuPDF
import pandas as pd

APP_NAME    = "POWE"
APP_VERSION = "11.0"
DAY_OFFSET  = 0  # Si tu Excel histórico trae fecha +1 día, cambia a 1.


# ============================================================
# Utilidades
# ============================================================
def clean_price(txt):
    if not txt:
        return None
    m = re.search(r'([0-9,]+\.\d{2})', str(txt))
    return float(m.group(1).replace(',', '')) if m else None


def parse_date_iso(txt):
    if not txt:
        return ""
    for fmt in ("%m/%d/%y", "%m/%d/%Y", "%Y-%m-%d"):
        try:
            d = datetime.strptime(txt.strip(), fmt)
            if DAY_OFFSET:
                d += timedelta(days=DAY_OFFSET)
            return d.strftime("%Y-%m-%dT00:00:00Z")
        except Exception:
            pass
    d = pd.to_datetime(txt, errors='coerce')
    if pd.notna(d):
        if DAY_OFFSET:
            d += pd.Timedelta(days=DAY_OFFSET)
        return pd.Timestamp(d).strftime("%Y-%m-%dT00:00:00Z")
    return txt


def iso_to_ts(iso_txt):
    try:
        return pd.to_datetime(iso_txt, utc=True, errors='coerce')
    except Exception:
        return pd.NaT


# ============================================================
# Parsers de PDF
# ============================================================
def extract_po_number_page(page):
    try:
        anchors = []
        for key in ["PO #:", "PO #", "PO#"]:
            anchors.extend(page.search_for(key))
        anchors = sorted(anchors, key=lambda r: (r.y0, r.x0))
        if anchors:
            r = anchors[0]
            words = page.get_text("words")
            y0, y1 = r.y0 - 1.5, r.y1 + 1.5
            cand = [w for w in words if (w[1] >= y0 and w[3] <= y1 and w[0] > r.x1 + 1)]
            cand.sort(key=lambda w: w[0])
            for w in cand:
                token = w[4].strip()
                if re.fullmatch(r'[A-Za-z0-9\-]+', token) and re.search(r'\d', token) and len(token) >= 5:
                    return token
        t = page.get_text("text")
        m = re.search(r'PO\s*#\s*:?\s*([A-Z0-9\-]{5,20})', t, re.IGNORECASE)
        if m:
            return m.group(1).strip()
        m = re.search(r'\b(\d{6,12})\b', t)
        if m:
            return m.group(1).strip()
    except Exception:
        pass
    return ""


def extract_header(texto, page):
    h = dict(po="", dtype="", ddate="")
    h["po"] = extract_po_number_page(page)
    m = re.search(r'Delivery Type[:\s]*([A-Z]{2,8})', texto, re.I)
    if m:
        h["dtype"] = m.group(1).upper()
    m = re.search(r'Delivery Date[:\s]*([0-9/\-]{6,10})', texto, re.I)
    if m:
        h["ddate"] = parse_date_iso(m.group(1))
    return h


def extract_client(page):
    t = page.get_text("text")
    lines = [ln.strip() for ln in t.splitlines() if ln.strip()]
    candidates = [ln for ln in lines if ln.startswith("WFM ") and "Global Perishable Purchasing" not in ln]
    for ln in candidates:
        if re.search(r'Distribution|Warehouse|Center|Cheshire|Denver|Florida|Richmond|Manor', ln, re.I):
            return ln
    return candidates[0] if candidates else "N/A"


def clean_desc(desc):
    if desc is None:
        return ""
    desc = re.sub(r'\b(CTN|TTL ST|PK)\b', '', desc, flags=re.I)
    desc = re.sub(r'\s*,\s*', ', ', desc)
    desc = re.sub(r',\s*,', ', ', desc)
    desc = re.sub(r'\s+', ' ', desc).strip()
    return desc


_EXCLUDE_LINE_RE = re.compile(
    r'^(Totals|Grand Total|CTN|Temp Recorder|Page\b|PO\b|Delivery\b|null|WFM|'
    r'Bill To|Ph:|External PO|Load Date|Pickup|Fax|Cooler|Address|PO\s*#|'
    r'Purchase Order)',
    flags=re.I
)


def extract_products(tabla, header):
    lines = [ln.strip() for ln in tabla.splitlines() if ln.strip()]
    productos, desc_buffer = [], []
    in_items, i = False, 0

    while i < len(lines):
        ln = lines[i]

        if ln == 'Ship To':
            in_items, desc_buffer = True, []
            i += 1
            continue

        if not in_items:
            i += 1
            continue

        if re.search(r'[A-Z]', ln) and not _EXCLUDE_LINE_RE.match(ln):
            desc_buffer.append(ln)
            i += 1
            continue

        if ln == 'CTN':
            seq = lines[i:i + 7] + [""] * 7
            price_m = re.search(r'\$?\s*([0-9,]+\.\d{2})', seq[2])
            price = float(price_m.group(1).replace(',', '')) if price_m else None
            code_m = re.search(r'\d{6,12}', seq[3])
            code = code_m.group(0) if code_m else ""
            try:
                boxes = int(float(seq[4].replace(',', '')))
            except Exception:
                boxes = None

            desc = clean_desc(" ".join(desc_buffer[-3:]))

            if desc and 'TEMP RECORDER' not in desc.upper():
                productos.append(dict(
                    **{"PO Number": header["po"], "Delivery Type": header["dtype"],
                       "Delivery Date": header["ddate"], "Client": header["client"]},
                    **{"Product Code": code, "Boxes": boxes,
                       "Description": desc, "Price x Box": price}
                ))
            desc_buffer = []
            i += 7
            continue

        i += 1

    if not productos:
        pat = re.compile(r'(\d{6,12}).{0,40}?\$\s*([0-9,]+\.\d{2})', flags=re.DOTALL)
        for m in pat.finditer(tabla):
            productos.append(dict(
                **{"PO Number": header["po"], "Delivery Type": header["dtype"],
                   "Delivery Date": header["ddate"], "Client": header["client"]},
                **{"Product Code": m.group(1), "Boxes": None,
                   "Description": "", "Price x Box": clean_price(m.group(2))}
            ))
    return productos


# ============================================================
# Reglas de ConectDate
# ============================================================
RULES = [
    # FOB
    ("FOB", "Pacific Northwest",       "Monday",    -6),
    ("FOB", "Southern California",     "Monday",    -6),
    ("FOB", "Richmond",                "Monday",    -6),
    ("FOB", "Mid Atlantic",            "Monday",    -4),
    ("FOB", "Cheshire",                "Sunday",    -4),
    ("FOB", "Chicago",                 "Monday",    -4),
    ("FOB", "Aurora",                  "Monday",    -5),
    ("FOB", "Manor",                   "Saturday",  -4),
    ("FOB", "Braselton",               "Monday",    -3),
    ("FOB", "Florida",                 "Wednesday", -2),
    ("FOB", "Pacific Northwest",       "Thursday",  -6),
    ("FOB", "Southern California",     "Tuesday",   -6),
    ("FOB", "Richmond",                "Thursday",  -6),
    ("FOB", "Mid Atlantic",            "Thursday",  -4),
    ("FOB", "Cheshire",                "Tuesday",   -4),
    ("FOB", "Chicago",                 "Wednesday", -4),
    ("FOB", "Aurora",                  "Thursday",  -5),
    ("FOB", "Manor",                   "Wednesday", -4),
    ("FOB", "Braselton",               "Wednesday", -3),
    ("FOB", "Florida",                 "Saturday",  -2),
    ("FOB", "Southern California",     "Thursday",  -6),
    ("FOB", "Southern California",     "Saturday",  -6),
    ("FOB", "Mid Atlantic",            "Saturday",  -4),
    ("FOB", "Cheshire",                "Wednesday", -4),
    ("FOB", "Cheshire",                "Friday",    -4),
    ("FOB", "Chicago",                 "Friday",    -4),
    ("FOB", "Richmond",                "Saturday",  -6),
    # CONS
    ("CONS", "Southwest Distribution",              "Saturday",  -3),
    ("CONS", "Southwest Distribution",              "Wednesday", -4),
    ("CONS", "South Distribution",                  "Wednesday", -2),
    ("CONS", "South Distribution",                  "Monday",    -2),
    ("CONS", "WFM DCM Midwest Distribution Center", "Thursday",  -3),
    ("CONS", "WFM DCM Midwest Distribution Center", "Tuesday",   -4),
    ("CONS", "WFM DCM Midwest Distribution Center", "Saturday",  -3),
    ("CONS", "Mid Atlantic",                        "Wednesday", -3),
    ("CONS", "Mid Atlantic",                        "Monday",    -3),
    ("CONS", "Mid Atlantic",                        "Saturday",  -3),
]


def compute_conect_date(dtype_txt, client_txt, delivery_iso):
    if not delivery_iso:
        return ""
    dt = iso_to_ts(delivery_iso)
    if pd.isna(dt):
        return ""
    dtype = (dtype_txt or "").strip().upper()
    client_lower = (client_txt or "").lower()
    weekday = dt.day_name()
    for r_dtype, r_client_sub, r_weekday, r_offset in RULES:
        if dtype == r_dtype and r_client_sub.lower() in client_lower and weekday == r_weekday:
            target = dt + pd.Timedelta(days=r_offset)
            return pd.Timestamp(target).strftime("%Y-%m-%dT00:00:00Z")
    return ""


# ============================================================
# Mapeo Location / KometCust
# ============================================================
_LOCATION_KOMET_MAP = [
    ("WFM Aurora",                               ("DDC", "VS 1434")),
    ("WFM Cheshire",                             ("NDC", "VS 1446")),
    ("WFM DCM Midwest Distribution Center",      ("MWD", "VS 1727")),
    ("WFM Florida",                              ("FLW", "VS 1451")),
    ("WFM MDW Mid Atlantic Warehouse",           ("MDW", "VS 1447")),
    ("WFM Pacific Northwest Canada - New",       ("PNW", "VS 1731")),
    ("WFM Richmond Distribution Center",         ("RDC", "VS 1728")),
    ("WFM South Distribution Center",            ("BRS", "VS 1445")),
    ("WFM Southern California Distribution",     ("SCD", "VS 1435")),
    ("WFM Southwest Distribution Manor",         ("SWD", "VS 1444")),
]
_LOCATION_KOMET_MAP = sorted(_LOCATION_KOMET_MAP, key=lambda kv: -len(kv[0]))


def map_location_komet(client_text):
    if not client_text:
        return "CONSULTAR", "CONSULTAR"
    low = client_text.lower()
    for key, (loc, komet) in _LOCATION_KOMET_MAP:
        if key.lower() in low:
            return loc, komet
    return "CONSULTAR", "CONSULTAR"


# ============================================================
# Pipeline principal (WEB-READY: trabaja con bytes en memoria)
# ============================================================
def procesar_pdf_bytes(pdf_bytes: bytes) -> pd.DataFrame | None:
    """
    Procesa un PDF de Whole Foods desde bytes en memoria.

    Args:
        pdf_bytes: contenido binario del PDF.

    Returns:
        DataFrame con las columnas finales, o None si no hay datos.
    """
    if not pdf_bytes:
        return None

    allrows = []
    doc = None
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        for p in doc:
            text_full = p.get_text("text")
            header = extract_header(text_full, p)
            header["client"] = extract_client(p)

            tabla = p.get_text("text", clip=fitz.Rect(20, 100, p.rect.x1 - 20, p.rect.y1 - 100))
            rows = extract_products(tabla, header)
            allrows.extend(rows)

        df = pd.DataFrame(allrows)
        if df.empty:
            return None

        # Normalizar numéricos
        df["Boxes"] = pd.to_numeric(df["Boxes"], errors="coerce").fillna(0).astype(int)
        df["Price x Box"] = pd.to_numeric(df["Price x Box"], errors="coerce")

        # Location / KometCust antes del groupby
        loc_komet = df["Client"].apply(
            lambda c: pd.Series(map_location_komet(c), index=["Location", "KometCust"])
        )
        df = pd.concat([df, loc_komet], axis=1)

        # Agrupar filas idénticas
        df = df.groupby(
            ["PO Number", "Delivery Type", "Delivery Date", "Client",
             "Location", "KometCust", "Product Code", "Price x Box", "Description"],
            dropna=False, as_index=False
        )["Boxes"].sum()

        # ConectDate al final
        df["ConectDate"] = df.apply(
            lambda r: compute_conect_date(r.get("Delivery Type"), r.get("Client"), r.get("Delivery Date")),
            axis=1
        )

        cols = ["PO Number", "Delivery Type", "Delivery Date", "Client",
                "Location", "KometCust", "Product Code", "Description",
                "Boxes", "Price x Box", "ConectDate"]
        df = df.reindex(columns=cols)
        return df

    finally:
        if doc is not None:
            doc.close()


def dataframe_a_xlsx_bytes(df: pd.DataFrame) -> bytes:
    """
    Convierte un DataFrame a bytes de un archivo .xlsx en memoria.
    No toca el disco: ideal para devolverlo por HTTP.
    """
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="POWE")
    buffer.seek(0)
    return buffer.getvalue()


def procesar_pdf_a_xlsx(pdf_bytes: bytes) -> bytes | None:
    """
    Pipeline completo: PDF (bytes) -> Excel (bytes).
    Devuelve None si el PDF no contiene datos extraíbles.
    """
    df = procesar_pdf_bytes(pdf_bytes)
    if df is None or df.empty:
        return None
    return dataframe_a_xlsx_bytes(df)


# ============================================================
# Para correr como CLI (opcional, útil para testing local)
# ============================================================
if __name__ == "__main__":
    import sys
    if len(sys.argv) < 3:
        print(f"Uso: python {sys.argv[0]} entrada.pdf salida.xlsx")
        sys.exit(1)

    pdf_path, out_path = sys.argv[1], sys.argv[2]
    with open(pdf_path, "rb") as f:
        pdf_bytes = f.read()

    xlsx_bytes = procesar_pdf_a_xlsx(pdf_bytes)
    if xlsx_bytes is None:
        print("No se pudo extraer información del PDF.")
        sys.exit(2)

    with open(out_path, "wb") as f:
        f.write(xlsx_bytes)
    print(f"OK -> {out_path}")
