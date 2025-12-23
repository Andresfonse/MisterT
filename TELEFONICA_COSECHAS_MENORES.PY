import os
import pandas as pd
import zipfile
import py7zr
import rarfile
import shutil
import re
from datetime import datetime

# --- CONFIGURACIÓN ---
CARPETA_ENTRADA = r"\\172.16.11.173\Telefonica\COLOMBIA\BI\ASIGNACION\12. Diciembre\Cosechas Moras Tempranas"
CARPETA_SALIDA  = r"C:\Users\cadeavila\Downloads"
TEMP_DIR        = r"C:\temp_koral\_extract"

# Crear carpetas necesarias
os.makedirs(CARPETA_SALIDA, exist_ok=True)
os.makedirs(os.path.dirname(TEMP_DIR), exist_ok=True)

# Columnas a limpiar por NOMBRE
COLUMNAS_A_LIMPIAR = [
    "TELEFONO", "TEL_1", "TEL_2", "TEL_3",
    "TELEFONO4", "TELEFONO5", "CELULAR1", "CELULAR2",
    "CELULAR3", "CELULAR4", "CELULAR5", "CELULAR11",
    "AX"   # si existiera como nombre
]

# Columnas a limpiar por ÍNDICE (Excel base 0 → AX=49 ... CC=80)
INDICES_COLUMNAS_TELEFONO = [49, 68, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80]

def limpiar_caracteres_ilegales(valor):
    """Elimina caracteres ilegales para Excel (caracteres de control)"""
    if pd.isna(valor):
        return ""
    
    # Convertir a string
    texto = str(valor)
    
    # Eliminar caracteres de control (0x00-0x1F excepto tab, newline, carriage return)
    # y otros caracteres problemáticos
    texto = re.sub(r'[\x00-\x08\x0B-\x0C\x0E-\x1F\x7F-\x9F]', '', texto)
    
    return texto

def limpiar_numero(valor: str) -> str:
    """Valida celular con reglas:
       - Solo dígitos
       - 10 dígitos y empieza en 3
       - Vacío si contiene muchos ceros
       - Vacío si termina en ceros o unos
    """
    if pd.isna(valor):
        return ""
    v = "".join(filter(str.isdigit, str(valor).strip()))
    if not v:
        return ""
    if "00000" in v or "0000" in v:
        return ""
    if v.endswith(("000", "0000", "00000", "111", "1111", "11111")):
        return ""
    if len(v) == 10 and v.startswith("3"):
        return v
    return ""

def quitar_duplicados_fila(row: pd.Series, columnas_existentes: list) -> pd.Series:
    """Elimina teléfonos duplicados en las columnas indicadas"""
    vistos = set()
    for col in columnas_existentes:
        val = row[col]
        if val and val not in vistos:
            vistos.add(val)
        else:
            row[col] = ""
    return row

def procesar_txt(ruta_txt: str, archivo_origen: str) -> pd.DataFrame:
    """Lee y procesa un archivo TXT"""
    with open(ruta_txt, "r", encoding="latin-1") as f:
        primera = f.readline()
    sep = "|" if "|" in primera else "~"

    df = pd.read_csv(
        ruta_txt,
        sep=sep,
        dtype=str,
        engine="python",
        encoding="latin-1",
        on_bad_lines="skip"
    )

    print(f"   📋 Columnas encontradas: {len(df.columns)}")
    df["Archivo_Origen"] = archivo_origen

    # 1️⃣ Limpiar columnas por nombre
    columnas_tel_existentes = [col for col in COLUMNAS_A_LIMPIAR if col in df.columns]
    for col in columnas_tel_existentes:
        df[col] = df[col].apply(limpiar_numero)

    # 2️⃣ Limpiar columnas por índice
    for idx in INDICES_COLUMNAS_TELEFONO:
        if idx < len(df.columns):
            colname = df.columns[idx]
            df[colname] = df[colname].apply(limpiar_numero)
            if colname not in columnas_tel_existentes:
                columnas_tel_existentes.append(colname)

    # 3️⃣ Eliminar duplicados fila a fila solo en las columnas procesadas
    if columnas_tel_existentes:
        df = df.apply(lambda row: quitar_duplicados_fila(row, columnas_tel_existentes), axis=1)
        print(f"   📞 Columnas limpiadas: {', '.join(columnas_tel_existentes)}")
    else:
        print("   ⚠️ No se encontraron columnas de teléfono para limpiar")

    return df

def procesar_archivo_comprimido(ruta_archivo: str) -> pd.DataFrame:
    """Extrae y procesa archivos comprimidos"""
    print(f"\n➡️ Procesando: {os.path.basename(ruta_archivo)}")
    
    if os.path.exists(TEMP_DIR):
        shutil.rmtree(TEMP_DIR, ignore_errors=True)
    os.makedirs(TEMP_DIR, exist_ok=True)

    try:
        if ruta_archivo.lower().endswith(".zip"):
            with zipfile.ZipFile(ruta_archivo) as z:
                z.extractall(TEMP_DIR)
        elif ruta_archivo.lower().endswith(".7z"):
            with py7zr.SevenZipFile(ruta_archivo, "r") as z:
                z.extractall(TEMP_DIR)
        elif ruta_archivo.lower().endswith(".rar"):
            with rarfile.RarFile(ruta_archivo) as z:
                z.extractall(TEMP_DIR)
        else:
            print(f"   ⚠️ Tipo no soportado: {ruta_archivo}")
            return pd.DataFrame()

        txts = [os.path.join(TEMP_DIR, f) for f in os.listdir(TEMP_DIR) if f.lower().endswith(".txt")]
        
        if not txts:
            print("   ⚠️ Sin archivos .txt dentro del comprimido")
            return pd.DataFrame()

        dfs = []
        for txt in txts:
            print(f"   📄 Leyendo: {os.path.basename(txt)}")
            df = procesar_txt(txt, os.path.basename(ruta_archivo))
            if not df.empty:
                dfs.append(df)

        if dfs:
            return pd.concat(dfs, ignore_index=True)
        return pd.DataFrame()

    except Exception as e:
        print(f"   ❌ Error procesando {os.path.basename(ruta_archivo)}: {str(e)}")
        return pd.DataFrame()
    
    finally:
        if os.path.exists(TEMP_DIR):
            shutil.rmtree(TEMP_DIR, ignore_errors=True)

def limpiar_dataframe_para_excel(df: pd.DataFrame) -> pd.DataFrame:
    """Limpia todo el DataFrame de caracteres ilegales para Excel"""
    print("🧹 Limpiando caracteres ilegales del DataFrame...")
    
    # Aplicar limpieza a todas las columnas de tipo object (texto)
    for col in df.columns:
        if df[col].dtype == 'object':
            df[col] = df[col].apply(limpiar_caracteres_ilegales)
    
    return df
        
def main():
    print("=" * 70)
    print("🚀 INICIANDO CONSOLIDACIÓN DE COSECHAS")
    print("=" * 70)
    
    archivos = [f for f in os.listdir(CARPETA_ENTRADA) if f.lower().endswith((".zip", ".7z", ".rar"))]
    
    if not archivos:
        print("\n⚠️ No se encontraron archivos comprimidos en la carpeta de entrada")
        return
        
    print(f"\n📦 Archivos a procesar: {len(archivos)}")
    
    dataframes = []
    for archivo in archivos:
        ruta_completa = os.path.join(CARPETA_ENTRADA, archivo)
        df = procesar_archivo_comprimido(ruta_completa)
        if not df.empty:
            dataframes.append(df)
            print(f"   ✅ Registros procesados: {len(df):,}")
        
    if not dataframes:
        print("\n⚠️ No se procesó ningún dato")
        return

    print("\n" + "=" * 70)
    print("📊 CONSOLIDANDO DATOS...")
    df_total = pd.concat(dataframes, ignore_index=True)
    
    # NUEVA LÍNEA: Limpiar caracteres ilegales antes de guardar
    df_total = limpiar_dataframe_para_excel(df_total)
    
    fecha_hora = datetime.now().strftime("%Y%m%d_%H%M%S")
    nombre_salida = f"cosecha_consolidado_{fecha_hora}.xlsx"
    ruta_salida = os.path.join(CARPETA_SALIDA, nombre_salida)
    
    print(f"💾 Guardando archivo consolidado...")
    
    try:
        df_total.to_excel(ruta_salida, index=False, engine="openpyxl")
    except Exception as e:
        print(f"❌ Error al guardar Excel: {str(e)}")
        print("💡 Intentando guardar como CSV alternativo...")
        ruta_csv = ruta_salida.replace('.xlsx', '.csv')
        df_total.to_csv(ruta_csv, index=False, encoding='utf-8-sig')
        print(f"✅ Guardado como CSV: {ruta_csv}")
        return
    
    print("=" * 70)
    print("✅ PROCESO COMPLETADO")
    print("=" * 70)
    print(f"📁 Archivo generado: {nombre_salida}")
    print(f"📍 Ruta completa: {ruta_salida}")
    print(f"📊 Total de registros: {len(df_total):,}")
    print(f"📋 Total de columnas: {len(df_total.columns)}")
    print("=" * 70)

if __name__ == "__main__":
    main()
    