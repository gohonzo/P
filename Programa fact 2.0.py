# ============================================================
# FACTURADOR / PRESUPUESTOS (AUTÓNOMO ESPAÑA) — UI MODERNA
# - CustomTkinter (botones redondeados, tabs, animaciones)
# - Facturas / Presupuestos + PDF con logo
# - Emisor editable (BD)
# - Clientes (BD)
# - Calculadora integrada
# - Código modular por ZONAS
# ============================================================

# === [ZONA 01: IMPORTS] ======================================
import json
import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP

# UI moderna
import customtkinter as ctk

# PDF
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors

# ============================================================
# === [ZONA 02: UTILIDADES / FORMATO] =========================
def d2(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

def parse_decimal(s: str) -> Decimal:
    return Decimal(str(s).strip().replace(",", "."))

def minutes_to_hours(mins: int) -> Decimal:
    return Decimal(mins) / Decimal(60)

def fmt_doc(n: int) -> str:
    return f"{n:06d}"

def safe_filename(s: str) -> str:
    return (s or "").replace(" ", "_").replace("/", "_").replace("\\", "_").replace(",", "")

def build_time_values(step_minutes=30):
    vals = []
    for h in range(0, 24):
        for m in range(0, 60, step_minutes):
            vals.append(f"{h:02d}:{m:02d}")
    return vals

def _br(s: str) -> str:
    return (s or "").replace("\n", "<br/>")

# ============================================================
# === [ZONA 03: DEFAULTS (SOLO INICIALIZACIÓN BD)] ============
# Paletas de temas (claro / oscuro / sistema) para varias estéticas.
THEME_PRESETS = {
    "Neón": {
        "GUI_NAME": "Neón",
        "ACCENT": "#8f00ff",
        "PRIMARY": "#111827",
        "SECONDARY": "#1f2937",
        "TEXT": "#f9fafb",
        "MUTED": "#9ca3af",
    },
    "Minimal": {
        "GUI_NAME": "Minimal",
        "ACCENT": "#10b981",
        "PRIMARY": "#f9fafb",
        "SECONDARY": "#e5e7eb",
        "TEXT": "#111827",
        "MUTED": "#6b7280",
    },
    "Vidrio": {
        "GUI_NAME": "Vidrio",
        "ACCENT": "#3b82f6",
        "PRIMARY": "#0b1221",
        "SECONDARY": "#132032",
        "TEXT": "#e5edff",
        "MUTED": "#9ca3af",
    },
}

# Cada preset genera un archivo JSON temporal de CustomTkinter.
def ensure_theme_files(base_dir: str) -> dict[str, str]:
    os.makedirs(base_dir, exist_ok=True)
    theme_files: dict[str, str] = {}

    for name, palette in THEME_PRESETS.items():
        theme_obj = {
            "CTk": {
                "fg_color": [palette["PRIMARY"], palette["SECONDARY"]],
                "hover_color": palette["ACCENT"],
                "text_color": [palette["TEXT"], palette["TEXT"]],
                "text_color_disabled": palette["MUTED"],
                "border_color": palette["ACCENT"],
                "button_color": [palette["ACCENT"], palette["ACCENT"]],
                "button_hover_color": [palette["ACCENT"], palette["ACCENT"]],
                "progress_color": palette["ACCENT"],
                "scrollbar_button_color": palette["ACCENT"],
                "scrollbar_button_hover_color": palette["ACCENT"],
            }
        }
        path = os.path.join(base_dir, f"theme_{name.lower()}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(theme_obj, f)
        theme_files[name] = path
    return theme_files

DEFAULT_ISSUER = {
    "issuer_name": "Juan de Dios García Romero",
    "issuer_nif": "28629144D",
    "issuer_address": "Calle Doctor Miguel Ríos Sarmientos, 46\n41006 Sevilla",
    "payment_method": "Transferencia bancaria",
    "iban": "ES97 1465 0100 99 1751002801",
    "logo_path": "",
    "iva_rate": "0.21",
    "irpf_rate": "0.07",
}

DEFAULT_DAY_RATE = Decimal("17.50")
DEFAULT_NIGHT_RATE = Decimal("22.00")

DEFAULT_CLIENTS = [
    ("OEDIM SOLUCIONES DE IMPRESIÓN SLU", "B02968857", "Calle Castellar, 44\n23009 Jaén"),
    ("Ddcreativos, diseño y comunicación visual, SLU", "B91976779", "Calle Adalid Domingo Pérez, 16\n41703 Dos Hermanas, Sevilla"),
    ("Fotodur S.L.", "B91992883", "Av. Europa, 54\n41089 Dos Hermanas, Sevilla"),
]

# ============================================================
# === [ZONA 04: REGLAS HORAS (DIURNO/NOCTURNO + COMIDA)] ======
NIGHT_START_HOUR = 22
NIGHT_END_HOUR = 6

LUNCH_START = 14 * 60
LUNCH_END = 16 * 60
LUNCH_EXEMPT_START_HOURS = {14, 15}

def is_night_minute(minute_of_day: int) -> bool:
    h = minute_of_day // 60
    return (h >= NIGHT_START_HOUR) or (h < NIGHT_END_HOUR)

def split_day_night_minutes(start_min: int, end_min: int) -> tuple[int, int]:
    day_m = 0
    night_m = 0
    for m in range(start_min, end_min):
        if is_night_minute(m):
            night_m += 1
        else:
            day_m += 1
    return day_m, night_m

def split_shift(start_dt: datetime, end_dt: datetime) -> tuple[int, int]:
    if end_dt <= start_dt:
        raise ValueError("La hora fin debe ser posterior a la hora inicio.")
    total_day = 0
    total_night = 0
    cur = start_dt

    while cur.date() < end_dt.date():
        s = cur.hour * 60 + cur.minute
        day_m, night_m = split_day_night_minutes(s, 1440)
        total_day += day_m
        total_night += night_m
        cur = datetime(cur.year, cur.month, cur.day) + timedelta(days=1)

    s = cur.hour * 60 + cur.minute
    e = end_dt.hour * 60 + end_dt.minute
    day_m, night_m = split_day_night_minutes(s, e)
    total_day += day_m
    total_night += night_m
    return total_day, total_night

def overlaps_lunch(start_dt: datetime, end_dt: datetime) -> bool:
    cur = start_dt
    while cur.date() <= end_dt.date():
        day_start = datetime(cur.year, cur.month, cur.day, 0, 0)
        lunch_a = day_start + timedelta(minutes=LUNCH_START)
        lunch_b = day_start + timedelta(minutes=LUNCH_END)

        a = max(start_dt, lunch_a)
        b = min(end_dt, lunch_b)
        if b > a:
            return True

        cur = day_start + timedelta(days=1)
        if cur > end_dt:
            break
    return False

def should_deduct_one_hour(start_dt: datetime, end_dt: datetime) -> bool:
    if start_dt.hour in LUNCH_EXEMPT_START_HOURS:
        return False
    return overlaps_lunch(start_dt, end_dt)

def apply_auto_deduction(day_m: int, night_m: int) -> tuple[int, int]:
    take = min(60, day_m)
    day_m -= take
    rem = 60 - take
    if rem > 0:
        night_m = max(0, night_m - rem)
    return day_m, night_m

# ============================================================
# === [ZONA 05: BD (APPDATA) + SETTINGS + CLIENTES] ===========
APP_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "FacturadorProUI")
os.makedirs(APP_DIR, exist_ok=True)
DB_FILE = os.path.join(APP_DIR, "facturador.db")

def db():
    con = sqlite3.connect(DB_FILE)
    con.execute("PRAGMA foreign_keys=ON;")
    return con

def init_db():
    con = db()
    cur = con.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS clients(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            cif TEXT NOT NULL,
            address TEXT NOT NULL
        );
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS stock(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sku TEXT NOT NULL,
            name TEXT NOT NULL,
            qty INTEGER NOT NULL,
            min_qty INTEGER NOT NULL,
            price REAL NOT NULL,
            location TEXT
        );
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS agenda(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            start TEXT NOT NULL,
            end TEXT NOT NULL,
            kind TEXT NOT NULL,
            notes TEXT
        );
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS settings(
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
    """)
    con.commit()

    def set_if_missing(k, v):
        cur.execute("SELECT value FROM settings WHERE key=?", (k,))
        if cur.fetchone() is None:
            cur.execute("INSERT INTO settings(key,value) VALUES(?,?)", (k, str(v)))

    # numeraciones
    set_if_missing("next_invoice_number", "32")
    set_if_missing("next_quote_number", "1")

    # tarifas
    set_if_missing("day_rate", str(DEFAULT_DAY_RATE))
    set_if_missing("night_rate", str(DEFAULT_NIGHT_RATE))

    # emisor
    for k, v in DEFAULT_ISSUER.items():
        set_if_missing(k, v)

    con.commit()

    # clientes demo
    cur.execute("SELECT COUNT(*) FROM clients;")
    if cur.fetchone()[0] == 0:
        cur.executemany("INSERT INTO clients(name,cif,address) VALUES(?,?,?)", DEFAULT_CLIENTS)
        con.commit()

    con.close()

def get_setting(k: str) -> str:
    con = db()
    cur = con.cursor()
    cur.execute("SELECT value FROM settings WHERE key=?", (k,))
    row = cur.fetchone()
    con.close()
    return row[0] if row else ""

def set_setting(k: str, v: str):
    con = db()
    cur = con.cursor()
    cur.execute("""
        INSERT INTO settings(key,value) VALUES(?,?)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value
    """, (k, str(v)))
    con.commit()
    con.close()

def list_clients():
    con = db()
    cur = con.cursor()
    cur.execute("SELECT id, name, cif, address FROM clients ORDER BY name;")
    rows = cur.fetchall()
    con.close()
    return rows

def add_client(name: str, cif: str, address: str):
    con = db()
    cur = con.cursor()
    cur.execute("INSERT INTO clients(name,cif,address) VALUES(?,?,?)",
                (name.strip(), cif.strip(), address.strip()))
    con.commit()
    con.close()

def update_client(cid: int, name: str, cif: str, address: str):
    con = db()
    cur = con.cursor()
    cur.execute("UPDATE clients SET name=?, cif=?, address=? WHERE id=?",
                (name.strip(), cif.strip(), address.strip(), cid))
    con.commit()
    con.close()

def delete_client(cid: int):
    con = db()
    cur = con.cursor()
    cur.execute("DELETE FROM clients WHERE id=?", (cid,))
    con.commit()
    con.close()

# STOCK -------------------------------------------------------
def list_stock():
    con = db()
    cur = con.cursor()
    cur.execute("SELECT id, sku, name, qty, min_qty, price, location FROM stock ORDER BY name;")
    rows = cur.fetchall()
    con.close()
    return rows

def add_stock(sku: str, name: str, qty: int, min_qty: int, price: Decimal, location: str):
    con = db()
    cur = con.cursor()
    cur.execute(
        "INSERT INTO stock(sku,name,qty,min_qty,price,location) VALUES(?,?,?,?,?,?)",
        (sku.strip(), name.strip(), qty, min_qty, float(price), location.strip()),
    )
    con.commit()
    con.close()

def update_stock(item_id: int, sku: str, name: str, qty: int, min_qty: int, price: Decimal, location: str):
    con = db()
    cur = con.cursor()
    cur.execute(
        "UPDATE stock SET sku=?, name=?, qty=?, min_qty=?, price=?, location=? WHERE id=?",
        (sku.strip(), name.strip(), qty, min_qty, float(price), location.strip(), item_id),
    )
    con.commit()
    con.close()

def delete_stock(item_id: int):
    con = db()
    cur = con.cursor()
    cur.execute("DELETE FROM stock WHERE id=?", (item_id,))
    con.commit()
    con.close()

# AGENDA ------------------------------------------------------
def list_events():
    con = db()
    cur = con.cursor()
    cur.execute("SELECT id, title, start, end, kind, notes FROM agenda ORDER BY start;")
    rows = cur.fetchall()
    con.close()
    return rows

def add_event(title: str, start: str, end: str, kind: str, notes: str):
    con = db()
    cur = con.cursor()
    cur.execute(
        "INSERT INTO agenda(title,start,end,kind,notes) VALUES(?,?,?,?,?)",
        (title.strip(), start.strip(), end.strip(), kind.strip(), notes.strip()),
    )
    con.commit()
    con.close()

def update_event(event_id: int, title: str, start: str, end: str, kind: str, notes: str):
    con = db()
    cur = con.cursor()
    cur.execute(
        "UPDATE agenda SET title=?, start=?, end=?, kind=?, notes=? WHERE id=?",
        (title.strip(), start.strip(), end.strip(), kind.strip(), notes.strip(), event_id),
    )
    con.commit()
    con.close()

def delete_event(event_id: int):
    con = db()
    cur = con.cursor()
    cur.execute("DELETE FROM agenda WHERE id=?", (event_id,))
    con.commit()
    con.close()

def get_issuer() -> dict:
    return {
        "issuer_name": get_setting("issuer_name"),
        "issuer_nif": get_setting("issuer_nif"),
        "issuer_address": get_setting("issuer_address"),
        "payment_method": get_setting("payment_method"),
        "iban": get_setting("iban"),
        "logo_path": get_setting("logo_path"),
        "iva_rate": get_setting("iva_rate"),
        "irpf_rate": get_setting("irpf_rate"),
    }

# ============================================================
# === [ZONA 06: MODELOS + CÁLCULO] ============================
@dataclass
class WorkLine:
    concept: str
    start_dt: datetime
    end_dt: datetime

def calculate(
    lines: list[WorkLine],
    extras: list[tuple[str, Decimal]],
    day_rate: Decimal,
    night_rate: Decimal,
    iva_rate: Decimal,
    irpf_rate: Decimal,
):
    total_day_m = 0
    total_night_m = 0
    bullets = []

    for ln in lines:
        day_m, night_m = split_shift(ln.start_dt, ln.end_dt)
        if should_deduct_one_hour(ln.start_dt, ln.end_dt):
            day_m, night_m = apply_auto_deduction(day_m, night_m)

        total_day_m += day_m
        total_night_m += night_m

        if ln.start_dt.date() == ln.end_dt.date():
            bullets.append(
                f"• {ln.concept} ({ln.start_dt.strftime('%d/%m/%Y')}) de {ln.start_dt.strftime('%H:%M')} a {ln.end_dt.strftime('%H:%M')}"
            )
        else:
            bullets.append(
                f"• {ln.concept} ({ln.start_dt.strftime('%d/%m/%Y %H:%M')} – {ln.end_dt.strftime('%d/%m/%Y %H:%M')})"
            )

    day_h = minutes_to_hours(total_day_m)
    night_h = minutes_to_hours(total_night_m)

    base_trabajo = d2(day_h * day_rate + night_h * night_rate)
    extras_total = d2(sum(a for _, a in extras) if extras else Decimal("0"))
    base = d2(base_trabajo + extras_total)

    iva = d2(base * iva_rate)
    irpf = d2(base * irpf_rate)
    total = d2(base + iva - irpf)

    return {
        "bullets": bullets,
        "day_hours": d2(day_h),
        "night_hours": d2(night_h),
        "base": base,
        "iva": iva,
        "irpf": irpf,
        "total": total,
        "extras": extras,
        "day_rate": day_rate,
        "night_rate": night_rate,
        "iva_rate": iva_rate,
        "irpf_rate": irpf_rate,
    }

# ============================================================
# === [ZONA 07: PDF (FACTURA / PRESUPUESTO) + LOGO] ===========
def generate_document_pdf(
    pdf_path: str,
    doc_type: str,  # "FACTURA" o "PRESUPUESTO"
    doc_no: int,
    issue_date: str,
    client: dict,
    issuer: dict,
    calc: dict,
    extra_header_lines: list[str] | None = None,
):
    styles = getSampleStyleSheet()
    normal = ParagraphStyle("normal", parent=styles["Normal"], fontSize=10, leading=13)
    bold = ParagraphStyle("bold", parent=styles["Normal"], fontSize=10, leading=13)
    bold.fontName = "Helvetica-Bold"
    title = ParagraphStyle("title", parent=styles["Title"], fontSize=18, alignment=1)
    title.fontName = "Helvetica-Bold"

    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=A4,
        leftMargin=18*mm, rightMargin=18*mm, topMargin=16*mm, bottomMargin=14*mm
    )
    story = []

    # Logo
    logo_path = (issuer.get("logo_path") or "").strip()
    if logo_path and os.path.exists(logo_path):
        try:
            img = Image(logo_path)
            img._restrictSize(45*mm, 20*mm)
            story.append(img)
            story.append(Spacer(1, 6))
        except:
            pass

    story.append(Paragraph(f"{doc_type} {fmt_doc(doc_no)}", title))
    story.append(Spacer(1, 2))
    story.append(Paragraph(f"Fecha de emisión: {issue_date}", normal))
    if extra_header_lines:
        for line in extra_header_lines:
            story.append(Paragraph(line, normal))
    story.append(Spacer(1, 10))

    story.append(Paragraph("Emisor:", bold))
    story.append(Paragraph(
        f"{issuer.get('issuer_name','')}<br/>{_br(issuer.get('issuer_address',''))}<br/>NIF: {issuer.get('issuer_nif','')}",
        normal
    ))
    story.append(Spacer(1, 8))

    story.append(Paragraph("Cliente:", bold))
    story.append(Paragraph(
        f"{client['name']}<br/>CIF: {client['cif']}<br/>{_br(client['address'])}",
        normal
    ))
    story.append(Spacer(1, 8))

    story.append(Paragraph(f"Detalles del {doc_type.lower()}:", bold))
    story.append(Paragraph("—", normal))
    story.append(Spacer(1, 8))

    story.append(Paragraph("Descripción:", bold))
    for b in calc["bullets"]:
        story.append(Paragraph(b, normal))
    for name, amt in calc["extras"]:
        story.append(Paragraph(f"• {name} ({d2(amt)} €)", normal))
    story.append(Spacer(1, 10))

    # Resumen horas
    data = [["Resumen de cantidades", ""]]
    if calc["day_hours"] > 0:
        data.append(["Horas diurnas", f"{calc['day_hours']} h × {calc['day_rate']} €"])
    if calc["night_hours"] > 0:
        data.append(["Horas nocturnas", f"{calc['night_hours']} h × {calc['night_rate']} €"])

    if len(data) > 1:
        tbl = Table(data, colWidths=[65*mm, 95*mm])
        tbl.setStyle(TableStyle([
            ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
            ("LINEBELOW", (0,0), (-1,0), 0.6, colors.black),
            ("FONTSIZE", (0,0), (-1,-1), 9),
            ("TOPPADDING", (0,0), (-1,-1), 4),
            ("BOTTOMPADDING", (0,0), (-1,-1), 4),
        ]))
        story.append(tbl)
        story.append(Spacer(1, 10))

    iva_pct = int((calc["iva_rate"] * 100).to_integral_value(rounding=ROUND_HALF_UP))
    irpf_pct = int((calc["irpf_rate"] * 100).to_integral_value(rounding=ROUND_HALF_UP))

    totals = [
        ["Base imponible:", f"{calc['base']} €"],
        [f"IVA ({iva_pct}%):", f"{calc['iva']} €"],
        [f"IRPF ({irpf_pct}%):", f"-{calc['irpf']} €"],
        ["TOTAL:", f"{calc['total']} €"],
    ]
    t2 = Table(totals, colWidths=[65*mm, 95*mm])
    t2.setStyle(TableStyle([
        ("FONTNAME", (0,0), (-1,-2), "Helvetica"),
        ("FONTNAME", (0,-1), (-1,-1), "Helvetica-Bold"),
        ("LINEABOVE", (0,-1), (-1,-1), 0.8, colors.black),
        ("FONTSIZE", (0,0), (-1,-1), 10),
        ("TOPPADDING", (0,0), (-1,-1), 4),
        ("BOTTOMPADDING", (0,0), (-1,-1), 4),
    ]))
    story.append(t2)
    story.append(Spacer(1, 10))

    if doc_type.upper() == "FACTURA":
        story.append(Paragraph(f"Forma de pago: {issuer.get('payment_method','')}", normal))
        story.append(Paragraph(f"IBAN: {issuer.get('iban','')}", normal))

    doc.build(story)

# ============================================================
# === [ZONA 08: UI HELPERS (ANIMACIONES / DIÁLOGOS)] ==========
def ui_flash(widget, ms=140):
    """Pequeña animación: baja un poco opacidad/colores simulada por cambio momentáneo."""
    try:
        old = widget.cget("fg_color")
    except:
        return

    def darker(c):
        # customtkinter acepta tuplas (light, dark) o string.
        # Si es tupla, oscurecemos ambos un poquito.
        if isinstance(c, tuple) and len(c) == 2:
            return ("#2b2b2b", "#1f1f1f")
        return "#2b2b2b"

    widget.configure(fg_color=darker(old))
    widget.after(ms, lambda: widget.configure(fg_color=old))

def ask_folder(title="Elige carpeta de salida"):
    # CustomTkinter no trae filedialog propio -> usamos Tk interop minimal:
    import tkinter.filedialog as fd
    return fd.askdirectory(title=title)

def ask_file_image(title="Elige un logo"):
    import tkinter.filedialog as fd
    return fd.askopenfilename(
        title=title,
        filetypes=[("Imágenes", "*.png *.jpg *.jpeg *.bmp"), ("Todos", "*.*")]
    )

def show_error(msg: str, title="Error"):
    ctk.CTkMessagebox(title=title, message=msg, icon="cancel")

def show_ok(msg: str, title="OK"):
    ctk.CTkMessagebox(title=title, message=msg, icon="check")

# Si no tienes CTkMessagebox instalado, te dejo fallback automático:
try:
    import CTkMessagebox  # type: ignore
except Exception:
    class _Fallback:
        def CTkMessagebox(self, title, message, icon=None):
            # fallback simple
            import tkinter.messagebox as mb
            if icon == "cancel":
                mb.showerror(title, message)
            else:
                mb.showinfo(title, message)
    ctk.CTkMessagebox = _Fallback().CTkMessagebox  # type: ignore

# ============================================================
# === [ZONA 09: APP UI PRINCIPAL (TABS)] ======================
class App(ctk.CTk):
    def __init__(self):
        super().__init__()

        # Apariencia global + temas creativos
        self.theme_files = ensure_theme_files(os.path.join(APP_DIR, "themes"))
        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme(self.theme_files["Neón"])

        self.title("Facturador Pro — Facturas y Presupuestos")
        self.geometry("1180x820")
        self.minsize(1050, 760)

        # Estado compartido (igual funciones que tu programa)
        self.clients = []
        self.work_lines: list[WorkLine] = []
        self.extras: list[tuple[str, Decimal]] = []
        self.stock_rows = []
        self.events = []

        self._build_topbar()

        # Tabs
        self.tabs = ctk.CTkTabview(self, corner_radius=16)
        self.tabs.pack(fill="both", expand=True, padx=18, pady=18)

        self.tab_invoice = self.tabs.add("Facturas")
        self.tab_quote = self.tabs.add("Presupuestos")
        self.tab_clients = self.tabs.add("Clientes")
        self.tab_issuer = self.tabs.add("Emisor / Logo")
        self.tab_calc = self.tabs.add("Calculadora")
        self.tab_stock = self.tabs.add("Stock / Almacén")
        self.tab_agenda = self.tabs.add("Agenda / Calendario")

        # construir
        self._build_invoice_tab()
        self._build_quote_tab()
        self._build_clients_tab()
        self._build_issuer_tab()
        self._build_calc_tab()
        self._build_stock_tab()
        self._build_agenda_tab()

        # cargar datos
        self.refresh_clients()
        self._sync_numbers()
        self._stock_reload()
        self._agenda_reload()

    def _build_topbar(self):
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=16, pady=(10, 2))

        ctk.CTkLabel(top, text="Modo", font=ctk.CTkFont(weight="bold")).pack(side="left", padx=(6, 8))
        self.cb_mode = ctk.CTkComboBox(top, values=["System", "Light", "Dark"], width=120, corner_radius=12, command=self._apply_theme)
        self.cb_mode.pack(side="left", padx=(0, 14))
        self.cb_mode.set("System")

        ctk.CTkLabel(top, text="Estética", font=ctk.CTkFont(weight="bold")).pack(side="left", padx=(6, 8))
        self.cb_palette = ctk.CTkComboBox(top, values=list(THEME_PRESETS.keys()), width=150, corner_radius=12, command=self._apply_theme)
        self.cb_palette.pack(side="left", padx=(0, 14))
        self.cb_palette.set("Neón")

        ctk.CTkLabel(top, text="Multi-versión creativa: Neón · Minimal · Vidrio", text_color="#9aa3af").pack(side="left", padx=6)

    def _apply_theme(self, _event=None):
        mode = self.cb_mode.get()
        palette = self.cb_palette.get()
        try:
            ctk.set_appearance_mode(mode)
            ctk.set_default_color_theme(self.theme_files.get(palette, list(self.theme_files.values())[0]))
        except Exception:
            ctk.set_default_color_theme("blue")

    # ------------------------------
    # === [ZONA 10: WIDGETS COMUNES] =
    def _card(self, parent, title: str):
        frame = ctk.CTkFrame(parent, corner_radius=18)
        frame.pack(fill="x", padx=14, pady=10)
        lbl = ctk.CTkLabel(frame, text=title, font=ctk.CTkFont(size=16, weight="bold"))
        lbl.pack(anchor="w", padx=14, pady=(12, 6))
        inner = ctk.CTkFrame(frame, corner_radius=14)
        inner.pack(fill="x", padx=14, pady=(0, 14))
        return frame, inner

    def refresh_clients(self):
        self.clients = list_clients()
        values = [f"{cid} | {name}" for cid, name, *_ in self.clients]
        self.cb_inv_client.configure(values=values)
        self.cb_qt_client.configure(values=values)
        if values:
            self.cb_inv_client.set(values[0])
            self.cb_qt_client.set(values[0])

        # refrescar lista en pestaña clientes
        self._clients_list_reload()

    def _sync_numbers(self):
        self.e_inv_no.delete(0, "end")
        self.e_inv_no.insert(0, get_setting("next_invoice_number"))
        self.e_qt_no.delete(0, "end")
        self.e_qt_no.insert(0, get_setting("next_quote_number"))

    # ------------------------------
    # === [ZONA 11: FACTURAS] =======
    def _build_invoice_tab(self):
        # Cabecera
        _, head = self._card(self.tab_invoice, "Datos de la factura")

        row = ctk.CTkFrame(head, corner_radius=14)
        row.pack(fill="x", padx=12, pady=12)

        self.cb_inv_client = ctk.CTkComboBox(row, values=[], width=420, corner_radius=12)
        self.cb_inv_client.grid(row=0, column=0, padx=10, pady=10, sticky="w")
        ctk.CTkLabel(row, text="Cliente", font=ctk.CTkFont(weight="bold")).grid(row=0, column=1, padx=8, pady=10, sticky="w")

        ctk.CTkLabel(row, text="Nº").grid(row=0, column=2, padx=(30, 8), pady=10, sticky="e")
        self.e_inv_no = ctk.CTkEntry(row, width=140, corner_radius=12)
        self.e_inv_no.grid(row=0, column=3, padx=8, pady=10, sticky="w")

        ctk.CTkLabel(row, text="Fecha (DD/MM/AAAA)").grid(row=0, column=4, padx=(30, 8), pady=10, sticky="e")
        self.e_inv_date = ctk.CTkEntry(row, width=170, corner_radius=12)
        self.e_inv_date.grid(row=0, column=5, padx=8, pady=10, sticky="w")
        self.e_inv_date.insert(0, datetime.now().strftime("%d/%m/%Y"))

        # Tarifas
        row2 = ctk.CTkFrame(head, corner_radius=14)
        row2.pack(fill="x", padx=12, pady=(0, 12))

        ctk.CTkLabel(row2, text="Tarifa diurna (€)").grid(row=0, column=0, padx=10, pady=10, sticky="w")
        self.e_inv_day = ctk.CTkEntry(row2, width=140, corner_radius=12)
        self.e_inv_day.grid(row=0, column=1, padx=8, pady=10, sticky="w")
        self.e_inv_day.insert(0, get_setting("day_rate"))

        ctk.CTkLabel(row2, text="Tarifa nocturna (€)").grid(row=0, column=2, padx=(30, 8), pady=10, sticky="w")
        self.e_inv_night = ctk.CTkEntry(row2, width=140, corner_radius=12)
        self.e_inv_night.grid(row=0, column=3, padx=8, pady=10, sticky="w")
        self.e_inv_night.insert(0, get_setting("night_rate"))

        # Trabajo y extras compartidos
        self._build_lines_block(self.tab_invoice, mode="invoice")

        # Botón PDF
        btn = ctk.CTkButton(
            self.tab_invoice, text="Generar PDF Factura",
            corner_radius=18, height=44,
            command=self.generate_invoice_pdf
        )
        btn.pack(anchor="e", padx=22, pady=16)

    # ------------------------------
    # === [ZONA 12: PRESUPUESTOS] ===
    def _build_quote_tab(self):
        _, head = self._card(self.tab_quote, "Datos del presupuesto")

        row = ctk.CTkFrame(head, corner_radius=14)
        row.pack(fill="x", padx=12, pady=12)

        self.cb_qt_client = ctk.CTkComboBox(row, values=[], width=420, corner_radius=12)
        self.cb_qt_client.grid(row=0, column=0, padx=10, pady=10, sticky="w")
        ctk.CTkLabel(row, text="Cliente", font=ctk.CTkFont(weight="bold")).grid(row=0, column=1, padx=8, pady=10, sticky="w")

        ctk.CTkLabel(row, text="Nº").grid(row=0, column=2, padx=(30, 8), pady=10, sticky="e")
        self.e_qt_no = ctk.CTkEntry(row, width=140, corner_radius=12)
        self.e_qt_no.grid(row=0, column=3, padx=8, pady=10, sticky="w")

        ctk.CTkLabel(row, text="Fecha (DD/MM/AAAA)").grid(row=0, column=4, padx=(30, 8), pady=10, sticky="e")
        self.e_qt_date = ctk.CTkEntry(row, width=170, corner_radius=12)
        self.e_qt_date.grid(row=0, column=5, padx=8, pady=10, sticky="w")
        self.e_qt_date.insert(0, datetime.now().strftime("%d/%m/%Y"))

        row2 = ctk.CTkFrame(head, corner_radius=14)
        row2.pack(fill="x", padx=12, pady=(0, 12))

        ctk.CTkLabel(row2, text="Validez (texto)").grid(row=0, column=0, padx=10, pady=10, sticky="w")
        self.e_qt_validity = ctk.CTkEntry(row2, width=240, corner_radius=12)
        self.e_qt_validity.grid(row=0, column=1, padx=8, pady=10, sticky="w")
        self.e_qt_validity.insert(0, "15 días")

        ctk.CTkLabel(row2, text="Tarifa diurna (€)").grid(row=0, column=2, padx=(30, 8), pady=10, sticky="w")
        self.e_qt_day = ctk.CTkEntry(row2, width=140, corner_radius=12)
        self.e_qt_day.grid(row=0, column=3, padx=8, pady=10, sticky="w")
        self.e_qt_day.insert(0, get_setting("day_rate"))

        ctk.CTkLabel(row2, text="Tarifa nocturna (€)").grid(row=0, column=4, padx=(30, 8), pady=10, sticky="w")
        self.e_qt_night = ctk.CTkEntry(row2, width=140, corner_radius=12)
        self.e_qt_night.grid(row=0, column=5, padx=8, pady=10, sticky="w")
        self.e_qt_night.insert(0, get_setting("night_rate"))

        self._build_lines_block(self.tab_quote, mode="quote")

        btn = ctk.CTkButton(
            self.tab_quote, text="Generar PDF Presupuesto",
            corner_radius=18, height=44,
            command=self.generate_quote_pdf
        )
        btn.pack(anchor="e", padx=22, pady=16)

    # ------------------------------
    # === [ZONA 13: BLOQUE LÍNEAS (TRABAJOS + EXTRAS)] ==========
    def _build_lines_block(self, parent, mode: str):
        # Nota: compartimos las listas en memoria (work_lines, extras).
        # Para mantener "mismas funciones", ambos tabs trabajan sobre lo mismo.
        # Si quieres listas separadas por tab, dímelo y lo separo en 2 estados.

        _, blk = self._card(parent, "Trabajos y conceptos")

        top = ctk.CTkFrame(blk, corner_radius=14)
        top.pack(fill="x", padx=12, pady=12)

        # Concepto
        self.concepts = [
            "Montaje FIBES", "Montaje LAGOH", "Montaje ALMAZUELA",
            "Rotulación", "Desmontaje", "Festival de cine", "Manual…"
        ]
        ctk.CTkLabel(top, text="Concepto").grid(row=0, column=0, padx=10, pady=10, sticky="w")
        self.cb_concept = ctk.CTkComboBox(top, values=self.concepts, width=220, corner_radius=12)
        self.cb_concept.grid(row=0, column=1, padx=8, pady=10, sticky="w")
        self.cb_concept.set(self.concepts[0])

        ctk.CTkLabel(top, text="Manual (si Manual…)").grid(row=0, column=2, padx=(20, 8), pady=10, sticky="w")
        self.e_manual = ctk.CTkEntry(top, width=320, corner_radius=12)
        self.e_manual.grid(row=0, column=3, padx=8, pady=10, sticky="w")

        # Fecha/hora/duración/días
        ctk.CTkLabel(top, text="Fecha inicio").grid(row=1, column=0, padx=10, pady=10, sticky="w")
        self.e_start_date = ctk.CTkEntry(top, width=150, corner_radius=12)
        self.e_start_date.grid(row=1, column=1, padx=8, pady=10, sticky="w")
        self.e_start_date.insert(0, datetime.now().strftime("%d/%m/%Y"))

        ctk.CTkLabel(top, text="Hora inicio").grid(row=1, column=2, padx=(20, 8), pady=10, sticky="w")
        self.cb_start_time = ctk.CTkComboBox(top, values=build_time_values(30), width=120, corner_radius=12)
        self.cb_start_time.grid(row=1, column=3, padx=8, pady=10, sticky="w")
        self.cb_start_time.set("08:00")

        ctk.CTkLabel(top, text="Días seguidos").grid(row=2, column=0, padx=10, pady=10, sticky="w")
        self.slider_days = ctk.CTkSlider(top, from_=1, to=14, number_of_steps=13)
        self.slider_days.grid(row=2, column=1, padx=8, pady=10, sticky="we")
        self.slider_days.set(1)
        self.lbl_days = ctk.CTkLabel(top, text="1", width=30)
        self.lbl_days.grid(row=2, column=1, padx=(8, 0), pady=10, sticky="e")

        ctk.CTkLabel(top, text="Duración (h)").grid(row=2, column=2, padx=(20, 8), pady=10, sticky="w")
        self.slider_dur = ctk.CTkSlider(top, from_=0.5, to=24.0, number_of_steps=47)
        self.slider_dur.grid(row=2, column=3, padx=8, pady=10, sticky="we")
        self.slider_dur.set(8.0)

        self.lbl_dur = ctk.CTkLabel(top, text="8.0 h", width=80)
        self.lbl_dur.grid(row=2, column=3, padx=(8, 0), pady=10, sticky="e")

        top.columnconfigure(1, weight=1)
        top.columnconfigure(3, weight=1)

        # animación sliders (actualizan labels)
        def _upd():
            self.lbl_days.configure(text=str(int(round(self.slider_days.get()))))
            self.lbl_dur.configure(text=f"{self.slider_dur.get():.1f} h")
            self.after(60, _upd)
        _upd()

        self.btn_add_work = ctk.CTkButton(
            blk, text="Añadir trabajo",
            corner_radius=18, height=40,
            command=self.add_work_line
        )
        self.btn_add_work.pack(anchor="e", padx=18, pady=(0, 10))

        # Extras
        extra = ctk.CTkFrame(blk, corner_radius=14)
        extra.pack(fill="x", padx=12, pady=10)

        ctk.CTkLabel(extra, text="Concepto extra").grid(row=0, column=0, padx=10, pady=10, sticky="w")
        self.e_extra_name = ctk.CTkEntry(extra, width=420, corner_radius=12)
        self.e_extra_name.grid(row=0, column=1, padx=8, pady=10, sticky="w")

        ctk.CTkLabel(extra, text="Importe (€)").grid(row=0, column=2, padx=(20, 8), pady=10, sticky="w")
        self.e_extra_amt = ctk.CTkEntry(extra, width=140, corner_radius=12)
        self.e_extra_amt.grid(row=0, column=3, padx=8, pady=10, sticky="w")

        self.btn_add_extra = ctk.CTkButton(
            extra, text="Añadir",
            corner_radius=18, height=36,
            command=self.add_extra
        )
        self.btn_add_extra.grid(row=0, column=4, padx=10, pady=10, sticky="e")

        # Listas (en vez de Listbox, usamos textbox/scroll para estética)
        lists = ctk.CTkFrame(blk, corner_radius=14)
        lists.pack(fill="both", expand=True, padx=12, pady=10)

        left = ctk.CTkFrame(lists, corner_radius=14)
        right = ctk.CTkFrame(lists, corner_radius=14)
        left.pack(side="left", fill="both", expand=True, padx=(10, 6), pady=10)
        right.pack(side="right", fill="both", expand=True, padx=(6, 10), pady=10)

        ctk.CTkLabel(left, text="Trabajos añadidos", font=ctk.CTkFont(weight="bold")).pack(anchor="w", padx=12, pady=(10, 6))
        self.txt_work = ctk.CTkTextbox(left, corner_radius=12)
        self.txt_work.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        ctk.CTkLabel(right, text="Conceptos / Importes", font=ctk.CTkFont(weight="bold")).pack(anchor="w", padx=12, pady=(10, 6))
        self.txt_extra = ctk.CTkTextbox(right, corner_radius=12)
        self.txt_extra.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        # Botones de gestión
        actions = ctk.CTkFrame(blk, corner_radius=14)
        actions.pack(fill="x", padx=12, pady=(0, 12))

        ctk.CTkButton(actions, text="Quitar último trabajo", corner_radius=18, command=self.pop_work).pack(side="left", padx=10, pady=10)
        ctk.CTkButton(actions, text="Quitar último concepto", corner_radius=18, command=self.pop_extra).pack(side="left", padx=10, pady=10)
        ctk.CTkButton(actions, text="Limpiar", corner_radius=18, command=self.clear_all).pack(side="left", padx=10, pady=10)

        # Render inicial
        self._render_lists()

    def _render_lists(self):
        self.txt_work.delete("1.0", "end")
        for ln in self.work_lines:
            if ln.start_dt.date() == ln.end_dt.date():
                self.txt_work.insert("end", f"- {ln.concept} | {ln.start_dt:%d/%m/%Y} {ln.start_dt:%H:%M}-{ln.end_dt:%H:%M}\n")
            else:
                self.txt_work.insert("end", f"- {ln.concept} | {ln.start_dt:%d/%m/%Y %H:%M} -> {ln.end_dt:%d/%m/%Y %H:%M}\n")

        self.txt_extra.delete("1.0", "end")
        for name, amt in self.extras:
            self.txt_extra.insert("end", f"- {name} | {d2(amt)} €\n")

    # ------------------------------
    # === [ZONA 14: ACCIONES LÍNEAS] =
    def add_work_line(self):
        ui_flash(self.btn_add_work)

        try:
            concept_sel = self.cb_concept.get().strip()
            concept = concept_sel
            if concept_sel.startswith("Manual"):
                concept = self.e_manual.get().strip()
                if not concept:
                    show_error("Escribe el concepto manual.")
                    return

            start_date = datetime.strptime(self.e_start_date.get().strip(), "%d/%m/%Y").date()
            sh, sm = self.cb_start_time.get().split(":")
            start_dt_base = datetime(start_date.year, start_date.month, start_date.day, int(sh), int(sm))

            days = int(round(self.slider_days.get()))
            dur_hours = float(self.slider_dur.get())
            dur = timedelta(minutes=int(dur_hours * 60))

            for i in range(days):
                start_dt = start_dt_base + timedelta(days=i)
                end_dt = start_dt + dur
                self.work_lines.append(WorkLine(concept=concept, start_dt=start_dt, end_dt=end_dt))

            self._render_lists()
        except Exception as e:
            show_error(f"No se pudo añadir el trabajo: {e}")

    def add_extra(self):
        ui_flash(self.btn_add_extra)
        name = self.e_extra_name.get().strip()
        amt = self.e_extra_amt.get().strip()

        if not name or not amt:
            show_error("Rellena concepto e importe.")
            return
        try:
            val = d2(parse_decimal(amt))
        except Exception:
            show_error("Importe inválido.")
            return

        self.extras.append((name, val))
        self.e_extra_name.delete(0, "end")
        self.e_extra_amt.delete(0, "end")
        self._render_lists()

    def pop_work(self):
        if not self.work_lines:
            return
        self.work_lines.pop()
        self._render_lists()

    def pop_extra(self):
        if not self.extras:
            return
        self.extras.pop()
        self._render_lists()

    def clear_all(self):
        self.work_lines.clear()
        self.extras.clear()
        self._render_lists()

    # ------------------------------
    # === [ZONA 15: GENERAR PDF] ====
    def _common_generate(self, doc_type: str):
        if not self.work_lines and not self.extras:
            show_error("Añade al menos un trabajo o un concepto.")
            return

        issuer = get_issuer()
        try:
            iva_rate = parse_decimal(issuer["iva_rate"])
            irpf_rate = parse_decimal(issuer["irpf_rate"])
        except Exception:
            show_error("IVA/IRPF inválidos. Revisa Emisor / Logo.")
            return

        # Selección por tipo
        if doc_type == "FACTURA":
            cb = self.cb_inv_client
            e_no = self.e_inv_no
            e_date = self.e_inv_date
            e_day = self.e_inv_day
            e_night = self.e_inv_night
            extra_header = None
            next_key = "next_invoice_number"
            fname_prefix = "factura"
        else:
            cb = self.cb_qt_client
            e_no = self.e_qt_no
            e_date = self.e_qt_date
            e_day = self.e_qt_day
            e_night = self.e_qt_night
            extra_header = [f"Validez: {self.e_qt_validity.get().strip()}"]
            next_key = "next_quote_number"
            fname_prefix = "presupuesto"

        if not cb.get():
            show_error("Selecciona un cliente.")
            return

        # doc_no
        try:
            doc_no = int(e_no.get().strip())
        except:
            show_error("Número inválido.")
            return

        # fecha
        issue_date = e_date.get().strip()
        try:
            datetime.strptime(issue_date, "%d/%m/%Y")
        except:
            show_error("Fecha inválida. Usa DD/MM/AAAA.")
            return

        # tarifas
        try:
            day_rate = d2(parse_decimal(e_day.get()))
            night_rate = d2(parse_decimal(e_night.get()))
            set_setting("day_rate", str(day_rate))
            set_setting("night_rate", str(night_rate))
        except:
            show_error("Tarifas inválidas.")
            return

        # cliente
        cid = int(cb.get().split("|")[0].strip())
        row = [r for r in self.clients if r[0] == cid][0]
        client = {"id": cid, "name": row[1], "cif": row[2], "address": row[3]}

        calc = calculate(self.work_lines, self.extras, day_rate, night_rate, iva_rate, irpf_rate)

        out_dir = ask_folder()
        if not out_dir:
            return

        pdf_path = os.path.join(
            out_dir,
            f"{fname_prefix}_{fmt_doc(doc_no)}_{safe_filename(client['name'])}.pdf"
        )

        try:
            generate_document_pdf(
                pdf_path=pdf_path,
                doc_type=doc_type,
                doc_no=doc_no,
                issue_date=issue_date,
                client=client,
                issuer=issuer,
                calc=calc,
                extra_header_lines=extra_header
            )
        except Exception as e:
            show_error(f"No se pudo generar el PDF: {e}")
            return

        # incrementar número si coincide
        try:
            nxt = int(get_setting(next_key))
            if doc_no == nxt:
                set_setting(next_key, str(nxt + 1))
        except:
            pass

        self.refresh_clients()
        self._sync_numbers()
        show_ok(f"PDF generado:\n{pdf_path}")

    def generate_invoice_pdf(self):
        self._common_generate("FACTURA")

    def generate_quote_pdf(self):
        self._common_generate("PRESUPUESTO")

    # ------------------------------
    # === [ZONA 16: CLIENTES TAB] ===
    def _build_clients_tab(self):
        _, body = self._card(self.tab_clients, "Gestión de clientes")

        top = ctk.CTkFrame(body, corner_radius=14)
        top.pack(fill="x", padx=12, pady=12)

        self.clients_combo = ctk.CTkComboBox(top, values=[], width=520, corner_radius=12)
        self.clients_combo.grid(row=0, column=0, padx=10, pady=10, sticky="w")

        ctk.CTkButton(top, text="Recargar", corner_radius=18, command=self.refresh_clients).grid(row=0, column=1, padx=10, pady=10)
        ctk.CTkButton(top, text="Borrar", corner_radius=18, fg_color="#b23b3b", hover_color="#8f2f2f",
                      command=self._client_delete_current).grid(row=0, column=2, padx=10, pady=10)

        form = ctk.CTkFrame(body, corner_radius=14)
        form.pack(fill="x", padx=12, pady=(0, 12))

        ctk.CTkLabel(form, text="Nombre").grid(row=0, column=0, padx=10, pady=10, sticky="w")
        self.e_c_name = ctk.CTkEntry(form, width=460, corner_radius=12)
        self.e_c_name.grid(row=0, column=1, padx=8, pady=10, sticky="w")

        ctk.CTkLabel(form, text="CIF").grid(row=1, column=0, padx=10, pady=10, sticky="w")
        self.e_c_cif = ctk.CTkEntry(form, width=200, corner_radius=12)
        self.e_c_cif.grid(row=1, column=1, padx=8, pady=10, sticky="w")

        ctk.CTkLabel(form, text="Dirección").grid(row=2, column=0, padx=10, pady=10, sticky="nw")
        self.t_c_addr = ctk.CTkTextbox(form, height=110, corner_radius=12)
        self.t_c_addr.grid(row=2, column=1, padx=8, pady=10, sticky="we")

        actions = ctk.CTkFrame(body, corner_radius=14)
        actions.pack(fill="x", padx=12, pady=(0, 12))

        ctk.CTkButton(actions, text="Cargar seleccionado", corner_radius=18, command=self._client_load_selected).pack(side="left", padx=10, pady=10)
        ctk.CTkButton(actions, text="Añadir nuevo", corner_radius=18, command=self._client_add).pack(side="left", padx=10, pady=10)
        ctk.CTkButton(actions, text="Guardar cambios", corner_radius=18, command=self._client_update).pack(side="left", padx=10, pady=10)

    def _clients_list_reload(self):
        values = [f"{cid} | {name}" for cid, name, *_ in self.clients]
        self.clients_combo.configure(values=values)
        if values:
            self.clients_combo.set(values[0])

    def _client_load_selected(self):
        if not self.clients_combo.get():
            return
        cid = int(self.clients_combo.get().split("|")[0].strip())
        row = [r for r in self.clients if r[0] == cid][0]
        self.e_c_name.delete(0, "end"); self.e_c_name.insert(0, row[1])
        self.e_c_cif.delete(0, "end"); self.e_c_cif.insert(0, row[2])
        self.t_c_addr.delete("1.0", "end"); self.t_c_addr.insert("end", row[3])

    def _client_add(self):
        name = self.e_c_name.get().strip()
        cif = self.e_c_cif.get().strip()
        addr = self.t_c_addr.get("1.0", "end").strip()
        if not name or not cif or not addr:
            show_error("Rellena Nombre, CIF y Dirección.")
            return
        add_client(name, cif, addr)
        self.refresh_clients()
        show_ok("Cliente añadido.")

    def _client_update(self):
        if not self.clients_combo.get():
            show_error("Selecciona un cliente.")
            return
        cid = int(self.clients_combo.get().split("|")[0].strip())
        name = self.e_c_name.get().strip()
        cif = self.e_c_cif.get().strip()
        addr = self.t_c_addr.get("1.0", "end").strip()
        if not name or not cif or not addr:
            show_error("Rellena Nombre, CIF y Dirección.")
            return
        update_client(cid, name, cif, addr)
        self.refresh_clients()
        show_ok("Cliente actualizado.")

    def _client_delete_current(self):
        if not self.clients_combo.get():
            return
        cid = int(self.clients_combo.get().split("|")[0].strip())
        delete_client(cid)
        self.refresh_clients()
        show_ok("Cliente borrado.")

    # ------------------------------
    # === [ZONA 17: EMISOR TAB] =====
    def _build_issuer_tab(self):
        _, body = self._card(self.tab_issuer, "Emisor / Impuestos / Logo")

        issuer = get_issuer()

        form = ctk.CTkFrame(body, corner_radius=14)
        form.pack(fill="x", padx=12, pady=12)

        def add_row(r, label, width=520):
            ctk.CTkLabel(form, text=label).grid(row=r, column=0, padx=10, pady=10, sticky="w")
            entry = ctk.CTkEntry(form, width=width, corner_radius=12)
            entry.grid(row=r, column=1, padx=8, pady=10, sticky="w")
            return entry

        self.e_i_name = add_row(0, "Nombre / Razón social")
        self.e_i_nif = add_row(1, "NIF", width=240)

        ctk.CTkLabel(form, text="Dirección").grid(row=2, column=0, padx=10, pady=10, sticky="nw")
        self.t_i_addr = ctk.CTkTextbox(form, height=120, corner_radius=12)
        self.t_i_addr.grid(row=2, column=1, padx=8, pady=10, sticky="we")

        self.e_i_pay = add_row(3, "Forma de pago (solo factura)")
        self.e_i_iban = add_row(4, "IBAN (solo factura)")

        self.e_i_iva = add_row(5, "IVA (ej: 0.21)", width=140)
        self.e_i_irpf = add_row(6, "IRPF (ej: 0.07)", width=140)

        ctk.CTkLabel(form, text="Logo (ruta)").grid(row=7, column=0, padx=10, pady=10, sticky="w")
        self.e_i_logo = ctk.CTkEntry(form, width=520, corner_radius=12)
        self.e_i_logo.grid(row=7, column=1, padx=8, pady=10, sticky="w")
        ctk.CTkButton(form, text="Elegir…", corner_radius=18, command=self._pick_logo).grid(row=7, column=2, padx=10, pady=10)

        # fill values
        self.e_i_name.insert(0, issuer["issuer_name"])
        self.e_i_nif.insert(0, issuer["issuer_nif"])
        self.t_i_addr.insert("end", issuer["issuer_address"])
        self.e_i_pay.insert(0, issuer["payment_method"])
        self.e_i_iban.insert(0, issuer["iban"])
        self.e_i_iva.insert(0, issuer["iva_rate"])
        self.e_i_irpf.insert(0, issuer["irpf_rate"])
        self.e_i_logo.insert(0, issuer["logo_path"])

        actions = ctk.CTkFrame(body, corner_radius=14)
        actions.pack(fill="x", padx=12, pady=(0, 12))

        self.btn_save_issuer = ctk.CTkButton(actions, text="Guardar Emisor", corner_radius=18, height=42, command=self._save_issuer)
        self.btn_save_issuer.pack(anchor="e", padx=12, pady=12)

    def _pick_logo(self):
        path = ask_file_image()
        if path:
            self.e_i_logo.delete(0, "end")
            self.e_i_logo.insert(0, path)

    def _save_issuer(self):
        ui_flash(self.btn_save_issuer, ms=160)
        try:
            _ = parse_decimal(self.e_i_iva.get())
            _ = parse_decimal(self.e_i_irpf.get())
        except:
            show_error("IVA/IRPF inválidos (usa 0.21, 0.07, etc.).")
            return

        set_setting("issuer_name", self.e_i_name.get().strip())
        set_setting("issuer_nif", self.e_i_nif.get().strip())
        set_setting("issuer_address", self.t_i_addr.get("1.0", "end").strip())
        set_setting("payment_method", self.e_i_pay.get().strip())
        set_setting("iban", self.e_i_iban.get().strip())
        set_setting("iva_rate", self.e_i_iva.get().strip())
        set_setting("irpf_rate", self.e_i_irpf.get().strip())
        set_setting("logo_path", self.e_i_logo.get().strip())

        show_ok("Emisor guardado.")

    # ------------------------------
    # === [ZONA 18: CALCULADORA TAB] =
    def _build_calc_tab(self):
        _, body = self._card(self.tab_calc, "Calculadora rápida (integrada)")

        calc = ctk.CTkFrame(body, corner_radius=14)
        calc.pack(fill="x", padx=12, pady=12)

        ctk.CTkLabel(calc, text="Escribe una operación (ej: 1200*0.21, (50+30)/2, etc.)").grid(row=0, column=0, padx=10, pady=10, sticky="w")
        self.e_expr = ctk.CTkEntry(calc, width=520, corner_radius=12)
        self.e_expr.grid(row=1, column=0, padx=10, pady=10, sticky="w")

        self.btn_eval = ctk.CTkButton(calc, text="Calcular", corner_radius=18, command=self._eval_calc)
        self.btn_eval.grid(row=1, column=1, padx=10, pady=10)

        self.lbl_res = ctk.CTkLabel(calc, text="Resultado: —", font=ctk.CTkFont(size=16, weight="bold"))
        self.lbl_res.grid(row=2, column=0, padx=10, pady=14, sticky="w")

        # Nota de seguridad: evaluador controlado
        note = ctk.CTkLabel(body, text="Nota: calculadora segura (sin acceso a archivos ni imports).", text_color="#9aa3af")
        note.pack(anchor="w", padx=22, pady=(0, 14))

    def _eval_calc(self):
        ui_flash(self.btn_eval)
        expr = self.e_expr.get().strip()
        if not expr:
            return
        # Evaluación segura: solo números y operadores básicos
        allowed = set("0123456789+-*/()., %")
        if any(ch not in allowed for ch in expr):
            show_error("Expresión no permitida. Usa solo números y +-*/().")
            return
        try:
            expr = expr.replace(",", ".")
            # eval sin builtins
            res = eval(expr, {"__builtins__": {}}, {})
            self.lbl_res.configure(text=f"Resultado: {res}")
        except Exception as e:
            show_error(f"No se pudo calcular: {e}")

# ------------------------------
# === [ZONA 19: STOCK / ALMACÉN] =
    def _build_stock_tab(self):
        _, body = self._card(self.tab_stock, "Control de stock avanzado")

        row = ctk.CTkFrame(body, corner_radius=14)
        row.pack(fill="x", padx=12, pady=12)

        labels = [
            ("SKU", 120, "e_stk_sku"),
            ("Nombre", 260, "e_stk_name"),
            ("Cantidad", 120, "e_stk_qty"),
            ("Stock mínimo", 140, "e_stk_min"),
            ("PVP (€)", 120, "e_stk_price"),
            ("Ubicación", 200, "e_stk_loc"),
        ]
        for idx, (text, width, attr) in enumerate(labels):
            ctk.CTkLabel(row, text=text).grid(row=0, column=idx*2, padx=8, pady=8, sticky="w")
            entry = ctk.CTkEntry(row, width=width, corner_radius=12)
            entry.grid(row=0, column=idx*2+1, padx=6, pady=8, sticky="w")
            setattr(self, attr, entry)

        actions = ctk.CTkFrame(body, corner_radius=14)
        actions.pack(fill="x", padx=12, pady=(0, 12))

        self.cb_stock = ctk.CTkComboBox(actions, values=[], width=420, corner_radius=12)
        self.cb_stock.pack(side="left", padx=10, pady=10)
        ctk.CTkButton(actions, text="Cargar", corner_radius=18, command=self._stock_load_selected).pack(side="left", padx=8, pady=10)
        ctk.CTkButton(actions, text="Añadir / Clonar", corner_radius=18, command=self._stock_add).pack(side="left", padx=8, pady=10)
        ctk.CTkButton(actions, text="Guardar", corner_radius=18, command=self._stock_update).pack(side="left", padx=8, pady=10)
        ctk.CTkButton(actions, text="Borrar", corner_radius=18, fg_color="#b23b3b", hover_color="#8f2f2f", command=self._stock_delete).pack(side="left", padx=8, pady=10)

        lists = ctk.CTkFrame(body, corner_radius=14)
        lists.pack(fill="both", expand=True, padx=12, pady=10)

        self.txt_stock = ctk.CTkTextbox(lists, corner_radius=12)
        self.txt_stock.pack(fill="both", expand=True, padx=12, pady=12)

        self.lbl_stock_alert = ctk.CTkLabel(body, text="Alertas de reposición: —", text_color="#f59e0b")
        self.lbl_stock_alert.pack(anchor="w", padx=18, pady=(0, 10))

    def _stock_reload(self):
        self.stock_rows = list_stock()
        values = [f"{sid} | {sku} | {name}" for sid, sku, name, *_ in self.stock_rows]
        self.cb_stock.configure(values=values)
        if values:
            self.cb_stock.set(values[0])

        self.txt_stock.delete("1.0", "end")
        alerts = []
        for sid, sku, name, qty, min_qty, price, loc in self.stock_rows:
            flag = " ⚠️" if qty <= min_qty else ""
            self.txt_stock.insert("end", f"- {name} ({sku}) | {qty} uds · Min {min_qty} · {d2(Decimal(price))} € | {loc or '—'}{flag}\n")
            if qty <= min_qty:
                alerts.append(f"{name} ({qty}/{min_qty})")
        self.lbl_stock_alert.configure(text="Alertas de reposición: " + (", ".join(alerts) if alerts else "—"))

    def _stock_load_selected(self):
        if not self.cb_stock.get():
            return
        sid = int(self.cb_stock.get().split("|")[0].strip())
        row = [r for r in self.stock_rows if r[0] == sid][0]
        _, sku, name, qty, min_qty, price, loc = row
        self.e_stk_sku.delete(0, "end"); self.e_stk_sku.insert(0, sku)
        self.e_stk_name.delete(0, "end"); self.e_stk_name.insert(0, name)
        self.e_stk_qty.delete(0, "end"); self.e_stk_qty.insert(0, str(qty))
        self.e_stk_min.delete(0, "end"); self.e_stk_min.insert(0, str(min_qty))
        self.e_stk_price.delete(0, "end"); self.e_stk_price.insert(0, str(price))
        self.e_stk_loc.delete(0, "end"); self.e_stk_loc.insert(0, loc or "")

    def _stock_form_values(self):
        sku = self.e_stk_sku.get().strip()
        name = self.e_stk_name.get().strip()
        qty = self.e_stk_qty.get().strip()
        min_qty = self.e_stk_min.get().strip()
        price = self.e_stk_price.get().strip()
        loc = self.e_stk_loc.get().strip()
        if not sku or not name:
            raise ValueError("Rellena SKU y Nombre.")
        qty_i = int(qty)
        min_i = int(min_qty)
        price_d = d2(parse_decimal(price))
        return sku, name, qty_i, min_i, price_d, loc

    def _stock_add(self):
        try:
            vals = self._stock_form_values()
            add_stock(*vals)
            self._stock_reload()
            show_ok("Artículo guardado.")
        except Exception as e:
            show_error(f"No se pudo guardar: {e}")

    def _stock_update(self):
        if not self.cb_stock.get():
            show_error("Selecciona un artículo.")
            return
        sid = int(self.cb_stock.get().split("|")[0].strip())
        try:
            vals = self._stock_form_values()
            update_stock(sid, *vals)
            self._stock_reload()
            show_ok("Artículo actualizado.")
        except Exception as e:
            show_error(f"No se pudo actualizar: {e}")

    def _stock_delete(self):
        if not self.cb_stock.get():
            return
        sid = int(self.cb_stock.get().split("|")[0].strip())
        delete_stock(sid)
        self._stock_reload()
        show_ok("Artículo eliminado.")

# ------------------------------
# === [ZONA 20: AGENDA / CALENDARIO] =
    def _build_agenda_tab(self):
        _, body = self._card(self.tab_agenda, "Agenda de clientes, eventos y facturación")

        form = ctk.CTkFrame(body, corner_radius=14)
        form.pack(fill="x", padx=12, pady=12)

        ctk.CTkLabel(form, text="Título").grid(row=0, column=0, padx=8, pady=8, sticky="w")
        self.e_ev_title = ctk.CTkEntry(form, width=360, corner_radius=12)
        self.e_ev_title.grid(row=0, column=1, padx=6, pady=8, sticky="w")

        ctk.CTkLabel(form, text="Fecha inicio (DD/MM/AAAA)").grid(row=1, column=0, padx=8, pady=8, sticky="w")
        self.e_ev_date_start = ctk.CTkEntry(form, width=150, corner_radius=12)
        self.e_ev_date_start.grid(row=1, column=1, padx=6, pady=8, sticky="w")
        self.e_ev_date_start.insert(0, datetime.now().strftime("%d/%m/%Y"))

        ctk.CTkLabel(form, text="Hora inicio").grid(row=1, column=2, padx=8, pady=8, sticky="w")
        self.e_ev_time_start = ctk.CTkEntry(form, width=110, corner_radius=12)
        self.e_ev_time_start.grid(row=1, column=3, padx=6, pady=8, sticky="w")
        self.e_ev_time_start.insert(0, "09:00")

        ctk.CTkLabel(form, text="Fecha fin").grid(row=2, column=0, padx=8, pady=8, sticky="w")
        self.e_ev_date_end = ctk.CTkEntry(form, width=150, corner_radius=12)
        self.e_ev_date_end.grid(row=2, column=1, padx=6, pady=8, sticky="w")
        self.e_ev_date_end.insert(0, datetime.now().strftime("%d/%m/%Y"))

        ctk.CTkLabel(form, text="Hora fin").grid(row=2, column=2, padx=8, pady=8, sticky="w")
        self.e_ev_time_end = ctk.CTkEntry(form, width=110, corner_radius=12)
        self.e_ev_time_end.grid(row=2, column=3, padx=6, pady=8, sticky="w")
        self.e_ev_time_end.insert(0, "10:00")

        ctk.CTkLabel(form, text="Tipo").grid(row=3, column=0, padx=8, pady=8, sticky="w")
        self.cb_ev_kind = ctk.CTkComboBox(form, values=["Reunión", "Entrega", "Cobro", "Instalación", "Otro"], width=160, corner_radius=12)
        self.cb_ev_kind.grid(row=3, column=1, padx=6, pady=8, sticky="w")
        self.cb_ev_kind.set("Reunión")

        ctk.CTkLabel(form, text="Notas").grid(row=4, column=0, padx=8, pady=8, sticky="nw")
        self.t_ev_notes = ctk.CTkTextbox(form, height=120, corner_radius=12)
        self.t_ev_notes.grid(row=4, column=1, columnspan=3, padx=6, pady=8, sticky="we")

        form.columnconfigure(1, weight=1)
        form.columnconfigure(3, weight=1)

        actions = ctk.CTkFrame(body, corner_radius=14)
        actions.pack(fill="x", padx=12, pady=(0, 12))

        self.cb_events = ctk.CTkComboBox(actions, values=[], width=420, corner_radius=12)
        self.cb_events.pack(side="left", padx=10, pady=10)
        ctk.CTkButton(actions, text="Cargar", corner_radius=18, command=self._agenda_load).pack(side="left", padx=8, pady=10)
        ctk.CTkButton(actions, text="Añadir", corner_radius=18, command=self._agenda_add).pack(side="left", padx=8, pady=10)
        ctk.CTkButton(actions, text="Guardar", corner_radius=18, command=self._agenda_update).pack(side="left", padx=8, pady=10)
        ctk.CTkButton(actions, text="Borrar", corner_radius=18, fg_color="#b23b3b", hover_color="#8f2f2f", command=self._agenda_delete).pack(side="left", padx=8, pady=10)

        lists = ctk.CTkFrame(body, corner_radius=14)
        lists.pack(fill="both", expand=True, padx=12, pady=10)

        self.txt_events = ctk.CTkTextbox(lists, corner_radius=12)
        self.txt_events.pack(fill="both", expand=True, padx=12, pady=12)

    def _parse_event_range(self):
        def _dt(date_s: str, time_s: str) -> datetime:
            return datetime.strptime(date_s.strip() + " " + time_s.strip(), "%d/%m/%Y %H:%M")
        start_dt = _dt(self.e_ev_date_start.get(), self.e_ev_time_start.get())
        end_dt = _dt(self.e_ev_date_end.get(), self.e_ev_time_end.get())
        if end_dt <= start_dt:
            raise ValueError("La fecha fin debe ser posterior a la inicio.")
        return start_dt, end_dt

    def _agenda_reload(self):
        self.events = list_events()
        values = [f"{eid} | {title}" for eid, title, *_ in self.events]
        self.cb_events.configure(values=values)
        if values:
            self.cb_events.set(values[0])

        self.txt_events.delete("1.0", "end")
        for eid, title, start, end, kind, notes in self.events:
            self.txt_events.insert("end", f"- {title} [{kind}] {start} → {end}\n  {notes or '—'}\n\n")

    def _agenda_load(self):
        if not self.cb_events.get():
            return
        eid = int(self.cb_events.get().split("|")[0].strip())
        ev = [r for r in self.events if r[0] == eid][0]
        _, title, start, end, kind, notes = ev
        start_dt = datetime.fromisoformat(start)
        end_dt = datetime.fromisoformat(end)
        self.e_ev_title.delete(0, "end"); self.e_ev_title.insert(0, title)
        self.e_ev_date_start.delete(0, "end"); self.e_ev_date_start.insert(0, start_dt.strftime("%d/%m/%Y"))
        self.e_ev_time_start.delete(0, "end"); self.e_ev_time_start.insert(0, start_dt.strftime("%H:%M"))
        self.e_ev_date_end.delete(0, "end"); self.e_ev_date_end.insert(0, end_dt.strftime("%d/%m/%Y"))
        self.e_ev_time_end.delete(0, "end"); self.e_ev_time_end.insert(0, end_dt.strftime("%H:%M"))
        self.cb_ev_kind.set(kind)
        self.t_ev_notes.delete("1.0", "end"); self.t_ev_notes.insert("end", notes or "")

    def _agenda_add(self):
        try:
            start_dt, end_dt = self._parse_event_range()
            add_event(
                self.e_ev_title.get().strip(),
                start_dt.isoformat(),
                end_dt.isoformat(),
                self.cb_ev_kind.get(),
                self.t_ev_notes.get("1.0", "end").strip(),
            )
            self._agenda_reload()
            show_ok("Evento añadido.")
        except Exception as e:
            show_error(f"No se pudo añadir: {e}")

    def _agenda_update(self):
        if not self.cb_events.get():
            show_error("Selecciona un evento.")
            return
        eid = int(self.cb_events.get().split("|")[0].strip())
        try:
            start_dt, end_dt = self._parse_event_range()
            update_event(
                eid,
                self.e_ev_title.get().strip(),
                start_dt.isoformat(),
                end_dt.isoformat(),
                self.cb_ev_kind.get(),
                self.t_ev_notes.get("1.0", "end").strip(),
            )
            self._agenda_reload()
            show_ok("Evento actualizado.")
        except Exception as e:
            show_error(f"No se pudo actualizar: {e}")

    def _agenda_delete(self):
        if not self.cb_events.get():
            return
        eid = int(self.cb_events.get().split("|")[0].strip())
        delete_event(eid)
        self._agenda_reload()
        show_ok("Evento eliminado.")

# ============================================================
# === [ZONA 21: MAIN] =========================================
def main():
    init_db()
    app = App()
    app.mainloop()

if __name__ == "__main__":
    main()
