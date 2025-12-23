#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Procesa y consolida todos los archivos Excel/CSV en la carpeta de entrada.
Limpia únicamente las columnas de teléfono en posiciones fijas (incluyendo AX=49).
"""

import os
import pandas as pd
import numpy as np
from datetime import datetime

# 📂 Ruta de entrada
RUTA_ENTRADA = r"\\172.16.11.173\Telefonica\COLOMBIA\BI\ASIGNACION\12. Diciembre\Provision Fija"

# 📅 Generar nombre dinámico con la fecha de hoy (formato YYYY-MM-DD)
fecha_hoy = datetime.now().strftime("%Y-%m-%d")

# 📂 Ruta de salida con nombre dinámico
RUTA_SALIDA = fr"C:\Users\cadeavila\Downloads\PROVISION_CAC_TELEFONICA_{fecha_hoy}.xlsx"

# 🔢 Índices de columnas a limpiar (base 0)
INDICES_COLUMNAS_TELEFONO = [49, 68, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80]

# 📌 Función para limpiar los valores de teléfono
def limpiar_telefono(valor):
    if pd.isna(valor):
        return ""
    valor = str(valor).strip()
    valor = "".join(c for c in valor if c.isdigit())

    if not valor:
        return ""
    if "0000" in valor:
        return ""
    if valor.endswith(("000","0000","00000","111","1111","11111")):
        return ""
    if len(valor) == 10 and valor.startswith("3"):  # celular válido en Colombia
        return valor

    return ""

# 📌 Procesa un archivo individual (Excel o CSV)
def procesar_archivo(ruta_archivo):
    print(f"🔹 Procesando: {ruta_archivo}")
    nombre = os.path.basename(ruta_archivo).lower()
    
    try:
        if nombre.endswith((".xlsx", ".xls")):
            df = pd.read_excel(ruta_archivo, dtype=str, engine="openpyxl")
        elif nombre.endswith(".csv"):
            df = pd.read_csv(ruta_archivo, sep="~", dtype=str, engine="python", encoding="latin-1", on_bad_lines="skip")
        else:
            print(f"⚠️ Formato no soportado: {ruta_archivo}")
            return None

        for idx in INDICES_COLUMNAS_TELEFONO:
            if idx < len(df.columns):
                colname = df.columns[idx]
                df[colname] = df[colname].apply(limpiar_telefono)

        return df

    except Exception as e:
        print(f"❌ Error procesando {ruta_archivo}: {e}")
        return None

# 📌 Función principal: consolida todos los archivos
def consolidar_archivos():
    print(f"📂 Buscando archivos en {RUTA_ENTRADA}")
    archivos = [os.path.join(RUTA_ENTRADA, f) for f in os.listdir(RUTA_ENTRADA)
                if f.lower().endswith((".xlsx", ".xls", ".csv"))]

    if not archivos:
        print("⚠️ No se encontraron archivos para procesar.")
        return

    dfs = []
    for archivo in archivos:
        df = procesar_archivo(archivo)
        if df is not None:
            dfs.append(df)

    if not dfs:
        print("⚠️ Ningún archivo válido procesado.")
        return

    df_final = pd.concat(dfs, ignore_index=True)
    
    df_final.to_excel(RUTA_SALIDA, index=False, engine="openpyxl")
    print(f"✅ Consolidado generado en: {RUTA_SALIDA}")

if __name__ == "__main__":
    consolidar_archivos()
