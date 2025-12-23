import os
import re
import pandas as pd
import pyodbc
from pathlib import Path
from datetime import datetime

# --- CONFIG SQL SERVER ---
SERVER = "172.16.11.160"
DATABASE = "Data warehouse"
USERNAME = "cgelvis"
PASSWORD = "Cac2023*"

# --- RUTAS DE CARPETAS PRINCIPALES ---
RUTA_ENTRADA = r"C:\Users\cadeavila\Desktop\MEJORTACOCRISTIAN"

# --- MAPEO DE CARPETAS -> TABLAS ---
MAPEO = {
    "IPhone": "TELEFONICA_IPHONE_AVI",
    "Provision": "TELEFONICA_PROVISION_AVI",
    "Churn": "TELEFONICA_CHURN_AVI",
    "Cosechas": "TELEFONICA_COSECHAS_AVI",
    "Vact": "TELEFONICA_VAC_AVI"
}

# --- CONEXIÓN SQL SERVER ---
def conectar_sql():
    conn_str = (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={SERVER};DATABASE={DATABASE};UID={USERNAME};PWD={PASSWORD};TrustServerCertificate=yes;"
    )
    return pyodbc.connect(conn_str)

# --- LIMPIEZA DE NOMBRES DE COLUMNAS ---
def limpiar_columnas(df):
    nuevas = []
    for col in df.columns:
        col_limpio = str(col).strip().lower()
        replacements = {
            " ": "_", "-": "_", ".": "_", "/": "_", "\\": "_",
            "á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u", "ñ": "n"
        }
        for k, v in replacements.items():
            col_limpio = col_limpio.replace(k, v)
        col_limpio = re.sub(r"[^a-zA-Z0-9_]", "", col_limpio)
        if not col_limpio:
            col_limpio = f"col_{len(nuevas)}"
        if col_limpio in nuevas:
            col_limpio = f"{col_limpio}_{len(nuevas)}"
        nuevas.append(col_limpio[:120])
    df.columns = nuevas
    return df

# --- OBTENER ARCHIVO MÁS RECIENTE ---
def obtener_mas_reciente(carpeta):
    p = Path(carpeta)
    archivos = list(p.glob("*.xlsx")) + list(p.glob("*.csv"))
    if not archivos:
        return None
    return max(archivos, key=lambda f: f.stat().st_mtime)

# --- CREAR TABLA (ELIMINA Y CREA SI EXISTE) ---
def crear_tabla(cursor, nombre_tabla, df):
    # 🔹 Si la tabla ya existe, se elimina
    cursor.execute(f"""
        IF OBJECT_ID('{nombre_tabla}', 'U') IS NOT NULL
            DROP TABLE [{nombre_tabla}];
    """)
    conn.commit()

    # 🔹 Crear la nueva tabla con columnas del DataFrame
    columnas = ", ".join([f"[{c}] NVARCHAR(MAX)" for c in df.columns])
    cursor.execute(f"""
        CREATE TABLE [{nombre_tabla}] (
            {columnas},
            archivo_origen NVARCHAR(255),
            fecha_insercion DATETIME
        )
    """)
    print(f"🆕 Tabla {nombre_tabla} recreada correctamente.")

# --- CARGAR DATOS A SQL SERVER ---
def cargar_a_sql(df, tabla, archivo, conn):
    df = limpiar_columnas(df)
    cursor = conn.cursor()

    # 🔹 Siempre borra y recrea la tabla
    crear_tabla(cursor, tabla, df)

    # 🔹 Preparar los datos
    fecha_insercion = datetime.now()
    data = [tuple(row) + (archivo, fecha_insercion) for row in df.astype(str).fillna("").values]

    # 🔹 Insertar
    cols = list(df.columns)
    placeholders = ", ".join(["?"] * (len(cols) + 2))
    insert_sql = f"""
        INSERT INTO [{tabla}] ({', '.join([f'[{c}]' for c in cols])}, archivo_origen, fecha_insercion)
        VALUES ({placeholders})
    """

    cursor.fast_executemany = True
    cursor.executemany(insert_sql, data)
    conn.commit()
    print(f"✅ Insertados {len(data)} registros en {tabla} desde {archivo}")

# --- LEER ARCHIVO (Excel o CSV) ---
def procesar_archivo(ruta):
    ext = ruta.suffix.lower()
    if ext == ".csv":
        df = pd.read_csv(ruta, dtype=str, sep=None, engine="python")
    else:
        df = pd.read_excel(ruta, dtype=str, engine="openpyxl")
    return df.fillna("")

# --- MAIN ---
def main():
    global conn  # 🔹 Necesario para usar conn en crear_tabla()
    conn = conectar_sql()

    for carpeta, tabla in MAPEO.items():
        ruta_carpeta = Path(RUTA_ENTRADA) / carpeta
        if not ruta_carpeta.exists():
            print(f"⚠️ Carpeta no encontrada: {ruta_carpeta}")
            continue

        archivo = obtener_mas_reciente(ruta_carpeta)
        if not archivo:
            print(f"⚠️ No hay archivos en {carpeta}")
            continue

        print(f"📂 Procesando: {archivo.name} -> Tabla: {tabla}")
        df = procesar_archivo(archivo)
        cargar_a_sql(df, tabla, archivo.name, conn)

    conn.close()
    print("🏁 Proceso finalizado correctamente para todas las carpetas.")

if __name__ == "__main__":
    main()
