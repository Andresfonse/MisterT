import requests
import pyodbc
import zipfile
import io
import pandas as pd
from datetime import datetime, timedelta
import os
import re
import sys
import select
import time

# ----------------------------------
# CONFIGURACIÓN AJUSTADA
# ----------------------------------
AUTH_URL = "https://cac-abogados-davivienda.gocontact.com/poll/auth/token"
GENERATE_URL = "https://cac-abogados-davivienda.gocontact.com/poll/api/reportdesigner/generateReport"
DOWNLOAD_URL = "https://cac-abogados-davivienda.gocontact.com/poll/api/reportdesigner/{reportJobId}/download"

# --- CREDENCIALES API GO CONTACT ---
BASIC_USER = "api_cac@cac-abogados-davivienda.gocontact.com"
BASIC_PASS = "&x/TKHY49qcnxNRr"

# --- SQL SERVER ---
SQL_SERVER = "172.16.11.160"
SQL_USER = "cgelvis"
SQL_PASS = "Cac2023*"
SQL_DATABASE = "Data warehouse"

# --- CONFIGURACIÓN DE REPORTES ---
REPORTES_CONFIG = [
    {
        "nombre": "CONTROLLER_OT_LOGGEO_AVI",
        "tabla": "CONTROLLER_OT_LOGGEO_AVI",
        "ownerType": "campaign",
        "templateId": 9,
        "ownerId": None,  # No se usa para campaign con includeALLOwners
        "includeALLOwners": True
    },
    {
        "nombre": "CONTROLLER_IN_LOGGEO_AVI",
        "tabla": "CONTROLLER_IN_LOGGEO_AVI",
        "ownerType": "queue",
        "templateId": 10,
        "ownerId": None,  # No se usa para queue con includeALLOwners
        "includeALLOwners": True
    },
    {
        "nombre": "LOGGEO_GO_CONTACT_DAVIVIENDA_AVI",
        "tabla": "LOGGEO_GO_CONTACT_DAVIVIENDA_AVI",
        "ownerType": "agents",
        "templateId": 7,
        "ownerId": None,  # No se usa para agents con includeALLOwners
        "includeALLOwners": True
    }
]

# --- RANGO DE FECHAS FIJO ---
FECHA_INICIO_FIJA = "2025-12-01 00:00:00"
FECHA_FIN_FIJA = "2025-12-31 23:59:59"

DATA_TYPE = 0
USUARIO_CARGA = "CrisAvi"
DOWNLOAD_PATH = r"C:\Users\cadeavila\Desktop"

# --- CONFIGURACIÓN DE ESPERA ---
MAX_INTENTOS_DESCARGA = 30  # Máximo 30 intentos
TIEMPO_ESPERA_ENTRE_INTENTOS = 10  # 10 segundos entre intentos

# ----------------------------------
# FUNCIÓN PARA ESPERAR ENTRADA CON TIMEOUT
# ----------------------------------
def obtener_opcion_usuario(timeout=30):
    """Solicita al usuario que elija una opción con timeout de 30 segundos."""
    print("\n" + "="*60)
    print("SELECCIONE MODO DE CARGA:")
    print("="*60)
    print("1 - BORRAR TODO Y CARGAR DESDE CERO")
    print("2 - CARGAR SOLO DATOS NUEVOS (INCREMENTAL)")
    print(f"\nEsperando {timeout} segundos... (Default: opción 2)")
    print("="*60)
    
    if os.name == 'nt':  # Windows
        import msvcrt
        start_time = time.time()
        entrada = ""
        
        while True:
            if msvcrt.kbhit():
                char = msvcrt.getch().decode('utf-8')
                if char in ['1', '2']:
                    entrada = char
                    break
                elif char == '\r':  # Enter
                    break
            
            if time.time() - start_time > timeout:
                break
            
            time.sleep(0.1)
        
        opcion = int(entrada) if entrada in ['1', '2'] else 2
    else:  # Unix/Linux
        import select
        i, o, e = select.select([sys.stdin], [], [], timeout)
        
        if i:
            entrada = sys.stdin.readline().strip()
            opcion = int(entrada) if entrada in ['1', '2'] else 2
        else:
            opcion = 2
    
    if opcion == 1:
        print("\n✅ Seleccionado: BORRAR TODO Y CARGAR DESDE CERO")
    else:
        print("\n✅ Seleccionado: CARGA INCREMENTAL (solo datos nuevos)")
    
    return opcion


# ----------------------------------
# 1. OBTENER TOKEN 
# ----------------------------------
def obtener_token():
    """Solicita y devuelve el token de acceso Bearer."""
    print("\n[TOKEN] Solicitando token de autenticación...")
    
    resp = requests.post(AUTH_URL, auth=(BASIC_USER, BASIC_PASS))
    
    if resp.status_code != 200:
        raise Exception(f"Error obteniendo token (HTTP {resp.status_code}): {resp.text}")
    
    token = resp.json().get("token")
    
    if not token:
        raise Exception("No se recibió token en la respuesta.")
    
    print("✅ Token recibido correctamente.")
    return token


# ----------------------------------
# 2. GENERAR REPORTE 
# ----------------------------------
def generar_reporte(token, config, start_date, end_date):
    """Genera el reporte en Go Contact y devuelve el reportJobId y domainUuid."""
    print(f"\n[REPORTE] Generando reporte para {config['nombre']}...")
    print(f"  - Owner Type: {config['ownerType']}")
    print(f"  - Template ID: {config['templateId']}")
    print(f"  - Rango: {start_date} a {end_date}")
    
    headers = {"Authorization": f"Bearer {token}"}
    
    payload = {
        "api_download": True,
        "ownerType": config["ownerType"],
        "startDate": start_date,
        "endDate": end_date,
        "dataType": DATA_TYPE,
        "templateId": config["templateId"],
        "includeALLOwners": config["includeALLOwners"]
    }
    
    resp = requests.post(GENERATE_URL, json=payload, headers=headers)
    
    if resp.status_code != 200:
        raise Exception(f"Error generando reporte (HTTP {resp.status_code}): {resp.text}")
    
    data = resp.json()
    report_job_id = data.get("reportJobId")
    domain_uuid = data.get("domainUuid")
    
    if not report_job_id:
        raise Exception("No se recibió reportJobId en la respuesta.")
    
    print(f"✅ Reporte generado. ReportJobId: {report_job_id}")
    return report_job_id, domain_uuid


# ----------------------------------
# 3. DESCARGAR ARCHIVO CON REINTENTOS
# ----------------------------------
def descargar_archivo(token, report_job_id):
    """Descarga el contenido del reporte, esperando a que esté listo."""
    print("[DESCARGA] Esperando a que el reporte esté listo...")
    
    headers = {"Authorization": f"Bearer {token}"}
    url = DOWNLOAD_URL.format(reportJobId=report_job_id)
    
    for intento in range(1, MAX_INTENTOS_DESCARGA + 1):
        print(f"  Intento {intento}/{MAX_INTENTOS_DESCARGA}...", end=" ")
        
        resp = requests.get(url, headers=headers)
        
        if resp.status_code == 200:
            print("✅ Descarga exitosa!")
            return resp
        elif resp.status_code == 202:
            print("⏳ Reporte en proceso, esperando...")
            time.sleep(TIEMPO_ESPERA_ENTRE_INTENTOS)
        else:
            raise Exception(f"Error descargando archivo (HTTP {resp.status_code}): {resp.text}")
    
    raise Exception(f"Timeout: El reporte no estuvo listo después de {MAX_INTENTOS_DESCARGA * TIEMPO_ESPERA_ENTRE_INTENTOS} segundos")


# ----------------------------------
# 4. GUARDAR ARCHIVO LOCALMENTE 
# ----------------------------------
def guardar_archivo_local(resp, config):
    """Guarda el contenido binario en el escritorio."""
    content_type = resp.headers.get("Content-Type", "")
    extension = ".zip"
    if "text/csv" in content_type:
        extension = ".csv"
    
    filename = f"reporte_{config['nombre']}_{datetime.now().strftime('%Y%m%d_%H%M%S')}{extension}"
    final_path = os.path.join(DOWNLOAD_PATH, filename)
    
    with open(final_path, "wb") as f:
        f.write(resp.content)
    
    print(f"✅ Archivo guardado en: {final_path}")
    return resp.content


# ----------------------------------
# 5. PROCESAR ARCHIVO (ZIP, CSV o XLSX)
# ----------------------------------
def limpiar_columnas(df):
    """Limpia los nombres de columna para que sean válidos en SQL Server."""
    nuevas_columnas = {}
    for col in df.columns:
        new_col = str(col).replace('"', '').replace(';', '').replace(',', '_')
        new_col = new_col.replace('[', '').replace(']', '').replace('(', '').replace(')', '')
        new_col = new_col.replace(' ', '_').replace('.', '_').replace('/', '_').replace('\\', '_')
        new_col = new_col.replace('-', '_').replace('&', '_').replace('%', '_').replace('#', '_')
        new_col = new_col.replace('?', '').replace('!', '').replace('*', '').replace('+', '_')
        new_col = new_col.replace('=', '_').replace('<', '_').replace('>', '_').replace('|', '_')
        new_col = new_col.replace('{', '').replace('}', '').replace('~', '_').replace('`', '')
        new_col = new_col.replace("'", "").replace(':', '_').replace('$', '_').replace('^', '_')
        
        new_col = re.sub(r'_+', '_', new_col)
        new_col = new_col.strip('_')
        
        if not new_col or new_col[0].isdigit():
            new_col = "Col_" + new_col if new_col else f"Col_{len(nuevas_columnas)}"
        
        original_col = new_col
        count = 1
        while new_col in nuevas_columnas.values():
            new_col = f"{original_col}_{count}"
            count += 1
        
        nuevas_columnas[col] = new_col
    
    df.rename(columns=nuevas_columnas, inplace=True)
    return df


def procesar_archivo(file_content):
    """Decodifica y lee el contenido del reporte en un DataFrame."""
    csv_args = {'sep': ';', 'encoding': 'utf-8', 'engine': 'python'}
    df = None
    file_io = io.BytesIO(file_content)
    
    try:
        z = zipfile.ZipFile(file_io)
        print("[PROCESO] Detectado contenido como ZIP, extrayendo...")
        for fname in z.namelist():
            if fname.endswith(".csv"):
                print(f"  Procesando {fname} (CSV)")
                df = pd.read_csv(z.open(fname), **csv_args)
                break
            if fname.endswith(".xlsx"):
                print(f"  Procesando {fname} (XLSX)")
                df = pd.read_excel(z.open(fname))
                break
        
        if df is None:
            raise zipfile.BadZipFile
    except zipfile.BadZipFile:
        file_io.seek(0)
        try:
            df = pd.read_csv(file_io, **csv_args)
            print("[PROCESO] Detectado contenido como CSV directo.")
        except Exception as e:
            raise Exception(f"No se pudo procesar el archivo. Error: {e}")
    
    if df is not None:
        df = limpiar_columnas(df)
        df.dropna(how='all', inplace=True)
    
    return df


# ----------------------------------
# 6. OBTENER ÚLTIMA FECHA CARGADA
# ----------------------------------
def obtener_ultima_fecha_cargada(tabla):
    """Obtiene la última fecha cargada en la tabla."""
    conn_str = (
        "DRIVER={ODBC Driver 17 for SQL Server};"
        f"SERVER={SQL_SERVER};"
        f"DATABASE={SQL_DATABASE};"
        f"UID={SQL_USER};"
        f"PWD={SQL_PASS}"
    )
    
    try:
        conn = pyodbc.connect(conn_str)
        cursor = conn.cursor()
        
        # Verificar si la tabla existe
        cursor.execute(f"""
            SELECT COUNT(*) 
            FROM INFORMATION_SCHEMA.TABLES 
            WHERE TABLE_NAME = '{tabla}'
        """)
        
        if cursor.fetchone()[0] == 0:
            conn.close()
            return None
        
        # Obtener la última fecha
        cursor.execute(f"""
            SELECT MAX(CAST(FechaInsercion AS DATE))
            FROM [dbo].[{tabla}]
        """)
        
        result = cursor.fetchone()[0]
        conn.close()
        
        return result
    except Exception as e:
        print(f"⚠️  Error verificando última fecha: {e}")
        return None


# ----------------------------------
# 7. CARGAR EN SQL SERVER
# ----------------------------------
def cargar_sql(df, config, report_job_id, domain_uuid, modo_carga):
    """Carga el DataFrame en SQL Server."""
    if df.empty:
        print("⚠️  El DataFrame está vacío. No hay datos para insertar.")
        return
    
    tabla = config["tabla"]
    print(f"\n[SQL] Preparando carga de {len(df)} registros en {tabla}...")
    
    df = df.fillna('')
    df = df.astype(str)
    
    df['ReporteJobId'] = str(report_job_id)
    df['DomainUuid'] = str(domain_uuid)
    df['FechaInsercion'] = datetime.now().strftime('%Y-%m-%d %H:%M:%S.%f')
    df['CargadoPor'] = USUARIO_CARGA
    
    conn_str = (
        "DRIVER={ODBC Driver 17 for SQL Server};"
        f"SERVER={SQL_SERVER};"
        f"DATABASE={SQL_DATABASE};"
        f"UID={SQL_USER};"
        f"PWD={SQL_PASS}"
    )
    conn = pyodbc.connect(conn_str)
    cursor = conn.cursor()
    
    try:
        if modo_carga == 1:  # Borrar y crear
            print(f"[SQL] Borrando tabla {tabla}...")
            cursor.execute(f"IF OBJECT_ID('[dbo].[{tabla}]', 'U') IS NOT NULL DROP TABLE [dbo].[{tabla}]")
            conn.commit()
            
            columnas_sql = [f"[{col}] NVARCHAR(MAX)" for col in df.columns]
            sql_definition = ", ".join(columnas_sql)
            
            print(f"[SQL] Creando tabla {tabla}...")
            cursor.execute(f"CREATE TABLE [dbo].[{tabla}] ({sql_definition})")
            conn.commit()
        else:  # Carga incremental
            # Verificar si la tabla existe
            cursor.execute(f"""
                SELECT COUNT(*) 
                FROM INFORMATION_SCHEMA.TABLES 
                WHERE TABLE_NAME = '{tabla}'
            """)
            
            if cursor.fetchone()[0] == 0:
                # Crear tabla si no existe
                columnas_sql = [f"[{col}] NVARCHAR(MAX)" for col in df.columns]
                sql_definition = ", ".join(columnas_sql)
                
                print(f"[SQL] Tabla no existe. Creando {tabla}...")
                cursor.execute(f"CREATE TABLE [dbo].[{tabla}] ({sql_definition})")
                conn.commit()
        
        # Insertar datos
        col_names = ", ".join([f"[{c}]" for c in df.columns])
        qmarks = ", ".join(["?"] * len(df.columns))
        insert_sql = f"INSERT INTO [dbo].[{tabla}] ({col_names}) VALUES ({qmarks})"
        
        print(f"[SQL] Insertando {len(df)} filas...")
        cursor.fast_executemany = True
        data_to_insert = [tuple(row) for row in df.values]
        cursor.executemany(insert_sql, data_to_insert)
        
        conn.commit()
        print(f"✅ Datos cargados correctamente en {tabla}. Total: {len(df)} filas")
    
    except Exception as e:
        conn.rollback()
        raise Exception(f"Error en carga SQL: {e}")
    finally:
        conn.close()


# ----------------------------------
# 8. CALCULAR RANGO DE FECHAS
# ----------------------------------
def calcular_rango_fechas(tabla, modo_carga):
    """Calcula el rango de fechas a consultar."""
    # USAR FECHAS FIJAS CONFIGURADAS
    return FECHA_INICIO_FIJA, FECHA_FIN_FIJA


# ----------------------------------
# 9. PROCESO PRINCIPAL
# ----------------------------------
def main():
    """Ejecuta el proceso completo de ETL para ambos reportes."""
    print("\n" + "="*60)
    print("SISTEMA ETL GO CONTACT - DAVIVIENDA")
    print("="*60)
    
    try:
        # Solicitar modo de carga
        modo_carga = obtener_opcion_usuario(timeout=30)
        
        # Obtener token una sola vez
        token = obtener_token()
        
        # Procesar cada reporte
        for config in REPORTES_CONFIG:
            print("\n" + "="*60)
            print(f"PROCESANDO: {config['nombre']}")
            print("="*60)
            
            # Calcular rango de fechas
            start_date, end_date = calcular_rango_fechas(config['tabla'], modo_carga)
            
            print(f"📅 Rango de fechas: {start_date} a {end_date}")
            
            # Generar reporte
            report_id, domain_uuid = generar_reporte(token, config, start_date, end_date)
            
            # Descargar archivo
            resp = descargar_archivo(token, report_id)
            file_content = guardar_archivo_local(resp, config)
            
            # Procesar archivo
            df = procesar_archivo(file_content)
            
            if df.empty:
                print(f"⚠️  {config['nombre']}: El reporte está vacío.")
                continue
            
            # Cargar en SQL Server
            cargar_sql(df, config, report_id, domain_uuid, modo_carga)
        
        print("\n" + "="*60)
        print("✅ PROCESO ETL COMPLETADO EXITOSAMENTE")
        print("="*60)
    
    except Exception as e:
        print("\n" + "="*60)
        print(f"❌ ERROR FATAL EN PROCESO ETL: {e}")
        print("="*60)


if __name__ == "__main__":
    main()
    
    
    