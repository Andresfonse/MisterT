import os
import pandas as pd
import csv
from pathlib import Path
from datetime import datetime


# Configuración de rutas
RUTA_ENTRADA = r"\\172.16.11.173\Telefonica\COLOMBIA\BI\ASIGNACION\12. Diciembre\Deasignaciones"
RUTA_SALIDA = r"C:\Users\cadeavila\Downloads"

def detectar_delimitador(archivo, encoding='utf-8'):
    """Detecta el delimitador de un archivo CSV/TXT"""
    try:
        with open(archivo, 'r', encoding=encoding, errors='ignore') as f:
            muestra = f.read(8192)
            sniffer = csv.Sniffer()
            delimitador = sniffer.sniff(muestra).delimiter
            return delimitador
    except:
        # Delimitadores comunes por defecto
        delimitadores = [',', ';', '\t', '|']
        for delim in delimitadores:
            try:
                df_test = pd.read_csv(archivo, sep=delim, nrows=5, encoding=encoding, on_bad_lines='skip')
                if len(df_test.columns) > 1:
                    return delim
            except:
                continue
        return ','

def leer_archivo(ruta_archivo):
    """Lee un archivo y retorna un DataFrame"""
    extension = Path(ruta_archivo).suffix.lower()
    
    try:
        if extension in ['.xlsx', '.xls']:
            df = pd.read_excel(ruta_archivo)
            print(f"✓ Leído (Excel): {os.path.basename(ruta_archivo)}")
            return df
        
        elif extension in ['.csv', '.txt']:
            # Intentar diferentes encodings
            encodings = ['utf-8', 'latin-1', 'cp1252', 'iso-8859-1']
            
            for encoding in encodings:
                try:
                    delimitador = detectar_delimitador(ruta_archivo, encoding)
                    df = pd.read_csv(ruta_archivo, sep=delimitador, encoding=encoding, on_bad_lines='skip')
                    print(f"✓ Leído ({extension.upper()}, delim: '{delimitador}', encoding: {encoding}): {os.path.basename(ruta_archivo)}")
                    return df
                except:
                    continue
            
            print(f"✗ Error al leer: {os.path.basename(ruta_archivo)}")
            return None
        
        else:
            print(f"⚠ Formato no soportado: {os.path.basename(ruta_archivo)}")
            return None
            
    except Exception as e:
        print(f"✗ Error al procesar {os.path.basename(ruta_archivo)}: {str(e)}")
        return None

def unificar_archivos():
    """Unifica todos los archivos de la carpeta de entrada"""
    
    print(f"\n{'='*70}")
    print(f"UNIFICADOR DE ARCHIVOS")
    print(f"{'='*70}\n")
    print(f"📁 Carpeta de entrada: {RUTA_ENTRADA}")
    print(f"💾 Carpeta de salida: {RUTA_SALIDA}\n")
    
    # Verificar que existe la carpeta de entrada
    if not os.path.exists(RUTA_ENTRADA):
        print(f"❌ Error: La carpeta de entrada no existe")
        return
    
    # Crear carpeta de salida si no existe
    os.makedirs(RUTA_SALIDA, exist_ok=True)
    
    # Obtener todos los archivos
    archivos = []
    extensiones_soportadas = ['.csv', '.txt', '.xlsx', '.xls']
    
    for archivo in os.listdir(RUTA_ENTRADA):
        ruta_completa = os.path.join(RUTA_ENTRADA, archivo)
        if os.path.isfile(ruta_completa) and Path(archivo).suffix.lower() in extensiones_soportadas:
            archivos.append(ruta_completa)
    
    if not archivos:
        print("❌ No se encontraron archivos para procesar")
        return
    
    print(f"📊 Archivos encontrados: {len(archivos)}\n")
    print("-" * 70)
    
    # Leer y unificar archivos
    dataframes = []
    
    for archivo in archivos:
        df = leer_archivo(archivo)
        if df is not None and not df.empty:
            # Agregar columna con el nombre del archivo origen
            df['archivo_origen'] = os.path.basename(archivo)
            dataframes.append(df)
    
    if not dataframes:
        print("\n❌ No se pudieron leer archivos válidos")
        return
    
    print("-" * 70)
    print(f"\n✓ Archivos procesados exitosamente: {len(dataframes)}")
    
    # Unificar todos los DataFrames
    df_unificado = pd.concat(dataframes, ignore_index=True)
    
    print(f"✓ Total de registros unificados: {len(df_unificado):,}")
    print(f"✓ Total de columnas: {len(df_unificado.columns)}")
    
    # Guardar archivos unificados en diferentes formatos
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    
    # Guardar como Excel
    archivo_excel = os.path.join(RUTA_SALIDA, f"unificado_{timestamp}.xlsx")
    df_unificado.to_excel(archivo_excel, index=False, engine='openpyxl')
    print(f"\n💾 Guardado (Excel): {archivo_excel}")
    
    # Guardar como CSV
    archivo_csv = os.path.join(RUTA_SALIDA, f"unificado_{timestamp}.csv")
    df_unificado.to_csv(archivo_csv, index=False, encoding='utf-8-sig')
    print(f"💾 Guardado (CSV): {archivo_csv}")
    
    print(f"\n{'='*70}")
    print("✅ PROCESO COMPLETADO EXITOSAMENTE")
    print(f"{'='*70}\n")

if __name__ == "__main__":
    try:
        unificar_archivos()
    except Exception as e:
        print(f"\n❌ Error general: {str(e)}")
    
    input("\nPresiona ENTER para cerrar...")
    
    