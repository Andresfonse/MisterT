import os
import time
import pandas as pd
import zipfile
import py7zr
import rarfile
import shutil
import logging
from datetime import datetime
from pathlib import Path



# --- CONFIGURACIÓN ---
CARPETA_ENTRADA = r"\\172.16.11.173\Telefonica\COLOMBIA\BI\ASIGNACION\12. Diciembre\Cosechas Moras Altas"
CARPETA_SALIDA = r"C:\Users\cadeavila\Downloads"

TEMP_DIR = r"C:\temp_extract"
INTERVALO = 60  # segundos


# Logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler(os.path.join(CARPETA_SALIDA, "monitor_log.log"), encoding="utf-8"),
        logging.StreamHandler()
    ]
)

COLUMNAS_TELEFONO = [
    "CELULAR", "TELEFONO", "TEL_1", "TEL_2", "TEL_3", "TELEFONO4", "TELEFONO5",
    "CELULAR1", "CELULAR2", "CELULAR3", "CELULAR4", "CELULAR5", "AF_CELULAR", "NUM_CELULAR"
]

def limpiar_temp():
    if os.path.exists(TEMP_DIR):
        shutil.rmtree(TEMP_DIR, ignore_errors=True)
    os.makedirs(TEMP_DIR, exist_ok=True)

def detectar_separador(ruta_txt):
    separadores = ['~', ',', ';', '\t', '|']
    with open(ruta_txt, "r", encoding="latin1", errors="ignore") as f:
        linea = f.readline()
    counts = {sep: linea.count(sep) for sep in separadores}
    sep = max(counts, key=counts.get)
    return sep if counts[sep] > 0 else "~"

def extraer_archivo(ruta):
    try:
        if ruta.lower().endswith(".zip"):
            with zipfile.ZipFile(ruta, "r") as z:
                z.extractall(TEMP_DIR)
        elif ruta.lower().endswith(".7z"):
            with py7zr.SevenZipFile(ruta, "r") as z:
                z.extractall(TEMP_DIR)
        elif ruta.lower().endswith(".rar"):
            with rarfile.RarFile(ruta, "r") as z:
                z.extractall(TEMP_DIR)
        else:
            logging.warning(f"Formato no soportado: {ruta}")
            return False
        return True
    except Exception as e:
        logging.error(f"Error extrayendo {ruta}: {e}")
        return False

def validar_numero(valor):
    if pd.isna(valor):
        return ""
    num = "".join([c for c in str(valor) if c.isdigit()])  # mantener solo dígitos

    # Caso normal: 10 dígitos que empiecen en 3
    if len(num) == 10 and num.startswith("3"):
        if num.endswith("0000"):
            return ""
        return num
        
    # Caso especial: 12 dígitos -> quitamos los 2 primeros
    if len(num) == 12:
        num = num[2:]
        if len(num) == 10 and num.startswith("3") and not num.endswith("0000"):
            return num

    return ""


def limpiar_columnas_telefonos(df):
    for col in COLUMNAS_TELEFONO:
        if col in df.columns:
            df[col] = df[col].apply(validar_numero)
    return df

def procesar_txt(ruta_txt, nombre_archivo):
    sep = detectar_separador(ruta_txt)
    encodings = ["latin1", "utf-8", "cp1252", "iso-8859-1"]
    for enc in encodings:
        try:
            df = pd.read_csv(ruta_txt, sep=sep, dtype=str, encoding=enc, engine="python")
            df["Archivo_Origen"] = nombre_archivo
            df = limpiar_columnas_telefonos(df)
            return df
        except Exception:
            continue
    logging.error(f"No se pudo leer el TXT: {ruta_txt}")
    return None

def procesar_comprimido(ruta_comprimido):
    nombre_archivo = os.path.basename(ruta_comprimido)
    logging.info(f"Procesando: {nombre_archivo}")
    limpiar_temp()
    if not extraer_archivo(ruta_comprimido):
        return None

    txts = []
    for root, _, files in os.walk(TEMP_DIR):
        for f in files:
            if f.lower().endswith(".txt"):
                txts.append(os.path.join(root, f))

    if not txts:
        logging.warning(f"No se encontraron TXT en {nombre_archivo}")
        return None

    dfs = []
    for txt in txts:
        df = procesar_txt(txt, nombre_archivo)
        if df is not None and not df.empty:
            dfs.append(df)

    if dfs:
        return pd.concat(dfs, ignore_index=True, sort=False)
    else:
        return None

def guardar_salida(df):
    nombre = f"VENTA_CUOTAS_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    ruta = os.path.join(CARPETA_SALIDA, nombre)
    df.to_csv(ruta, sep="|", index=False, encoding="utf-8-sig")
    logging.info(f"Consolidado guardado en {ruta}")

def main():
    logging.info("🚀 Iniciando monitor")
    while True:
        archivos = [f for f in os.listdir(CARPETA_ENTRADA) if f.lower().endswith((".zip", ".rar", ".7z"))]
        if archivos:
            dfs_totales = []
            for archivo in archivos:
                ruta = os.path.join(CARPETA_ENTRADA, archivo)
                df = procesar_comprimido(ruta)
                if df is not None:
                    dfs_totales.append(df)
                else:
                    logging.warning(f"Archivo no procesado: {archivo}")
            if dfs_totales:
                df_final = pd.concat(dfs_totales, ignore_index=True, sort=False)
                guardar_salida(df_final)
        else:
            logging.info("⏳ No hay archivos nuevos")
        time.sleep(INTERVALO)

if __name__ == "__main__":
    main()
