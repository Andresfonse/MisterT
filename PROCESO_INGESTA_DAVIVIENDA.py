import os
import json
import re
import base64
import requests
from datetime import datetime, timedelta
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import shutil
import zipfile
import time
import pyodbc
from typing import Dict, List

# ==================== CONFIGURACIÓN ====================

API_BASE_URL = "https://cac-abogados-davivienda.gocontact.com/poll"
API_USER = "api_cac@cac-abogados-davivienda.gocontact.com"
API_PASSWORD = "&x/TKHY49qcnxNRr"
API_CALLS_REAL_URL = "https://cac-abogados-davivienda.gocontact.com/poll/api/calls?uuid={uuid}&language=en"

RECORDING_BASE_URL = "https://cac-abogados-davivienda.gocontact.com/poll"

# Rutas (Mantenidas, pero no usadas para creación de archivos)
ZIP_BASE_PATH = r"\\172.16.11.212\sig\4. Base de datos\2025\9. septiembre\DAVIVIENDA\BI_DAV"
TEMP_DIR_PATH = r"C:\Users\cadeavila\Downloads\TEMP_FINAL"

OBLIGACIONES_VACIAS =  ""

# SQL Server
SQL_SERVER = "172.16.11.160"
SQL_DATABASE = "Data Warehouse"
SQL_TABLE = "GESTION_GO_CONTACT_DAVIVIENDA_AVI"
SQL_USERNAME = "cgelvis"
SQL_PASSWORD = "Cac2023*"

# Horarios
SCHEDULED_TIMES = ['08:42', '11:00','12:00','13:00','14:00','14:30','15:00','15:30','16:00','16:30','17:00','17:30','18:00','18:05']

# ==================== VARIABLES GLOBALES ====================

current_token = None
token_expiry = None
uuids_procesados = set()

# Contadores globales para tracking
stats = {
    "json_creados": 0, # Este contador ya no se usará
    "registros_procesados": 0,
    "json_historicos": 0 # Este contador ya no se usará
}

# ==================== UTILIDADES ====================

def normalize_uuid(u):
    if u is None:
        return ""
    u_str = str(u).strip()
    u_str = re.sub(r'^[\{\(]+|[\}\)]+$', '', u_str)
    return u_str.replace(" ", "").lower()

def formatear_fecha_para_json(fecha_str: str) -> str:
    """Convierte 20251102110520 a 2025-11-02 11:05:59 (formato requerido)"""
    if not fecha_str or len(fecha_str) < 14:
        return fecha_str
    try:
        año = fecha_str[0:4]
        mes = fecha_str[4:6]
        dia = fecha_str[6:8]
        hora = fecha_str[8:10]
        minuto = fecha_str[10:12]
        segundo = fecha_str[12:14]
        return f"{año}-{mes}-{dia} {hora}:{minuto}:{segundo}"
    except:
        return fecha_str

def extraer_fecha_completa(fecha_str: str) -> str:
    """Extrae fecha completa DD-MM-YYYY de YYYYMMDDHHMMSS"""
    if not fecha_str or len(fecha_str) < 8:
        return None
    try:
        año = fecha_str[0:4]
        mes = fecha_str[4:6]
        dia = fecha_str[6:8]
        return f"{dia}-{mes}-{año}"
    except:
        return None

def sanitize_filename(text: str) -> str:
    return re.sub(r'[\\/:*?"<>|]', '_', text)

def find_key_recursive(obj, key_target):
    if obj is None:
        return None
    def normalize_key(k):
        return re.sub(r'[\s\-_]+', '', str(k).lower())
    target_norm = normalize_key(key_target)
    if isinstance(obj, dict):
        for k, v in obj.items():
            if normalize_key(k) == target_norm:
                return v
            res = find_key_recursive(v, key_target)
            if res is not None:
                return res
    elif isinstance(obj, list):
        for item in obj:
            res = find_key_recursive(item, key_target)
            if res is not None:
                return res
    return None

def calcular_tiempo_restante():
    """Calcula tiempo hasta el próximo corte"""
    now = datetime.now()
    proximos = []
    
    for scheduled in SCHEDULED_TIMES:
        h, m = map(int, scheduled.split(':'))
        scheduled_time = now.replace(hour=h, minute=m, second=0, microsecond=0)
        
        if scheduled_time <= now:
            scheduled_time += timedelta(days=1)
        
        proximos.append(scheduled_time)
    
    proximo = min(proximos)
    delta = proximo - now
    
    horas = int(delta.total_seconds() // 3600)
    minutos = int((delta.total_seconds() % 3600) // 60)
    
    return f"{horas}h {minutos}m", proximo.strftime('%I:%M %p')

# ==================== SQL SERVER ====================

def get_sql_connection():
    try:
        conn_str = (
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER={SQL_SERVER};"
            f"DATABASE={SQL_DATABASE};"
            f"UID={SQL_USERNAME};"
            f"PWD={SQL_PASSWORD};"
        )
        return pyodbc.connect(conn_str, timeout=10)
    except Exception as e:
        print(f"❌ Error SQL: {e}")
        return None

def crear_tabla_si_no_existe():
    conn = get_sql_connection()
    if not conn:
        return False
    try:
        cursor = conn.cursor()
        table_name = SQL_TABLE.split('.')[-1]
        
        create_query = f"""
        IF NOT EXISTS (SELECT * FROM sysobjects WHERE name='{table_name}' AND xtype='U')
        BEGIN
            CREATE TABLE {SQL_TABLE} (
                id INT IDENTITY(1,1) PRIMARY KEY,
                uuid NVARCHAR(255) NOT NULL,
                Casa_de_cobranza NVARCHAR(50),
                ID_Llamada NVARCHAR(100),
                Tipo_ID_Cliente NVARCHAR(10),
                ID_Cliente NVARCHAR(100),
                Tipo_ID_Asesor NVARCHAR(10),
                ID_Asesor NVARCHAR(100),
                Fecha_Llamada NVARCHAR(50),
                Duracion NVARCHAR(50),
                Tipo_de_Resultado NVARCHAR(255),
                No_de_Obligacion NVARCHAR(MAX),
                SI_se_corto_o_NO_la_llamada NVARCHAR(10),
                Tipo_de_Interaccion NVARCHAR(255),
                link_grabacion NVARCHAR(MAX) NOT NULL,
                fecha_carga DATETIME DEFAULT GETDATE(),
                INDEX idx_uuid (uuid)
            )
        END
        """
        cursor.execute(create_query)
        conn.commit()
        cursor.close()
        conn.close()
        return True
    except Exception as e:
        print(f"❌ Error creando tabla: {e}")
        if conn:
            conn.close()
        return False

def cargar_uuids_procesados():
    """
    Carga UUIDs que ya tienen link_grabacion (para NO reprocesar)
    """
    global uuids_procesados
    conn = get_sql_connection()
    if not conn:
        return
    try:
        cursor = conn.cursor()
        cursor.execute(f"""
            SELECT DISTINCT uuid 
            FROM {SQL_TABLE} 
            WHERE link_grabacion IS NOT NULL 
            AND link_grabacion <> ''
        """)
        uuids_procesados = {row[0] for row in cursor.fetchall() if row[0]}
        cursor.close()
        conn.close()
        print(f"📋 UUIDs ya procesados con grabación: {len(uuids_procesados)}")
    except Exception as e:
        print(f"⚠️ Error cargando UUIDs: {e}")
        if conn:
            conn.close()

def obtener_todos_registros_sql():
    """
    Se mantiene solo por si se requiere en el futuro, pero no se usa en el proceso simplificado.
    """
    conn = get_sql_connection()
    if not conn:
        return []
    
    try:
        cursor = conn.cursor()
        cursor.execute(f"""
            SELECT 
                uuid, Casa_de_cobranza, ID_Llamada, Tipo_ID_Cliente, ID_Cliente,
                Tipo_ID_Asesor, ID_Asesor, Fecha_Llamada, Duracion, Tipo_de_Resultado,
                No_de_Obligacion, SI_se_corto_o_NO_la_llamada, Tipo_de_Interaccion,
                link_grabacion
            FROM {SQL_TABLE}
            WHERE link_grabacion IS NOT NULL AND link_grabacion <> ''
            ORDER BY Fecha_Llamada
        """)
        
        registros = []
        for row in cursor.fetchall():
            registros.append({
                "uuid": row[0],
                "Casa de cobranza": row[1] or "",
                "ID Llamada": row[2] or "",
                "Tipo ID Cliente": row[3] or "",
                "ID Cliente": row[4] or "",
                "Tipo ID Asesor": row[5] or "",
                "ID Asesor": row[6] or "",
                "Fecha Llamada": row[7] or "",
                "Duracion": row[8] or "",
                "Tipo de Resultado": row[9] or "",
                "No. de Obligacion": row[10] or "",
                "SI se corto o NO la llamada.": row[11] or "",
                "Tipo de Interaccion": row[12] or "",
                "link_grabacion": row[13] or ""
            })
        
        cursor.close()
        conn.close()
        return registros
    except Exception as e:
        print(f"❌ Error obteniendo registros históricos: {e}")
        if conn:
            conn.close()
        return []

def guardar_en_sql(records: List[Dict]):
    if not records:
        return 0
    
    conn = get_sql_connection()
    if not conn:
        return 0
    
    insertados = 0
    
    try:
        cursor = conn.cursor()
        
        query = f"""
        INSERT INTO {SQL_TABLE} 
        (uuid, Casa_de_cobranza, ID_Llamada, Tipo_ID_Cliente, ID_Cliente, Tipo_ID_Asesor, 
         ID_Asesor, Fecha_Llamada, Duracion, Tipo_de_Resultado, No_de_Obligacion, 
         SI_se_corto_o_NO_la_llamada, Tipo_de_Interaccion, link_grabacion)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        
        for r in records:
            try:
                # Normalizar los campos para la inserción
                params = (
                    r.get("uuid", ""),
                    r.get("Casa de cobranza", ""),
                    r.get("ID Llamada", ""),
                    r.get("Tipo ID Cliente", ""),
                    r.get("ID Cliente", ""),
                    r.get("Tipo ID Asesor", ""),
                    r.get("ID Asesor", ""),
                    r.get("Fecha Llamada", ""),
                    r.get("Duracion", ""),
                    r.get("Tipo de Resultado", ""),
                    r.get("No. de Obligacion", ""),
                    r.get("SI se corto o NO la llamada.", ""),
                    r.get("Tipo de Interaccion", ""),
                    r.get("link_grabacion", "")
                )
                cursor.execute(query, params)
                insertados += 1
            except Exception as e:
                print(f"⚠️ Error insertando {r.get('uuid')}: {e}")
        
        conn.commit()
        cursor.close()
        conn.close()
        return insertados
    except Exception as e:
        print(f"❌ Error guardando en SQL: {e}")
        if conn:
            conn.rollback()
            conn.close()
        return 0

# ==================== TOKEN Y API ====================

def get_gocontact_token():
    global current_token, token_expiry
    try:
        credentials = f"{API_USER}:{API_PASSWORD}"
        token_base64 = base64.b64encode(credentials.encode()).decode()
        headers = {"Authorization": f"Basic {token_base64}"}
        response = requests.post(f"{API_BASE_URL}/auth/token", headers=headers, timeout=20)
        if response.status_code == 200:
            data = response.json()
            if data.get("success"):
                current_token = data["token"]
                expire_seconds = data.get("expire_in", 86400)
                token_expiry = datetime.now() + timedelta(seconds=expire_seconds)
                return True
        return False
    except Exception as e:
        print(f"❌ Error token: {e}")
        return False

def ensure_token():
    global current_token, token_expiry
    if not current_token or not token_expiry or datetime.now() >= token_expiry - timedelta(seconds=30):
        return get_gocontact_token()
    return True

def fetch_maestra():
    if not ensure_token():
        return None
    try:
        headers = {"Authorization": f"Bearer {current_token}"}
        response = requests.get(f"{API_BASE_URL}/api/tables/maestra_gestion", headers=headers, timeout=60)
        if response.status_code == 200:
            data = response.json()
            if isinstance(data, dict) and "data" in data:
                data = data["data"]
            return data if isinstance(data, list) else [data]
        return None
    except Exception as e:
        print(f"❌ Error maestra: {e}")
        return None

def get_call_info(uuid):
    """Obtiene Talk Time, Recording Path y Contact Phone"""
    uuid_norm = normalize_uuid(uuid)
    if not uuid_norm or not ensure_token():
        return "", "", ""
    
    try:
        url = API_CALLS_REAL_URL.format(uuid=uuid_norm)
        headers = {"Authorization": f"Bearer {current_token}"}
        response = requests.get(url, headers=headers, timeout=15)
        
        if response.status_code == 200:
            data = response.json()
            
            # Talk Time (Duracion)
            talk_time = find_key_recursive(data, "Talk Time")
            if not talk_time:
                talk_time = find_key_recursive(data, "talktime")
            talk_time = str(talk_time) if talk_time else ""
            
            # Recording Path
            recording = find_key_recursive(data, "substring")
            if isinstance(recording, str):
                recording = recording.strip().strip('"').strip("'")
            elif isinstance(recording, list) and recording:
                recording = str(recording[0]).strip().strip('"').strip("'")
            else:
                recording = ""
            
            # Contact Phone
            contact_phone = find_key_recursive(data, "contact_phone")
            if not contact_phone:
                contact_phone = find_key_recursive(data, "contactphone")
            contact_phone = str(contact_phone) if contact_phone else ""
            
            return talk_time, recording, contact_phone
        
        return "", "", ""
    except:
        return "", "", ""

def extraer_fecha_de_json(fecha_llamada: str) -> str:
    """
    Extrae fecha en formato YYYYMMDDHHMMSS desde la Fecha Llamada del JSON
    que viene como '2025-11-02 11:05:59'
    """
    if not fecha_llamada:
        return ""
    
    try:
        # Remover caracteres no numéricos
        solo_numeros = re.sub(r'[^0-9]', '', fecha_llamada)
        if len(solo_numeros) >= 14:
            return solo_numeros[:14]
        return solo_numeros
    except:
        return ""

# Se elimina la función crear_json_desde_sql_record

# ==================== PROCESO PRINCIPAL ====================

def procesar_todo():
    global stats
    
    # Resetear stats (los contadores de JSON se mantienen, pero siempre serán 0)
    stats = {
        "json_creados": 0,
        "registros_procesados": 0,
        "json_historicos": 0
    }
    
    print(f"\n{'='*70}")
    print(f"🚀 INICIO PROCESO DE INGESTA SQL - {datetime.now().strftime('%d/%m/%Y %I:%M:%S %p')}")
    print(f"{'='*70}\n")
    
    # Se elimina la limpieza y creación del directorio temporal
    
    # Obtener maestra
    print("📥 Descargando maestra...")
    maestra = fetch_maestra()
    if not maestra:
        print("❌ No se pudo obtener maestra")
        return
    
    print(f"✅ Maestra obtenida: {len(maestra)} registros")
    
    # Filtrar SOLO nuevos (que NO están en uuids_procesados)
    nuevos = [r for r in maestra if normalize_uuid(r.get("uuid")) not in uuids_procesados]
    
    print(f"📋 Registros nuevos detectados: {len(nuevos)}")
    
    if nuevos:
        print(f"🔍 Consultando cuáles tienen link de grabación...")
        
        # Consultar info en paralelo
        records_con_grabacion = []
        
        with ThreadPoolExecutor(max_workers=20) as executor:
            futures = {executor.submit(get_call_info, r.get("uuid")): r for r in nuevos}
            
            for future in as_completed(futures):
                r = futures[future]
                try:
                    talk_time, recording_path, contact_phone = future.result()
                    
                    if recording_path:
                        if recording_path.startswith("http"):
                            link_completo = recording_path
                        else:
                            # Asegurar el link completo de grabación
                            link_completo = RECORDING_BASE_URL.rstrip("/") + recording_path
                        
                        records_con_grabacion.append({
                            "raw_data": r,
                            "talk_time": talk_time,
                            "contact_phone": contact_phone,
                            "link_grabacion": link_completo
                        })
                except:
                    pass
        
        print(f"✅ Registros nuevos con link de grabación: {len(records_con_grabacion)}")
        
        if records_con_grabacion:
            # Agrupar obligaciones por identificación
            print("🔗 Agrupando obligaciones por cliente...")
            obligations = defaultdict(list)
            for item in records_con_grabacion:
                r = item["raw_data"]
                idc = str(r.get("identificacion", "")).strip()
                obl = str(r.get("obligacion", "")).strip()
                if idc and obl and obl not in obligations[idc]:
                    obligations[idc].append(obl)
            
            obligations_map = {k: ",".join(v) for k, v in obligations.items()}
            print(f"✅ Obligaciones agrupadas para {len(obligations_map)} clientes")
            
            print(f"\n📊 Procesando {len(records_con_grabacion)} registros nuevos para SQL...")
            
            records_finales = []
            
            for idx, item in enumerate(records_con_grabacion, 1):
                r = item["raw_data"]
                
                idc = str(r.get("identificacion", "")).strip()
                fecha_raw = str(r.get("fecha_de_llamada", "")).strip()
                uuid_str = str(r.get("uuid", "")).strip()
                
                fecha_formateada = formatear_fecha_para_json(fecha_raw)
                
                # Crear el registro para SQL
                sql_record_data = {
                    "Casa de cobranza": "Cac",
                    "ID Llamada": uuid_str,
                    "Tipo ID Cliente": "CC",
                    "ID Cliente": idc,
                    "Tipo ID Asesor": "CC",
                    "ID Asesor": r.get("identificacion_de_agente", ""),
                    "Fecha Llamada": fecha_formateada,
                    "Duracion": item["talk_time"],
                    "Tipo de Resultado": r.get("nivel_dos", ""),
                    "No. de Obligacion": obligations_map.get(idc, ""),
                    "SI se corto o NO la llamada.": "",
                    "Tipo de Interaccion": r.get("tipo_de_llamada", "")
                }
                
                stats["registros_procesados"] += 1
                
                # Guardar para SQL (con uuid interno y link de grabación)
                records_finales.append({
                    "uuid": r.get("uuid", ""),
                    **sql_record_data,
                    "link_grabacion": item["link_grabacion"]
                })
                
                if idx % 100 == 0:
                    print(f"   ✅ Registros listos para SQL: {idx}/{len(records_con_grabacion)}")
            
            # Guardar nuevos en SQL
            if records_finales:
                insertados = guardar_en_sql(records_finales)
                print(f"\n💾 Nuevos registros guardados en SQL: {insertados}")
                
                # Actualizar UUIDs procesados en memoria
                for r in records_finales:
                    uuids_procesados.add(r["uuid"])
        else:
            print("⚠️ No hay registros nuevos con grabación")
    else:
        print("✅ No hay registros nuevos para procesar")
    
    # ===== SE ELIMINA LA SECCIÓN DE REGENERACIÓN DE ZIP COMPLETO =====
    
    # El proceso de 'obtener_todos_registros_sql' y 'crear_json_desde_sql_record'
    # junto con la creación del ZIP ha sido ELIMINADO.
    
    # Resumen final
    print(f"\n{'='*70}")
    print(f"📊 RESUMEN FINAL:")
    print(f"{'─'*70}")
    print(f"   • Registros nuevos procesados e insertados en SQL: {stats['registros_procesados']}")
    print(f"   • UUIDs totales cargados en memoria (históricos + nuevos): {len(uuids_procesados)}")
    print(f"{'='*70}\n")
    
    print(f"✅ PROCESO DE INGESTA SQL COMPLETADO - {datetime.now().strftime('%d/%m/%Y %I:%M:%S %p')}")
    print(f"{'='*70}\n")

# ==================== MAIN ====================

def main():
    print("\n" + "="*70)
    print("🚀 SISTEMA GOCONTACT - CAC ABOGADOS (SOLO INGESTA SQL)")
    print("="*70)
    print(f"⏰ Horarios de ejecución de ingesta: {', '.join(SCHEDULED_TIMES)}")
    print("="*70 + "\n")
    
    if not crear_tabla_si_no_existe():
        print("❌ Error verificando tabla")
        exit(1)
    
    cargar_uuids_procesados()
    
    print("✅ Sistema iniciado\n")
    
    try:
        while True:
            now = datetime.now()
            # La verificación de hora se mantiene para la ejecución programada de la ingesta
            
            ejecutar = False
            for scheduled in SCHEDULED_TIMES:
                h, m = map(int, scheduled.split(':'))
                # Se ajusta la lógica de minutos para ejecutar una sola vez en el minuto.
                if now.hour == h and now.minute == m:
                    ejecutar = True
                    break
            
            if ejecutar:
                procesar_todo()
                time.sleep(120)  # Esperar 2 minutos para evitar doble ejecución en el mismo minuto
            else:
                tiempo_restante, proxima_hora = calcular_tiempo_restante()
                print(f"⏰ Próximo corte de ingesta: {proxima_hora} (en {tiempo_restante})")
                time.sleep(60)
                
    except KeyboardInterrupt:
        print("\n⏹️  SISTEMA DETENIDO")

if __name__ == "__main__":
    main()