import os
import re
import pandas as pd
import pyodbc
from pathlib import Path

# === CONFIG SQL SERVER ===
SERVER   = "172.16.11.160"
DATABASE = "Data Warehouse"
USERNAME = "cgelvis"
PASSWORD = "Cac2023*"

TABLA_URUGUAY = "TELEFONICA_URUGUAY_AVI"

# === RUTA DEL ARCHIVO ===
RUTA_ARCHIVO = r"C:\Users\cadeavila\Desktop\ASIGNACION URUGUAY BUSSINES.xlsx"

# --- CONEXIÓN ---
def conectar_sql():
    conn_str = (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={SERVER};DATABASE={DATABASE};UID={USERNAME};PWD={PASSWORD};TrustServerCertificate=yes;"
    )
    return pyodbc.connect(conn_str)

# --- LIMPIEZA DE NOMBRES DE COLUMNAS ---
def limpiar_columnas(df: pd.DataFrame) -> pd.DataFrame:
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
        col_limpio = re.sub(r"[^a-z0-9_]", "", col_limpio)
        if not col_limpio:
            col_limpio = f"col_{len(nuevas)}"
        if col_limpio in nuevas:
            col_limpio = f"{col_limpio}_{len(nuevas)}"
        nuevas.append(col_limpio[:120])
    df.columns = nuevas
    return df

# --- CREAR TABLA SI NO EXISTE ---
def crear_tabla_si_no_existe(cursor, nombre_tabla, df):
    cursor.execute("""
        SELECT COUNT(*) 
        FROM INFORMATION_SCHEMA.TABLES 
        WHERE TABLE_NAME = ? AND TABLE_SCHEMA = 'dbo'
    """, nombre_tabla)
    existe = cursor.fetchone()[0] > 0
    if existe:
        return
    cols = ", ".join([f"[{c}] NVARCHAR(MAX)" for c in df.columns])
    cursor.execute(f"CREATE TABLE [{nombre_tabla}] ({cols}, archivo_origen NVARCHAR(255))")

# --- CARGAR DATOS (BORRAR Y REEMPLAZAR) ---
def cargar_a_sql(df, tabla, archivo, conn):
    df = limpiar_columnas(df)

    # Quitar columna archivo_origen si ya existiera en el Excel
    if "archivo_origen" in df.columns:
        df = df.drop(columns=["archivo_origen"])

    cursor = conn.cursor()
    crear_tabla_si_no_existe(cursor, tabla, df)

    # Borrar datos existentes
    cursor.execute(f"DELETE FROM [{tabla}]")
    conn.commit()
    print(f"🗑️ Datos anteriores eliminados de {tabla}")

    # Preparar INSERT
    cols = list(df.columns)
    placeholders = ", ".join(["?"] * (len(cols) + 1))  # +1 para archivo_origen
    insert_sql = f"INSERT INTO [{tabla}] ({', '.join([f'[{c}]' for c in cols])}, archivo_origen) VALUES ({placeholders})"

    data = [tuple(row) + (archivo,) for row in df.astype(str).fillna("SIN DATO").values]

    cursor.fast_executemany = True
    cursor.executemany(insert_sql, data)
    conn.commit()
    print(f"✅ Insertados {len(data)} registros desde {archivo} en {tabla}")

# --- LEER EXCEL ---
def procesar_archivo(ruta_archivo):
    df = pd.read_excel(ruta_archivo, dtype=str, engine="openpyxl")
    return df.fillna("SIN DATO")

# --- MAIN ---
def main():
    if not os.path.exists(RUTA_ARCHIVO):
        print(f"⚠️ No se encontró el archivo: {RUTA_ARCHIVO}")
        return

    conn = conectar_sql()
    print(f"📂 Procesando archivo: {Path(RUTA_ARCHIVO).name}")

    df = procesar_archivo(RUTA_ARCHIVO)
    cargar_a_sql(df, TABLA_URUGUAY, Path(RUTA_ARCHIVO).name, conn)

    conn.close()
    print("🏁 Proceso finalizado.")

if __name__ == "__main__":
    main()
