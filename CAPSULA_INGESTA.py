import os
import re
import json
import time
import threading
import hashlib
import pyodbc
import requests
import base64
import zipfile
from datetime import datetime, timedelta
from flask import Flask, render_template_string, request, jsonify, send_file
from functools import wraps
from collections import defaultdict

# ==================== CONFIGURACIÓN ====================
API_BASE_URL = "https://cac-abogados-davivienda.gocontact.com/poll"
API_USER = "api_cac@cac-abogados-davivienda.gocontact.com"
API_PASSWORD = "&x/TKHY49qcnxNRr"
API_CALLS_REAL_ID =  "https://cac-abogados-davivienda.gocontact.com/poll/api/calls?uuid=(Aqui pasaras el UUID de la columna UUID de nuestra base y traeremos la columna (Talk Time) y la agregaremos a nuestra base segun el dato cruzado si no encuentra nada cuando busque el uuid pondra vacio  y en la base aparecera esa columna pero le pondremos de nombre Duracion &language=en"
FOLDER_PRINICPAL_GRABACIONES = r"\\172.16.11.212\sig\4. Base de datos\2025\9. septiembre\DAVIVIENDA\BI_DAV\Grabaciones_Test_CDVL_2025_TACOCOSH"

SHA_CODE_256 = 
BULK_INSERT_ = 

SQL_SERVER = "172.16.11.160"
SQL_DATABASE = "Inventarios"
SQL_USERNAME = "cgelvis"
SQL_PASSWORD = "Cac2023*"
SQL_TABLE = "GESTION_GO_CONTACT_DAVIVIENDA_AVILA"

JSON_PATH = r"\\172.16.11.212\sig\4. Base de datos\2025\9. septiembre\DAVIVIENDA\BI_DAV\JSONS"
JSON_FULL_NAME = "GESTION_GO_CONTACT_DAVIVIENDA_AVILA.json"
JSON_FILTERED_NAME = "GESTION_GO_CONTACT_DAVIVIENDA_AVILA_FILTRADO.json"
JSON_PREFIX = "cob_cac"

FLASK_HOST = "0.0.0.0"
FLASK_PORT = 5000
PUBLIC_IP = "10.189.164.65"
REQUIRED_TOKEN = "Deavila31819805432025"

SYNC_INTERVAL = 30
CHECK_INTERVAL = 10

# ==================== VARIABLES GLOBALES ====================
current_token = None
token_expiry = None
last_update = None
last_data_hash = None
is_running = False
sync_thread = None
cached_data = []

app = Flask(__name__)

# ==================== UTILIDADES ====================
def calculate_data_hash(data):
    """Calcula hash MD5 de los datos para detectar cambios"""
    try:
        data_str = json.dumps(data, sort_keys=True)
        return hashlib.md5(data_str.encode()).hexdigest()
    except:
        return None

def sanitize_column_name(name):
    """Sanitiza nombres de columna para SQL Server"""
    if not isinstance(name, str):
        name = str(name)
    name = name.strip()
    sanitized = re.sub(r'[^0-9a-zA-Z_]', '_', name)
    if re.match(r'^[0-9]', sanitized):
        sanitized = "col_" + sanitized
    return sanitized or "col_unknown"

def clean_for_json(obj):
    """Limpia objetos para serialización JSON"""
    if isinstance(obj, (datetime,)):
        return obj.isoformat()
    if isinstance(obj, bytes):
        return obj.decode('utf-8', errors='ignore')
    return str(obj) if obj is not None else ""

# ==================== AUTENTICACIÓN FLASK ====================
def require_token(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        token = request.args.get('token') or request.headers.get('Authorization')
        if not token:
            return jsonify({
                "success": False,
                "error": "Token no proporcionado",
                "message": "Debe proporcionar el token en la URL (?token=...) o en el header Authorization"
            }), 401
        
        if token != REQUIRED_TOKEN:
            return jsonify({
                "success": False,
                "error": "Token inválido",
                "message": "El token proporcionado no es válido"
            }), 403
        
        return f(*args, **kwargs)
    return decorated_function

# ==================== GESTIÓN DE TOKEN GOCONTACT ====================
def get_gocontact_token():
    """Obtiene token de autenticación de GoContact usando Basic Auth"""
    global current_token, token_expiry
    
    try:
        credentials = f"{API_USER}:{API_PASSWORD}"
        token_base64 = base64.b64encode(credentials.encode()).decode()
        
        headers = {
            "Authorization": f"Basic {token_base64}",
            "Content-Type": "application/json"
        }
        
        response = requests.post(
            f"{API_BASE_URL}/auth/token",
            headers=headers,
            timeout=30
        )
        
        if response.status_code == 200:
            data = response.json()
            if data.get("success"):
                current_token = data.get("token")
                expire_seconds = data.get("expire_in", 86400)
                token_expiry = datetime.now() + timedelta(seconds=expire_seconds)
                print(f"✅ Token obtenido exitosamente. Expira en {expire_seconds}s ({token_expiry.strftime('%Y-%m-%d %H:%M:%S')})")
                return True
        
        print(f"❌ Error obteniendo token: {response.status_code} - {response.text[:200]}")
        return False
    
    except Exception as e:
        print(f"❌ Excepción obteniendo token: {str(e)}")
        return False

def ensure_valid_token():
    """Asegura que el token esté válido, renovándolo si es necesario"""
    global current_token, token_expiry
    
    if not current_token or not token_expiry:
        return get_gocontact_token()
    
    if datetime.now() >= token_expiry - timedelta(minutes=5):
        print("🔄 Token próximo a expirar, renovando...")
        return get_gocontact_token()
    
    return True

# ==================== OBTENCIÓN DE DATOS ====================
def fetch_gocontact_data():
    """Obtiene datos de la API de GoContact"""
    global cached_data
    
    if not ensure_valid_token():
        print("❌ No se pudo validar el token")
        return None
    
    try:
        headers = {
            "Authorization": f"Bearer {current_token}",
            "Content-Type": "application/json"
        }
        
        response = requests.get(
            f"{API_BASE_URL}/api/tables/maestra_gestion",
            headers=headers,
            timeout=60
        )
        
        if response.status_code == 200:
            data = response.json()
            
            if isinstance(data, dict):
                for key in ['data', 'result', 'rows', 'records']:
                    if key in data and isinstance(data[key], list):
                        data = data[key]
                        break
                else:
                    data = [data]
            
            if not isinstance(data, list):
                data = [data]
            
            cleaned_data = []
            for item in data:
                if isinstance(item, dict):
                    cleaned_item = {k: clean_for_json(v) for k, v in item.items()}
                    cleaned_data.append(cleaned_item)
            
            cached_data = cleaned_data
            print(f"✅ Datos obtenidos: {len(cleaned_data)} registros")
            return cleaned_data
        
        print(f"❌ Error HTTP {response.status_code}: {response.text[:200]}")
        return None
    
    except Exception as e:
        print(f"❌ Excepción obteniendo datos: {str(e)}")
        return None

# ==================== AGRUPACIÓN DE OBLIGACIONES ====================
def group_obligations_by_identification(data):
    """Agrupa todas las obligaciones por identificación"""
    obligations_map = defaultdict(list)
    
    for record in data:
        if isinstance(record, dict):
            identificacion = str(record.get('identificacion', '')).strip()
            obligacion = str(record.get('obligacion', '')).strip()
            
            if identificacion and obligacion:
                if obligacion not in obligations_map[identificacion]:
                    obligations_map[identificacion].append(obligacion)
    
    # Convertir a string separado por comas
    result = {}
    for identificacion, obligations in obligations_map.items():
        result[identificacion] = ','.join(obligations)
    
    print(f"📊 Obligaciones agrupadas para {len(result)} identificaciones")
    return result

# ==================== GUARDADO DE JSON ====================
def save_json_full(data):
    """Guarda JSON completo con todos los campos + ID_Grabacion vacío"""
    try:
        os.makedirs(JSON_PATH, exist_ok=True)
        
        data_with_id = []
        for record in data:
            if isinstance(record, dict):
                record_copy = dict(record)
                record_copy['ID_Grabacion'] = ""
                data_with_id.append(record_copy)
            else:
                data_with_id.append({'value': record, 'ID_Grabacion': ""})
        
        full_path = os.path.join(JSON_PATH, JSON_FULL_NAME)
        with open(full_path, 'w', encoding='utf-8') as f:
            json.dump(data_with_id, f, ensure_ascii=False, indent=2)
        
        print(f"✅ JSON completo guardado: {full_path} ({len(data_with_id)} registros)")
        return True
    
    except Exception as e:
        print(f"❌ Error guardando JSON completo: {str(e)}")
        return False

def save_json_filtered(data):
    """Guarda JSON filtrado con las nuevas columnas y orden especificado"""
    try:
        os.makedirs(JSON_PATH, exist_ok=True)
        
        # Agrupar obligaciones por identificación
        obligations_grouped = group_obligations_by_identification(data)
        
        filtered_data = []
        for record in data:
            if isinstance(record, dict):
                identificacion = str(record.get('identificacion', '')).strip()
                
                filtered_record = {
                    'casa_de_cobranza': record.get('casa_de_cobranza', ''),
                    'uuid': record.get('uuid', ''),
                    'tipo_id_cliente': 'CC',  # Valor fijo
                    'ID Cliente': record.get('identificacion', ''),  # Renombrado
                    'tipo_id_asesor': 'CC',  # Valor fijo
                    'ID Asesor': record.get('identificacion_de_agente', ''),  # Renombrado
                    'Fecha Llamada': record.get('fecha_de_llamada', ''),  # Renombrado
                    'Hora Llamada': record.get('hora_de_llamada', ''),  # Renombrado
                    'Duracion': '',  # Vacío por defecto
                    'Tipo de resultado': record.get('nivel_dos', ''),  # Renombrado
                    'No de obligacion': obligations_grouped.get(identificacion, ''),  # Obligaciones agrupadas
                    'si_se_corto_o_no_la_llamada': '',  # Vacío por defecto
                    'Tipo de Interaccion': record.get('tipo_de_llamada', '')  # Renombrado
                }
                filtered_data.append(filtered_record)
        
        filtered_path = os.path.join(JSON_PATH, JSON_FILTERED_NAME)
        with open(filtered_path, 'w', encoding='utf-8') as f:
            json.dump(filtered_data, f, ensure_ascii=False, indent=2)
        
        print(f"✅ JSON filtrado guardado: {filtered_path} ({len(filtered_data)} registros)")
        return True
    
    except Exception as e:
        print(f"❌ Error guardando JSON filtrado: {str(e)}")
        return False

def save_individual_jsons(data):
    """Guarda JSONs individuales por cada gestión con nuevo formato de nombre"""
    try:
        os.makedirs(JSON_PATH, exist_ok=True)
        
        # Limpiar JSONs individuales antiguos
        old_files = [f for f in os.listdir(JSON_PATH) 
                     if f.startswith(JSON_PREFIX) and f.endswith('.json')]
        for old_file in old_files:
            try:
                os.remove(os.path.join(JSON_PATH, old_file))
            except:
                pass
        
        # Agrupar obligaciones por identificación
        obligations_grouped = group_obligations_by_identification(data)
        
        count = 0
        saved_files = []
        
        for record in data:
            if not isinstance(record, dict):
                continue
            
            identificacion = str(record.get('identificacion', 'UNKNOWN')).strip()
            telefono = str(record.get('telefono_al_que_llamo', 'UNKNOWN')).strip()
            fecha_llamada = record.get('fecha_de_llamada', '')
            
            # Formatear fecha como número: YYYYMMDDHHMMSS
            fecha_str = ''.join(filter(str.isdigit, str(fecha_llamada)))[:14]
            if not fecha_str or len(fecha_str) < 8:
                fecha_str = datetime.now().strftime("%Y%m%d%H%M%S")
            
            # Nombre de archivo: cob_cac_identificacion_telefono_al_que_llamo_fecha_de_llamada.json
            filename = f"{JSON_PREFIX}_{identificacion}_{telefono}_{fecha_str}.json"
            filepath = os.path.join(JSON_PATH, filename)
            
            # Registro con nuevo formato
            simplified_record = {
                'casa_de_cobranza': record.get('casa_de_cobranza', ''),
                'uuid': record.get('uuid', ''),
                'tipo_id_cliente': 'CC',
                'ID Cliente': identificacion,
                'tipo_id_asesor': 'CC',
                'ID Asesor': record.get('identificacion_de_agente', ''),
                'Fecha Llamada': fecha_llamada,
                'Hora Llamada': record.get('hora_de_llamada', ''),
                'Duracion': '',
                'Tipo de resultado': record.get('nivel_dos', ''),
                'No de obligacion': obligations_grouped.get(identificacion, ''),  # Todas las obligaciones agrupadas
                'si_se_corto_o_no_la_llamada': '',
                'Tipo de Interaccion': record.get('tipo_de_llamada', '')
            }
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(simplified_record, f, ensure_ascii=False, indent=2)
            
            saved_files.append(filepath)
            count += 1
        
        print(f"✅ {count} JSONs individuales guardados")
        
        # Crear ZIP con todos los JSONs individuales
        create_individual_zip(saved_files)
        
        return True
    
    except Exception as e:
        print(f"❌ Error guardando JSONs individuales: {str(e)}")
        return False

def create_individual_zip(json_files):
    """Crea un ZIP con todos los JSONs individuales filtrados"""
    try:
        print(f"📦 Iniciando creación de ZIP filtrado...")
        print(f"   Archivos a comprimir: {len(json_files)}")
        
        if not json_files:
            print("⚠️ No hay archivos para comprimir en ZIP filtrado")
            return None
        
        fecha_hora = datetime.now().strftime("%Y%m%d_%H%M%S")
        zip_filename = f"INGESTA_CORTE_{fecha_hora}.zip"
        zip_path = os.path.join(JSON_PATH, zip_filename)
        
        print(f"   Nombre del ZIP: {zip_filename}")
        print(f"   Ruta completa: {zip_path}")
        
        # Limpiar ZIPs antiguos del mismo tipo
        old_zips = [f for f in os.listdir(JSON_PATH) 
                    if f.startswith("INGESTA_CORTE_") and f.endswith('.zip')]
        if old_zips:
            print(f"   🗑️ Eliminando {len(old_zips)} ZIP(s) antiguo(s)...")
            for old_zip in old_zips:
                try:
                    os.remove(os.path.join(JSON_PATH, old_zip))
                    print(f"      Eliminado: {old_zip}")
                except Exception as e:
                    print(f"      Error eliminando {old_zip}: {str(e)}")
        
        # Crear nuevo ZIP
        files_added = 0
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for json_file in json_files:
                if os.path.exists(json_file):
                    arcname = os.path.basename(json_file)
                    zipf.write(json_file, arcname)
                    files_added += 1
                else:
                    print(f"      ⚠️ Archivo no existe: {json_file}")
        
        if os.path.exists(zip_path):
            zip_size = os.path.getsize(zip_path) / 1024
            print(f"✅ ZIP filtrado creado exitosamente: {zip_filename}")
            print(f"   📊 Archivos comprimidos: {files_added}")
            print(f"   💾 Tamaño: {zip_size:.2f} KB")
            print(f"   📍 Ubicación: {zip_path}")
            return zip_path
        else:
            print(f"❌ El archivo ZIP no se creó: {zip_path}")
            return None
    
    except Exception as e:
        print(f"❌ Error creando ZIP individual: {str(e)}")
        import traceback
        traceback.print_exc()
        return None

def save_complete_jsons_and_zip(data):
    """Guarda JSONs completos (uno por registro) y los comprime en un ZIP"""
    try:
        print(f"📦 Iniciando creación de JSONs completos y ZIP...")
        print(f"   Registros a procesar: {len(data)}")
        
        os.makedirs(JSON_PATH, exist_ok=True)
        
        # Crear carpeta temporal para JSONs completos
        temp_complete_folder = os.path.join(JSON_PATH, "_temp_complete_jsons")
        if os.path.exists(temp_complete_folder):
            import shutil
            shutil.rmtree(temp_complete_folder)
        os.makedirs(temp_complete_folder, exist_ok=True)
        print(f"   Carpeta temporal: {temp_complete_folder}")
        
        saved_files = []
        count = 0
        
        for record in data:
            if not isinstance(record, dict):
                continue
            
            # Agregar ID_Grabacion vacío
            record_copy = dict(record)
            record_copy['ID_Grabacion'] = ""
            
            identificacion = str(record.get('identificacion', 'UNKNOWN')).strip()
            telefono = str(record.get('telefono_al_que_llamo', 'UNKNOWN')).strip()
            fecha_llamada = record.get('fecha_de_llamada', '')
            
            # Formatear fecha
            fecha_str = ''.join(filter(str.isdigit, str(fecha_llamada)))[:14]
            if not fecha_str or len(fecha_str) < 8:
                fecha_str = datetime.now().strftime("%Y%m%d%H%M%S")
            
            # Nombre de archivo: cob_cac_identificacion_telefono_al_que_llamo_fecha_de_llamada.json
            filename = f"{JSON_PREFIX}_{identificacion}_{telefono}_{fecha_str}.json"
            filepath = os.path.join(temp_complete_folder, filename)
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(record_copy, f, ensure_ascii=False, indent=2)
            
            saved_files.append(filepath)
            count += 1
        
        print(f"✅ {count} JSONs completos creados en carpeta temporal")
        
        if not saved_files:
            print("⚠️ No hay archivos para comprimir en ZIP completo")
            return None
        
        # Crear ZIP con todos los JSONs completos
        fecha_hora = datetime.now().strftime("%Y%m%d_%H%M%S")
        zip_filename = f"INGESTA_COMPLETA_CORTE_{fecha_hora}.zip"
        zip_path = os.path.join(JSON_PATH, zip_filename)
        
        print(f"   Nombre del ZIP: {zip_filename}")
        print(f"   Ruta completa: {zip_path}")
        
        # Limpiar ZIPs completos antiguos
        old_zips = [f for f in os.listdir(JSON_PATH) 
                    if f.startswith("INGESTA_COMPLETA_CORTE_") and f.endswith('.zip')]
        if old_zips:
            print(f"   🗑️ Eliminando {len(old_zips)} ZIP(s) completo(s) antiguo(s)...")
            for old_zip in old_zips:
                try:
                    os.remove(os.path.join(JSON_PATH, old_zip))
                    print(f"      Eliminado: {old_zip}")
                except Exception as e:
                    print(f"      Error eliminando {old_zip}: {str(e)}")
        
        # Crear nuevo ZIP
        files_added = 0
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
            for json_file in saved_files:
                if os.path.exists(json_file):
                    arcname = os.path.basename(json_file)
                    zipf.write(json_file, arcname)
                    files_added += 1
        
        if os.path.exists(zip_path):
            zip_size = os.path.getsize(zip_path) / 1024
            print(f"✅ ZIP completo creado exitosamente: {zip_filename}")
            print(f"   📊 Archivos comprimidos: {files_added}")
            print(f"   💾 Tamaño: {zip_size:.2f} KB")
            print(f"   📍 Ubicación: {zip_path}")
        else:
            print(f"❌ El archivo ZIP no se creó: {zip_path}")
            zip_path = None
        
        # Limpiar carpeta temporal
        print(f"   🧹 Limpiando carpeta temporal...")
        import shutil
        shutil.rmtree(temp_complete_folder, ignore_errors=True)
        
        return zip_path
    
    except Exception as e:
        print(f"❌ Error creando JSONs completos y ZIP: {str(e)}")
        import traceback
        traceback.print_exc()
        return None

# ==================== SQL SERVER ====================
def get_sql_connection():
    """Obtiene conexión a SQL Server"""
    try:
        conn_str = (
            f"DRIVER={{ODBC Driver 17 for SQL Server}};"
            f"SERVER={SQL_SERVER};"
            f"DATABASE={SQL_DATABASE};"
            f"UID={SQL_USERNAME};"
            f"PWD={SQL_PASSWORD};"
            f"TrustServerCertificate=yes;"
        )
        return pyodbc.connect(conn_str, timeout=30)
    except Exception as e:
        print(f"❌ Error conectando a SQL Server: {str(e)}")
        return None

def recreate_sql_table(cursor, columns):
    """Recrea la tabla SQL con las columnas necesarias"""
    try:
        cursor.execute(f"""
            IF OBJECT_ID(N'{SQL_TABLE}', N'U') IS NOT NULL 
                DROP TABLE {SQL_TABLE};
        """)
        
        cols_sql = [
            "id INT IDENTITY(1,1) PRIMARY KEY",
            "fecha_carga DATETIME DEFAULT GETDATE()"
        ]
        
        for col in columns:
            cols_sql.append(f"[{col}] NVARCHAR(MAX) NULL")
        
        if 'ID_Grabacion' not in columns:
            cols_sql.append("[ID_Grabacion] NVARCHAR(MAX) NULL")
        
        create_sql = f"CREATE TABLE {SQL_TABLE} ({', '.join(cols_sql)});"
        cursor.execute(create_sql)
        cursor.commit()
        
        print(f"✅ Tabla {SQL_TABLE} recreada con {len(columns) + 3} columnas")
        return True
    
    except Exception as e:
        print(f"❌ Error recreando tabla: {str(e)}")
        return False

def sync_to_sql_server(data):
    """Sincroniza datos a SQL Server"""
    if not data:
        print("⚠️ No hay datos para sincronizar a SQL Server")
        return False
    
    conn = get_sql_connection()
    if not conn:
        return False
    
    try:
        cursor = conn.cursor()
        
        all_columns = set()
        for record in data:
            if isinstance(record, dict):
                for key in record.keys():
                    all_columns.add(sanitize_column_name(key))
        
        all_columns.add('ID_Grabacion')
        columns = sorted(list(all_columns))
        
        if not recreate_sql_table(cursor, columns):
            return False
        
        insert_cols = [f"[{col}]" for col in columns]
        placeholders = ','.join(['?'] * len(columns))
        insert_sql = f"INSERT INTO {SQL_TABLE} ({','.join(insert_cols)}) VALUES ({placeholders})"
        
        inserted = 0
        for record in data:
            if not isinstance(record, dict):
                continue
            
            values = []
            for col in columns:
                value = ""
                
                if col == 'ID_Grabacion':
                    value = ""
                else:
                    for key, val in record.items():
                        if sanitize_column_name(key) == col:
                            value = str(val) if val is not None else ""
                            break
                
                values.append(value)
            
            cursor.execute(insert_sql, values)
            inserted += 1
        
        conn.commit()
        print(f"✅ {inserted} registros insertados en SQL Server")
        return True
    
    except Exception as e:
        print(f"❌ Error sincronizando a SQL Server: {str(e)}")
        return False
    
    finally:
        conn.close()

def read_sql_table():
    """Lee todos los datos de la tabla SQL"""
    conn = get_sql_connection()
    if not conn:
        return None
    
    try:
        cursor = conn.cursor()
        cursor.execute(f"SELECT * FROM {SQL_TABLE}")
        
        columns = [column[0] for column in cursor.description]
        rows = cursor.fetchall()
        
        result = []
        for row in rows:
            row_dict = {}
            for i, col in enumerate(columns):
                value = row[i]
                if isinstance(value, datetime):
                    value = value.isoformat()
                row_dict[col] = value
            result.append(row_dict)
        
        return result
    
    except Exception as e:
        print(f"❌ Error leyendo tabla SQL: {str(e)}")
        return None
    
    finally:
        conn.close()

# ==================== SINCRONIZACIÓN AUTOMÁTICA ==================== Andressssss
def sync_process():
    """Proceso de sincronización que detecta cambios automáticamente"""
    global last_update, last_data_hash, is_running
    
    print("🚀 Iniciando monitoreo de cambios en tiempo real...")
    
    while is_running:
        try:
            print(f"\n{'='*70}")
            print(f"🔍 Verificando cambios: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            print(f"{'='*70}")
            
            # Obtener datos
            data = fetch_gocontact_data()
            
            if data:
                # Calcular hash de los datos
                current_hash = calculate_data_hash(data)
                
                # Verificar si hubo cambios
                if current_hash != last_data_hash:
                    print("🔄 ¡CAMBIOS DETECTADOS! Sincronizando...")
                    
                    # Guardar JSONs
                    save_json_full(data)
                    save_json_filtered(data)
                    save_individual_jsons(data)  # Crea JSONs filtrados + ZIP
                    save_complete_jsons_and_zip(data)  # Crea JSONs completos + ZIP
                    
                    # Sincronizar con SQL Server
                    sync_to_sql_server(data)
                    
                    last_data_hash = current_hash
                    last_update = datetime.now()
                    
                    print(f"✅ Sincronización completada: {last_update.strftime('%Y-%m-%d %H:%M:%S')}")
                else:
                    print("✓ Sin cambios detectados")
            else:
                print("⚠️ No se obtuvieron datos")
            
            print(f"⏳ Próxima verificación en {CHECK_INTERVAL} segundos...")
            time.sleep(CHECK_INTERVAL)
        
        except Exception as e:
            print(f"❌ Error en sincronización: {str(e)}")
            time.sleep(CHECK_INTERVAL)

def start_sync_thread():
    """Inicia el thread de sincronización automática"""
    global sync_thread, is_running
    
    if not is_running:
        is_running = True
        sync_thread = threading.Thread(target=sync_process, daemon=True)
        sync_thread.start()
        print("✅ Thread de sincronización iniciado")

def stop_sync_thread():
    """Detiene el thread de sincronización"""
    global is_running
    is_running = False
    print("⏸️ Thread de sincronización detenido")

# ==================== FLASK ROUTES ====================
HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>GoContact API - Sistema de Gestión en Tiempo Real</title>
    <style>
        * { margin: 0; padding: 0; box-sizing: border-box; }
        body {
            font-family: 'Segoe UI', Arial, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            padding: 20px;
        }
        .container {
            max-width: 1200px;
            margin: 0 auto;
            background: white;
            border-radius: 20px;
            padding: 40px;
            box-shadow: 0 20px 60px rgba(0,0,0,0.3);
        }
        h1 {
            color: #333;
            margin-bottom: 10px;
            font-size: 2.2em;
        }
        .subtitle {
            color: #666;
            margin-bottom: 30px;
            font-size: 1.1em;
        }
        .status-banner {
            background: linear-gradient(135deg, #00b09b, #96c93d);
            color: white;
            padding: 25px;
            border-radius: 15px;
            margin-bottom: 30px;
            display: flex;
            align-items: center;
            gap: 15px;
        }
        .status-indicator {
            width: 20px;
            height: 20px;
            border-radius: 50%;
            background: white;
            animation: pulse 2s infinite;
        }
        @keyframes pulse {
            0%, 100% { opacity: 1; transform: scale(1); }
            50% { opacity: 0.6; transform: scale(1.1); }
        }
        .info-grid {
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
            gap: 20px;
            margin: 30px 0;
        }
        .info-card {
            background: linear-gradient(135deg, #667eea, #764ba2);
            color: white;
            padding: 25px;
            border-radius: 12px;
            box-shadow: 0 4px 15px rgba(0,0,0,0.1);
        }
        .info-label {
            font-size: 0.9em;
            opacity: 0.9;
            margin-bottom: 8px;
        }
        .info-value {
            font-size: 1.5em;
            font-weight: bold;
        }
        .endpoints {
            background: #f8f9fa;
            padding: 25px;
            border-radius: 12px;
            margin-top: 30px;
        }
        .endpoints h3 {
            color: #333;
            margin-bottom: 15px;
        }
        .endpoint-item {
            background: white;
            padding: 15px;
            margin: 10px 0;
            border-radius: 8px;
            border-left: 4px solid #667eea;
            font-family: 'Courier New', monospace;
            font-size: 0.9em;
        }
        .method {
            display: inline-block;
            background: #667eea;
            color: white;
            padding: 3px 8px;
            border-radius: 4px;
            font-size: 0.8em;
            margin-right: 10px;
        }
        .footer {
            text-align: center;
            color: #666;
            margin-top: 40px;
            padding-top: 20px;
            border-top: 2px solid #eee;
        }
    </style>
    <script>
        setInterval(() => location.reload(), 30000);
    </script>
</head>
<body>
    <div class="container">
        <h1>🚀 GoContact API - Sistema de Gestión</h1>
        <p class="subtitle">Monitoreo y Sincronización en Tiempo Real</p>
        
        <div class="status-banner">
            <div class="status-indicator"></div>
            <div>
                <h2 style="margin:0">TODOS LOS PROCESOS ESTÁN CORRIENDO EN TIEMPO REAL</h2>
                <p style="margin:5px 0 0 0; opacity:0.9">Sistema activo y detectando cambios automáticamente</p>
            </div>
        </div>
        
        <div class="info-grid">
            <div class="info-card">
                <div class="info-label">📅 Última Actualización</div>
                <div class="info-value">{{ last_update }}</div>
            </div>
            <div class="info-card">
                <div class="info-label">🔐 Estado del Token</div>
                <div class="info-value">{{ token_status }}</div>
            </div>
            <div class="info-card">
                <div class="info-label">📊 Registros Totales</div>
                <div class="info-value">{{ record_count }}</div>
            </div>
            <div class="info-card">
                <div class="info-label">🗄️ SQL Server</div>
                <div class="info-value">{{ sql_status }}</div>
            </div>
            <div class="info-card">
                <div class="info-label">📄 JSON Completo</div>
                <div class="info-value">✅ Actualizado</div>
            </div>
            <div class="info-card">
                <div class="info-label">📋 JSON Filtrado</div>
                <div class="info-value">✅ Actualizado</div>
            </div>
            <div class="info-card">
                <div class="info-label">📦 ZIP Filtrado</div>
                <div class="info-value">{{ zip_filtered_status }}</div>
            </div>
            <div class="info-card">
                <div class="info-label">📦 ZIP Completo</div>
                <div class="info-value">{{ zip_complete_status }}</div>
            </div>
        </div>
        
        <div class="endpoints">
            <h3>🔗 Endpoints de la API</h3>
            <p style="color:#666; margin-bottom:15px">Todos los endpoints requieren el parámetro <code>?token={{ required_token }}</code></p>
            
            <div class="endpoint-item">
                <span class="method">GET</span>
                <strong>/api/data-full</strong> - Obtiene el JSON completo con todos los campos
            </div>
            
            <div class="endpoint-item">
                <span class="method">GET</span>
                <strong>/api/data-filtered</strong> - Obtiene el JSON filtrado (identificacion, obligacion, fecha_gestion, ID_Grabacion)
            </div>
            
            <div class="endpoint-item">
                <span class="method">GET</span>
                <strong>/api/data-individual</strong> - Obtiene todos los JSONs individuales
            </div>
            
            <div class="endpoint-item">
                <span class="method">GET</span>
                <strong>/api/data-sql</strong> - Obtiene los datos actuales de SQL Server
            </div>
            
            <div class="endpoint-item">
                <span class="method">POST</span>
                <strong>/api/force-sync</strong> - Fuerza una sincronización inmediata
            </div>
            
            <div class="endpoint-item">
                <span class="method">GET</span>
                <strong>/api/status</strong> - Obtiene el estado del sistema
            </div>
            
            <div class="endpoint-item">
                <span class="method">GET</span>
                <strong>/api/download-zip-filtered</strong> - Descarga el ZIP con JSONs filtrados
            </div>
            
            <div class="endpoint-item">
                <span class="method">GET</span>
                <strong>/api/download-zip-complete</strong> - Descarga el ZIP con JSONs completos
            </div>
        </div>
        
        <div class="footer">
            <p><strong>🔄 Verificación automática cada {{ check_interval }} segundos</strong></p>
            <p>📡 Servidor: {{ public_ip }}:{{ server_port }} (Escuchando en todas las interfaces)</p>
            <p>📂 Carpeta JSON: {{ json_path }}</p>
        </div>
    </div>
</body>
</html>
"""

@app.route('/')
@require_token
def index():
    """Dashboard principal"""
    record_count = 0
    sql_status = "⚠️ Sin datos"
    zip_filtered_status = "⚠️ No generado"
    zip_complete_status = "⚠️ No generado"
    
    # Contar registros del JSON completo
    try:
        json_full_path = os.path.join(JSON_PATH, JSON_FULL_NAME)
        if os.path.exists(json_full_path):
            with open(json_full_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                record_count = len(data)
    except:
        pass
    
    # Verificar SQL
    try:
        sql_data = read_sql_table()
        if sql_data:
            sql_status = f"✅ {len(sql_data):,} registros"
    except:
        pass
    
    # Verificar ZIPs
    try:
        files = os.listdir(JSON_PATH)
        for f in files:
            if f.startswith("INGESTA_CORTE_") and f.endswith('.zip'):
                zip_filtered_status = "✅ Disponible"
            elif f.startswith("INGESTA_COMPLETA_CORTE_") and f.endswith('.zip'):
                zip_complete_status = "✅ Disponible"
    except:
        pass
    
    token_status = "✅ Válido" if (current_token and token_expiry and datetime.now() < token_expiry) else "⚠️ Renovando"
    last_update_str = last_update.strftime('%Y-%m-%d %H:%M:%S') if last_update else "Iniciando..."
    
    return render_template_string(
        HTML_TEMPLATE,
        last_update=last_update_str,
        token_status=token_status,
        record_count=f"{record_count:,}",
        sql_status=sql_status,
        zip_filtered_status=zip_filtered_status,
        zip_complete_status=zip_complete_status,
        check_interval=CHECK_INTERVAL,
        public_ip=PUBLIC_IP,
        server_port=FLASK_PORT,
        json_path=JSON_PATH,
        required_token=REQUIRED_TOKEN
    )

@app.route('/api/data-full')
@require_token
def api_data_full():
    """API: Retorna el JSON completo con todos los campos"""
    try:
        json_path = os.path.join(JSON_PATH, JSON_FULL_NAME)
        if not os.path.exists(json_path):
            return jsonify({
                "success": False,
                "error": "JSON completo no encontrado",
                "message": "El archivo no existe. Espere la primera sincronización."
            }), 404
        
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        return jsonify({
            "success": True,
            "count": len(data),
            "data": data,
            "last_update": last_update.isoformat() if last_update else None
        })
    
    except Exception as e:
        return jsonify({
            "success": False,
            "error": "Error leyendo JSON completo",
            "message": str(e)
        }), 500

@app.route('/api/data-filtered')
@require_token
def api_data_filtered():
    """API: Retorna el JSON filtrado (solo 4 campos)"""
    try:
        json_path = os.path.join(JSON_PATH, JSON_FILTERED_NAME)
        if not os.path.exists(json_path):
            return jsonify({
                "success": False,
                "error": "JSON filtrado no encontrado",
                "message": "El archivo no existe. Espere la primera sincronización."
            }), 404
        
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        return jsonify({
            "success": True,
            "count": len(data),
            "data": data,
            "fields": ["identificacion", "obligacion", "fecha_gestion", "ID_Grabacion"],
            "last_update": last_update.isoformat() if last_update else None
        })
    
    except Exception as e:
        return jsonify({
            "success": False,
            "error": "Error leyendo JSON filtrado",
            "message": str(e)
        }), 500

@app.route('/api/data-individual')
@require_token
def api_data_individual():
    """API: Retorna todos los JSONs individuales"""
    try:
        if not os.path.exists(JSON_PATH):
            return jsonify({
                "success": False,
                "error": "Carpeta no encontrada",
                "message": f"La carpeta {JSON_PATH} no existe"
            }), 404
        
        # Buscar archivos individuales
        files = [f for f in os.listdir(JSON_PATH) 
                if f.startswith(JSON_PREFIX) and f.endswith('.json')]
        
        records = []
        for filename in files:
            filepath = os.path.join(JSON_PATH, filename)
            try:
                with open(filepath, 'r', encoding='utf-8') as f:
                    record = json.load(f)
                    records.append(record)
            except:
                continue
        
        return jsonify({
            "success": True,
            "count": len(records),
            "data": records,
            "files_found": len(files),
            "last_update": last_update.isoformat() if last_update else None
        })
    
    except Exception as e:
        return jsonify({
            "success": False,
            "error": "Error leyendo JSONs individuales",
            "message": str(e)
        }), 500

@app.route('/api/data-sql')
@require_token
def api_data_sql():
    """API: Retorna los datos de SQL Server"""
    try:
        rows = read_sql_table()
        
        if rows is None:
            return jsonify({
                "success": False,
                "error": "Error leyendo SQL Server",
                "message": "No se pudo conectar o leer la tabla"
            }), 500
        
        return jsonify({
            "success": True,
            "count": len(rows),
            "data": rows,
            "table": SQL_TABLE,
            "server": SQL_SERVER,
            "database": SQL_DATABASE,
            "last_update": last_update.isoformat() if last_update else None
        })
    
    except Exception as e:
        return jsonify({
            "success": False,
            "error": "Error en consulta SQL",
            "message": str(e)
        }), 500

@app.route('/api/force-sync', methods=['GET', 'POST'])
@require_token
def api_force_sync():
    """API: Fuerza una sincronización inmediata"""
    try:
        print("\n🔄 SINCRONIZACIÓN FORZADA INICIADA")
        
        # Obtener datos
        data = fetch_gocontact_data()
        
        if not data:
            return jsonify({
                "success": False,
                "error": "No se pudieron obtener datos",
                "message": "Error al consultar la API de GoContact"
            }), 500
        
        # Guardar JSONs
        json_full_saved = save_json_full(data)
        json_filtered_saved = save_json_filtered(data)
        json_individual_saved = save_individual_jsons(data)  # Crea ZIP filtrado
        json_complete_zip = save_complete_jsons_and_zip(data)  # Crea ZIP completo
        
        # Sincronizar SQL
        sql_synced = sync_to_sql_server(data)
        
        # Actualizar hash y timestamp
        global last_data_hash, last_update
        last_data_hash = calculate_data_hash(data)
        last_update = datetime.now()
        
        return jsonify({
            "success": True,
            "message": "Sincronización forzada completada exitosamente",
            "results": {
                "records_processed": len(data),
                "json_full_saved": json_full_saved,
                "json_filtered_saved": json_filtered_saved,
                "json_individual_saved": json_individual_saved,
                "json_complete_zip_created": json_complete_zip is not None,
                "sql_synced": sql_synced
            },
            "timestamp": last_update.isoformat()
        })
    
    except Exception as e:
        return jsonify({
            "success": False,
            "error": "Error en sincronización forzada",
            "message": str(e)
        }), 500

@app.route('/api/status')
@require_token
def api_status():
    """API: Retorna el estado actual del sistema"""
    try:
        # Contar registros
        record_count = 0
        try:
            json_full_path = os.path.join(JSON_PATH, JSON_FULL_NAME)
            if os.path.exists(json_full_path):
                with open(json_full_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    record_count = len(data)
        except:
            pass
        
        # Estado SQL
        sql_record_count = 0
        try:
            sql_data = read_sql_table()
            if sql_data:
                sql_record_count = len(sql_data)
        except:
            pass
        
        # Buscar ZIPs creados
        zip_filtered = None
        zip_complete = None
        try:
            files = os.listdir(JSON_PATH)
            for f in files:
                if f.startswith("INGESTA_CORTE_") and f.endswith('.zip'):
                    zip_filtered = f
                elif f.startswith("INGESTA_COMPLETA_CORTE_") and f.endswith('.zip'):
                    zip_complete = f
        except:
            pass
        
        return jsonify({
            "success": True,
            "status": {
                "system_running": is_running,
                "token_valid": current_token is not None and token_expiry and datetime.now() < token_expiry,
                "token_expiry": token_expiry.isoformat() if token_expiry else None,
                "last_update": last_update.isoformat() if last_update else None,
                "last_data_hash": last_data_hash
            },
            "data": {
                "json_record_count": record_count,
                "sql_record_count": sql_record_count
            },
            "files": {
                "zip_filtered": zip_filtered,
                "zip_complete": zip_complete
            },
            "config": {
                "check_interval": CHECK_INTERVAL,
                "sync_interval": SYNC_INTERVAL,
                "json_path": JSON_PATH,
                "sql_server": SQL_SERVER,
                "sql_database": SQL_DATABASE,
                "sql_table": SQL_TABLE,
                "public_ip": PUBLIC_IP
            },
            "timestamp": datetime.now().isoformat()
        })
    
    except Exception as e:
        return jsonify({
            "success": False,
            "error": "Error obteniendo estado",
            "message": str(e)
        }), 500

@app.route('/api/download-zip-filtered')
@require_token
def api_download_zip_filtered():
    """API: Descarga el ZIP con JSONs filtrados"""
    try:
        # Buscar el ZIP más reciente
        files = [f for f in os.listdir(JSON_PATH) 
                if f.startswith("INGESTA_CORTE_") and f.endswith('.zip')]
        
        if not files:
            return jsonify({
                "success": False,
                "error": "ZIP no encontrado",
                "message": "No se ha generado ningún ZIP filtrado aún"
            }), 404
        
        # Ordenar por fecha (más reciente primero)
        files.sort(reverse=True)
        zip_file = files[0]
        zip_path = os.path.join(JSON_PATH, zip_file)
        
        return send_file(
            zip_path,
            mimetype='application/zip',
            as_attachment=True,
            download_name=zip_file
        )
    
    except Exception as e:
        return jsonify({
            "success": False,
            "error": "Error descargando ZIP filtrado",
            "message": str(e)
        }), 500

@app.route('/api/download-zip-complete')
@require_token
def api_download_zip_complete():
    """API: Descarga el ZIP con JSONs completos"""
    try:
        # Buscar el ZIP más reciente
        files = [f for f in os.listdir(JSON_PATH) 
                if f.startswith("INGESTA_COMPLETA_CORTE_") and f.endswith('.zip')]
        
        if not files:
            return jsonify({
                "success": False,
                "error": "ZIP no encontrado",
                "message": "No se ha generado ningún ZIP completo aún"
            }), 404
        
        # Ordenar por fecha (más reciente primero)
        files.sort(reverse=True)
        zip_file = files[0]
        zip_path = os.path.join(JSON_PATH, zip_file)
        
        return send_file(
            zip_path,
            mimetype='application/zip',
            as_attachment=True,
            download_name=zip_file
        )
    
    except Exception as e:
        return jsonify({
            "success": False,
            "error": "Error descargando ZIP completo",
            "message": str(e)
        }), 500

# ==================== INICIO DE LA APLICACIÓN ====================
if __name__ == "__main__":
    print("="*70)
    print("🚀 INICIANDO SISTEMA GOCONTACT API - GESTIÓN EN TIEMPO REAL")
    print("="*70)
    print(f"📡 Servidor: {FLASK_HOST}:{FLASK_PORT}")
    print(f"🔐 Token requerido: {REQUIRED_TOKEN}")
    print(f"⏱️ Verificación de cambios: cada {CHECK_INTERVAL} segundos")
    print(f"📂 Carpeta JSON: {JSON_PATH}")
    print(f"🗄️ SQL Server: {SQL_SERVER}")
    print(f"📊 Base de datos: {SQL_DATABASE}")
    print(f"📋 Tabla: {SQL_TABLE}")
    print("="*70)
    
    # Crear carpeta destino
    try:
        os.makedirs(JSON_PATH, exist_ok=True)
        print(f"✅ Carpeta JSON creada/verificada: {JSON_PATH}")
    except Exception as e:
        print(f"⚠️ Advertencia: No se pudo crear la carpeta JSON: {str(e)}")
    
    # Obtener token inicial
    print("\n🔐 Obteniendo token de autenticación...")
    if not get_gocontact_token():
        print("❌ ERROR: No se pudo obtener el token inicial.")
        print("   Verifique las credenciales de la API:")
        print(f"   - Usuario: {API_USER}")
        print(f"   - URL: {API_BASE_URL}/auth/token")
        print("\n⚠️ El sistema continuará pero no podrá sincronizar datos hasta obtener el token.")
    else:
        print("✅ Token obtenido exitosamente")
    
    # Iniciar sincronización automática
    print("\n🔄 Iniciando sincronización automática...")
    start_sync_thread()
    
    print("\n" + "="*70)
    print("✅ SISTEMA INICIADO CORRECTAMENTE")
    print("="*70)
    print(f"\n🌐 Acceda al dashboard en:")
    print(f"   http://{PUBLIC_IP}:{FLASK_PORT}/?token={REQUIRED_TOKEN}")
    print(f"   http://localhost:{FLASK_PORT}/?token={REQUIRED_TOKEN}")
    print(f"\n📚 Documentación de endpoints:")
    print(f"   - GET  /api/data-full?token={REQUIRED_TOKEN}")
    print(f"   - GET  /api/data-filtered?token={REQUIRED_TOKEN}")
    print(f"   - GET  /api/data-individual?token={REQUIRED_TOKEN}")
    print(f"   - GET  /api/data-sql?token={REQUIRED_TOKEN}")
    print(f"   - POST /api/force-sync?token={REQUIRED_TOKEN}")
    print(f"   - GET  /api/status?token={REQUIRED_TOKEN}")
    print(f"   - GET  /api/download-zip-filtered?token={REQUIRED_TOKEN}")
    print(f"   - GET  /api/download-zip-complete?token={REQUIRED_TOKEN}")
    print("\n" + "="*70)
    print("🎯 El sistema está monitoreando cambios en tiempo real")
    print("="*70 + "\n")
    
    # Iniciar servidor Flask
    try:
        app.run(host=FLASK_HOST, port=FLASK_PORT, debug=False, threaded=True)
    except Exception as e:
        print(f"\n❌ Error al iniciar el servidor Flask: {str(e)}")
        print("   Verifique que:")
        print(f"   - El puerto {FLASK_PORT} esté disponible")
        print(f"   - Tenga permisos para escuchar en {FLASK_HOST}")
        stop_sync_thread()