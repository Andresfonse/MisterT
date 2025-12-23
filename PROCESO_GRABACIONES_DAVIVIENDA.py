import requests
import time
import os
import zipfile
import pyodbc
from pathlib import Path
from datetime import datetime

# ===========================
# CONFIGURACIÓN
# ===========================
TOKEN_URL = "https://cac-abogados-davivienda.gocontact.com/poll/auth/token"
LOGIN_URL = "https://cac-abogados-davivienda.gocontact.com/fs/php/action_user.php"
INDEX_URL = "https://cac-abogados-davivienda.gocontact.com/index.php"
MAESTRA_API = "https://cac-abogados-davivienda.gocontact.com/poll/api/tables/maestra_gestion"

BASIC_USER = "api_cac@cac-abogados-davivienda.gocontact.com"
BASIC_PASS = "&x/TKHY49qcnxNRr"

SQL_SERVER = "172.16.11.160"
SQL_DATABASE = "Data Warehouse"
SQL_TABLE = "GESTION_GO_CONTACT_DAVIVIENDA_AVILA"
SQL_USERNAME = "cgelvis"
SQL_PASSWORD = "Cac2023*"

OUTPUT_DIR = r"\\172.16.11.212\Developer"
TEMP_DIR = str(Path.home() / "Downloads" / "temp_mp3")
ZIP_NAME = "GRABACIONES_INGESTA_CDVL.ZIP"
DOWNLOADED_FILE = "grabaciones_descargadas.txt"

# Ciclo de 5 minutos
SLEEP_SECONDS = 300

os.makedirs(TEMP_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)
if not os.path.exists(DOWNLOADED_FILE):
    open(DOWNLOADED_FILE, "w").close()

# ===========================
# UTILIDADES
# ===========================
def limpiar_link(url: str) -> str:
    """Elimina '/poll/' si aparece en la URL (corrige 404 conocidos)."""
    if not url:
        return url
    # Reemplace solo la primera ocurrencia de '/poll/' para preservar slashes válidos
    return url.replace("/poll/", "/", 1)

def fecha_a_texto_sin_slash(fecha_raw):
    """Recibe formatos: '24/11/2025', '2025-11-24', '24/11/2025 10:00:00' o datetime.
       Devuelve '24112025' o '00000000' si no se puede parsear."""
    if not fecha_raw:
        return "00000000"
    # Si es datetime
    if isinstance(fecha_raw, datetime):
        return fecha_raw.strftime("%d%m%Y")
    s = str(fecha_raw).strip()
    # Si trae hora, descartar hora
    if " " in s:
        s = s.split(" ")[0]
    # Manejar dd/mm/yyyy
    if "/" in s:
        parts = s.split("/")
        if len(parts) >= 3:
            d, m, y = parts[0], parts[1], parts[2]
            d = d.zfill(2); m = m.zfill(2)
            return f"{d}{m}{y}"
    # Manejar yyyy-mm-dd
    if "-" in s:
        parts = s.split("-")
        if len(parts) >= 3:
            y, m, d = parts[0], parts[1], parts[2]
            d = d.zfill(2); m = m.zfill(2)
            return f"{d}{m}{y}"
    # Fallback
    return "00000000"

# ===========================
# SQL SERVER
# ===========================
def obtener_nuevos_links_from_sql():
    """Lee la tabla y devuelve filas con (id, ID_Cliente, uuid, Fecha_Llamada, link_grabacion) que aún no se han descargado."""
    conn_str = (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={SQL_SERVER};"
        f"DATABASE={SQL_DATABASE};"
        f"UID={SQL_USERNAME};"
        f"PWD={SQL_PASSWORD}"
    )
    conn = pyodbc.connect(conn_str)
    cursor = conn.cursor()

    query = f"""
    SELECT id, ID_Cliente, uuid, Fecha_Llamada, link_grabacion
    FROM [{SQL_DATABASE}].[dbo].[{SQL_TABLE}]
    WHERE link_grabacion IS NOT NULL AND link_grabacion <> ''
    """

    cursor.execute(query)
    rows = cursor.fetchall()
    conn.close()

    descargadas = set()
    with open(DOWNLOADED_FILE, "r", encoding="utf-8") as f:
        descargadas = set(l.strip() for l in f if l.strip())

    pendientes = []
    for row in rows:
        # row fields depend on orden: id, ID_Cliente, uuid, Fecha_Llamada, link_grabacion
        id_, id_cliente, uuid, fecha_llamada, link = row
        link_clean = limpiar_link(link)
        if link_clean not in descargadas:
            pendientes.append({
                "id": id_,
                "id_cliente": str(id_cliente),
                "uuid": str(uuid),
                "fecha_llamada": fecha_llamada,
                "link": link_clean
            })
    return pendientes

# ===========================
# GO CONTACT: TOKEN / LOGIN / MAESTRA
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
        print(f"[INFO] POST 1 loginUser intento {intento}/3...")
        try:
            r = session.post(LOGIN_URL,
                             params={"portableagent": "true", "action": "loginUser"},
                             data=payload,
                             headers=headers,
                             timeout=20)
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
    headers = {"Authorization": f"Bearer {token}"}
    try:
        session.post(INDEX_URL, headers=headers, timeout=10)
        print("[INFO] index.php invocado.")
    except Exception as e:
        print("[WARN] fallo estabilizar sesión:", e)

# Cache local de la maestra para evitar consultas repetidas en el mismo ciclo
_maestra_cache = None
_maestra_cache_ts = 0
MAESTRA_CACHE_TTL = 60  # segundos

def obtener_maestra(session: requests.Session, token: str):
    """Obtiene y cachea la tabla maestra desde la API. Devuelve lista de dicts."""
    global _maestra_cache, _maestra_cache_ts
    now = time.time()
    if _maestra_cache and (now - _maestra_cache_ts) < MAESTRA_CACHE_TTL:
        return _maestra_cache
    headers = {"Authorization": f"Bearer {token}"}
    try:
        r = session.get(MAESTRA_API, headers=headers, timeout=20)
        r.raise_for_status()
        data = r.json()
        # data puede venir como {'data': [...]} o directamente lista; normalizamos
        if isinstance(data, dict):
            if "data" in data and isinstance(data["data"], list):
                rows = data["data"]
            else:
                # intentar buscar clave con lista
                rows = next((v for v in data.values() if isinstance(v, list)), [])
        elif isinstance(data, list):
            rows = data
        else:
            rows = []
    except Exception as e:
        print("[WARN] No se pudo obtener maestra_gestion:", e)
        rows = []

    _maestra_cache = rows
    _maestra_cache_ts = now
    return rows

def buscar_telefono_por_uuid(session: requests.Session, token: str, uuid: str):
    """Busca telefono_al_que_llamo en la maestra por uuid. Retorna string o 'sintelf' si no existe."""
    try:
        rows = obtener_maestra(session, token)
        for r in rows:
            # normalizar claves posibles
            if not isinstance(r, dict):
                continue
            r_uuid = r.get("uuid") or r.get("UUID") or r.get("Uuid")
            if r_uuid and str(r_uuid) == str(uuid):
                telefono = r.get("telefono_al_que_llamo") or r.get("telefono") or r.get("telefono_al_que_llamo ")
                if telefono:
                    return str(telefono)
        return "sintelf"
    except Exception as e:
        print("[WARN] buscar_telefono_por_uuid:", e)
        return "sintelf"

# ===========================
# DESCARGA Y ZIP
# ===========================
def descargar_mp3(session: requests.Session, token: str, url: str, destino: str) -> bool:
    headers = {"Authorization": f"Bearer {token}"}
    for intento in range(1, 4):
        print(f"[INFO] GET {url} (intento {intento}/3)...")
        try:
            r = session.get(url, headers=headers, stream=True, timeout=60)
            if r.status_code == 403:
                print("[WARN] 403 Forbidden, reintentando...")
                time.sleep(1)
                continue
            if r.status_code == 404:
                print("[WARN] 404 Not Found para:", url)
                return False
            r.raise_for_status()
            with open(destino, "wb") as f:
                for chunk in r.iter_content(16 * 1024):
                    if chunk:
                        f.write(chunk)
            print("[OK] Descargado:", destino)
            return True
        except Exception as e:
            print("[ERROR] descargar_mp3:", e)
            time.sleep(1)
    print("[ERROR] No se pudo descargar tras 3 intentos:", url)
    return False

def crear_zip_sobrescribir(dest_dir: str, temp_dir: str):
    zip_path = os.path.join(dest_dir, ZIP_NAME)
    # Crear zip (sobrescribe)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for file in os.listdir(temp_dir):
            full = os.path.join(temp_dir, file)
            z.write(full, arcname=file)
    print("[OK] ZIP creado en:", zip_path)
    # Limpiar temp
    for f in os.listdir(temp_dir):
        os.remove(os.path.join(temp_dir, f))
    return zip_path

# ===========================
# BUCLE PRINCIPAL
# ===========================
def main():
    print("=== SISTEMA DE DESCARGA - GRABACIONES (5 minutos) ===")
    while True:
        try:
            pendientes = obtener_nuevos_links_from_sql()
            if not pendientes:
                print("[INFO] No hay nuevas grabaciones. Esperando 5 minutos...")
                time.sleep(SLEEP_SECONDS)
                continue

            print(f"[INFO] Encontradas {len(pendientes)} nuevas grabaciones.")

            # iniciar sesión y token
            session = requests.Session()
            token = obtener_token()
            login_user(session, token)
            estabilizar_sesion(session, token)

            for item in pendientes:
                id_ = item["id"]
                id_cliente = item["id_cliente"]
                uuid = item["uuid"]
                fecha_llamada_raw = item["fecha_llamada"]
                link = item["link"]

                # obtener telefono desde maestra (cacheada)
                telefono = buscar_telefono_por_uuid(session, token, uuid)

                # preparar nombre de archivo
                fecha_txt = fecha_a_texto_sin_slash(fecha_llamada_raw)
                # safe_uuid ya no es necesario
                safe_cliente = id_cliente.replace("/", "_")
                safe_tel = telefono.replace("/", "_")
                
                # *** LÍNEA MODIFICADA: Se quitó {safe_uuid}_ del nombre ***
                filename = f"cob_cac_{safe_cliente}_{safe_tel}_{fecha_txt}.mp3" 
                
                destino = os.path.join(TEMP_DIR, filename)

                # Descargar (si link no vacío)
                if not link:
                    print(f"[WARN] Link vacío para id {id_}, saltando.")
                    continue

                ok = descargar_mp3(session, token, link, destino)
                if ok:
                    # marcar como descargado
                    with open(DOWNLOADED_FILE, "a", encoding="utf-8") as f:
                        f.write(link + "\n")
                else:
                    print(f"[WARN] No descargado (se mantendrá pendiente): {link}")

            # Generar ZIP único (sobrescribe)
            crear_zip_sobrescribir(OUTPUT_DIR, TEMP_DIR)

        except Exception as e:
            print("[ERROR] Excepción en ciclo principal:", e)

        print(f"[INFO] Ciclo terminado. Esperando {SLEEP_SECONDS} segundos...\n")
        time.sleep(SLEEP_SECONDS)


if __name__ == "__main__":
    main()