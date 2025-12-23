import os
import zipfile
import pandas as pd
from datetime import datetime

# --- Rutas ---
CARPETA_FULLSTACK = r"\\172.16.11.173\Telefonica\COLOMBIA\BI\PAGOS\12. Diciembre"

ARCHIVO_CUENTAS = r"C:\Users\cadeavila\Downloads\CUENTAS DICIEMBRE 2025 14.xlsx"

CARPETA_SALIDA = r"C:\Users\cadeavila\Downloads"

# --- Columnas de salida Pagos.xlsx ---

COLUMNAS_SALIDA = [
    "CUENTA_FS", "TIP_IDENT", "NUM_IDENT", "CICLO", "CARTERA_SERVICIO", "CARTERA_VAC",
    "CARTERA_EQUIPO", "CARTERA_MONEY", "CARTERA_INTERES_MONEY", "CARTERA_IVA_INTERES_MONEY",
    "TOTAL_CARTERA_MONEY", "TOTAL_CARTERA", "DIAS_MORA_SERVICIO", "DIAS_MORA_VAC", "DIAS_MORA_EQUIPO",
    "DIAS_MORA_MONEY", "DIAS_MORA_INTERESES_MONEY", "DIAS_MORA_IVA_INTERESES_MONEY", "DIAS_MORA", "EDAD_MORA",
    "EDAD_MORA_SERVICIO", "SISTEMA", "CARTERA_CLAUSULA", "DIAS_MORA_CLAUSULA", "DES_ESTADO", "DES_ESTADO_CRM",
    "FEC_ESTADO", "CONTEO_CUENTA", "TIPO_CLIENTE", "CALIFICACION", "CAL3M", "CAL6M", "Hoja2.CUENTA"
]

# --- Columnas del segundo archivo ---
COLUMNAS_PAGOS = [
    "NUMERO_CUENTA", "FECHA_PAGO", "CANAL_RECAUDO", "PAGO_SERVICIO", "PAGO_VAC",
    "PAGO_EQUIPO", "PAGO_CLAUSULA", "PAGO_MONEY", "SISTEMA", "HORA_PAGO"
]

# --- Detectar separador ---
def detectar_separador(ruta_txt):
    separadores = ["|", "~", ",", ";", "\t"]
    with open(ruta_txt, "r", encoding="latin1", errors="ignore") as f:
        linea = f.readline()
    counts = {sep: linea.count(sep) for sep in separadores}
    return max(counts, key=counts.get)

# --- ZIP más reciente ---
zip_files = [os.path.join(CARPETA_FULLSTACK, f) for f in os.listdir(CARPETA_FULLSTACK) if f.lower().endswith(".zip")]
if not zip_files:
    raise FileNotFoundError("No se encontraron archivos ZIP en la carpeta FULLSTACK.")

zip_mas_reciente = max(zip_files, key=os.path.getmtime)
print(f"ZIP más reciente: {zip_mas_reciente}")

# --- TXT más reciente dentro del ZIP ---
with zipfile.ZipFile(zip_mas_reciente, "r") as z:
    txt_files = [f for f in z.namelist() if f.lower().endswith(".txt")]
    if not txt_files:
        raise FileNotFoundError("No se encontraron TXT dentro del ZIP.")

    info_archivos = [(f, z.getinfo(f).date_time) for f in txt_files]
    txt_mas_reciente = max(info_archivos, key=lambda x: x[1])[0]
    print(f"TXT más reciente dentro del ZIP: {txt_mas_reciente}")

    z.extract(txt_mas_reciente, "./temp")
    ruta_txt = os.path.join("./temp", txt_mas_reciente)

# --- Cargar TXT ---
sep = detectar_separador(ruta_txt)
df = pd.read_csv(ruta_txt, sep=sep, dtype=str, encoding="latin1", engine="python")

# --- Cargar Excel de cuentas ---
cuentas_df = pd.read_excel(ARCHIVO_CUENTAS, dtype=str)
cuentas_lista = cuentas_df["CUENTA"].astype(str).str.strip().unique().tolist()

# --- Buscar columna de cuenta ---
col_cuenta = None
for col in df.columns:
    if "cuenta" in col.lower() or "numero_cuenta" in col.lower():
        col_cuenta = col
        break

if not col_cuenta:
    raise ValueError("No se encontró ninguna columna que contenga 'cuenta' en el TXT.")

print(f"Columna de cuenta detectada: {col_cuenta}")

# --- Verificar que existan las columnas necesarias para pagos ---
if not all(col in df.columns for col in ["NUMERO_CUENTA", "FECHA_PAGO"]):
    print("⚠️ El TXT no contiene las columnas necesarias para generar archivos de pagos.")
    print(f"Columnas encontradas: {list(df.columns)}")
    exit()

# --- ARCHIVO 1: PAGOS DE NOVIEMBRE (MES 11) ---
df_pagos_nov = df[df["NUMERO_CUENTA"].astype(str).isin(cuentas_lista)].copy()
df_pagos_nov["FECHA_PAGO"] = pd.to_datetime(df_pagos_nov["FECHA_PAGO"], errors="coerce")
df_pagos_nov = df_pagos_nov[df_pagos_nov["FECHA_PAGO"].dt.month == 12]

# Asegurar columnas de pagos
for col in COLUMNAS_PAGOS:
    if col not in df_pagos_nov.columns:
        df_pagos_nov[col] = ""

df_pagos_nov = df_pagos_nov[COLUMNAS_PAGOS]
df_pagos_nov["CUENTA"] = df_pagos_nov["NUMERO_CUENTA"]

# Guardar archivo de Noviembre
fecha_actual = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
nombre_pagos_nov = f"PAGOS_CAC_TELEFONICA_{fecha_actual}_CADEAVILABI_NOV.xlsx"
ruta_pagos_nov = os.path.join(CARPETA_SALIDA, nombre_pagos_nov)
df_pagos_nov.to_excel(ruta_pagos_nov, index=False, engine="openpyxl")
print(f"✅ Archivo de pagos NOVIEMBRE guardado en: {ruta_pagos_nov}")
print(f"   Total registros: {len(df_pagos_nov)}")

# --- PREGUNTA INTERACTIVA PARA ARCHIVO ADICIONAL ---
print("\n" + "="*60)
print("¿Deseas generar un archivo adicional de pagos?")
print("  1. Escribe 'yes' para TODOS los pagos (sin filtro de fecha)")
print("  2. Escribe un rango de fechas (ej: 2025-01-01,2025-12-31)")
print("  3. Presiona Enter para omitir")
print("="*60)

respuesta = input("Tu respuesta: ").strip()

if respuesta.lower() == "yes":
    # TODOS los pagos (sin filtro de fecha)
    df_pagos_todos = df[df["NUMERO_CUENTA"].astype(str).isin(cuentas_lista)].copy()
    
    # Asegurar columnas de pagos
    for col in COLUMNAS_PAGOS:
        if col not in df_pagos_todos.columns:
            df_pagos_todos[col] = ""
    
    df_pagos_todos = df_pagos_todos[COLUMNAS_PAGOS]
    df_pagos_todos["CUENTA"] = df_pagos_todos["NUMERO_CUENTA"]
    
    nombre_pagos_todos = f"PAGOS_CAC_TELEFONICA_{fecha_actual}_CADEAVILABI_TODOS.xlsx"
    ruta_pagos_todos = os.path.join(CARPETA_SALIDA, nombre_pagos_todos)
    df_pagos_todos.to_excel(ruta_pagos_todos, index=False, engine="openpyxl")
    print(f"✅ Archivo de TODOS los pagos guardado en: {ruta_pagos_todos}")
    print(f"   Total registros: {len(df_pagos_todos)}")

elif "," in respuesta:
    # Rango de fechas
    try:
        fecha_inicio, fecha_fin = respuesta.split(",")
        fecha_inicio = pd.to_datetime(fecha_inicio.strip())
        fecha_fin = pd.to_datetime(fecha_fin.strip())
        
        df_pagos_rango = df[df["NUMERO_CUENTA"].astype(str).isin(cuentas_lista)].copy()
        df_pagos_rango["FECHA_PAGO"] = pd.to_datetime(df_pagos_rango["FECHA_PAGO"], errors="coerce")
        df_pagos_rango = df_pagos_rango[
            (df_pagos_rango["FECHA_PAGO"] >= fecha_inicio) & 
            (df_pagos_rango["FECHA_PAGO"] <= fecha_fin)
        ]
        
        # Asegurar columnas de pagos
        for col in COLUMNAS_PAGOS:
            if col not in df_pagos_rango.columns:
                df_pagos_rango[col] = ""
        
        df_pagos_rango = df_pagos_rango[COLUMNAS_PAGOS]
        df_pagos_rango["CUENTA"] = df_pagos_rango["NUMERO_CUENTA"]
        
        nombre_pagos_rango = f"PAGOS_CAC_TELEFONICA_{fecha_actual}_CADEAVILABI_RANGO.xlsx"
        ruta_pagos_rango = os.path.join(CARPETA_SALIDA, nombre_pagos_rango)
        df_pagos_rango.to_excel(ruta_pagos_rango, index=False, engine="openpyxl")
        print(f"✅ Archivo de pagos RANGO guardado en: {ruta_pagos_rango}")
        print(f"   Período: {fecha_inicio.date()} a {fecha_fin.date()}")
        print(f"   Total registros: {len(df_pagos_rango)}")
    except Exception as e:
        print(f"⚠️ Error procesando el rango de fechas: {e}")
else:
    print("⏭️ Omitiendo archivo adicional de pagos.")

print("\n🎉 Proceso completado.")