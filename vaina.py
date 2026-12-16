import os
import io
import sqlite3
from datetime import datetime
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

try:
    import libsql
except ImportError:
    libsql = None

# --- CONFIGURACIÓN DE INTERFAZ Y ESTILOS MÓVIL/MINIMALISTAS ---
st.set_page_config(page_title="Punto Yali - ERP", layout="wide")

st.markdown("""
    <style>
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
    .block-container {
        padding-top: 1rem;
        padding-bottom: 2rem;
    }
    div[data-testid="stVerticalBlock"] > div[style*="border"] {
        border-radius: 12px;
        border: 1px solid rgba(128, 128, 128, 0.15);
        padding: 16px;
        background-color: rgba(255, 255, 255, 0.015);
        box-shadow: 0 4px 12px rgba(0, 0, 0, 0.03);
    }
    .stButton button {
        border-radius: 8px;
        font-weight: 600;
        width: 100%;
        height: 3rem;
        transition: all 0.2s ease-in-out;
    }
    div[data-testid="stMetric"] {
        background-color: rgba(128, 128, 128, 0.03);
        padding: 12px;
        border-radius: 10px;
        border: 1px solid rgba(128, 128, 128, 0.1);
    }
    </style>
""", unsafe_allow_html=True)

# --- CONEXIÓN A BASE DE DATOS (CON CACHÉ DE CONFIGURACIÓN REMOTA) ---
@st.cache_resource
def _obtener_config_db():
    turso_url = None
    turso_token = ""
    if libsql is not None:
        try:
            if "TURSO_URL" in st.secrets:
                turso_url = st.secrets["TURSO_URL"]
                turso_token = st.secrets.get("TURSO_TOKEN", "")
        except Exception:
            pass
        if not turso_url and os.getenv("TURSO_URL"):
            turso_url = os.getenv("TURSO_URL")
            turso_token = os.getenv("TURSO_TOKEN", "")
    return bool(turso_url), turso_url, turso_token

def conectar_db():
    usar_turso, turso_url, turso_token = _obtener_config_db()
    if usar_turso:
        return libsql.connect(database=turso_url, auth_token=turso_token)
    conn = sqlite3.connect('sistema_negocio.db', timeout=10, check_same_thread=False)
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
    except Exception:
        pass
    return conn

def consultar_df(query, params=()):
    conn = conectar_db()
    try:
        cursor = conn.cursor()
        cursor.execute(query, params)
        rows = cursor.fetchall()
        cols = [desc[0] for desc in cursor.description] if cursor.description else []
        return pd.DataFrame(rows, columns=cols)
    finally:
        conn.close()

def limpiar_caches():
    cargar_productos.clear()
    cargar_categorias.clear()
    cargar_deudas_activas.clear()
    cargar_cierres.clear()

def _pdf_escape(texto):
    s = str(texto or "")
    s = s.encode("cp1252", errors="replace").decode("cp1252")
    s = s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return s

def _char_width_aprox(ch, font_size):
    if ch in "ilI1.,:;'|! ":
        return font_size * 0.28
    if ch in "mwMW@%":
        return font_size * 0.78
    if ch.isupper():
        return font_size * 0.62
    return font_size * 0.50

def _truncar_texto_pdf(texto, max_width, font_size):
    s = str(texto or "").strip()
    ancho = 0.0
    res = []
    for ch in s:
        w = _char_width_aprox(ch, font_size)
        if ancho + w > max_width - (font_size * 1.2):
            return "".join(res).rstrip() + "..."
        res.append(ch)
        ancho += w
    return "".join(res)

def generar_pdf_inventario_precios(df_items, tasa):
    # A4: 595 x 842 pt
    W, H = 595.0, 842.0
    margin_x = 40.0
    top_y = H - 45.0
    bottom_y = 48.0
    row_h = 20.0
    header_h = 24.0

    col_prod_x = margin_x + 6.0
    col_prod_max_w = 315.0
    col_usd_right = 445.0
    col_bs_right = W - margin_x - 6.0

    fecha_hoy = datetime.now().strftime("%d/%m/%Y %I:%M %p")
    total_articulos = len(df_items)

    filas = []
    for _, r in df_items.iterrows():
        nombre = str(r.get("nombre", "") or "").strip()
        precio_usd = float(r.get("precio_venta", 0.0) or 0.0)
        es_pes = int(r.get("es_pesado", 0) or 0) == 1
        sufijo = "/Kg" if es_pes else ""
        precio_bs = precio_usd * float(tasa or 0.0)
        filas.append((
            nombre,
            f"${precio_usd:,.2f}{sufijo}",
            f"{precio_bs:,.2f} Bs.{sufijo}"
        ))

    paginas_cmds = []

    def iniciar_pagina(es_primera):
        c = []
        y = top_y
        if es_primera:
            c.append("0.11 0.16 0.24 rg")
            c.append(f"BT /F2 16 Tf {margin_x:.1f} {y:.1f} Td ({_pdf_escape('PUNTO YALI - LISTA DE PRECIOS')}) Tj ET")
            y -= 18.0
            c.append("0.38 0.42 0.48 rg")
            sub = f"Fecha: {fecha_hoy}   |   Tasa: {tasa:,.2f} Bs./$   |   Total articulos: {total_articulos}"
            c.append(f"BT /F1 9.5 Tf {margin_x:.1f} {y:.1f} Td ({_pdf_escape(sub)}) Tj ET")
            y -= 18.0
        else:
            c.append("0.38 0.42 0.48 rg")
            c.append(f"BT /F2 10 Tf {margin_x:.1f} {y:.1f} Td ({_pdf_escape('PUNTO YALI - LISTA DE PRECIOS (Continuacion)')}) Tj ET")
            y -= 16.0

        c.append("0.15 0.22 0.33 rg")
        c.append(f"{margin_x:.1f} {y - header_h + 6:.1f} {W - 2*margin_x:.1f} {header_h:.1f} re f")
        c.append("1 1 1 rg")
        ty = y - 11.0
        c.append(f"BT /F2 9.5 Tf {col_prod_x:.1f} {ty:.1f} Td ({_pdf_escape('PRODUCTO')}) Tj ET")
        h_usd = "PRECIO ($)"
        w_usd = sum(_char_width_aprox(ch, 9.5) for ch in h_usd)
        c.append(f"BT /F2 9.5 Tf {col_usd_right - w_usd:.1f} {ty:.1f} Td ({_pdf_escape(h_usd)}) Tj ET")
        h_bs = "PRECIO (Bs.)"
        w_bs = sum(_char_width_aprox(ch, 9.5) for ch in h_bs)
        c.append(f"BT /F2 9.5 Tf {col_bs_right - w_bs:.1f} {ty:.1f} Td ({_pdf_escape(h_bs)}) Tj ET")

        return c, y - header_h + 6.0

    def cerrar_pagina(c, p_num):
        c.append("0.45 0.48 0.52 rg")
        pie = f"Pagina {p_num}"
        c.append(f"BT /F1 8.5 Tf {W - margin_x - 45.0:.1f} 26.0 Td ({_pdf_escape(pie)}) Tj ET")
        paginas_cmds.append("\n".join(c))

    page_num = 1
    cmds, cur_y = iniciar_pagina(True)

    if not filas:
        cmds.append("0.2 0.2 0.2 rg")
        cmds.append(f"BT /F1 10 Tf {col_prod_x:.1f} {cur_y - 18.0:.1f} Td ({_pdf_escape('No hay productos registrados en el inventario.')}) Tj ET")
    else:
        for idx, (nom, p_usd_txt, p_bs_txt) in enumerate(filas):
            if cur_y - row_h < bottom_y:
                cerrar_pagina(cmds, page_num)
                page_num += 1
                cmds, cur_y = iniciar_pagina(False)

            if idx % 2 == 1:
                cmds.append("0.96 0.97 0.98 rg")
                cmds.append(f"{margin_x:.1f} {cur_y - row_h:.1f} {W - 2*margin_x:.1f} {row_h:.1f} re f")

            cmds.append("0.88 0.90 0.92 RG 0.4 w")
            cmds.append(f"{margin_x:.1f} {cur_y - row_h:.1f} m {W - margin_x:.1f} {cur_y - row_h:.1f} l S")

            ty = cur_y - 14.0
            nom_fit = _truncar_texto_pdf(nom, col_prod_max_w, 9.5)
            cmds.append("0.10 0.12 0.15 rg")
            cmds.append(f"BT /F1 9.5 Tf {col_prod_x:.1f} {ty:.1f} Td ({_pdf_escape(nom_fit)}) Tj ET")

            w_u = sum(_char_width_aprox(ch, 9.5) for ch in p_usd_txt)
            cmds.append("0.08 0.35 0.18 rg")
            cmds.append(f"BT /F2 9.5 Tf {col_usd_right - w_u:.1f} {ty:.1f} Td ({_pdf_escape(p_usd_txt)}) Tj ET")

            w_b = sum(_char_width_aprox(ch, 9.5) for ch in p_bs_txt)
            cmds.append("0.20 0.24 0.30 rg")
            cmds.append(f"BT /F1 9.5 Tf {col_bs_right - w_b:.1f} {ty:.1f} Td ({_pdf_escape(p_bs_txt)}) Tj ET")

            cur_y -= row_h

    cerrar_pagina(cmds, page_num)

    objects = []
    num_pages = len(paginas_cmds)
    page_obj_ids = [5 + i * 2 for i in range(num_pages)]
    kids_str = " ".join(f"{pid} 0 R" for pid in page_obj_ids)

    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [ {kids_str} ] /Count {num_pages} >>".encode("ascii"))
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")

    for i, stream_txt in enumerate(paginas_cmds):
        c_id = 5 + i * 2 + 1
        stream_bytes = stream_txt.encode("cp1252", errors="replace")
        page_dict = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {int(W)} {int(H)}] "
            f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
            f"/Contents {c_id} 0 R >>"
        ).encode("ascii")
        content_obj = (
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )
        objects.append(page_dict)
        objects.append(content_obj)

    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for idx, obj_bytes in enumerate(objects, start=1):
        offsets.append(buf.tell())
        buf.write(f"{idx} 0 obj\n".encode("ascii"))
        buf.write(obj_bytes)
        buf.write(b"\nendobj\n")

    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))

    trailer = (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF"
    ).encode("ascii")
    buf.write(trailer)
    return buf.getvalue()

def parse_float(val, default=0.0):
    if val is None:
        return default
    if isinstance(val, (int, float)):
        return float(val)
    try:
        return float(str(val).strip().replace(',', '.'))
    except ValueError:
        return default

# --- INICIALIZACIÓN Y MIGRACIÓN ÚNICA POR INSTANCIA DEL SERVIDOR ---
@st.cache_resource
def preparar_base_de_datos():
    conn = conectar_db()
    try:
        cursor = conn.cursor()
        cursor.executescript('''
            CREATE TABLE IF NOT EXISTS cierres_diarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT, 
                fecha TEXT, 
                ganancia_neta REAL,
                efectivo_usd REAL,
                efectivo_bs REAL,
                punto_neto REAL,
                pago_movil_transferencia REAL,
                balance_total_usd REAL
            );
            CREATE TABLE IF NOT EXISTS productos (
                id INTEGER PRIMARY KEY AUTOINCREMENT, 
                nombre TEXT UNIQUE, 
                categoria TEXT, 
                precio_venta REAL, 
                costo_insumo REAL, 
                porcentaje_ganancia REAL DEFAULT 0,
                aplica_iva INTEGER DEFAULT 0,
                stock REAL
            );
            CREATE TABLE IF NOT EXISTS ventas_maestro (
                id INTEGER PRIMARY KEY AUTOINCREMENT, 
                fecha TEXT, 
                subtotal REAL, 
                impuesto REAL, 
                total REAL, 
                metodo_pago TEXT, 
                cliente TEXT,
                monto_efectivo_usd REAL DEFAULT 0,
                monto_efectivo_bs REAL DEFAULT 0,
                monto_pago_movil REAL DEFAULT 0,
                monto_punto REAL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS ventas_detalle (
                id INTEGER PRIMARY KEY AUTOINCREMENT, 
                venta_id INTEGER, 
                producto_id INTEGER, 
                cantidad REAL, 
                precio_unitario REAL,
                unidades_stock REAL DEFAULT 1,
                FOREIGN KEY(venta_id) REFERENCES ventas_maestro(id), 
                FOREIGN KEY(producto_id) REFERENCES productos(id)
            );
            CREATE TABLE IF NOT EXISTS egresos_maestro (
                id INTEGER PRIMARY KEY AUTOINCREMENT, 
                fecha TEXT, 
                proveedor TEXT, 
                tipo_gasto TEXT, 
                subtotal REAL, 
                porcentaje_impuesto REAL, 
                monto_impuesto REAL, 
                total REAL,
                origen_fondo TEXT DEFAULT 'Banco Bs.',
                monto_efectivo_usd REAL DEFAULT 0,
                monto_efectivo_bs REAL DEFAULT 0,
                monto_bancos_bs REAL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS egresos_detalle (
                id INTEGER PRIMARY KEY AUTOINCREMENT, 
                egreso_id INTEGER, 
                producto_id INTEGER, 
                cantidad INTEGER, 
                costo_unitario REAL, 
                FOREIGN KEY(egreso_id) REFERENCES egresos_maestro(id), 
                FOREIGN KEY(producto_id) REFERENCES productos(id)
            );
            CREATE TABLE IF NOT EXISTS deudas (
                id INTEGER PRIMARY KEY AUTOINCREMENT, 
                cliente TEXT, 
                monto_total REAL, 
                saldo_pendiente REAL, 
                fecha_origen TEXT, 
                ultima_actualizacion TEXT,
                detalles TEXT DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS prestamos_personales (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha TEXT,
                persona TEXT,
                monto REAL,
                concepto TEXT,
                estado TEXT DEFAULT 'Pendiente'
            );
            CREATE TABLE IF NOT EXISTS historial_inventario (
                id INTEGER PRIMARY KEY AUTOINCREMENT, 
                producto_id INTEGER, 
                producto_nombre TEXT, 
                fecha TEXT, 
                stock_anterior REAL, 
                stock_nuevo REAL, 
                motivo TEXT
            );
            CREATE TABLE IF NOT EXISTS movimientos_capital (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fecha TEXT,
                tipo TEXT,
                efectivo_usd REAL DEFAULT 0,
                efectivo_bs REAL DEFAULT 0,
                bancos_bs REAL DEFAULT 0,
                concepto TEXT
            );
            CREATE TABLE IF NOT EXISTS categorias (id INTEGER PRIMARY KEY AUTOINCREMENT, nombre TEXT UNIQUE);
            CREATE TABLE IF NOT EXISTS notas_generales (id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT, nota TEXT);
            CREATE TABLE IF NOT EXISTS configuracion (clave TEXT PRIMARY KEY, valor TEXT);
            CREATE INDEX IF NOT EXISTS idx_ventas_fecha ON ventas_maestro(fecha);
            CREATE INDEX IF NOT EXISTS idx_ventas_cliente ON ventas_maestro(cliente);
            CREATE INDEX IF NOT EXISTS idx_egresos_fecha ON egresos_maestro(fecha);
            CREATE INDEX IF NOT EXISTS idx_detalle_venta ON ventas_detalle(venta_id);
            CREATE INDEX IF NOT EXISTS idx_deudas_saldo ON deudas(saldo_pendiente);
        ''')

        cursor.execute("SELECT COUNT(*) FROM configuracion WHERE clave = 'tasa_dolar'")
        if cursor.fetchone()[0] == 0:
            cursor.execute("INSERT INTO configuracion (clave, valor) VALUES ('tasa_dolar', '880.0')")

        cursor.execute("SELECT COUNT(*) FROM categorias")
        if cursor.fetchone()[0] == 0:
            cats_iniciales = ["Papelería", "Cigarrillos", "Heladería", "Charcutería / Quesos", "Impresiones y Diseño", "Otros"]
            for c in cats_iniciales:
                cursor.execute("INSERT OR IGNORE INTO categorias (nombre) VALUES (?)", (c,))

        columnas_a_verificar = [
            ("ventas_maestro", "metodo_pago", "TEXT"),
            ("ventas_maestro", "cliente", "TEXT"),
            ("ventas_maestro", "monto_efectivo_usd", "REAL DEFAULT 0"),
            ("ventas_maestro", "monto_efectivo_bs", "REAL DEFAULT 0"),
            ("ventas_maestro", "monto_pago_movil", "REAL DEFAULT 0"),
            ("ventas_maestro", "monto_punto", "REAL DEFAULT 0"),
            ("productos", "unidades_por_caja", "REAL DEFAULT 1"),
            ("productos", "es_cigarrillo", "INTEGER DEFAULT 0"),
            ("productos", "es_pesado", "INTEGER DEFAULT 0"),
            ("productos", "porcentaje_ganancia", "REAL DEFAULT 0"),
            ("productos", "aplica_iva", "INTEGER DEFAULT 0"),
            ("productos", "observaciones", "TEXT DEFAULT ''"),
            ("deudas", "detalles", "TEXT DEFAULT ''"),
            ("ventas_detalle", "unidades_stock", "REAL DEFAULT 1"),
            ("movimientos_capital", "efectivo_usd", "REAL DEFAULT 0"),
            ("movimientos_capital", "efectivo_bs", "REAL DEFAULT 0"),
            ("movimientos_capital", "bancos_bs", "REAL DEFAULT 0"),
            ("egresos_maestro", "origen_fondo", "TEXT DEFAULT 'Banco Bs.'"),
            ("egresos_maestro", "monto_efectivo_usd", "REAL DEFAULT 0"),
            ("egresos_maestro", "monto_efectivo_bs", "REAL DEFAULT 0"),
            ("egresos_maestro", "monto_bancos_bs", "REAL DEFAULT 0")
        ]
        for tabla, columna, tipo in columnas_a_verificar:
            try:
                cursor.execute(f"ALTER TABLE {tabla} ADD COLUMN {columna} {tipo}")
            except Exception:
                pass

        conn.commit()
    finally:
        conn.close()
    return True

# --- CONSULTAS CACHEADAS PARA VELOCIDAD EN STREAMLIT CLOUD ---
@st.cache_data(ttl=300)
def obtener_tasa_actual():
    conn = conectar_db()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT valor FROM configuracion WHERE clave = 'tasa_dolar'")
        resultado = cursor.fetchone()
        return float(resultado[0]) if resultado else 880.0
    finally:
        conn.close()

def guardar_tasa_actual(nueva_tasa):
    conn = conectar_db()
    try:
        cursor = conn.cursor()
        cursor.execute("INSERT OR REPLACE INTO configuracion (clave, valor) VALUES ('tasa_dolar', ?)", (str(nueva_tasa),))
        conn.commit()
    finally:
        conn.close()
    obtener_tasa_actual.clear()

@st.cache_data(ttl=120)
def cargar_productos():
    return consultar_df("SELECT * FROM productos ORDER BY nombre ASC")

@st.cache_data(ttl=300)
def cargar_categorias():
    df = consultar_df("SELECT nombre FROM categorias ORDER BY nombre ASC")
    return df['nombre'].tolist() if not df.empty else []

@st.cache_data(ttl=60)
def cargar_deudas_activas():
    return consultar_df("SELECT id, cliente, monto_total, saldo_pendiente, fecha_origen FROM deudas WHERE saldo_pendiente >= 0.01 ORDER BY cliente ASC")

@st.cache_data(ttl=120)
def cargar_cierres():
    return consultar_df("SELECT fecha as 'Fecha', ganancia_neta as 'Ganancia ($)', balance_total_usd as 'Balance ($)' FROM cierres_diarios ORDER BY id DESC")

preparar_base_de_datos()

if 'carrito' not in st.session_state:
    st.session_state.carrito = []

# =========================================================================
# --- ENCABEZADO SUPERIOR MÓVIL ---
# =========================================================================
st.markdown("### 🏛️ Punto Yali - ERP")

col_tasa_m, col_mod_m = st.columns([1, 2])
with col_tasa_m:
    tasa_guardada = obtener_tasa_actual()
    tasa_dolar = st.number_input("Tasa ($ / Bs.)", min_value=1.0, value=tasa_guardada, step=0.10, format="%.2f")
    if tasa_dolar != tasa_guardada:
        guardar_tasa_actual(tasa_dolar)

with col_mod_m:
    modulos_lista = [
        "🛒 Registrar Venta (Punto de Venta)", 
        "📦 Inventario y Productos", 
        "📊 Dashboard / Cierre Caja", 
        "💰 Finanzas, Gastos y Capital",
        "👥 Control de Deudores (Fiados)",
        "🛠️ Mantenimiento de Sistema",
        "📜 Historial de Cierres"  
    ]
    modulo = st.selectbox("📌 ¿Qué deseas hacer?", modulos_lista, label_visibility="visible")

st.markdown("---")

# ==========================================
# MÓDULO: PUNTO DE VENTA (POS)
# ==========================================
if modulo == "🛒 Registrar Venta (Punto de Venta)":
    st.title("🛒 Punto de Venta (POS)")
    st.caption("Facturación rápida tipo caja registradora.")
    
    # Script ligero para que al escribir en el buscador y presionar Tab/Enter se seleccione la opción resaltada
    components.html("""
        <script>
        (function() {
            const doc = window.parent.document;
            if (doc._posTabHookInstalled) return;
            doc._posTabHookInstalled = true;
            doc.addEventListener('keydown', function(e) {
                if (e.key === 'Tab' && !e.shiftKey) {
                    const active = doc.activeElement;
                    if (active && active.getAttribute('role') === 'combobox') {
                        const listbox = doc.querySelector('[role="listbox"]');
                        if (listbox) {
                            const highlighted = listbox.querySelector('[aria-selected="true"]') || listbox.querySelector('[role="option"]');
                            if (highlighted) {
                                e.preventDefault();
                                e.stopPropagation();
                                highlighted.click();
                            }
                        }
                    }
                }
            }, true);
        })();
        </script>
    """, height=0, width=0)
    
    df_prod = cargar_productos()
    
    if df_prod.empty:
        st.warning("El inventario está vacío.")
    else:
        with st.container(border=True):
            prod_nombre = st.selectbox(
                "🔎 Buscar / Seleccionar Producto (Escribe, Tab/Enter para elegir)",
                df_prod['nombre'].tolist(),
                key="pos_buscador_prod"
            )
            info_p = df_prod[df_prod['nombre'] == prod_nombre].iloc[0]
            p_id_sel = int(info_p['id'])
            stock_actual = float(info_p['stock'] or 0.0)
            es_cigarrillo = int(info_p['es_cigarrillo'] or 0)
            es_pesado = int(info_p.get('es_pesado', 0) or 0)
            u_caja = float(info_p['unidades_por_caja'] or 1.0)
            precio_defecto_usd = float(info_p['precio_venta'] or 0.0)
            
            # --- PRODUCTOS POR PESO (KILEADOS CON PRECIO/KG EDITABLE) ---
            if es_pesado == 1 or prod_nombre.strip().upper() in ["QUESO SEMIDURO", "QUESO DURO"]:
                precio_kg_bs_base = round(precio_defecto_usd * tasa_dolar, 2)
                st.caption(f"⚖️ Stock: **{stock_actual:.3f} Kg** | Lista: **${precio_defecto_usd:.2f}/Kg** ({precio_kg_bs_base:,.2f} Bs./Kg)")
                
                c_p1, c_p2, c_p3 = st.columns([1.1, 1.1, 1.2])
                with c_p1:
                    gramos_vender = st.number_input("⚖️ Gramos (g)", min_value=1, value=250, step=50, key=f"gramos_{p_id_sel}")
                with c_p2:
                    precio_kg_bs_manual = st.number_input(
                        "🏷️ Precio/Kg (Bs.)",
                        min_value=0.0,
                        value=float(precio_kg_bs_base),
                        step=1.0,
                        format="%.2f",
                        key=f"pkg_bs_{p_id_sel}"
                    )
                
                kilos_vender = gramos_vender / 1000.0
                precio_kg_usd_efectivo = precio_kg_bs_manual / tasa_dolar if tasa_dolar > 0 else 0.0
                subtotal_bs_peso = round(kilos_vender * precio_kg_bs_manual, 2)
                subtotal_usd_peso = subtotal_bs_peso / tasa_dolar if tasa_dolar > 0 else 0.0
                
                with c_p3:
                    st.metric("Total Ítem", f"${subtotal_usd_peso:.2f}", f"{subtotal_bs_peso:,.2f} Bs.")
                
                if st.button("➕ Agregar al Carrito", type="primary", key=f"add_peso_{p_id_sel}"):
                    st.session_state.carrito.append({
                        'id': p_id_sel,
                        'nombre': f"{prod_nombre} ({gramos_vender}g)",
                        'unidades_stock': kilos_vender,
                        'cantidad_pantalla': kilos_vender,
                        'precio_u': precio_kg_usd_efectivo,
                        'subtotal': subtotal_usd_peso,
                        'es_pesado': True
                    })
                    st.rerun()
            
            # --- PRODUCTOS NORMALES Y DETALLADOS ---
            else:
                if es_cigarrillo == 1:
                    opcion_empaque = st.radio("Empaque", ["Unidad/Suelto", "Caja Cerrada"], horizontal=True, key=f"emp_{p_id_sel}")
                    precio_ref_actual = (precio_defecto_usd / u_caja) if (opcion_empaque == "Unidad/Suelto" and u_caja > 0) else precio_defecto_usd
                else:
                    opcion_empaque = "Normal"
                    precio_ref_actual = precio_defecto_usd

                c_n1, c_n2, c_n3 = st.columns([1.0, 1.2, 1.1])
                with c_n1:
                    cant_vender = st.number_input("Cantidad", min_value=1, value=1, step=1, key=f"cant_pos_{p_id_sel}")
                with c_n2:
                    precio_bs_input = st.number_input(
                        "Precio Unit. (Bs.)",
                        min_value=0.0,
                        value=float(round(precio_ref_actual * tasa_dolar, 2)),
                        step=0.50,
                        format="%.2f",
                        key=f"pu_bs_{p_id_sel}_{opcion_empaque}"
                    )
                    precio_u_final = precio_bs_input / tasa_dolar if tasa_dolar > 0 else 0.0
                with c_n3:
                    sub_prev_usd = cant_vender * precio_u_final
                    sub_prev_bs = cant_vender * precio_bs_input
                    st.metric("Subtotal", f"${sub_prev_usd:.2f}", f"{sub_prev_bs:,.2f} Bs.")
                
                st.caption(f"📦 Stock disponible: **{stock_actual:.1f} U** | Ref. Lista: **${precio_ref_actual:.2f}** ({precio_ref_actual * tasa_dolar:,.2f} Bs.)")
                
                if st.button("➕ Agregar al Carrito", type="primary", key=f"add_norm_{p_id_sel}"):
                    if es_cigarrillo == 1 and opcion_empaque == "Unidad/Suelto":
                        factor_stock = 1.0
                        nombre_carrito = f"{prod_nombre} (Suelto)"
                    elif es_cigarrillo == 1 and opcion_empaque == "Caja Cerrada":
                        factor_stock = u_caja
                        nombre_carrito = prod_nombre
                    else:
                        factor_stock = 1.0
                        nombre_carrito = prod_nombre
                        
                    st.session_state.carrito.append({
                        'id': p_id_sel, 
                        'nombre': nombre_carrito, 
                        'unidades_stock': cant_vender * factor_stock,
                        'cantidad_pantalla': cant_vender, 
                        'precio_u': precio_u_final, 
                        'subtotal': cant_vender * precio_u_final,
                        'es_pesado': False
                    })
                    st.rerun()

        # ==============================================================
        # --- CARRITO COMPACTO TIPO PSKLOUD (LÍNEAS JUNTAS Y EDITABLES) ---
        # ==============================================================
        if st.session_state.carrito:
            st.markdown("#### 🧾 Detalle de Factura (Carrito)")
            
            with st.container(border=True):
                # Cabecera compacta tipo tabla POS
                h1, h2, h3, h4, h5 = st.columns([3.0, 1.3, 1.3, 1.6, 0.6])
                h1.caption("**PRODUCTO**")
                h2.caption("**CANT / GR**")
                h3.caption("**UNIT ($/Bs)**")
                h4.caption("**TOTAL ($/Bs)**")
                h5.caption("**✖**")
                
                carrito_actualizado = []
                for i, item in enumerate(st.session_state.carrito):
                    c1, c2, c3, c4, c5 = st.columns([3.0, 1.3, 1.3, 1.6, 0.6], vertical_alignment="center")
                    p_u_usd = item['precio_u']
                    p_u_bs = p_u_usd * tasa_dolar
                    es_item_pesado = item.get('es_pesado', False)
                    
                    with c1:
                        st.markdown(f"**{item['nombre']}**")
                    with c2:
                        if es_item_pesado:
                            nuevo_peso_g = st.number_input(
                                "g", min_value=1,
                                value=int(round(item['cantidad_pantalla'] * 1000)),
                                step=25, key=f"peso_item_{i}", label_visibility="collapsed"
                            )
                            nueva_cant = nuevo_peso_g / 1000.0
                        else:
                            nueva_cant = st.number_input(
                                "cant", min_value=1,
                                value=int(item['cantidad_pantalla']),
                                step=1, key=f"cant_item_{i}", label_visibility="collapsed"
                            )
                    
                    sub_usd = nueva_cant * p_u_usd
                    sub_bs = sub_usd * tasa_dolar
                    
                    with c3:
                        if es_item_pesado:
                            st.markdown(f"${p_u_usd:.2f}/Kg<br><span style='font-size:0.8em;color:gray;'>{p_u_bs:,.2f} Bs</span>", unsafe_allow_html=True)
                        else:
                            st.markdown(f"${p_u_usd:.2f}<br><span style='font-size:0.8em;color:gray;'>{p_u_bs:,.2f} Bs</span>", unsafe_allow_html=True)
                    with c4:
                        st.markdown(f"**${sub_usd:.2f}**<br><span style='font-size:0.85em;color:#2e7d32;font-weight:600;'>{sub_bs:,.2f} Bs.</span>", unsafe_allow_html=True)
                    with c5:
                        eliminar = st.button("🗑️", key=f"del_item_{i}", help="Quitar línea")
                    
                    if not eliminar:
                        factor_unitario = item['unidades_stock'] / item['cantidad_pantalla'] if item['cantidad_pantalla'] > 0 else 1.0
                        item_modificado = item.copy()
                        item_modificado['cantidad_pantalla'] = nueva_cant
                        item_modificado['unidades_stock'] = nueva_cant * factor_unitario
                        item_modificado['subtotal'] = sub_usd
                        if es_item_pesado:
                            nombre_base = item['nombre'].split(" (")[0]
                            item_modificado['nombre'] = f"{nombre_base} ({int(round(nueva_cant * 1000))}g)"
                        carrito_actualizado.append(item_modificado)
            
            st.session_state.carrito = carrito_actualizado
            
            if st.session_state.carrito:
                total_usd = sum(item['subtotal'] for item in st.session_state.carrito)
                total_bs = total_usd * tasa_dolar
                
                col_usd, col_bs = st.columns(2)
                col_usd.metric("💵 TOTAL DÓLARES", f"${total_usd:.2f}")
                col_bs.metric("🇻🇪 TOTAL BOLÍVARES", f"{total_bs:,.2f} Bs.")
                
                with st.container(border=True):
                    st.subheader("💳 Cierre Financiero")
                    pago_mixto = st.checkbox("🔀 Pago fraccionado / mixto")
                    
                    if not pago_mixto:
                        metodo_pago = st.selectbox("Método de Pago", ["Efectivo (Divisa/USD)", "Efectivo (Bolívares)", "Pago Móvil / Transferencia", "Punto de Venta (Tarjeta)", "Fiado (Crédito)", "Consumo Interno"])
                        
                        if metodo_pago == "Fiado (Crédito)":
                            df_deudores_activos = cargar_deudas_activas()
                            lista_deudores_activos = df_deudores_activos['cliente'].unique().tolist() if not df_deudores_activos.empty else []
                            
                            opciones_deudor = ["-- Seleccionar deudor --", "➕ Registrar Nuevo Deudor"] + lista_deudores_activos
                            sel_deudor_pos = st.selectbox("Seleccionar Deudor", opciones_deudor)
                            
                            if sel_deudor_pos == "➕ Registrar Nuevo Deudor":
                                cliente_name = st.text_input("Nombre del nuevo deudor:")
                            elif sel_deudor_pos == "-- Seleccionar deudor --":
                                cliente_name = ""
                            else:
                                cliente_name = sel_deudor_pos
                        elif metodo_pago == "Punto de Venta (Tarjeta)":
                            cliente_name = st.text_input("Cliente / Referencia")
                        else:
                            cliente_name = ""
                        
                        m_ef_usd = total_usd if metodo_pago == "Efectivo (Divisa/USD)" else 0.0
                        m_ef_bs = total_bs if metodo_pago == "Efectivo (Bolívares)" else 0.0
                        m_pm = total_bs if metodo_pago == "Pago Móvil / Transferencia" else 0.0
                        m_ptv = total_bs * 0.98 if metodo_pago == "Punto de Venta (Tarjeta)" else 0.0
                        
                        if metodo_pago == "Efectivo (Divisa/USD)":
                            monto_recibido_usd = st.number_input("💵 Recibido en Efectivo USD ($)", min_value=float(round(total_usd, 2)), value=float(round(total_usd, 2)))
                            vuelto_usd = round(monto_recibido_usd - total_usd, 2)
                            vuelto_bs = round(vuelto_usd * tasa_dolar, 2)
                            st.info(f"💵 **VUELTO:** ${vuelto_usd:.2f} *({vuelto_bs:.2f} Bs.)*")
                            
                        elif metodo_pago == "Efectivo (Bolívares)":
                            monto_recibido_bs = st.number_input("💵 Recibido en Efectivo Bs.", min_value=float(round(total_bs, 2)), value=float(round(total_bs, 2)))
                            vuelto_bs = round(monto_recibido_bs - total_bs, 2)
                            vuelto_usd = round(vuelto_bs / tasa_dolar, 2) if tasa_dolar > 0 else 0.0
                            st.info(f"💵 **VUELTO:** {vuelto_bs:.2f} Bs. *(${vuelto_usd:.2f})*")

                        monto_ingreso_caja = total_usd if metodo_pago != "Punto de Venta (Tarjeta)" else total_usd * 0.98
                        if metodo_pago in ["Consumo Interno", "Fiado (Crédito)"]:
                            monto_ingreso_caja = 0.0
                            m_ef_usd = m_ef_bs = m_pm = m_ptv = 0.0
                            
                        metodo_final_str = metodo_pago
                        bloquear_registro = False
                        
                        if metodo_pago == "Fiado (Crédito)" and not cliente_name:
                            st.warning("⚠️ Debes seleccionar o registrar un deudor.")
                            bloquear_registro = True
                        
                    else:
                        p_ef_usd = st.number_input("Efectivo USD ($)", min_value=0.0, value=0.0, key="mix_ef_usd")
                        p_ef_bs = st.number_input("Efectivo Bs.", min_value=0.0, value=0.0, key="mix_ef_bs")
                        p_pm = st.number_input("Pago Móvil", min_value=0.0, value=0.0, key="mix_pm")
                        p_ptv_bruto = st.number_input("Punto Venta", min_value=0.0, value=0.0, key="mix_ptv")
                        
                        p_ptv_neto = p_ptv_bruto * 0.98
                        suma_parcial_usd = p_ef_usd + (p_ef_bs / tasa_dolar if tasa_dolar > 0 else 0) + (p_pm / tasa_dolar if tasa_dolar > 0 else 0) + (p_ptv_neto / tasa_dolar if tasa_dolar > 0 else 0)
                        diferencia = round(suma_parcial_usd - total_usd, 2)
                        
                        if diferencia < -0.01:
                            st.warning(f"⚠️ Faltan por distribuir **${abs(diferencia):.2f}**")
                            bloquear_registro = True
                        elif diferencia > 0.01:
                            st.success(f"✅ VUELTO: ${diferencia:.2f}")
                            bloquear_registro = False
                        else:
                            st.success("✅ ¡Montos exactos!")
                            bloquear_registro = False
                            
                        cliente_name = ""
                        m_ef_usd = p_ef_usd
                        m_ef_bs = p_ef_bs
                        m_pm = p_pm
                        m_ptv = p_ptv_neto
                        monto_ingreso_caja = total_usd if total_usd > 0 else 0.0
                        metodo_final_str = "Pago Mixto"

                    col_acc1, col_acc2 = st.columns([1, 2])
                    with col_acc1:
                        if st.button("🗑️ Vaciar"):
                            st.session_state.carrito = []
                            st.rerun()
                    with col_acc2:
                        if st.button("✅ Registrar Venta", type="primary", disabled=bloquear_registro):
                            conn = conectar_db()
                            try:
                                cursor = conn.cursor()
                                ahora_exacto = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                                
                                cursor.execute("""INSERT INTO ventas_maestro 
                                    (fecha, subtotal, impuesto, total, metodo_pago, cliente, monto_efectivo_usd, monto_efectivo_bs, monto_pago_movil, monto_punto) 
                                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                    (ahora_exacto, total_usd, 0.0, monto_ingreso_caja, metodo_final_str, cliente_name, m_ef_usd, m_ef_bs, m_pm, m_ptv))
                                venta_id = cursor.lastrowid
                                
                                detalles_compra = ", ".join([
                                    f"{item['nombre']}" if item.get('es_pesado') else f"{item['cantidad_pantalla']}x {item['nombre']}" 
                                    for item in st.session_state.carrito
                                ])
                                
                                detalles_rows = [(venta_id, item['id'], item['cantidad_pantalla'], item['precio_u'], item['unidades_stock']) for item in st.session_state.carrito]
                                stock_rows = [(item['unidades_stock'], item['id']) for item in st.session_state.carrito]
                                cursor.executemany("INSERT INTO ventas_detalle (venta_id, producto_id, cantidad, precio_unitario, unidades_stock) VALUES (?, ?, ?, ?, ?)", detalles_rows)
                                cursor.executemany("UPDATE productos SET stock = stock - ? WHERE id = ?", stock_rows)
                                    
                                if not pago_mixto and metodo_pago == "Fiado (Crédito)":
                                    cursor.execute("SELECT id, detalles FROM deudas WHERE cliente = ? AND saldo_pendiente >= 0.01", (cliente_name,))
                                    deuda_existente = cursor.fetchone()
                                    
                                    if deuda_existente:
                                        nuevos_detalles = f"{deuda_existente[1]} | + {detalles_compra}" if deuda_existente[1] else detalles_compra
                                        cursor.execute("UPDATE deudas SET monto_total = monto_total + ?, saldo_pendiente = saldo_pendiente + ?, ultima_actualizacion = ?, detalles = ? WHERE id = ?",
                                                       (total_usd, total_usd, ahora_exacto, nuevos_detalles, int(deuda_existente[0])))
                                    else:
                                        cursor.execute("INSERT INTO deudas (cliente, monto_total, saldo_pendiente, fecha_origen, ultima_actualizacion, detalles) VALUES (?, ?, ?, ?, ?, ?)",
                                                       (cliente_name, total_usd, total_usd, ahora_exacto, ahora_exacto, detalles_compra))
                                    
                                conn.commit()
                            finally:
                                conn.close()
                            st.session_state.carrito = []
                            limpiar_caches()
                            st.success("🎉 ¡Venta procesada con éxito!")
                            st.rerun()

# ==========================================
# MÓDULO: INVENTARIO Y PRODUCTOS
# ==========================================
elif modulo == "📦 Inventario y Productos":
    st.title("📦 Centro de Control de Inventario")
    st.caption("Gestión ágil de existencias, precios y creación de artículos.")
    
    tab_inv, tab_nuevo, tab_cat, tab_pizarra, tab_hist = st.tabs([
        "📋 Existencias", "➕ Nuevo", "📁 Categorías", "📝 Pizarra", "📜 Auditoría"
    ])
    
    lista_cats_db = cargar_categorias()
    df_prod_all = cargar_productos()
    
    with tab_inv:
        if not df_prod_all.empty:
            pdf_precios_bytes = generar_pdf_inventario_precios(df_prod_all, tasa_dolar)
            st.download_button(
                label="📄 Descargar Lista de Precios (PDF)",
                data=pdf_precios_bytes,
                file_name=f"Inventario_Precios_{datetime.now().strftime('%Y%m%d')}.pdf",
                mime="application/pdf",
                type="primary",
                key="btn_pdf_inventario_precios"
            )
        
        col_f1, col_f2 = st.columns(2)
        with col_f1:
            cat_filtro = st.selectbox("🔍 Categoría:", ["Todas las Categorías"] + lista_cats_db)
        with col_f2:
            busq_texto = st.text_input("🔎 Buscar:", placeholder="Nombre del artículo...")
        
        df_prod = df_prod_all.copy()
        if not df_prod.empty:
            if cat_filtro != "Todas las Categorías":
                df_prod = df_prod[df_prod['categoria'] == cat_filtro]
            if busq_texto:
                df_prod = df_prod[df_prod['nombre'].str.contains(busq_texto, case=False, na=False)]
            
        st.markdown("---")
        
        if not df_prod.empty:
            ITEMS_POR_PAGINA = 10
            total_productos = len(df_prod)
            paginas_totales = (total_productos - 1) // ITEMS_POR_PAGINA + 1
            
            if paginas_totales > 1:
                pagina_actual = st.selectbox("📄 Página:", range(1, paginas_totales + 1), format_func=lambda x: f"Página {x} de {paginas_totales}")
            else:
                pagina_actual = 1
            
            inicio = (pagina_actual - 1) * ITEMS_POR_PAGINA
            df_pagina = df_prod.iloc[inicio:inicio + ITEMS_POR_PAGINA]
            
            for _, prod in df_pagina.iterrows():
                p_id = int(prod['id'])
                p_nombre = prod['nombre']
                p_cat = prod['categoria']
                p_costo = float(prod['costo_insumo'] or 0.0)
                p_ganancia = float(prod.get('porcentaje_ganancia', 40.0) or 0.0)
                p_iva = int(prod.get('aplica_iva', 0) or 0) == 1
                p_stock = float(prod['stock'] or 0.0)
                p_precio = float(prod['precio_venta'] or 0.0)
                p_obs = str(prod['observaciones'] or '')
                p_es_cig = int(prod.get('es_cigarrillo', 0) or 0) == 1
                p_es_pesado = int(prod.get('es_pesado', 0) or 0) == 1
                p_u_caja = float(prod.get('unidades_por_caja', 1.0) or 1.0)
                
                estado_txt = "🔴 Crítico" if p_stock <= 3 else ("🟡 Bajo" if p_stock <= 10 else "🟢 Normal")
                unidad_lbl = "Kg" if p_es_pesado else "U"
                precio_lbl = f"${p_precio:.2f}/Kg" if p_es_pesado else f"${p_precio:.2f}"
                header_exp = f"📦 **{p_nombre}** | Stock: **{p_stock:.3f} {unidad_lbl}** ({estado_txt}) | **{precio_lbl}**" if p_es_pesado else f"📦 **{p_nombre}** | Stock: **{p_stock:.1f} {unidad_lbl}** ({estado_txt}) | **{precio_lbl}**"
                
                with st.expander(header_exp):
                    with st.form(f"form_edit_{p_id}"):
                        c1, c2 = st.columns(2)
                        with c1:
                            e_nombre = st.text_input("Nombre del Artículo", value=p_nombre, key=f"nom_{p_id}")
                            e_cat = st.selectbox("Categoría", lista_cats_db, index=lista_cats_db.index(p_cat) if p_cat in lista_cats_db else 0, key=f"cat_{p_id}")
                            e_costo_str = st.text_input("Costo Base ($) [Por Kg si es pesado]", value=str(p_costo), key=f"costo_{p_id}")
                            e_ganancia_str = st.text_input("Ganancia (%)", value=str(p_ganancia), key=f"gan_{p_id}")
                            e_iva = st.checkbox("🏛️ ¿Aplica IVA (16%)?", value=p_iva, key=f"iva_{p_id}")
                            
                            e_costo = parse_float(e_costo_str, p_costo)
                            e_ganancia = parse_float(e_ganancia_str, p_ganancia)
                            
                            m_dec = e_ganancia / 100
                            div = 1.0 - m_dec if m_dec < 1.0 else 0.01
                            p_sin_i = e_costo / div if div > 0 else e_costo
                            e_pv = p_sin_i * 1.16 if e_iva else p_sin_i
                            st.info(f"💵 **Venta Calc:** ${e_pv:.2f}" + (" / Kg" if p_es_pesado else ""))
                            
                        with c2:
                            e_stock_str = st.text_input("Stock Actual (Kg si es pesado)", value=str(p_stock), key=f"stk_{p_id}")
                            e_motivo = st.text_input("Motivo de ajuste", placeholder="Ej: Conteo físico...", key=f"mot_{p_id}")
                            e_es_pesado = st.checkbox("⚖️ Se vende por peso (Kg / Gramos)", value=p_es_pesado, key=f"pes_{p_id}")
                            e_es_cig = st.checkbox("📦 Caja / Detallado", value=p_es_cig, key=f"cig_{p_id}")
                            e_u_caja_str = st.text_input("Unidades por caja", value=str(p_u_caja), key=f"ucaj_{p_id}")
                            
                            e_stock = parse_float(e_stock_str, p_stock)
                            e_u_caja = parse_float(e_u_caja_str, p_u_caja)
                            e_obs = st.text_area("Observaciones", value=p_obs, key=f"obs_{p_id}")
                            
                        if st.form_submit_button("💾 Guardar Cambios de este Artículo", type="primary"):
                            conn = conectar_db()
                            try:
                                cursor = conn.cursor()
                                v_cig = 1 if (e_es_cig and not e_es_pesado) else 0
                                v_pes = 1 if e_es_pesado else 0
                                v_iva = 1 if e_iva else 0
                                
                                cursor.execute("""UPDATE productos SET 
                                    nombre=?, categoria=?, precio_venta=?, costo_insumo=?, porcentaje_ganancia=?, aplica_iva=?, stock=?, unidades_por_caja=?, es_cigarrillo=?, es_pesado=?, observaciones=? 
                                    WHERE id=?""",
                                    (e_nombre, e_cat, round(e_pv, 2), e_costo, e_ganancia, v_iva, e_stock, e_u_caja, v_cig, v_pes, e_obs, p_id))
                                
                                if p_stock != e_stock:
                                    cursor.execute("INSERT INTO historial_inventario (producto_id, producto_nombre, fecha, stock_anterior, stock_nuevo, motivo) VALUES (?, ?, ?, ?, ?, ?)",
                                                   (p_id, e_nombre, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), p_stock, e_stock, e_motivo if e_motivo else "Ajuste rápido"))
                                conn.commit()
                            finally:
                                conn.close()
                            limpiar_caches()
                            st.success("✔️ Actualizado con éxito.")
                            st.rerun()

                    confirmar_del = st.checkbox(f"⚠️ Activar opción para eliminar '{p_nombre}'", key=f"chk_del_{p_id}")
                    if confirmar_del:
                        if st.button("🗑️ ELIMINAR ESTE PRODUCTO", key=f"btn_del_{p_id}", type="primary"):
                            conn = conectar_db()
                            try:
                                cursor = conn.cursor()
                                cursor.execute("DELETE FROM productos WHERE id = ?", (p_id,))
                                cursor.execute("DELETE FROM historial_inventario WHERE producto_id = ?", (p_id,))
                                conn.commit()
                            finally:
                                conn.close()
                            limpiar_caches()
                            st.error("💥 Producto eliminado.")
                            st.rerun()
        else:
            st.info("No se encontraron productos.")

    with tab_nuevo:
        st.subheader("➕ Registrar Nuevo Producto")
        with st.form("form_nuevo_prod_seguro"):
            col1, col2 = st.columns(2)
            with col1:
                nombre_n = st.text_input("Nombre del Artículo", placeholder="Ej: QUESO SEMIDURO")
                categoria_n = st.selectbox("Categoría", lista_cats_db if lista_cats_db else ["Otros"], key="cat_nuevo")
                costo_str_n = st.text_input("Costo Base ($) [Por 1 Kg si es pesado]", value="0.00", key="costo_nuevo")
                ganancia_str_n = st.text_input("Ganancia (%)", value="40.00", key="gan_nuevo")
                iva_n = st.checkbox("🏛️ ¿Aplica IVA (16%)?", key="iva_nuevo")
                
                costo_n = parse_float(costo_str_n)
                ganancia_n = parse_float(ganancia_str_n, 40.0)
                
                m_dec_n = ganancia_n / 100
                div_n = 1.0 - m_dec_n if m_dec_n < 1.0 else 0.01
                p_sin_iva_n = costo_n / div_n if div_n > 0 else costo_n
                precio_v_n = p_sin_iva_n * 1.16 if iva_n else p_sin_iva_n
                st.info(f"💵 **Precio Venta:** ${precio_v_n:.2f}")

            with col2:
                stock_str_n = st.text_input("Stock Inicial (En Kilos si es pesado)", value="0", key="stock_nuevo")
                obs_n = st.text_area("Observaciones", placeholder="Detalles...", key="obs_nuevo")
                stock_n = parse_float(stock_str_n)
                
                st.markdown("---")
                es_pesado_n = st.checkbox("⚖️ ¿Se vende por peso (Kg / Gramos)?", key="pesado_nuevo")
                es_cig_n = st.checkbox("📦 ¿Se vende por caja y suelto?", key="cig_nuevo")
                u_caja_str_n = st.text_input("Unidades en caja", value="20", key="ucaj_nuevo")
                u_caja_n = parse_float(u_caja_str_n, 20.0)
            
            if st.form_submit_button("💾 Guardar Nuevo Producto", type="primary"):
                if nombre_n:
                    conn = conectar_db()
                    try:
                        cursor = conn.cursor()
                        val_pes = 1 if es_pesado_n else 0
                        val_cig = 1 if (es_cig_n and not es_pesado_n) else 0
                        val_iva = 1 if iva_n else 0
                        
                        cursor.execute("""INSERT INTO productos 
                            (nombre, categoria, precio_venta, costo_insumo, porcentaje_ganancia, aplica_iva, stock, unidades_por_caja, es_cigarrillo, es_pesado, observaciones) 
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (nombre_n.strip(), categoria_n, round(precio_v_n, 2), costo_n, ganancia_n, val_iva, stock_n, u_caja_n, val_cig, val_pes, obs_n))
                        
                        cursor.execute("INSERT INTO historial_inventario (producto_id, producto_nombre, fecha, stock_anterior, stock_nuevo, motivo) VALUES (?, ?, ?, ?, ?, ?)",
                                       (cursor.lastrowid, nombre_n.strip(), datetime.now().strftime("%Y-%m-%d %H:%M:%S"), 0.0, stock_n, "Ingreso Inicial"))
                        conn.commit()
                        limpiar_caches()
                        st.success("✔️ Producto registrado correctamente.")
                        st.rerun()
                    except Exception:
                        st.error("❌ Ya existe un producto con ese nombre.")
                    finally:
                        conn.close()
                else:
                    st.warning("⚠️ Debes asignar un nombre.")

    with tab_cat:
        with st.form("form_cat"):
            nueva_cat = st.text_input("Nueva Categoría")
            if st.form_submit_button("Crear"):
                if nueva_cat:
                    conn = conectar_db()
                    try:
                        cursor = conn.cursor()
                        cursor.execute("INSERT INTO categorias (nombre) VALUES (?)", (nueva_cat.strip(),))
                        conn.commit()
                        cargar_categorias.clear()
                        st.success("Categoría creada.")
                        st.rerun()
                    except Exception:
                        st.error("Ya existe.")
                    finally:
                        conn.close()
        st.markdown("**Categorías Activas:**")
        for cat in lista_cats_db:
            st.markdown(f"- 🏷️ {cat}")

    with tab_pizarra:
        nota_texto = st.text_area("Nueva nota:", placeholder="Recordatorio...")
        if st.button("📌 Publicar Nota"):
            if nota_texto:
                conn = conectar_db()
                try:
                    cursor = conn.cursor()
                    cursor.execute("INSERT INTO notas_generales (fecha, nota) VALUES (?, ?)", (datetime.now().strftime("%Y-%m-%d %H:%M"), nota_texto))
                    conn.commit()
                finally:
                    conn.close()
                st.rerun()
        
        df_notas = consultar_df("SELECT id, fecha, nota FROM notas_generales ORDER BY id DESC")
        if not df_notas.empty:
            for _, row in df_notas.iterrows():
                with st.container(border=True):
                    st.caption(f"🗓️ {row['fecha']}")
                    st.write(row['nota'])
                    if st.button("🗑️ Borrar", key=f"del_nota_{row['id']}"):
                        conn = conectar_db()
                        try:
                            cursor = conn.cursor()
                            cursor.execute("DELETE FROM notas_generales WHERE id=?", (int(row['id']),))
                            conn.commit()
                        finally:
                            conn.close()
                        st.rerun()

    with tab_hist:
        df_hist = consultar_df("SELECT fecha as 'Fecha', producto_nombre as 'Producto', stock_anterior as 'Antes', stock_nuevo as 'Nuevo', motivo as 'Motivo' FROM historial_inventario ORDER BY id DESC LIMIT 100")
        st.dataframe(df_hist, use_container_width=True, hide_index=True)

# ==========================================
# MÓDULO: DASHBOARD Y CIERRE
# ==========================================
elif modulo == "📊 Dashboard / Cierre Caja":
    st.title("📊 Panel de Control y Cierre de Caja")
    st.caption(f"Métricas financieras reales del día · Tasa aplicada: **{tasa_dolar:,.2f} Bs./$**")
    
    fecha_seleccionada = st.date_input("📅 Seleccionar Día:", value=datetime.now())
    hoy = fecha_seleccionada.strftime("%Y-%m-%d")
    param_hoy = f"{hoy}%"
    
    # 1. Consultar ventas / movimientos del día
    df_ventas_hoy = consultar_df("SELECT * FROM ventas_maestro WHERE fecha LIKE ?", (param_hoy,))
    
    # 2. Consultar costo unitario de cada detalle vendido hoy (separando contado vs fiado)
    df_detalles_hoy = consultar_df("""
        SELECT 
            vm.id AS venta_id,
            vm.metodo_pago,
            vm.subtotal AS venta_subtotal,
            vm.total AS venta_total,
            COALESCE(vd.unidades_stock, vd.cantidad) * (
                CASE 
                    WHEN p.es_cigarrillo = 1 AND p.unidades_por_caja > 0 THEN p.costo_insumo / p.unidades_por_caja 
                    ELSE p.costo_insumo 
                END
            ) AS costo_linea
        FROM ventas_detalle vd
        JOIN productos p ON vd.producto_id = p.id
        JOIN ventas_maestro vm ON vd.venta_id = vm.id
        WHERE vm.fecha LIKE ?
          AND vm.metodo_pago != 'Consumo Interno'
          AND vm.metodo_pago NOT LIKE 'Abono%'
    """, (param_hoy,))
    
    # 3. Consultar gastos y compras del día
    df_egresos_hoy = consultar_df("""
        SELECT tipo_gasto, proveedor, total, origen_fondo,
               monto_efectivo_usd, monto_efectivo_bs, monto_bancos_bs
        FROM egresos_maestro
        WHERE fecha LIKE ?
    """, (param_hoy,))

    # --- CÁLCULOS VENTAS DE CONTADO VS FIADO ---
    if not df_ventas_hoy.empty:
        df_contado = df_ventas_hoy[
            (~df_ventas_hoy['metodo_pago'].str.startswith('Abono', na=False)) &
            (df_ventas_hoy['metodo_pago'] != 'Consumo Interno') &
            (df_ventas_hoy['metodo_pago'] != 'Fiado (Crédito)')
        ]
        df_fiado = df_ventas_hoy[df_ventas_hoy['metodo_pago'] == 'Fiado (Crédito)']
        df_abonos = df_ventas_hoy[df_ventas_hoy['metodo_pago'].str.startswith('Abono', na=False)]
    else:
        df_contado = pd.DataFrame(columns=['subtotal', 'total', 'metodo_pago'])
        df_fiado = pd.DataFrame(columns=['subtotal', 'total', 'metodo_pago'])
        df_abonos = pd.DataFrame(columns=['subtotal', 'total', 'metodo_pago'])

    if not df_detalles_hoy.empty:
        costo_contado_usd = float(df_detalles_hoy[df_detalles_hoy['metodo_pago'] != 'Fiado (Crédito)']['costo_linea'].sum())
        costo_fiado_usd = float(df_detalles_hoy[df_detalles_hoy['metodo_pago'] == 'Fiado (Crédito)']['costo_linea'].sum())
    else:
        costo_contado_usd = 0.0
        costo_fiado_usd = 0.0

    # Contado (efectivo, punto, pago móvil, mixto)
    vendido_contado_bruto_usd = float(df_contado['subtotal'].sum()) if not df_contado.empty else 0.0
    vendido_contado_neto_usd = float(df_contado['total'].sum()) if not df_contado.empty else 0.0
    comision_punto_usd = max(0.0, vendido_contado_bruto_usd - vendido_contado_neto_usd)
    ganancia_contado_usd = vendido_contado_neto_usd - costo_contado_usd

    # Fiado (despachado a crédito)
    despachado_fiado_usd = float(df_fiado['subtotal'].sum()) if not df_fiado.empty else 0.0
    ganancia_fiado_usd = despachado_fiado_usd - costo_fiado_usd

    # Abonos / Pagos de fiados cobrados hoy
    abonos_bruto_usd = float(df_abonos['subtotal'].sum()) if not df_abonos.empty else 0.0
    abonos_neto_usd = float(df_abonos['total'].sum()) if not df_abonos.empty else 0.0
    comision_abonos_usd = max(0.0, abonos_bruto_usd - abonos_neto_usd)
    # Margen promedio histórico de la cartera/inventario para estimar utilidad realizada en el cobro
    df_margen_prom = consultar_df("""
        SELECT COALESCE(AVG(
            CASE WHEN precio_venta > 0 AND costo_insumo >= 0 
                 THEN (precio_venta - costo_insumo) / precio_venta 
                 ELSE 0.25 END
        ), 0.25) AS margen_prom
        FROM productos WHERE precio_venta > 0
    """)
    margen_prom = float(df_margen_prom.iloc[0]['margen_prom']) if not df_margen_prom.empty else 0.25
    ganancia_abonos_est_usd = (abonos_bruto_usd * margen_prom) - comision_abonos_usd

    # Gastos del día (separando gastos operativos de compras de mercancía)
    if not df_egresos_hoy.empty:
        gastos_operativos_usd = float(df_egresos_hoy[df_egresos_hoy['tipo_gasto'] != 'Compra de Mercancía / Insumos']['total'].sum())
        compras_mercancia_usd = float(df_egresos_hoy[df_egresos_hoy['tipo_gasto'] == 'Compra de Mercancía / Insumos']['total'].sum())
        egresos_totales_usd = float(df_egresos_hoy['total'].sum())
        egr_ef_usd = float(df_egresos_hoy['monto_efectivo_usd'].sum())
        egr_ef_bs = float(df_egresos_hoy['monto_efectivo_bs'].sum())
        egr_bancos_bs = float(df_egresos_hoy['monto_bancos_bs'].sum())
    else:
        gastos_operativos_usd = 0.0
        compras_mercancia_usd = 0.0
        egresos_totales_usd = 0.0
        egr_ef_usd = 0.0
        egr_ef_bs = 0.0
        egr_bancos_bs = 0.0

    # Totales consolidados
    total_despachado_dia_usd = vendido_contado_bruto_usd + despachado_fiado_usd
    ganancia_bruta_ventas_usd = ganancia_contado_usd + ganancia_fiado_usd
    ganancia_neta_real_usd = ganancia_contado_usd - gastos_operativos_usd

    # Arqueo real de caja del día (Ingresos cobrados hoy menos egresos pagados hoy por vía)
    ing_ef_usd = float(df_ventas_hoy['monto_efectivo_usd'].sum()) if ('monto_efectivo_usd' in df_ventas_hoy.columns and not df_ventas_hoy.empty) else 0.0
    ing_ef_bs = float(df_ventas_hoy['monto_efectivo_bs'].sum()) if ('monto_efectivo_bs' in df_ventas_hoy.columns and not df_ventas_hoy.empty) else 0.0
    ing_pm_bs = float(df_ventas_hoy['monto_pago_movil'].sum()) if ('monto_pago_movil' in df_ventas_hoy.columns and not df_ventas_hoy.empty) else 0.0
    ing_ptv_bs = float(df_ventas_hoy['monto_punto'].sum()) if ('monto_punto' in df_ventas_hoy.columns and not df_ventas_hoy.empty) else 0.0

    neto_ef_usd = ing_ef_usd - egr_ef_usd
    neto_ef_bs = ing_ef_bs - egr_ef_bs
    neto_bancos_bs = (ing_pm_bs + ing_ptv_bs) - egr_bancos_bs
    caja_real_total_usd = neto_ef_usd + ((neto_ef_bs + neto_bancos_bs) / tasa_dolar if tasa_dolar > 0 else 0.0)
    caja_real_total_bs = caja_real_total_usd * tasa_dolar

    def fmt_dual(usd_val):
        return f"${usd_val:,.2f}", f"{usd_val * tasa_dolar:,.2f} Bs."

    # ==========================================================
    # BLOQUE 1: RESUMEN EJECUTIVO DEL DÍA
    # ==========================================================
    st.markdown("### 📌 Resumen General del Día")
    r1, r2, r3, r4 = st.columns(4)
    u, b = fmt_dual(total_despachado_dia_usd)
    r1.metric("🛍️ Total Despachado", u, b)
    u, b = fmt_dual(ganancia_contado_usd)
    r2.metric("📈 Ganancia Contado", u, b)
    u, b = fmt_dual(gastos_operativos_usd)
    r3.metric("💸 Gastos Operativos", u, b)
    u, b = fmt_dual(ganancia_neta_real_usd)
    r4.metric("🏆 Utilidad Neta (Contado - Gastos)", u, b)

    # ==========================================================
    # BLOQUE 2: DESGLOSE POR OPERACIÓN (CONTADO / FIADO / ABONOS)
    # ==========================================================
    st.markdown("### 🧾 Desglose Operativo (Dólares y Bolívares)")
    col_op1, col_op2, col_op3 = st.columns(3)

    with col_op1:
        with st.container(border=True):
            st.markdown("#### 💵 1. Ventas al Contado")
            st.write(f"• **Vendido Bruto:** ${vendido_contado_bruto_usd:,.2f} *({vendido_contado_bruto_usd * tasa_dolar:,.2f} Bs.)*")
            st.write(f"• **Comisión Punto (2%):** -${comision_punto_usd:,.2f} *(-{comision_punto_usd * tasa_dolar:,.2f} Bs.)*")
            st.write(f"• **Costo Mercancía:** -${costo_contado_usd:,.2f} *(-{costo_contado_usd * tasa_dolar:,.2f} Bs.)*")
            st.markdown("---")
            st.success(f"**Ganancia Contado:** ${ganancia_contado_usd:,.2f} **({ganancia_contado_usd * tasa_dolar:,.2f} Bs.)**")

    with col_op2:
        with st.container(border=True):
            st.markdown("#### 📋 2. Despachado Fiado")
            st.write(f"• **Total Fiado Hoy:** ${despachado_fiado_usd:,.2f} *({despachado_fiado_usd * tasa_dolar:,.2f} Bs.)*")
            st.write(f"• **Costo Mercancía:** -${costo_fiado_usd:,.2f} *(-{costo_fiado_usd * tasa_dolar:,.2f} Bs.)*")
            st.write("• **Estado:** *Por cobrar en cartera*")
            st.markdown("---")
            st.info(f"**Ganancia Proyectada:** ${ganancia_fiado_usd:,.2f} **({ganancia_fiado_usd * tasa_dolar:,.2f} Bs.)**")

    with col_op3:
        with st.container(border=True):
            st.markdown("#### 🤝 3. Cobros / Abonos de Fiados")
            st.write(f"• **Cobrado Bruto:** ${abonos_bruto_usd:,.2f} *({abonos_bruto_usd * tasa_dolar:,.2f} Bs.)*")
            st.write(f"• **Neto Recibido:** ${abonos_neto_usd:,.2f} *({abonos_neto_usd * tasa_dolar:,.2f} Bs.)*")
            st.write(f"• **Margen Ref. ({margen_prom*100:.0f}%):** ~${ganancia_abonos_est_usd:,.2f}")
            st.markdown("---")
            st.success(f"**Ganancia en Cobro:** ~${ganancia_abonos_est_usd:,.2f} **({ganancia_abonos_est_usd * tasa_dolar:,.2f} Bs.)**")

    # ==========================================================
    # BLOQUE 3: GASTOS Y REPOSICIÓN DEL DÍA
    # ==========================================================
    st.markdown("### 📤 Salidas de Dinero del Día")
    g1, g2, g3 = st.columns(3)
    u, b = fmt_dual(gastos_operativos_usd)
    g1.metric("🧾 Gastos Operativos", u, b)
    u, b = fmt_dual(compras_mercancia_usd)
    g2.metric("📦 Compra Mercancía (Stock)", u, b)
    u, b = fmt_dual(egresos_totales_usd)
    g3.metric("🔻 Total Egresos del Día", u, b)

    # ==========================================================
    # BLOQUE 4: ARQUEO REAL DE CAJA Y BANCOS DEL DÍA
    # ==========================================================
    st.markdown("### 🏦 Dinero Real en Caja y Bancos (Hoy)")
    with st.container(border=True):
        a1, a2, a3, a4 = st.columns(4)
        a1.metric("💵 Efectivo USD (Neto)", f"${neto_ef_usd:,.2f}", f"{neto_ef_usd * tasa_dolar:,.2f} Bs.")
        a2.metric("🇻🇪 Efectivo Bs. (Neto)", f"{neto_ef_bs:,.2f} Bs.", f"${(neto_ef_bs / tasa_dolar if tasa_dolar > 0 else 0.0):,.2f}")
        a3.metric("📱 Pago Móvil (Ingresos)", f"{ing_pm_bs:,.2f} Bs.", f"${(ing_pm_bs / tasa_dolar if tasa_dolar > 0 else 0.0):,.2f}")
        a4.metric("💳 Punto Neto (-2%)", f"{ing_ptv_bs:,.2f} Bs.", f"${(ing_ptv_bs / tasa_dolar if tasa_dolar > 0 else 0.0):,.2f}")

        if egr_bancos_bs > 0:
            st.caption(f"ℹ️ Pagos desde Banco/PM hoy: **-{egr_bancos_bs:,.2f} Bs.** | Neto Bancos del día: **{neto_bancos_bs:,.2f} Bs.** (${(neto_bancos_bs / tasa_dolar if tasa_dolar > 0 else 0.0):,.2f})")

        st.markdown("---")
        tot_c1, tot_c2 = st.columns(2)
        tot_c1.metric("⚖️ DINERO REAL TOTAL EN CAJA ($)", f"${caja_real_total_usd:,.2f}", "Ingresos cobrados - Egresos pagados hoy")
        tot_c2.metric("⚖️ DINERO REAL TOTAL EN CAJA (Bs.)", f"{caja_real_total_bs:,.2f} Bs.", f"A tasa {tasa_dolar:,.2f} Bs./$")

    if st.button("🏁 EJECUTAR CIERRE DE CAJA DIARIO", type="primary"):
        conn = conectar_db()
        try:
            cursor = conn.cursor()
            cursor.execute("""INSERT INTO cierres_diarios 
                (fecha, ganancia_neta, efectivo_usd, efectivo_bs, punto_neto, pago_movil_transferencia, balance_total_usd) 
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (hoy, ganancia_neta_real_usd, neto_ef_usd, neto_ef_bs, ing_ptv_bs, ing_pm_bs, caja_real_total_usd))
            conn.commit()
        finally:
            conn.close()
        cargar_cierres.clear()
        st.success("🔒 ¡Cierre guardado con éxito!")
        st.balloons()

# ==========================================
# MÓDULO: FINANZAS, GASTOS Y CAPITAL (UNIFICADO)
# ==========================================
elif modulo == "💰 Finanzas, Gastos y Capital":
    st.title("💰 Módulo de Finanzas, Gastos y Capital")
    st.caption("Tesorería unificada, compras de mercancía y gastos operativos.")
    
    PIN_SECRETO = "1234"
    password_input = st.text_input("🔒 Contraseña de seguridad:", type="password")
    
    if password_input != PIN_SECRETO:
        if password_input != "":
            st.error("❌ Contraseña incorrecta.")
        st.stop()
    
    st.success("🔓 Acceso autorizado.")
    st.markdown("---")
    
    # Consultas agregadas directas en SQL (mucho más rápido que traer todas las filas)
    df_mov_agg = consultar_df("""
        SELECT
            COALESCE(SUM(CASE WHEN tipo = 'Inyección de Capital' THEN efectivo_usd ELSE -efectivo_usd END), 0) AS ef_usd,
            COALESCE(SUM(CASE WHEN tipo = 'Inyección de Capital' THEN efectivo_bs ELSE -efectivo_bs END), 0) AS ef_bs,
            COALESCE(SUM(CASE WHEN tipo = 'Inyección de Capital' THEN bancos_bs ELSE -bancos_bs END), 0) AS bancos_bs
        FROM movimientos_capital
    """)
    df_ven_agg = consultar_df("""
        SELECT
            COALESCE(SUM(monto_efectivo_usd), 0) AS ef_usd,
            COALESCE(SUM(monto_efectivo_bs), 0) AS ef_bs,
            COALESCE(SUM(monto_pago_movil + monto_punto), 0) AS bancos_bs
        FROM ventas_maestro
        WHERE metodo_pago != 'Consumo Interno'
    """)
    df_egr_agg = consultar_df("""
        SELECT
            COALESCE(SUM(monto_efectivo_usd), 0) AS ef_usd,
            COALESCE(SUM(monto_efectivo_bs), 0) AS ef_bs,
            COALESCE(SUM(monto_bancos_bs), 0) AS bancos_bs
        FROM egresos_maestro
    """)

    acum_ef_usd = float(df_mov_agg.iloc[0]['ef_usd']) + float(df_ven_agg.iloc[0]['ef_usd']) - float(df_egr_agg.iloc[0]['ef_usd'])
    acum_ef_bs = float(df_mov_agg.iloc[0]['ef_bs']) + float(df_ven_agg.iloc[0]['ef_bs']) - float(df_egr_agg.iloc[0]['ef_bs'])
    acum_bancos_bs = float(df_mov_agg.iloc[0]['bancos_bs']) + float(df_ven_agg.iloc[0]['bancos_bs']) - float(df_egr_agg.iloc[0]['bancos_bs'])
                
    st.markdown("### 🏛️ Saldos Reales")
    col_s1, col_s2, col_s3 = st.columns(3)
    col_s1.metric("💵 Ef. USD", f"${acum_ef_usd:,.2f}")
    col_s2.metric("💵 Ef. Bs", f"{acum_ef_bs:,.2f} Bs.")
    col_s3.metric("🏦 Bancos", f"{acum_bancos_bs:,.2f} Bs.")
    
    st.markdown("---")
    tab_gastos, tab_capital, tab_hist_gastos = st.tabs([
        "💸 Registrar Gasto / Compra", "🏦 Movimiento de Capital", "📋 Últimos Gastos"
    ])
    
    with tab_gastos:
        with st.form("form_egresos_unificado"):
            tipo_gasto = st.selectbox("Tipo de Gasto", [
                "Compra de Mercancía / Insumos",
                "Pago de Salarios",
                "Servicios Públicos",
                "Alquiler / Condominio",
                "Flete / Transporte",
                "Seguro de Punto de Venta",
                "Impuestos / Alcaldía",
                "Otros Gastos Operativos"
            ])
            desc_gasto = st.text_input("Detalle / Proveedor", placeholder="Ej: Compra distribuidora, Pago luz...")
            col_g1, col_g2 = st.columns(2)
            with col_g1:
                moneda_egreso = st.selectbox("Moneda del Gasto", ["Dólares ($)", "Bolívares (Bs.)"])
                monto_eg = st.number_input("Monto", min_value=0.0, format="%.2f")
            with col_g2:
                origen_egreso = st.selectbox("¿De dónde salió el dinero?", ["Efectivo USD", "Efectivo Bs.", "Banco / Cuenta Bs."])
            
            if st.form_submit_button("💾 Registrar Gasto", type="primary"):
                if monto_eg <= 0:
                    st.error("❌ Monto inválido.")
                else:
                    if moneda_egreso == "Dólares ($)":
                        m_usd = monto_eg
                        m_bs = monto_eg * tasa_dolar
                    else:
                        m_bs = monto_eg
                        m_usd = monto_eg / tasa_dolar if tasa_dolar > 0 else 0.0
                        
                    ef_usd_reg = m_usd if origen_egreso == "Efectivo USD" else 0.0
                    ef_bs_reg = m_bs if origen_egreso == "Efectivo Bs." else 0.0
                    bancos_reg = m_bs if origen_egreso == "Banco / Cuenta Bs." else 0.0
                    
                    conn = conectar_db()
                    try:
                        cursor = conn.cursor()
                        cursor.execute("""INSERT INTO egresos_maestro 
                            (fecha, proveedor, tipo_gasto, subtotal, porcentaje_impuesto, monto_impuesto, total, origen_fondo, monto_efectivo_usd, monto_efectivo_bs, monto_bancos_bs) 
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), desc_gasto, tipo_gasto, m_usd, 0.0, 0.0, m_usd, origen_egreso, ef_usd_reg, ef_bs_reg, bancos_reg))
                        conn.commit()
                    finally:
                        conn.close()
                    st.success("✔️ Gasto registrado y descontado de los saldos.")
                    st.rerun()

    with tab_capital:
        with st.form("form_mov_capital_separado"):
            tipo_mov = st.selectbox("Operación", ["Inyección de Capital", "Retiro de Capital"])
            m_ef_usd = st.number_input("Efectivo USD ($)", min_value=0.0, value=0.0)
            m_ef_bs = st.number_input("Efectivo Bs.", min_value=0.0, value=0.0)
            m_bancos_bs = st.number_input("Banco (Bs.)", min_value=0.0, value=0.0)
            concepto_mov = st.text_input("Concepto", placeholder="Descripción...")
            
            if st.form_submit_button("💾 Guardar Movimiento", type="primary"):
                if m_ef_usd <= 0 and m_ef_bs <= 0 and m_bancos_bs <= 0:
                    st.error("❌ Ingresa un monto válido.")
                else:
                    conn = conectar_db()
                    try:
                        cursor = conn.cursor()
                        cursor.execute("""INSERT INTO movimientos_capital 
                            (fecha, tipo, efectivo_usd, efectivo_bs, bancos_bs, concepto) 
                            VALUES (?, ?, ?, ?, ?, ?)""",
                            (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), tipo_mov, m_ef_usd, m_ef_bs, m_bancos_bs, concepto_mov if concepto_mov else tipo_mov))
                        conn.commit()
                    finally:
                        conn.close()
                    st.success("✔️ Movimiento registrado.")
                    st.rerun()

    with tab_hist_gastos:
        df_ult_gastos = consultar_df("""
            SELECT fecha AS 'Fecha', tipo_gasto AS 'Tipo', proveedor AS 'Detalle', 
                   ROUND(total, 2) AS 'Monto Ref ($)', origen_fondo AS 'Origen'
            FROM egresos_maestro 
            ORDER BY id DESC LIMIT 30
        """)
        if not df_ult_gastos.empty:
            st.dataframe(df_ult_gastos, use_container_width=True, hide_index=True)
        else:
            st.info("No hay gastos registrados aún.")

# ==========================================
# MÓDULO: DEUDORES (FIADOS)
# ==========================================
elif modulo == "👥 Control de Deudores (Fiados)":
    st.title("👥 Cuentas por Cobrar (Fiados)")
    st.caption(f"Gestión profesional de cartera, antigüedad, abonos duales ($ / Bs.) y estados de cuenta · Tasa: **{tasa_dolar:,.2f} Bs./$**")
    
    # Una sola consulta SQL con fechas completas para minimizar roundtrips a Turso/SQLite
    df_deudas = consultar_df("""
        SELECT id, cliente, monto_total, saldo_pendiente, fecha_origen, ultima_actualizacion, detalles
        FROM deudas
        WHERE saldo_pendiente >= 0.01
        ORDER BY saldo_pendiente DESC, cliente ASC
    """)
    
    if not df_deudas.empty:
        total_cartera_usd = float(df_deudas['saldo_pendiente'].sum())
        total_cartera_bs = total_cartera_usd * tasa_dolar
        cant_deudores = len(df_deudas)
        
        # Calcular días de antigüedad por deudor
        ahora_dt = datetime.now()
        def calc_dias(f_str):
            try:
                dt = datetime.strptime(str(f_str)[:19], "%Y-%m-%d %H:%M:%S")
                return max(0, (ahora_dt - dt).days)
            except Exception:
                return 0
                
        df_deudas['dias_mora'] = df_deudas['fecha_origen'].apply(calc_dias)
        deudores_criticos = int((df_deudas['dias_mora'] >= 15).sum())
        
        # --- KPIs GLOBALES DE CARTERA ---
        k1, k2, k3 = st.columns(3)
        k1.metric("💰 Cartera Total ($)", f"${total_cartera_usd:,.2f}", f"{total_cartera_bs:,.2f} Bs.")
        k2.metric("👥 Deudores Activos", f"{cant_deudores} clientes", f"Prom: ${(total_cartera_usd / cant_deudores):,.2f}")
        k3.metric("⏳ Cuentas +15 Días", f"{deudores_criticos}", "Prioridad de cobro" if deudores_criticos > 0 else "Cartera sana")
        
        st.markdown("---")
        
        # --- FILTROS RÁPIDOS EN MEMORIA (CERO CONSULTAS EXTRA) ---
        col_f1, col_f2 = st.columns([2, 1])
        with col_f1:
            filtro_cliente = st.text_input("🔎 Buscar deudor por nombre:", placeholder="Escribe el nombre...")
        with col_f2:
            orden_deudores = st.selectbox("Ordenar por:", ["Mayor saldo ($)", "Más antiguos (días)", "Nombre (A-Z)"])
            
        df_filtrado = df_deudas.copy()
        if filtro_cliente.strip():
            df_filtrado = df_filtrado[df_filtrado['cliente'].str.contains(filtro_cliente.strip(), case=False, na=False)]
            
        if orden_deudores == "Mayor saldo ($)":
            df_filtrado = df_filtrado.sort_values(by=["saldo_pendiente", "cliente"], ascending=[False, True])
        elif orden_deudores == "Más antiguos (días)":
            df_filtrado = df_filtrado.sort_values(by=["dias_mora", "saldo_pendiente"], ascending=[False, False])
        else:
            df_filtrado = df_filtrado.sort_values(by="cliente", ascending=True)
            
        if df_filtrado.empty:
            st.info("No hay deudores que coincidan con la búsqueda.")
        else:
            # Precargar en 2 consultas batcheadas los movimientos y artículos de los clientes filtrados (evita N+1 queries)
            clientes_lista = df_filtrado['cliente'].tolist()
            placeholders = ",".join(["?"] * len(clientes_lista))
            
            df_all_articulos = consultar_df(f"""
                SELECT vd.id AS detalle_id, vd.venta_id, vd.producto_id, COALESCE(vd.unidades_stock, vd.cantidad) AS unidades_stock,
                       vm.cliente, p.nombre, p.es_pesado, vd.cantidad, vd.precio_unitario, vm.fecha
                FROM ventas_detalle vd
                JOIN productos p ON vd.producto_id = p.id
                JOIN ventas_maestro vm ON vd.venta_id = vm.id
                WHERE vm.cliente IN ({placeholders})
                  AND vm.metodo_pago = 'Fiado (Crédito)'
                ORDER BY vm.fecha DESC, vd.id DESC
            """, tuple(clientes_lista))
            
            clientes_abono_lista = [f"Abono Deuda - {c}" for c in clientes_lista]
            df_all_abonos = consultar_df(f"""
                SELECT cliente, fecha, subtotal, total, metodo_pago,
                       monto_efectivo_usd, monto_efectivo_bs, monto_pago_movil, monto_punto
                FROM ventas_maestro
                WHERE cliente IN ({placeholders})
                  AND metodo_pago LIKE 'Abono%'
                ORDER BY fecha DESC
            """, tuple(clientes_abono_lista))
            
            for _, row in df_filtrado.iterrows():
                d_id = int(row['id'])
                cliente_actual = row['cliente']
                saldo_usd = float(row['saldo_pendiente'])
                monto_orig_usd = float(row['monto_total'] or saldo_usd)
                saldo_bs = saldo_usd * tasa_dolar
                fecha_origen = str(row['fecha_origen'] or '')
                dias = int(row['dias_mora'])
                
                if dias >= 15:
                    badge_tiempo = f"🔴 {dias}d"
                elif dias >= 7:
                    badge_tiempo = f"🟡 {dias}d"
                else:
                    badge_tiempo = f"🟢 {dias}d" if dias > 0 else "🟢 Hoy"
                
                alerta_limite = " ⚠️" if saldo_usd >= 50.0 else ""
                
                with st.expander(f"👤 **{cliente_actual}**{alerta_limite} — Saldo: **${saldo_usd:,.2f}** *({saldo_bs:,.2f} Bs.)* · {badge_tiempo}"):
                    # Pestañas internas para mantener la vista ultra limpia y rápida
                    t_cobro, t_detalle, t_wa = st.tabs(["💵 Registrar Abono", "📋 Historial de Cuenta", "📲 Mensaje WhatsApp"])
                    
                    with t_cobro:
                        c_m1, c_m2 = st.columns(2)
                        with c_m1:
                            moneda_abono = st.radio(
                                "Moneda en que paga el cliente:",
                                ["Dólares ($)", "Bolívares (Bs.)"],
                                horizontal=True,
                                key=f"mon_ab_{d_id}"
                            )
                        with c_m2:
                            metodo_pago_abono = st.selectbox(
                                "Vía de Pago:",
                                ["Efectivo (Divisa/USD)", "Efectivo (Bolívares)", "Pago Móvil / Transferencia", "Punto de Venta (Tarjeta)"],
                                index=0 if moneda_abono == "Dólares ($)" else 2,
                                key=f"metodo_abono_{d_id}"
                            )
                        
                        if moneda_abono == "Dólares ($)":
                            monto_abono_usd = st.number_input(
                                "Monto a abonar ($):",
                                min_value=0.01,
                                max_value=float(round(saldo_usd, 2)),
                                value=float(round(saldo_usd, 2)),
                                step=1.0,
                                format="%.2f",
                                key=f"abono_usd_{d_id}"
                            )
                            equiv_bs = monto_abono_usd * tasa_dolar
                            st.caption(f"💱 Equivalente a tasa actual: **{equiv_bs:,.2f} Bs.**")
                        else:
                            max_bs = float(round(saldo_usd * tasa_dolar, 2))
                            monto_abono_bs = st.number_input(
                                "Monto recibido en Bolívares (Bs.):",
                                min_value=1.0,
                                max_value=max(1.0, max_bs),
                                value=max(1.0, max_bs),
                                step=10.0,
                                format="%.2f",
                                key=f"abono_bs_{d_id}"
                            )
                            monto_abono_usd = round(monto_abono_bs / tasa_dolar, 2) if tasa_dolar > 0 else 0.0
                            # Evitar que por redondeo supere en 1 centavo el saldo
                            if monto_abono_usd > saldo_usd:
                                monto_abono_usd = round(saldo_usd, 2)
                            st.caption(f"💱 Descuenta de la deuda: **${monto_abono_usd:,.2f}**")
                            
                        nuevo_bal_prev = max(0.0, round(saldo_usd - monto_abono_usd, 2))
                        if nuevo_bal_prev < 0.01:
                            st.success("✅ **Este pago salda por completo la deuda ($0.00 restante).**")
                        else:
                            st.info(f"📉 **Saldo restante tras el abono:** ${nuevo_bal_prev:,.2f} *({nuevo_bal_prev * tasa_dolar:,.2f} Bs.)*")
                        
                        if st.button("✅ Confirmar y Procesar Abono", key=f"btn_abono_{d_id}", type="primary"):
                            if monto_abono_usd <= 0:
                                st.error("❌ Monto inválido.")
                            else:
                                conn = conectar_db()
                                try:
                                    cursor = conn.cursor()
                                    ahora_exacto = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                                    
                                    # Mantener trazabilidad: poner saldo en 0.0 en lugar de borrar la fila
                                    cursor.execute(
                                        "UPDATE deudas SET saldo_pendiente = ?, ultima_actualizacion = ? WHERE id = ?",
                                        (nuevo_bal_prev, ahora_exacto, d_id)
                                    )
                                    
                                    m_ef_usd = monto_abono_usd if metodo_pago_abono == "Efectivo (Divisa/USD)" else 0.0
                                    m_ef_bs = (monto_abono_usd * tasa_dolar) if metodo_pago_abono == "Efectivo (Bolívares)" else 0.0
                                    m_pm = (monto_abono_usd * tasa_dolar) if metodo_pago_abono == "Pago Móvil / Transferencia" else 0.0
                                    m_ptv = (monto_abono_usd * tasa_dolar * 0.98) if metodo_pago_abono == "Punto de Venta (Tarjeta)" else 0.0
                                    monto_ingreso_caja = monto_abono_usd if metodo_pago_abono != "Punto de Venta (Tarjeta)" else monto_abono_usd * 0.98
                                        
                                    cursor.execute("""INSERT INTO ventas_maestro 
                                        (fecha, subtotal, impuesto, total, metodo_pago, cliente, monto_efectivo_usd, monto_efectivo_bs, monto_pago_movil, monto_punto) 
                                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                        (ahora_exacto, monto_abono_usd, 0.0, monto_ingreso_caja, f"Abono - {metodo_pago_abono}", f"Abono Deuda - {cliente_actual}", m_ef_usd, m_ef_bs, m_pm, m_ptv))
                                    
                                    conn.commit()
                                finally:
                                    conn.close()
                                limpiar_caches()
                                st.success("✅ Abono registrado correctamente.")
                                st.rerun()
                                
                    with t_detalle:
                        st.caption(f"📅 Inicio de cuenta: **{fecha_origen}** · Acumulado histórico del ciclo: **${monto_orig_usd:,.2f}**")
                        
                        df_art_cli = df_all_articulos[
                            (df_all_articulos['cliente'] == cliente_actual) &
                            (df_all_articulos['fecha'] >= fecha_origen)
                        ] if not df_all_articulos.empty else pd.DataFrame()
                        
                        if not df_art_cli.empty:
                            st.markdown("**🛒 Artículos Fiados:**")
                            items_formateados = []
                            opciones_borrar_art = []
                            for _, art in df_art_cli.iterrows():
                                det_id = int(art['detalle_id'])
                                v_id_art = int(art['venta_id'])
                                p_id_art = int(art['producto_id'])
                                u_stk_art = float(art['unidades_stock'] or art['cantidad'] or 0.0)
                                p_u_usd = float(art['precio_unitario'])
                                cant = float(art['cantidad'])
                                sub_usd = round(cant * p_u_usd, 2)
                                es_pes = int(art.get('es_pesado', 0) or 0) == 1
                                cant_str = f"{cant:.3f} Kg" if es_pes else f"{int(cant)}"
                                items_formateados.append({
                                    "ID": det_id,
                                    "Fecha": str(art['fecha'])[:16],
                                    "Artículo": art['nombre'],
                                    "Cant.": cant_str,
                                    "Unit ($)": f"${p_u_usd:.2f}",
                                    "Total ($)": f"${sub_usd:.2f}",
                                    "Total (Bs.)": f"{sub_usd * tasa_dolar:,.2f}"
                                })
                                opciones_borrar_art.append({
                                    "detalle_id": det_id,
                                    "venta_id": v_id_art,
                                    "producto_id": p_id_art,
                                    "unidades_stock": u_stk_art,
                                    "monto_usd": sub_usd,
                                    "label": f"#{det_id} · {art['nombre']} ({cant_str}) — ${sub_usd:.2f} [{str(art['fecha'])[:10]}]"
                                })
                            st.dataframe(pd.DataFrame(items_formateados), use_container_width=True, hide_index=True)

                            with st.expander("🗑️ Quitar un artículo erróneo de esta cuenta", expanded=False):
                                mapa_art = {o["label"]: o for o in opciones_borrar_art}
                                sel_art_lbl = st.selectbox(
                                    "Selecciona el artículo a eliminar:",
                                    list(mapa_art.keys()),
                                    key=f"sel_art_del_{d_id}"
                                )
                                dev_stock_art = st.checkbox(
                                    "Devolver unidades/peso al stock del producto",
                                    value=True,
                                    key=f"dev_stk_art_{d_id}"
                                )
                                if st.button("🗑️ Eliminar Artículo y Descontar Saldo", key=f"btn_del_art_{d_id}", type="primary"):
                                    chosen = mapa_art[sel_art_lbl]
                                    conn = conectar_db()
                                    try:
                                        cursor = conn.cursor()
                                        ahora_exacto = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                                        monto_restar = float(chosen["monto_usd"])
                                        v_id_c = int(chosen["venta_id"])
                                        d_det_c = int(chosen["detalle_id"])

                                        cursor.execute("DELETE FROM ventas_detalle WHERE id = ?", (d_det_c,))

                                        if dev_stock_art and chosen["unidades_stock"] > 0:
                                            cursor.execute(
                                                "UPDATE productos SET stock = stock + ? WHERE id = ?",
                                                (float(chosen["unidades_stock"]), int(chosen["producto_id"]))
                                            )

                                        # Actualizar totales de la venta asociada
                                        cursor.execute("SELECT COUNT(*), COALESCE(SUM(cantidad * precio_unitario), 0.0) FROM ventas_detalle WHERE venta_id = ?", (v_id_c,))
                                        cnt_rem, sub_rem = cursor.fetchone()
                                        sub_rem = float(sub_rem or 0.0)
                                        if int(cnt_rem or 0) == 0:
                                            cursor.execute("DELETE FROM ventas_maestro WHERE id = ?", (v_id_c,))
                                        else:
                                            cursor.execute(
                                                "UPDATE ventas_maestro SET subtotal = ?, total = ? WHERE id = ?",
                                                (round(sub_rem, 2), round(sub_rem, 2), v_id_c)
                                            )

                                        # Descontar el monto del artículo del saldo pendiente y monto total del deudor
                                        cursor.execute(
                                            """UPDATE deudas
                                               SET monto_total = MAX(0.0, ROUND(monto_total - ?, 2)),
                                                   saldo_pendiente = MAX(0.0, ROUND(saldo_pendiente - ?, 2)),
                                                   ultima_actualizacion = ?
                                               WHERE id = ?""",
                                            (monto_restar, monto_restar, ahora_exacto, d_id)
                                        )
                                        conn.commit()
                                    finally:
                                        conn.close()
                                    limpiar_caches()
                                    st.success(f"Artículo eliminado y descontados ${monto_restar:.2f} de la cuenta de {cliente_actual}.")
                                    st.rerun()
                        elif row['detalles']:
                            st.info(f"📝 Detalle registrado: {row['detalles']}")
                        else:
                            st.info("Sin artículos detallados para esta cuenta.")
                            
                        df_ab_cli = df_all_abonos[
                            (df_all_abonos['cliente'] == f"Abono Deuda - {cliente_actual}") &
                            (df_all_abonos['fecha'] >= fecha_origen)
                        ] if not df_all_abonos.empty else pd.DataFrame()
                        
                        if not df_ab_cli.empty:
                            st.markdown("**🤝 Abonos Realizados en este Ciclo:**")
                            abonos_fmt = []
                            for _, ab in df_ab_cli.iterrows():
                                ab_u = float(ab['subtotal'])
                                abonos_fmt.append({
                                    "Fecha": str(ab['fecha'])[:16],
                                    "Método": str(ab['metodo_pago']).replace("Abono - ", ""),
                                    "Abonado ($)": f"${ab_u:,.2f}",
                                    "Equiv. (Bs.)": f"{ab_u * tasa_dolar:,.2f} Bs."
                                })
                            st.dataframe(pd.DataFrame(abonos_fmt), use_container_width=True, hide_index=True)
                            
                    with t_wa:
                        formato_wa = st.radio(
                            "Formato de fechas en el mensaje:",
                            ["Agrupado por día", "Fecha al lado de cada producto"],
                            horizontal=True,
                            key=f"fmt_wa_{d_id}"
                        )
                        
                        def _fmt_fecha_corta(f_str):
                            s = str(f_str)
                            try:
                                return datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S").strftime("%d/%m/%Y")
                            except Exception:
                                return s[:10]

                        def _fmt_via_abono(ab_row):
                            met = str(ab_row.get('metodo_pago', '') or '').replace("Abono - ", "").strip()
                            ab_u = float(ab_row.get('subtotal', 0.0) or 0.0)
                            if met == "Efectivo (Divisa/USD)":
                                return f"${ab_u:,.2f} _(Efectivo USD)_"
                            elif met == "Efectivo (Bolívares)":
                                m_bs = float(ab_row.get('monto_efectivo_bs', 0.0) or 0.0)
                                bs_txt = f" — {m_bs:,.2f} Bs." if m_bs > 0 else ""
                                return f"${ab_u:,.2f} _(Efectivo Bs.{bs_txt})_"
                            elif met == "Pago Móvil / Transferencia":
                                m_bs = float(ab_row.get('monto_pago_movil', 0.0) or 0.0)
                                bs_txt = f" — {m_bs:,.2f} Bs." if m_bs > 0 else ""
                                return f"${ab_u:,.2f} _(Pago Móvil / Transf.{bs_txt})_"
                            elif met == "Punto de Venta (Tarjeta)":
                                m_ptv = float(ab_row.get('monto_punto', 0.0) or 0.0)
                                m_bruto_bs = (m_ptv / 0.98) if m_ptv > 0 else 0.0
                                bs_txt = f" — {m_bruto_bs:,.2f} Bs." if m_bruto_bs > 0 else ""
                                return f"${ab_u:,.2f} _(Punto de Venta{bs_txt})_"
                            return f"${ab_u:,.2f} _({met})_" if met else f"${ab_u:,.2f}"

                        lineas_wa = [
                            f"Hola *{cliente_actual}*, saludos de *Punto Yali* 👋",
                            f"Te compartimos el resumen de tu cuenta pendiente al día *{datetime.now().strftime('%d/%m/%Y')}*:",
                            ""
                        ]
                        if not df_art_cli.empty:
                            df_wa = df_art_cli.copy()
                            df_wa['_fecha_dia'] = df_wa['fecha'].apply(_fmt_fecha_corta)
                            
                            if formato_wa == "Agrupado por día":
                                for dia_lbl, grp in df_wa.groupby('_fecha_dia', sort=False):
                                    subtotal_dia = sum(
                                        float(r['cantidad']) * float(r['precio_unitario'])
                                        for _, r in grp.iterrows()
                                    )
                                    lineas_wa.append(f"📅 *{dia_lbl}* (Subtotal: ${subtotal_dia:.2f}):")
                                    for _, art in grp.iterrows():
                                        cant = float(art['cantidad'])
                                        sub_u = cant * float(art['precio_unitario'])
                                        es_pes = int(art.get('es_pesado', 0) or 0) == 1
                                        c_lbl = f"{cant:.3f}Kg" if es_pes else f"{int(cant)}x"
                                        lineas_wa.append(f"  • {c_lbl} {art['nombre']}: ${sub_u:.2f}")
                                    lineas_wa.append("")
                            else:
                                for _, art in df_wa.iterrows():
                                    cant = float(art['cantidad'])
                                    sub_u = cant * float(art['precio_unitario'])
                                    es_pes = int(art.get('es_pesado', 0) or 0) == 1
                                    c_lbl = f"{cant:.3f}Kg" if es_pes else f"{int(cant)}x"
                                    lineas_wa.append(f"• {c_lbl} {art['nombre']} _({art['_fecha_dia']})_: ${sub_u:.2f}")
                                lineas_wa.append("")

                        if not df_ab_cli.empty:
                            df_ab_wa = df_ab_cli.sort_values(by="fecha", ascending=True)
                            lineas_wa.append("✅ *Abonos Realizados:*")
                            for _, ab in df_ab_wa.iterrows():
                                f_ab_corta = _fmt_fecha_corta(ab['fecha'])
                                detalle_ab = _fmt_via_abono(ab)
                                lineas_wa.append(f"  • {f_ab_corta}: -{detalle_ab}")
                            lineas_wa.append("")

                        lineas_wa.append(f"💰 *Saldo Pendiente:* ${saldo_usd:,.2f} ({saldo_bs:,.2f} Bs. a tasa {tasa_dolar:,.2f})")
                        lineas_wa.append("¡Gracias por tu preferencia! 🙏")
                        
                        st.code("\n".join(lineas_wa), language=None)
    else:
        st.success("🎉 ¡Todos los clientes están al día!")

# ==========================================
# MÓDULO: MANTENIMIENTO
# ==========================================
elif modulo == "🛠️ Mantenimiento de Sistema":
    st.title("🛠️ Mantenimiento del Sistema")
    st.caption("Herramientas de control administrativo y corrección de registros.")
    
    tab_borrado, tab_limpieza = st.tabs(["🎯 Borrado Quirúrgico", "🧹 Reseteo Total"])
    
    with tab_borrado:
        st.subheader("Eliminar Registros Específicos")
        st.write("Selecciona y elimina transacciones erróneas o deudas fantasma de forma directa.")
        
        col1, col2 = st.columns(2)
        
        with col1:
            st.markdown("#### 1️⃣ Venta o Abono")
            df_ventas_err = consultar_df("SELECT id, fecha, metodo_pago, subtotal, total, cliente FROM ventas_maestro ORDER BY id DESC LIMIT 20")
            
            if not df_ventas_err.empty:
                st.dataframe(df_ventas_err, use_container_width=True, hide_index=True)
                id_venta_del = st.selectbox("ID de la Venta/Abono a borrar:", df_ventas_err['id'].tolist())
                ajustar_deuda_y_stock = st.checkbox("Restar de la deuda (si era Fiado) y devolver stock", value=True, key="chk_aj_venta")
                
                if st.button("🗑️ Borrar Venta Seleccionada", type="primary"):
                    conn = conectar_db()
                    try:
                        cursor = conn.cursor()
                        v_id_int = int(id_venta_del)
                        cursor.execute("SELECT metodo_pago, subtotal, cliente, fecha FROM ventas_maestro WHERE id=?", (v_id_int,))
                        v_row = cursor.fetchone()
                        
                        cursor.execute("SELECT producto_id, COALESCE(unidades_stock, cantidad) FROM ventas_detalle WHERE venta_id=?", (v_id_int,))
                        det_rows = cursor.fetchall()
                        
                        if ajustar_deuda_y_stock and det_rows:
                            for p_id_d, u_stk_d in det_rows:
                                if p_id_d is not None and u_stk_d:
                                    cursor.execute("UPDATE productos SET stock = stock + ? WHERE id = ?", (float(u_stk_d), int(p_id_d)))
                        
                        if ajustar_deuda_y_stock and v_row and v_row[0] == "Fiado (Crédito)" and v_row[2]:
                            monto_fiado_borrar = float(v_row[1] or 0.0)
                            cli_fiado = v_row[2]
                            cursor.execute("""
                                UPDATE deudas
                                SET monto_total = MAX(0.0, monto_total - ?),
                                    saldo_pendiente = MAX(0.0, saldo_pendiente - ?),
                                    ultima_actualizacion = ?
                                WHERE cliente = ? AND saldo_pendiente >= 0.01
                            """, (monto_fiado_borrar, monto_fiado_borrar, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), cli_fiado))
                        
                        cursor.execute("DELETE FROM ventas_detalle WHERE venta_id=?", (v_id_int,))
                        cursor.execute("DELETE FROM ventas_maestro WHERE id=?", (v_id_int,))
                        conn.commit()
                    finally:
                        conn.close()
                    limpiar_caches()
                    st.success(f"Venta/Abono {id_venta_del} eliminado y deuda/stock sincronizados.")
                    st.rerun()
            else:
                st.info("No hay ventas registradas recientemente.")
                
        with col2:
            st.markdown("#### 2️⃣ Deuda / Fiado")
            df_deudas_err = consultar_df("SELECT id, cliente, monto_total, saldo_pendiente FROM deudas ORDER BY id DESC")
            
            if not df_deudas_err.empty:
                st.dataframe(df_deudas_err, use_container_width=True, hide_index=True)
                id_deuda_del = st.selectbox("ID de la Deuda a borrar:", df_deudas_err['id'].tolist())
                
                if st.button("🗑️ Borrar Deuda Seleccionada", type="primary"):
                    conn = conectar_db()
                    try:
                        cursor = conn.cursor()
                        cursor.execute("DELETE FROM deudas WHERE id=?", (int(id_deuda_del),))
                        conn.commit()
                    finally:
                        conn.close()
                    limpiar_caches()
                    st.success(f"Deuda {id_deuda_del} eliminada del registro.")
                    st.rerun()
            else:
                st.info("No hay deudas registradas actualmente.")

    with tab_limpieza:
        st.warning("⚠️ **¡Atención!** Esta sección borra todos los movimientos financieros, ventas, egresos y deudas de golpe. El inventario de productos se mantiene intacto.")
        confirmar_limpieza = st.checkbox("Entiendo las consecuencias y deseo borrar TODOS los movimientos financieros permanentemente.")
        
        if st.button("🚨 BORRAR MOVIMIENTOS FINANCIEROS", disabled=not confirmar_limpieza, type="primary"):
            conn = conectar_db()
            try:
                cursor = conn.cursor()
                tablas_a_limpiar = [
                    'ventas_maestro', 'ventas_detalle', 'egresos_maestro', 
                    'egresos_detalle', 'deudas', 'historial_inventario', 'notas_generales', 'cierres_diarios', 'movimientos_capital', 'prestamos_personales'
                ]
                for tabla in tablas_a_limpiar:
                    try:
                        cursor.execute(f"DELETE FROM {tabla}")
                    except Exception:
                        pass
                conn.commit()
            finally:
                conn.close()
            limpiar_caches()
            st.success("✅ Sistema limpiado por completo.")
            st.balloons()

# ==========================================
# MÓDULO: HISTORIAL DE CIERRES
# ==========================================
elif modulo == "📜 Historial de Cierres":
    st.title("📜 Historial de Cierres")
    
    df_cierres = cargar_cierres()
    
    if not df_cierres.empty:
        st.dataframe(df_cierres, use_container_width=True, hide_index=True)
        
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df_cierres.to_excel(writer, index=False, sheet_name='Cierres')
            
        st.download_button(
            label="📊 Descargar Excel",
            data=output.getvalue(),
            file_name=f"Cierres_{datetime.now().strftime('%Y%m%d')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary"
        )
    else:
        st.info("No hay cierres registrados.")
