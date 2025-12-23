import os
import re
import pandas as pd
import pyodbc
from pathlib import Path

# --- CONFIG SQL SERVER ---
SERVER = "172.16.11.160"
DATABASE = "Inventarios"  
USERNAME = "cgelvis"
PASSWORD = "Cac2023*"

TABLA_CUARTILES = "CUARTILES_CAC_ABOGADOS"  # 👈 tabla nueva

# --- RUTA ---
RUTA_CUARTILES = r"C:\Users\cadeavila\Desktop\CUARTILES"

# --- CONEXIÓN ---
def conectar_sql():
    conn_str = (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={SERVER};DATABASE={DATABASE};UID={USERNAME};PWD={PASSWORD};TrustServerCertificate=yes;"
    )
    return pyodbc.connect(conn_str)

# --- LIMPIEZA DE COLUMNAS ---
def limpiar_columnas(df):
    nuevas = []
    for col in df.columns:
        col_limpio = str(col).strip().lower()
        replacements = {
            " ": "_", "-": "_", ".": "_", "/": "_", "\\": "_",
            "á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u",
            "ñ": "n"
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

# --- LISTAR ARCHIVOS ---
def listar_archivos(carpeta):
    p = Path(carpeta)
    if not p.exists():
        return []
    return [f for f in p.glob("*.xlsx")]

# --- CREAR TABLA SI NO EXISTE ---
def crear_tabla_si_no_existe(cursor, nombre_tabla, df):
    cursor.execute("""
        SELECT COUNT(*) 
        FROM INFORMATION_SCHEMA.TABLES 
        WHERE TABLE_NAME = ? AND TABLE_SCHEMA='dbo'
    """, nombre_tabla)
    existe = cursor.fetchone()[0] > 0
    if existe:
        return
    cols = ", ".join([f"[{c}] NVARCHAR(MAX)" for c in df.columns])
    cursor.execute(f"CREATE TABLE [{nombre_tabla}] ({cols}, archivo_origen NVARCHAR(255))")

# --- CARGAR A SQL ---
def cargar_a_sql(df, tabla, archivo, conn):
    df = limpiar_columnas(df)
    cursor = conn.cursor()
    crear_tabla_si_no_existe(cursor, tabla, df)

    # Verificar si ya está cargado el archivo
    cursor.execute(f"SELECT COUNT(*) FROM [{tabla}] WHERE archivo_origen = ?", archivo)
    ya_cargado = cursor.fetchone()[0] > 0
    if ya_cargado:
        print(f"⏩ {archivo} ya cargado, se omite.")
        return

    cols = list(df.columns)
    placeholders = ", ".join(["?"] * (len(cols) + 1))  # +1 por archivo_origen
    insert_sql = f"INSERT INTO [{tabla}] ({', '.join([f'[{c}]' for c in cols])}, archivo_origen) VALUES ({placeholders})"

    data = [tuple(row) + (archivo,) for row in df.astype(str).fillna("").values]

    cursor.fast_executemany = True
    cursor.executemany(insert_sql, data)
    conn.commit()
    print(f"✅ Insertados {len(data)} registros de {archivo} en {tabla}")

# --- PROCESAR ARCHIVO (con validación) ---
def procesar_archivo(ruta_archivo):
    try:
        df = pd.read_excel(ruta_archivo, dtype=str, engine="openpyxl")
        return df.fillna("")
    except Exception as e:
        print(f"❌ Error leyendo {ruta_archivo.name}: {e}")
        return None

# --- MAIN ---
def main():
    print("🚀 Iniciando proceso de cargue de CUARTILES...\n")
    conn = conectar_sql()

    archivos = listar_archivos(RUTA_CUARTILES)
    if not archivos:
        print("⚠️ No se encontraron archivos en la carpeta CUARTILES.")
        return

    for archivo in archivos:
        print(f"📂 Procesando archivo: {archivo.name}")
        df = procesar_archivo(archivo)
        if df is None:  # 👈 si no se pudo leer, continúa con el siguiente
            continue
        cargar_a_sql(df, TABLA_CUARTILES, archivo.name, conn)

    conn.close()
    print("\n🏁 Proceso finalizado correctamente.")

# --- EJECUCIÓN ---
if __name__ == "__main__":
    main()
