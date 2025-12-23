import os
import zipfile
import pandas as pd
import pyodbc
from datetime import datetime
import time as t
from pathlib import Path

# ==========================================================
# CONFIGURACIÓN
# ==========================================================
RUTAS_MESES = {

    "12": r"\\172.16.11.173\Telefonica\COLOMBIA\BI\PAGOS\12. Diciembre",
}

SERVER = "172.16.11.160"
DATABASE = "Data Warehouse"
USERNAME = "cgelvis"
PASSWORD = "Cac2023*"

TABLA_SQL = "TELEFONICA_PAGOS_HISTORICO_AVI"

# Separadores posibles
SEPARADORES = ["|", "~", ",", ";", "\t"]

# ==========================================================
# FUNCIONES AUXILIARES
# ==========================================================
def detectar_separador(ruta_txt):
    with open(ruta_txt, "r", encoding="latin1", errors="ignore") as f:
        linea = f.readline()
    counts = {sep: linea.count(sep) for sep in SEPARADORES}
    return max(counts, key=counts.get)


def conectar_sql():
    conn_str = (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={SERVER};DATABASE={DATABASE};UID={USERNAME};PWD={PASSWORD};"
        f"TrustServerCertificate=yes;Connection Timeout=60;Command Timeout=0;"
    )
    return pyodbc.connect(conn_str)


def limpiar_columna(nombre):
    """Limpia nombres de columnas para SQL Server"""
    # Reemplazar caracteres especiales
    nombre = nombre.strip()
    nombre = nombre.replace(" ", "_")
    nombre = nombre.replace(".", "_")
    nombre = nombre.replace("-", "_")
    nombre = nombre.replace("/", "_")
    nombre = nombre.replace("(", "")
    nombre = nombre.replace(")", "")
    nombre = nombre.replace("[", "")
    nombre = nombre.replace("]", "")
    # Asegurar que no empiece con número
    if nombre and nombre[0].isdigit():
        nombre = "COL_" + nombre
    return nombre[:128]  # Límite de SQL Server


def crear_tabla_desde_dataframe(df, cursor):
    """Crea la tabla basándose en las columnas del DataFrame"""
    
    # Limpiar nombres de columnas
    df.columns = [limpiar_columna(col) for col in df.columns]
    
    # Eliminar tabla si existe
    cursor.execute(f"""
        IF OBJECT_ID('{TABLA_SQL}', 'U') IS NOT NULL
            DROP TABLE {TABLA_SQL}
    """)
    
    # Crear definición de columnas
    columnas_sql = []
    columnas_sql.append("id INT IDENTITY(1,1) PRIMARY KEY")
    columnas_sql.append("MES NVARCHAR(20)")
    columnas_sql.append("FECHA_INSERCION DATETIME DEFAULT GETDATE()")
    columnas_sql.append("CARGADA_POR NVARCHAR(100) DEFAULT 'CrisAVI'")
    
    # Agregar columnas del CSV
    for col in df.columns:
        columnas_sql.append(f"[{col}] NVARCHAR(MAX)")
    
    create_statement = f"""
        CREATE TABLE {TABLA_SQL} (
            {', '.join(columnas_sql)}
        )
    """
    
    cursor.execute(create_statement)
    cursor.connection.commit()
    print(f"✅ Tabla creada con {len(df.columns)} columnas del archivo")


def obtener_zip_mas_reciente(ruta_mes):
    """Obtiene el archivo ZIP más reciente de una carpeta"""
    zips = [os.path.join(ruta_mes, f) for f in os.listdir(ruta_mes) if f.lower().endswith(".zip")]
    
    if not zips:
        return None
    
    # Ordenar por fecha de modificación (más reciente primero)
    zips.sort(key=lambda x: os.path.getmtime(x), reverse=True)
    return zips[0]


def cargar_registros(df, mes, conn):
    """Carga los registros del DataFrame a SQL Server"""
    cursor = conn.cursor()
    
    ahora = datetime.now()
    
    # Preparar columnas para INSERT
    columnas_df = list(df.columns)
    columnas_insert = ["MES", "FECHA_INSERCION", "CARGADA_POR"] + [f"[{col}]" for col in columnas_df]
    placeholders = ", ".join(["?"] * len(columnas_insert))
    
    insert_sql = f"""
        INSERT INTO {TABLA_SQL} ({', '.join(columnas_insert)})
        VALUES ({placeholders})
    """
    
    # Procesar en lotes de 1000 registros
    BATCH_SIZE = 10000000
    total_registros = len(df)
    registros_insertados = 0
    
    for i in range(0, total_registros, BATCH_SIZE):
        batch = df.iloc[i:i + BATCH_SIZE]
        datos = []
        
        for _, row in batch.iterrows():
            fila = [mes, ahora, "CrisAVI"]
            # Agregar valores de cada columna
            for col in columnas_df:
                valor = row[col]
                # Convertir NaN a None
                if pd.isna(valor):
                    fila.append(None)
                else:
                    fila.append(str(valor))
            datos.append(tuple(fila))
        
        try:
            cursor.fast_executemany = True
            cursor.executemany(insert_sql, datos)
            conn.commit()
            registros_insertados += len(datos)
            print(f"  ⏳ Insertados {registros_insertados}/{total_registros} registros...")
        except Exception as e:
            print(f"⚠ Error insertando lote: {e}")
            # Intentar reconectar
            try:
                conn = conectar_sql()
                cursor = conn.cursor()
                cursor.fast_executemany = True
                cursor.executemany(insert_sql, datos)
                conn.commit()
                registros_insertados += len(datos)
                print(f"  ✅ Recuperado. Insertados {registros_insertados}/{total_registros} registros...")
            except Exception as e2:
                print(f"❌ No se pudo insertar el lote después de reintentar: {e2}")
                raise
    
    print(f"✅ Total insertado: {registros_insertados} registros")
    return conn


def procesar_todos_los_meses(conn):
    """Procesa el ZIP más reciente de cada mes y carga todo"""
    
    print("\n" + "=" * 60)
    print("RECOPILANDO ARCHIVOS MÁS RECIENTES DE CADA MES")
    print("=" * 60)
    
    # Encontrar el ZIP más reciente de todos los meses
    zip_mas_reciente = None
    mes_mas_reciente = None
    fecha_mas_reciente = None
    
    for mes, ruta in RUTAS_MESES.items():
        zip_path = obtener_zip_mas_reciente(ruta)
        if zip_path:
            fecha_mod = os.path.getmtime(zip_path)
            print(f"📂 Mes {mes}: {os.path.basename(zip_path)}")
            
            if fecha_mas_reciente is None or fecha_mod > fecha_mas_reciente:
                fecha_mas_reciente = fecha_mod
                zip_mas_reciente = zip_path
                mes_mas_reciente = mes
    
    if not zip_mas_reciente:
        print("❌ No se encontraron archivos ZIP en ninguna carpeta")
        return
    
    print("\n" + "=" * 60)
    print(f"📦 PROCESANDO ZIP MÁS RECIENTE DE TODOS LOS MESES")
    print(f"   Mes: {mes_mas_reciente}")
    print(f"   Archivo: {os.path.basename(zip_mas_reciente)}")
    print("=" * 60 + "\n")
    
    # Procesar el ZIP
    try:
        Path("./temp").mkdir(exist_ok=True)
        
        with zipfile.ZipFile(zip_mas_reciente, "r") as z:
            txt_files = [f for f in z.namelist() if f.lower().endswith((".txt", ".csv"))]
            
            if not txt_files:
                print("⚠ ZIP sin archivos TXT/CSV. Se omite.")
                return
            
            # Procesar el primer archivo encontrado
            txt = txt_files[0]
            print(f"📄 Procesando: {txt}")
            
            tmp_path = f"./temp/{os.path.basename(txt)}"
            z.extract(txt, "./temp")
            
            try:
                sep = detectar_separador(tmp_path)
                print(f"🔍 Separador detectado: '{sep}'")
                df = pd.read_csv(tmp_path, sep=sep, dtype=str, encoding="latin1", engine="python")
                
                print(f"📊 Datos leídos: {len(df)} filas, {len(df.columns)} columnas")
                print(f"📋 Columnas: {', '.join(df.columns[:5])}{'...' if len(df.columns) > 5 else ''}")
                
            except Exception as e:
                print(f"❌ Error leyendo archivo: {e}")
                return
            
            # Crear tabla y cargar datos
            cursor = conn.cursor()
            print("\n🔨 Creando tabla en SQL Server...")
            crear_tabla_desde_dataframe(df, cursor)
            
            print("\n📥 Cargando datos a SQL Server...")
            conn = cargar_registros(df, mes_mas_reciente, conn)
            
            # Limpiar archivo temporal
            try:
                os.remove(tmp_path)
            except:
                pass
            
    except Exception as e:
        print(f"❌ Error procesando ZIP: {e}")
        raise


# ==========================================================
# FUNCIÓN PRINCIPAL
# ==========================================================
def main():
    print("=" * 60)
    print("CARGA DE ARCHIVOS ZIP - PAGOS TELEFÓNICA")
    print("=" * 60)
    print("\n🔄 Este script cargará el ZIP MÁS RECIENTE de todos los meses")
    print("⚠️  La tabla será recreada completamente\n")
    print("⏱️  Iniciando en 15 segundos (presione Ctrl+C para cancelar)...\n")
    
    try:
        t.sleep(15)
    except KeyboardInterrupt:
        print("\n❌ Proceso cancelado por el usuario")
        return
    
    print("🚀 Iniciando proceso...\n")
    
    conn = conectar_sql()
    
    try:
        procesar_todos_los_meses(conn)
    except Exception as e:
        print(f"\n❌ Error durante el proceso: {e}")
    finally:
        conn.close()
    
    print("\n" + "=" * 60)
    print("✅ PROCESO FINALIZADO")
    print("=" * 60)


if __name__ == "__main__":
    main()