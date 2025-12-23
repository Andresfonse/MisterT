import requests
import time
import os
import zipfile
import pyodbc
import json
from pathlib import Path
from datetime import datetime, timedelta
import re
import win32com.client  # Outlook COM
from collections import defaultdict
import sys
from mutagen.mp3 import MP3  # Para obtener duración del MP3
import threading

# ===========================
# CONFIGURACIÓN
# ===========================
TOKEN_URL = "https://cac-abogados-davivienda.gocontact.com/poll/auth/token"
LOGIN_URL = "https://cac-abogados-davivienda.gocontact.com/fs/php/action_user.php"
INDEX_URL = "https://cac-abogados-davivienda.gocontact.com/index.php"
MAESTRA_API = "https://cac-abogados-davivienda.gocontact.com/poll/api/tables/maestra_gestion"
CALLS_API = "https://cac-abogados-davivienda.gocontact.com/poll/api/calls"

BASIC_USER = "api_cac@cac-abogados-davivienda.gocontact.com"
BASIC_PASS = "&x/TKHY49qcnxNRr"

# SQL SERVER - NUEVA TABLA
SQL_SERVER = "172.16.11.160"
SQL_DATABASE = "Data Warehouse"
SQL_TABLE = "GESTION_GO_CONTACT_DAVIVIENDA_AVIL"  # CAMBIO: Nueva tabla
SQL_USERNAME = "cgelvis"
SQL_PASSWORD = "Cac2023*"

# RUTA DE DESTINO - NUEVA UBICACIÓN
OUTPUT_DIR = r"\\172.16.11.212\cubo_davivienda2\History74720061[10]"  # CAMBIO: Nueva ruta
TEMP_DIR = str(Path.home() / "Downloads" / "temp_grabaciones")
ZIP_NAME = "GRABACIONES_INGESTA_CDVL.ZIP"
DOWNLOADED_FILE = r"\\172.16.11.212\sig\4. Base de datos\2025\9. septiembre\DAVIVIENDA\BI_DAV\grabaciones_descargadas_avil.txt"
ID_COUNTER_FILE = r"\\172.16.11.212\sig\4. Base de datos\2025\9. septiembre\DAVIVIENDA\BI_DAV\ultimo_id_json_avil.txt"


# CONFIGURACIÓN DE CORREO OUTLOOK
EMAIL_TO = ("analista_reporting1@abogadoscac.com.co")
EMAIL_CC = ""

# Ciclo de 12 horas (43200 segundos)
SLEEP_SECONDS = 43200

# ID incremental inicial
ID_INICIAL = 2531365

os.makedirs(TEMP_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)

if not os.path.exists(DOWNLOADED_FILE):
    open(DOWNLOADED_FILE, "w").close()

# ===========================
# GESTIÓN DE ID INCREMENTAL
# ===========================
def cargar_ultimo_id():
    """Carga el último ID usado desde el archivo"""
    if os.path.exists(ID_COUNTER_FILE):
        try:
            with open(ID_COUNTER_FILE, "r") as f:
                return int(f.read().strip())
        except:
            return ID_INICIAL
    return ID_INICIAL

def guardar_ultimo_id(id_actual):
    """Guarda el último ID usado en el archivo"""
    with open(ID_COUNTER_FILE, "w") as f:
        f.write(str(id_actual))

def obtener_siguiente_id():
    """Obtiene el siguiente ID incremental y lo guarda"""
    ultimo_id = cargar_ultimo_id()
    siguiente_id = ultimo_id + 1
    guardar_ultimo_id(siguiente_id)
    return siguiente_id

# ===========================
# UTILIDADES
# ===========================
def limpiar_link(url: str) -> str:
    """
    Asegura que la URL esté en formato correcto.
    Si viene sin dominio, agrega el dominio base.
    """
    if not url:
        return url
    
    url = url.strip()
    
    # Si ya tiene el protocolo, retornarla tal cual
    if url.startswith("http://") or url.startswith("https://"):
        return url
    
    # Si empieza con /poll/, quitarlo
    if url.startswith("/poll/"):
        url = url.replace("/poll/", "/", 1)
    
    # Si no tiene dominio, agregarlo
    if url.startswith("/"):
        url = "https://cac-abogados-davivienda.gocontact.com" + url
    
    return url

def limpiar_fecha_para_nombre(fecha_str: str) -> str:
    if not fecha_str:
        return ""
    fecha_limpia = fecha_str.replace("-", "").replace("/", "").replace(":", "").replace(" ", "").replace("_", "")
    return fecha_limpia.strip()

def formatear_fecha_para_json(fecha_str: str) -> str:
    """Formatea fecha para JSON: 2025-12-17 14:30:45 → 2025-12-17-14-30-45"""
    if not fecha_str:
        return ""
    if isinstance(fecha_str, datetime):
        return fecha_str.strftime("%Y-%m-%d-%H-%M-%S")
    try:
        # Intentar parsear diferentes formatos
        fecha_limpia = str(fecha_str).strip()
        
        # Formato: 2025-12-17 14:30:45
        if " " in fecha_limpia:
            dt = datetime.strptime(fecha_limpia, "%Y-%m-%d %H:%M:%S")
            return dt.strftime("%Y-%m-%d-%H-%M-%S")
        
        # Formato: 2025/12/17 14:30:45
        if "/" in fecha_limpia:
            dt = datetime.strptime(fecha_limpia, "%Y/%m/%d %H:%M:%S")
            return dt.strftime("%Y-%m-%d-%H-%M-%S")
        
        return fecha_limpia
    except:
        return str(fecha_str)

def extraer_carpeta_de_link(link: str) -> str:
    """Extrae la carpeta del link de grabación"""
    patron = r'/\d{4}/([A-Za-z]{3})/(\d{1,2})/'
    match = re.search(patron, link)
    
    if match:
        mes = match.group(1)
        dia = match.group(2)
        return f"{mes} {dia}"
    
    return datetime.now().strftime("%b %-d" if os.name != 'nt' else "%b %#d")

def cargar_links_descargados() -> set:
    descargados = set()
    if os.path.exists(DOWNLOADED_FILE):
        with open(DOWNLOADED_FILE, "r", encoding="utf-8") as f:
            descargados = set(l.strip() for l in f if l.strip())
    return descargados

def registrar_link_descargado(link: str):
    with open(DOWNLOADED_FILE, "a", encoding="utf-8") as f:
        f.write(link + "\n")

def obtener_duracion_mp3(mp3_path: str) -> str:
    """Obtiene la duración del archivo MP3 en segundos"""
    try:
        audio = MP3(mp3_path)
        duracion_segundos = int(audio.info.length)
        print(f"[INFO] Duración del MP3: {duracion_segundos} segundos")
        return str(duracion_segundos)
    except Exception as e:
        print(f"[WARN] No se pudo obtener duración del MP3: {e}")
        return "0"

# ===========================
# ANÁLISIS DESDE SQL SERVER (NUEVA TABLA)
# ===========================
def obtener_estadisticas_desde_sql() -> dict:
    """
    Consulta SQL Server para obtener estadísticas de archivos por carpeta.
    ADAPTADO PARA LA NUEVA TABLA: GESTION_GO_CONTACT_DAVIVIENDA_AVIL
    """
    stats = {}
    
    try:
        conn_str = (
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER={SQL_SERVER};"
            f"DATABASE={SQL_DATABASE};"
            f"UID={SQL_USERNAME};"
            f"PWD={SQL_PASSWORD}"
        )
        conn = pyodbc.connect(conn_str)
        cursor = conn.cursor()
        
        # Query adaptada a la nueva tabla
        query = f"""
        WITH CTE AS (
            SELECT 
                Ruta_de_la_grabacion,
                SUBSTRING(
                    Ruta_de_la_grabacion,
                    CHARINDEX('/Dec/', Ruta_de_la_grabacion) + 5,
                    CHARINDEX('/', Ruta_de_la_grabacion, CHARINDEX('/Dec/', Ruta_de_la_grabacion) + 5) 
                        - (CHARINDEX('/Dec/', Ruta_de_la_grabacion) + 5)
                ) AS dia
            FROM [dbo].[{SQL_TABLE}]
            WHERE Ruta_de_la_grabacion LIKE '%/Dec/%'
        )
        SELECT 
            CONCAT('Dec/', dia) AS Dia,
            COUNT(DISTINCT Ruta_de_la_grabacion) AS MP3_JSON
        FROM CTE
        GROUP BY dia
        ORDER BY TRY_CAST(dia AS INT);
        """
        
        cursor.execute(query)
        rows = cursor.fetchall()
        
        for row in rows:
            carpeta = row[0]  # Dec/1, Dec/2, etc.
            count = row[1]    # Cantidad de archivos
            
            stats[carpeta] = {
                'mp3': count,
                'json': count
            }
        
        conn.close()
        print(f"[INFO] Estadísticas obtenidas desde SQL: {len(stats)} carpetas encontradas")
        
    except Exception as e:
        print(f"[ERROR] No se pudo obtener estadísticas desde SQL: {e}")
        import traceback
        traceback.print_exc()
    
    return stats

# ===========================
# ENVÍO DE CORREO CON OUTLOOK
# ===========================
def crear_html_reporte(stats: dict, zip_path: str, fecha: str) -> str:
    """Crea el HTML del correo con formato profesional y tabla de estadísticas"""
    carpetas_ordenadas = sorted(stats.keys())
    
    total_mp3 = sum(s['mp3'] for s in stats.values())
    total_json = sum(s['json'] for s in stats.values())
    
    filas_html = ""
    for carpeta in carpetas_ordenadas:
        mp3_count = stats[carpeta]['mp3']
        json_count = stats[carpeta]['json']
        filas_html += f"""
        <tr>
            <td style="padding: 12px; border-bottom: 1px solid #e0e0e0;">{carpeta}</td>
            <td style="padding: 12px; text-align: center; border-bottom: 1px solid #e0e0e0;">{mp3_count}</td>
            <td style="padding: 12px; text-align: center; border-bottom: 1px solid #e0e0e0;">{json_count}</td>
        </tr>
        """
    
    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <style>
            body {{
                font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
                line-height: 1.6;
                color: #333333;
                max-width: 800px;
                margin: 0 auto;
                padding: 20px;
            }}
            .header {{
                background: linear-gradient(135deg, #1e3c72 0%, #2a5298 100%);
                color: white;
                padding: 30px;
                border-radius: 10px 10px 0 0;
                text-align: center;
            }}
            .content {{
                background: #ffffff;
                padding: 30px;
                border: 1px solid #e0e0e0;
                border-top: none;
            }}
            .info-box {{
                background: #f8f9fa;
                border-left: 4px solid #2a5298;
                padding: 15px;
                margin: 20px 0;
                border-radius: 4px;
            }}
            .info-box strong {{
                color: #1e3c72;
            }}
            table {{
                width: 100%;
                border-collapse: collapse;
                margin: 20px 0;
                box-shadow: 0 2px 4px rgba(0,0,0,0.1);
            }}
            thead {{
                background: #2a5298;
                color: white;
            }}
            thead th {{
                padding: 15px;
                text-align: left;
                font-weight: 600;
                text-transform: uppercase;
                font-size: 12px;
                letter-spacing: 0.5px;
            }}
            tbody tr:nth-child(even) {{
                background: #f8f9fa;
            }}
            tbody tr:hover {{
                background: #e3f2fd;
            }}
            .totals {{
                background: #1e3c72;
                color: white;
                font-weight: 600;
            }}
            .totals td {{
                padding: 15px !important;
            }}
            .footer {{
                background: #f8f9fa;
                padding: 20px;
                border-radius: 0 0 10px 10px;
                text-align: center;
                color: #666;
                font-size: 12px;
                border: 1px solid #e0e0e0;
                border-top: none;
            }}
            .success-badge {{
                display: inline-block;
                background: #28a745;
                color: white;
                padding: 5px 15px;
                border-radius: 20px;
                font-size: 12px;
                font-weight: 600;
                margin: 10px 0;
            }}
        </style>
    </head>
    <body>
        <div class="header">
            <div class="success-badge">✓ PROCESO COMPLETADO</div>
        </div>
        
        <div class="content">
            <p>Cordial saludo,</p>
            
            <p>Por medio del presente correo, nos permitimos informar que el proceso de carga 
            de grabaciones telefónicas ha sido <strong>completado exitosamente</strong> el día de hoy.</p>
            
            <div class="info-box">
                <strong>📁 Ubicación del archivo:</strong><br>
                <code>{zip_path}</code>
            </div>
            
            <div class="info-box">
                <strong>📅 Fecha de generación:</strong> {fecha}<br>
                <strong>📦 Nombre del archivo:</strong> {ZIP_NAME}
            </div>
            
            <h3 style="color: #1e3c72; border-bottom: 2px solid #2a5298; padding-bottom: 10px;">
                Detalle de Archivos por Carpeta
            </h3>
            
            <table>
                <thead>
                    <tr>
                        <th>Carpeta</th>
                        <th style="text-align: center;">Archivos MP3</th>
                        <th style="text-align: center;">Archivos JSON</th>
                    </tr>
                </thead>
                <tbody>
                    {filas_html}
                    <tr class="totals">
                        <td><strong>TOTAL GENERAL</strong></td>
                        <td style="text-align: center;"><strong>{total_mp3}</strong></td>
                        <td style="text-align: center;"><strong>{total_json}</strong></td>
                    </tr>
                </tbody>
            </table>
            
            <p style="margin-top: 30px;">
                Los archivos se encuentran organizados por fecha dentro del archivo ZIP, 
                facilitando su consulta y procesamiento posterior.
            </p>
            
            <p>Quedamos atentos a cualquier observación o requerimiento adicional, se envía la ruta adjuntada para que la puedan tomar.</p>
            
            <p style="margin-top: 30px;">
                <strong>Atentamente,</strong><br>
                <span style="color: #1e3c72; font-weight: 600;">Cristian De Avila</span><br>
                <span style="color: #666; font-size: 14px;">Analista Business Intelligence - CAC Abogados</span><br>
                <span style="color: #666; font-size: 14px;">Better Th U</span>
            </p>
        </div>
        
        <div class="footer">
            <p style="margin: 5px 0;">
                <strong>Este es un correo automático generado por el sistema.</strong>
            </p>
            <p style="margin: 5px 0; color: #999;">
                Por favor no responder a este mensaje.
            </p>
        </div>
    </body>
    </html>
    """
    
    return html

def enviar_correo_outlook(zip_path: str):
    """Envía el correo usando Outlook COM directamente"""
    try:
        print("\n[CORREO] Preparando envío de reporte por Outlook...")
        
        stats = obtener_estadisticas_desde_sql()
        
        if not stats:
            print("[CORREO] No hay datos en SQL para reportar. No se enviará correo.")
            return False
        
        print("[CORREO] Conectando con Outlook...")
        outlook = win32com.client.Dispatch('Outlook.Application')
        mail = outlook.CreateItem(0)
        
        to_addresses = ";".join(EMAIL_TO) if isinstance(EMAIL_TO, tuple) else EMAIL_TO
        mail.To = to_addresses
        
        if isinstance(EMAIL_CC, (tuple, list)):
            mail.CC = ";".join(EMAIL_CC)
        else:
            mail.CC = EMAIL_CC
        
        fecha_hoy = datetime.now().strftime('%d/%m/%Y')
        mail.Subject = f"✓ Reporte de Carga - Grabaciones Davivienda - {fecha_hoy}"
        
        fecha_actual = datetime.now().strftime('%d de %B de %Y - %H:%M:%S')
        html_content = crear_html_reporte(stats, zip_path, fecha_actual)
        
        mail.HTMLBody = html_content
        
        print(f"[CORREO] Enviando correo a: {mail.To}")
        print(f"[CORREO] Con copia a: {mail.CC}")
        mail.Send()
        
        print(f"[CORREO] ✓ Correo enviado exitosamente por Outlook")
        return True
        
    except Exception as e:
        print(f"[CORREO] ❌ Error al enviar correo por Outlook: {e}")
        import traceback
        traceback.print_exc()
        return False

# ===========================
# SQL SERVER - NUEVA ESTRUCTURA
# ===========================
def obtener_nuevos_links_from_sql():
    """
    Obtiene registros de la NUEVA TABLA: GESTION_GO_CONTACT_DAVIVIENDA_AVIL
    """
    conn_str = (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={SQL_SERVER};"
        f"DATABASE={SQL_DATABASE};"
        f"UID={SQL_USERNAME};"
        f"PWD={SQL_PASSWORD}"
    )
    conn = pyodbc.connect(conn_str)
    cursor = conn.cursor()
    
    # Query adaptada a la nueva estructura
    query = f"""
        SELECT 
            UUID_de_llamada,
            Call_start,
            Ruta_de_la_grabacion,
            Talk_Time,
            IDENTIFICACION,
            Phone,
            TIPO_ID,
            Owner_Type,
            Nivel_2,
            Obligaciones
        FROM [dbo].[{SQL_TABLE}]
        WHERE Ruta_de_la_grabacion IS NOT NULL 
        AND Ruta_de_la_grabacion <> ''
        AND IDENTIFICACION IS NOT NULL
        AND IDENTIFICACION <> ''
    """
    
    cursor.execute(query)
    rows = cursor.fetchall()
    conn.close()
    
    descargadas = cargar_links_descargados()
    pendientes = []
    links_vistos = set()
    
    for row in rows:
        (uuid, call_start, ruta_grabacion, talk_time, identificacion,
         phone, tipo_id, owner_type, nivel_2, obligaciones) = row
        
        link_clean = limpiar_link(ruta_grabacion)
        
        if link_clean not in descargadas and link_clean not in links_vistos:
            links_vistos.add(link_clean)
            
            fecha_nombre = limpiar_fecha_para_nombre(str(call_start))
            fecha_json = formatear_fecha_para_json(call_start)
            carpeta = extraer_carpeta_de_link(link_clean)
            
            pendientes.append({
                "uuid": str(uuid),
                "casa_cobranza": "Cac",  # Por defecto
                "id_llamada": str(uuid),
                "tipo_id_cliente": str(tipo_id) if tipo_id else "CC",
                "id_cliente": str(identificacion) if identificacion else "",
                "tipo_id_asesor": "CC",  # Por defecto
                "id_asesor": "",  # No disponible en nueva tabla
                "fecha_llamada_nombre": fecha_nombre,
                "fecha_llamada_json": fecha_json,
                "duracion": str(talk_time) if talk_time else "",
                "tipo_resultado": str(nivel_2) if nivel_2 else "",
                "no_obligacion": str(obligaciones) if obligaciones else "",
                "se_corto": "",  # No disponible en nueva tabla
                "tipo_interaccion": str(owner_type) if owner_type else "",
                "link": link_clean,
                "carpeta": carpeta,
                "telefono": str(phone) if phone else ""
            })
    
    return pendientes

# ===========================
# GO CONTACT
# ===========================
def obtener_token():
    print("[INFO] Solicitando token Bearer...")
    r = requests.post(TOKEN_URL, auth=(BASIC_USER, BASIC_PASS), timeout=20)
    r.raise_for_status()
    data = r.json()
    token = data.get("token") or data.get("access_token") or data.get("Token")
    if not token:
        raise Exception("No se obtuvo token desde la API.")
    print("[OK] Token obtenido.")
    return token

def login_user(session: requests.Session, token: str):
    payload = {
        "portableagent": "true",
        "action": "loginUser",
        "username": "api@cac-abogados-davivienda.gocontact.com",
        "password": "23a763b81da6646646ad865b53ebb68ed71d7c53484dc0b116b8f4c1e4780495bde78aca2ec8a0344688f683fefe57f3928cc9055e4e7b0825e3d4946e54da62"
    }
    headers = {"Authorization": f"Bearer {token}"}
    
    for intento in range(1, 4):
        print(f"[INFO] POST loginUser intento {intento}/3...")
        try:
            r = session.post(LOGIN_URL, data=payload, headers=headers, timeout=20)
            if r.status_code == 200:
                print("[OK] loginUser OK.")
                return True
            else:
                print(f"[WARN] loginUser status {r.status_code} (intento {intento})")
        except Exception as e:
            print("[ERROR] login_user:", e)
        time.sleep(1)
    
    raise Exception("No se pudo autenticar con loginUser tras 3 intentos.")

def estabilizar_sesion(session: requests.Session, token: str):
    try:
        session.post(INDEX_URL, headers={"Authorization": f"Bearer {token}"}, timeout=10)
        print("[INFO] index.php invocado.")
    except Exception as e:
        print("[WARN] fallo estabilizar sesión:", e)

_maestra_cache = None
_maestra_cache_ts = 0
MAESTRA_CACHE_TTL = 60

def obtener_maestra(session: requests.Session, token: str):
    global _maestra_cache, _maestra_cache_ts
    now = time.time()
    if _maestra_cache and (now - _maestra_cache_ts) < MAESTRA_CACHE_TTL:
        return _maestra_cache
    
    try:
        r = session.get(MAESTRA_API, headers={"Authorization": f"Bearer {token}"}, timeout=20)
        r.raise_for_status()
        data = r.json()
        if isinstance(data, dict) and "data" in data:
            rows = data["data"]
        elif isinstance(data, list):
            rows = data
        else:
            rows = []
    except Exception as e:
        print(f"[ERROR] Falló al obtener Maestra API: {e}")
        rows = []
    
    _maestra_cache = rows
    _maestra_cache_ts = now
    return rows

def buscar_telefono_por_uuid(session: requests.Session, token: str, uuid: str, telefono_sql: str):
    """
    Busca teléfono. Primero intenta usar el teléfono de SQL.
    Si no existe, busca en Maestra y luego en API /calls
    """
    # Si ya tenemos teléfono de SQL, usarlo
    if telefono_sql and telefono_sql.strip():
        print(f"[OK] Teléfono desde SQL para UUID {uuid}: {telefono_sql}")
        return str(telefono_sql).strip()
    
    print(f"[INFO] Teléfono vacío en SQL. Buscando en Maestra/API para UUID {uuid}...")
    
    try:
        rows = obtener_maestra(session, token)
        TELEFONO_CAMPOS = [
            "telefono_al_que_llamo", "telefono", "Telefono", 
            "phone", "Phone", "celular"
        ]
        
        for r in rows:
            if not isinstance(r, dict):
                continue
            r_uuid = r.get("uuid") or r.get("UUID") or r.get("Uuid")
            if r_uuid and str(r_uuid) == str(uuid):
                telefono = None
                for campo in TELEFONO_CAMPOS:
                    telefono = r.get(campo)
                    if telefono:
                        break
                if telefono:
                    print(f"[OK] Teléfono encontrado en Maestra para UUID {uuid}: {telefono}")
                    return str(telefono).strip()
        
        print(f"[INFO] UUID {uuid} no encontrado en Maestra. Consultando API /calls...")
    except Exception as e:
        print(f"[WARN] Error al buscar en Maestra: {e}")
    
    try:
        params = {"uuid": uuid, "language": "en"}
        headers = {"Authorization": f"Bearer {token}"}
        r = session.get(CALLS_API, params=params, headers=headers, timeout=20)
        r.raise_for_status()
        data = r.json()
        
        if isinstance(data, list) and len(data) > 0:
            for item in data:
                if isinstance(item, dict) and "calls" in item:
                    calls = item["calls"]
                    if isinstance(calls, list) and len(calls) > 0:
                        contact_phone = calls[0].get("contact_phone")
                        if contact_phone:
                            print(f"[OK] Teléfono encontrado en API /calls para UUID {uuid}: {contact_phone}")
                            return str(contact_phone).strip()
        
        print(f"[WARN] No se encontró contact_phone en la respuesta de /calls para UUID {uuid}")
        return "sintelf_api_vacio"
    except Exception as e:
        print(f"[ERROR] Error al consultar API /calls para UUID {uuid}: {e}")
        return "sintelf_api_error"

def obtener_duracion_de_api(session: requests.Session, token: str, uuid: str):
    """Busca la duración (talk_time > 0) en el API /calls"""
    try:
        params = {"uuid": uuid, "language": "en"}
        headers = {"Authorization": f"Bearer {token}"}
        r = session.get(CALLS_API, params=params, headers=headers, timeout=20)
        r.raise_for_status()
        data = r.json()
        
        if isinstance(data, list) and len(data) > 0:
            for item in data:
                if isinstance(item, dict) and "calls" in item:
                    calls = item["calls"]
                    if isinstance(calls, list):
                        for call in calls:
                            talk_time = call.get("talk_time", 0)
                            if talk_time and int(talk_time) > 0:
                                print(f"[OK] Duración encontrada en API /calls para UUID {uuid}: {talk_time}s")
                                return str(talk_time)
        
        print(f"[INFO] No se encontró talk_time > 0 en API /calls para UUID {uuid}")
        return None
    except Exception as e:
        print(f"[WARN] Error al buscar duración en API /calls: {e}")
        return None

# ===========================
# DESCARGA Y JSON
# ===========================
def descargar_mp3(session, token, original_url, uuid, destino, filename):
    """Descarga el archivo MP3 con reintentos y URLs alternativas"""
    headers = {"Authorization": f"Bearer {token}"}
    
    # Asegurar que original_url tenga el dominio completo
    if not original_url.startswith("http"):
        original_url = "https://cac-abogados-davivienda.gocontact.com" + original_url
    
    # Construir URL fallback
    base_domain = "https://cac-abogados-davivienda.gocontact.com"
    fallback_url = f"{base_domain}/poll/fs/sound/call/{uuid}.mp3"
    
    urls_a_intentar = [
        ("ORIGINAL", original_url),
        ("FALLBACK_UUID", fallback_url)
    ]
    
    for source, url_a_intentar in urls_a_intentar:
        print(f"[INFO] Intentando descarga ({source}): {url_a_intentar}")
        for intento in range(1, 3):
            try:
                r = session.get(url_a_intentar, headers=headers, stream=True, timeout=60)
                if r.status_code == 404:
                    print(f"[WARN] 404 Not Found en intento {intento} con URL {source}. Probando siguiente URL/reintento...")
                    break
                r.raise_for_status()
                
                with open(destino, "wb") as f:
                    for chunk in r.iter_content(16 * 1024):
                        if chunk:
                            f.write(chunk)
                
                print(f"[OK] ✓ Descargado exitosamente ({source}): {filename}")
                return True
            except requests.exceptions.HTTPError as http_err:
                print(f"[ERROR] HTTP Error ({source}, Intento {intento}): {http_err} - Status: {r.status_code}")
                time.sleep(1)
            except Exception as e:
                print(f"[ERROR] Excepción al descargar ({source}, Intento {intento}): {e}")
                time.sleep(1)
    
    print(f"[ERROR] ❌ Fallo al descargar: {filename} - Ambas URLs fallaron.")
    return False

def crear_json(item: dict, filename_base: str, temp_dir: str, id_llamada_incremental: str, duracion_final: str):
    json_data = {
        "Casa de cobranza": item["casa_cobranza"],
        "ID Llamada": id_llamada_incremental,
        "Tipo ID Cliente": item["tipo_id_cliente"],
        "ID Cliente": item["id_cliente"],
        "Tipo ID Asesor": item["tipo_id_asesor"],
        "ID Asesor": item["id_asesor"],
        "Fecha Llamada": item["fecha_llamada_json"],
        "Duracion": duracion_final,
        "Tipo de Resultado": item["tipo_resultado"],
        "No. de Obligacion": item["no_obligacion"],
        "SI se corto o NO la llamada.": item["se_corto"],
        "Tipo de Interaccion": item["tipo_interaccion"]
    }
    
    json_filename = filename_base + ".json"
    json_path = os.path.join(temp_dir, json_filename)
    
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(json_data, f, indent=4, ensure_ascii=False)
    
    print(f"[OK] ✓ JSON creado: {json_filename} con ID Llamada: {id_llamada_incremental}")
    return json_path

def actualizar_zip_incremental(dest_dir: str, temp_dir: str, carpetas_archivos: dict):
    zip_path = os.path.join(dest_dir, ZIP_NAME)
    modo = 'a' if os.path.exists(zip_path) else 'w'
    
    with zipfile.ZipFile(zip_path, modo, zipfile.ZIP_DEFLATED) as z:
        archivos_existentes = set(z.namelist()) if modo == 'a' else set()
        
        for carpeta, archivos in carpetas_archivos.items():
            for archivo in archivos:
                arcname = f"{carpeta}/{archivo}"
                
                if arcname not in archivos_existentes:
                    archivo_path = os.path.join(temp_dir, archivo)
                    if os.path.exists(archivo_path):
                        z.write(archivo_path, arcname=arcname)
                        print(f"[ZIP] Agregado: {arcname}")
    
    for f in os.listdir(temp_dir):
        try:
            os.remove(os.path.join(temp_dir, f))
        except:
            pass
    
    return zip_path

def recrear_zip_desde_cero():
    zip_path = os.path.join(OUTPUT_DIR, ZIP_NAME)
    
    print("\n" + "=" * 60)
    print("⚠️  ADVERTENCIA: RECREAR ZIP DESDE CERO")
    print("=" * 60)
    print("Esta acción eliminará:")
    print(f"  • El archivo ZIP actual: {ZIP_NAME}")
    print(f"  • El registro de descargas: {DOWNLOADED_FILE}")
    print(f"  • El contador de ID incremental: {ID_COUNTER_FILE}")
    print("\nTodos los archivos se volverán a descargar desde SQL.")
    print("=" * 60)
    
    return True

def obtener_opcion_usuario_con_timeout():
    """
    Pregunta al usuario si desea recrear el ZIP.
    Si no responde en 30 segundos, continúa en modo incremental automáticamente.
    """
    print("\n¿Desea recrear el ZIP desde cero?")
    print("1. NO - Continuar en modo incremental (recomendado)")
    print("2. SI - Eliminar todo y empezar de nuevo")
    print("\n⏱️  Esperando respuesta (30 segundos)...")
    print("Si no responde, se continuará en modo INCREMENTAL automáticamente.\n")
    
    respuesta = [None]
    
    def input_con_timeout():
        try:
            respuesta[0] = input("Seleccione una opción (1 o 2): ").strip()
        except:
            pass
    
    thread = threading.Thread(target=input_con_timeout, daemon=True)
    thread.start()
    thread.join(timeout=30)
    
    if respuesta[0] is None:
        print("\n⏱️  Tiempo agotado. Continuando en modo INCREMENTAL...")
        return "1"
    
    return respuesta[0]

# ===========================
# BUCLE PRINCIPAL
# ===========================
def main():
    
    print("=" * 60)
    print("SISTEMA DE DESCARGA - GRABACIONES + JSON (INCREMENTAL)")
    print("TABLA: GESTION_GO_CONTACT_DAVIVIENDA_AVIL")
    print("=" * 60)
    print(f"[CONFIG] Ciclo cada: {SLEEP_SECONDS // 3600} horas")
    print(f"[CONFIG] Destino ZIP: {OUTPUT_DIR}")
    print(f"[CONFIG] Temp Dir: {TEMP_DIR}")
    print(f"[CONFIG] Destinatarios: {EMAIL_TO}")
    print(f"[CONFIG] Con copia: {EMAIL_CC}")
    print(f"[CONFIG] ID Inicial: {ID_INICIAL}")
    print(f"[CONFIG] Último ID usado: {cargar_ultimo_id()}")
    print("=" * 60)
    
    opcion = obtener_opcion_usuario_con_timeout()
    
    if opcion == "2":
        if recrear_zip_desde_cero():
            zip_path = os.path.join(OUTPUT_DIR, ZIP_NAME)
            if os.path.exists(zip_path):
                os.remove(zip_path)
                print(f"[OK] ✓ ZIP eliminado: {zip_path}")
            
            if os.path.exists(DOWNLOADED_FILE):
                os.remove(DOWNLOADED_FILE)
                open(DOWNLOADED_FILE, "w").close()
                print(f"[OK] ✓ Registro de descargas limpiado")
            
            if os.path.exists(ID_COUNTER_FILE):
                os.remove(ID_COUNTER_FILE)
                print(f"[OK] ✓ Contador de ID reiniciado")
            
            print("\n[INFO] Sistema reiniciado. Se descargarán todos los archivos nuevamente.")
    elif opcion != "1":
        print("\n[ERROR] Opción no válida. Saliendo del sistema...")
        sys.exit(1)
        
    print("\n" + "=" * 60)
    print("Iniciando ciclo de descargas (modo incremental)...")
    print("=" * 60)
    
    while True:
        descargas_exitosas = 0
        saltados = 0
        carpetas_archivos = {}
        
        try:
            print(f"\n[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] Iniciando ciclo de descarga...")
            
            pendientes = obtener_nuevos_links_from_sql()
            
            if not pendientes:
                print("[INFO] No hay nuevas grabaciones pendientes.")
                print(f"[INFO] Esperando {SLEEP_SECONDS // 3600} horas hasta el próximo ciclo...")
                time.sleep(SLEEP_SECONDS)
                continue
            
            print(f"[INFO] Se encontraron {len(pendientes)} grabaciones pendientes (links únicos).")
            
            session = requests.Session()
            token = obtener_token()
            login_user(session, token)
            estabilizar_sesion(session, token)
            
            for idx, item in enumerate(pendientes, 1):
                id_cliente = item["id_cliente"]
                uuid = item["uuid"]
                fecha_nombre = item["fecha_llamada_nombre"]
                link_original = item["link"]
                carpeta = item["carpeta"]
                duracion_sql = item["duracion"]
                telefono_sql = item["telefono"]
                
                print(f"\n[{idx}/{len(pendientes)}] Procesando UUID: {uuid} -> Carpeta: {carpeta}")
                
                # Buscar teléfono (prioriza SQL, luego Maestra/API)
                telefono = buscar_telefono_por_uuid(session, token, uuid, telefono_sql)
                
                if telefono.startswith("sintelf"):
                    print(f"[WARN] ⚠️ UUID {uuid} - No se pudo obtener teléfono válido: {telefono}")
                    saltados += 1
                    continue
                
                # Si ID Cliente está vacío, lo dejamos vacío
                safe_cliente = id_cliente.replace("/", "_").replace("\\", "_") if id_cliente else ""
                safe_tel = telefono.replace("/", "_").replace("\\", "_")
                
                filename_base = f"cob_cac_{safe_cliente}_{safe_tel}_{fecha_nombre}"
                
                mp3_filename = filename_base + ".mp3"
                mp3_path = os.path.join(TEMP_DIR, mp3_filename)
                
                if not link_original:
                    print(f"[SKIP] Link vacío para UUID {uuid}")
                    continue
                
                ok = descargar_mp3(session, token, link_original, uuid, mp3_path, mp3_filename)
                
                if ok:
                    # DETERMINAR DURACIÓN FINAL
                    duracion_final = duracion_sql
                    
                    # Si está vacía o es "0", buscar alternativas
                    if not duracion_final or duracion_final == "0":
                        print(f"[INFO] Duración vacía o 0 para UUID {uuid}. Buscando en API...")
                        duracion_api = obtener_duracion_de_api(session, token, uuid)
                        
                        if duracion_api:
                            duracion_final = duracion_api
                        else:
                            print(f"[INFO] No se encontró duración en API. Extrayendo del MP3...")
                            duracion_final = obtener_duracion_mp3(mp3_path)
                    
                    print(f"[INFO] Duración final asignada: {duracion_final}s")
                    
                    # OBTENER ID INCREMENTAL
                    id_llamada_incremental = str(obtener_siguiente_id())
                    
                    json_filename = filename_base + ".json"
                    crear_json(item, filename_base, TEMP_DIR, id_llamada_incremental, duracion_final)
                    
                    if carpeta not in carpetas_archivos:
                        carpetas_archivos[carpeta] = []
                    carpetas_archivos[carpeta].append(mp3_filename)
                    carpetas_archivos[carpeta].append(json_filename)
                    
                    registrar_link_descargado(link_original)
                    descargas_exitosas += 1
            
            print("\n" + "=" * 60)
            print(f"RESUMEN DEL CICLO:")
            print(f"  • Total pendientes: {len(pendientes)}")
            print(f"  • Descargas exitosas: {descargas_exitosas}")
            print(f"  • Saltados (sin teléfono): {saltados}")
            print(f"  • Carpetas creadas/actualizadas: {len(carpetas_archivos)}")
            print(f"  • Último ID usado: {cargar_ultimo_id()}")
            print("=" * 60)
            
            if descargas_exitosas > 0:
                print(f"\n[INFO] Actualizando ZIP con {descargas_exitosas} grabaciones + JSON...")
                zip_path = actualizar_zip_incremental(OUTPUT_DIR, TEMP_DIR, carpetas_archivos)
                print(f"[OK] ✓ ZIP actualizado exitosamente: {zip_path}")
                
                # ENVIAR CORREO AL FINALIZAR LA EJECUCIÓN
                print("\n" + "=" * 60)
                print("ENVIANDO REPORTE POR CORREO...")
                print("=" * 60)
                enviar_correo_outlook(zip_path)
            else:
                print("[INFO] No se completó ninguna descarga. ZIP sin cambios.")
            
        except Exception as e:
            print(f"\n[ERROR] ❌ Excepción en ciclo principal: {e}")
            import traceback
            traceback.print_exc()
        
        print(f"\n[INFO] ⏳ Esperando {SLEEP_SECONDS // 3600} horas hasta el próximo ciclo...")
        print(f"[INFO] Próxima ejecución aproximada: {(datetime.now() + timedelta(seconds=SLEEP_SECONDS)).strftime('%Y-%m-%d %H:%M:%S')}")
        time.sleep(SLEEP_SECONDS)

if __name__ == "__main__":
    main()