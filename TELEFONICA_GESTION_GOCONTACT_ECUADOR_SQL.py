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

TABLA_GESTION = "GestionEcuadorBussines"  # 👈 tabla nueva

# --- RUTA ---
ARCHIVO_GESTION = r"\\172.16.11.173\Telefonica\ECUADOR\ASIGNACION\MARCA Y GESTION\GESTION ECUADOR.xlsx"

# --- CONEXIÓN ---
def conectar_sql():
    conn_str = (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={SERVER};DATABASE={DATABASE};UID={USERNAME};PWD={PASSWORD};TrustServerCertificate=yes;"
    )
    return pyodbc.connect(conn_str)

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
    cursor.execute(f"CREATE TABLE [{nombre_tabla}] ({cols}, archivo_origen NVARCHAR(255), ultima_modificacion DATETIME)")

def cargar_a_sql(df, tabla, archivo, ultima_modif, conn):
    df = limpiar_columnas(df)
    cursor = conn.cursor()
    crear_tabla_si_no_existe(cursor, tabla, df)

    # Verificar si ya está cargada esta versión del archivo
    cursor.execute(f"SELECT COUNT(*) FROM [{tabla}] WHERE archivo_origen = ? AND ultima_modificacion = ?", (archivo, ultima_modif))
    ya_cargado = cursor.fetchone()[0] > 0
    if ya_cargado:
        print(f"⏩ {archivo} sin cambios (última modif: {ultima_modif}), se omite.")
        return

    # Eliminar versiones anteriores de este archivo
    cursor.execute(f"DELETE FROM [{tabla}] WHERE archivo_origen = ?", archivo)

    cols = list(df.columns)
    placeholders = ", ".join(["?"] * (len(cols) + 2))  # +2 por archivo_origen y ultima_modificacion
    insert_sql = f"INSERT INTO [{tabla}] ({', '.join([f'[{c}]' for c in cols])}, archivo_origen, ultima_modificacion) VALUES ({placeholders})"

    data = [tuple(row) + (archivo, ultima_modif) for row in df.astype(str).fillna("").values]

    cursor.fast_executemany = True
    cursor.executemany(insert_sql, data)
    conn.commit()
    print(f"✅ Insertados {len(data)} registros de {archivo} en {tabla}")

def procesar_archivo(ruta_archivo):
    df = pd.read_excel(ruta_archivo, dtype=str, engine="openpyxl")
    return df.fillna("")

# --- MAIN ---
def main():
    if not os.path.exists(ARCHIVO_GESTION):
        print("⚠️ No se encontró el archivo GESTION ECUADOR.")
        return

    ultima_modif = pd.to_datetime(os.path.getmtime(ARCHIVO_GESTION), unit="s")

    conn = conectar_sql()
    df = procesar_archivo(ARCHIVO_GESTION)
    cargar_a_sql(df, TABLA_GESTION, os.path.basename(ARCHIVO_GESTION), ultima_modif, conn)

    conn.close()
    print("🏁 Proceso finalizado.")

if __name__ == "__main__":
    main()
