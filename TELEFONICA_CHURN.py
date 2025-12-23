import os
import pandas as pd
import logging
from datetime import datetime
import re

# --- CONFIGURACIÓN ---
ARCHIVO_ENTRADA = r"\\172.16.11.173\Telefonica\COLOMBIA\BI\ASIGNACION\12. Diciembre\Churn Movil\2_Churn_Movil_Transfer_Diciembre25_TCAC_20251201.csv"
CARPETA_SALIDA = r"C:\Users\cadeavila\Downloads"
LOG_LOCAL = r"C:\temp\proceso_log.log"

# SOLO estas posiciones de columnas de Excel (índice base 0)
# AX=49, BQ=68, BS=70, BT=71, BU=72, BV=73, BW=74, BX=75, BY=76, BZ=77, CA=78, CB=79, CC=80
INDICES_COLUMNAS_TELEFONO = [49, 68, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80]

# --- Logging ---
os.makedirs(CARPETA_SALIDA, exist_ok=True)
os.makedirs(os.path.dirname(LOG_LOCAL), exist_ok=True)


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler(LOG_LOCAL, encoding="utf-8", mode='w'),
        logging.StreamHandler()
    ]
)

# --- Validación de números ---
def validar_numero(valor):
    """
    Valida y limpia números de teléfono colombianos.
    Retorna string vacío si no cumple criterios.
    """
    if pd.isna(valor):
        return ""
    
    valor_str = str(valor).strip()
    if valor_str == "" or valor_str.lower() in ["nan", "none", "null"]:
        return ""
    
    # Extraer solo dígitos
    num = re.sub(r'\D', '', valor_str)
    
    if not num:
        return ""
    
    # Si tiene 12 dígitos, quitar los 2 primeros (código país)
    if len(num) == 12:
        num = num[2:]
    
    # Si tiene 11 dígitos y empieza con 57, quitar prefijo
    if len(num) == 11 and num.startswith("57"):
        num = num[2:]
    
    # Debe tener exactamente 10 dígitos
    if len(num) != 10:
        return ""
    
    # Debe empezar por 3 (celular colombiano)
    if not num.startswith("3"):
        return ""
    
    # Validar que no termine con secuencias repetidas (3+ dígitos iguales)
    ultimo_digito = num[-1]
    if num.endswith(ultimo_digito * 3):
        return ""
    
    # Validar que no sea todo el mismo número
    if len(set(num)) == 1:
        return ""
    
    # Validar que no tenga más de 5 dígitos consecutivos iguales
    for digito in "0123456789":
        if digito * 6 in num:
            return ""
    
    return num


def eliminar_duplicados_fila(fila, columnas_telefono):
    """
    Elimina números duplicados dentro de una misma fila.
    Si un número aparece en múltiples columnas, solo deja el primero.
    """
    vistos = set()
    fila_limpia = fila.copy()
    
    for col in columnas_telefono:
        valor = str(fila[col]).strip()
        
        # Si el valor no está vacío
        if valor and valor != "" and valor.lower() not in ["nan", "none", "null"]:
            # Si ya lo vimos antes en esta fila, limpiarlo
            if valor in vistos:
                fila_limpia[col] = ""
            else:
                # Si es la primera vez que lo vemos, guardarlo
                vistos.add(valor)
    
    return fila_limpia


def excel_column_name(n):
    """Convierte índice numérico a nombre de columna Excel (0->A, 25->Z, 26->AA)"""
    name = ""
    n += 1  # Excel es 1-indexed
    while n > 0:
        n -= 1
        name = chr(n % 26 + 65) + name
        n //= 26
    return name


def obtener_columnas_por_indices(df, indices):
    """
    Obtiene las columnas exactas por sus índices numéricos
    """
    columnas_validas = []
    
    logging.info("📍 Identificando columnas específicas por índice:")
    
    for idx in indices:
        if idx < len(df.columns):
            col_name = df.columns[idx]
            excel_col = excel_column_name(idx)
            columnas_validas.append(col_name)
            logging.info(f"   ✅ Índice {idx:2d} = Excel {excel_col:3s} = Columna: {col_name}")
        else:
            logging.warning(f"   ⚠️ Índice {idx} fuera de rango (total columnas: {len(df.columns)})")
    
    return columnas_validas


def generar_reporte_limpieza(df_original, df_limpio, columnas_procesadas, duplicados_eliminados):
    """
    Genera reporte detallado de la limpieza realizada
    """
    logging.info("\n" + "="*80)
    logging.info("📊 REPORTE DETALLADO DE LIMPIEZA")
    logging.info("="*80)
    
    total_celdas_procesadas = 0
    total_celdas_limpiadas = 0
    
    for col in columnas_procesadas:
        # Contar valores no vacíos originales
        valores_originales = df_original[col].fillna("").astype(str).str.strip()
        con_dato_original = (valores_originales != "").sum()
        
        # Contar valores no vacíos después de limpieza
        valores_limpios = df_limpio[col].fillna("").astype(str).str.strip()
        con_dato_limpio = (valores_limpios != "").sum()
        
        # Calcular limpiados
        limpiados = con_dato_original - con_dato_limpio
        porcentaje = (limpiados / con_dato_original * 100) if con_dato_original > 0 else 0
        
        total_celdas_procesadas += con_dato_original
        total_celdas_limpiadas += limpiados
        
        # Obtener índice de columna
        idx_col = df_original.columns.get_loc(col)
        excel_col = excel_column_name(idx_col)
        
        logging.info(f"\n📞 {excel_col} (Índice {idx_col}): {col}")
        logging.info(f"   • Valores originales con datos: {con_dato_original:,}")
        logging.info(f"   • Valores válidos después: {con_dato_limpio:,}")
        logging.info(f"   • Valores limpiados/eliminados: {limpiados:,} ({porcentaje:.2f}%)")
        
        # Mostrar algunos ejemplos de valores limpiados (si hay)
        if limpiados > 0:
            cambios = (valores_originales != "") & (valores_limpios == "")
            ejemplos = df_original.loc[cambios, col].head(3).tolist()
            if ejemplos:
                logging.info(f"   • Ejemplos limpiados: {ejemplos}")
    
    logging.info("\n" + "="*80)
    logging.info(f"📊 RESUMEN TOTAL:")
    logging.info(f"   • Columnas procesadas: {len(columnas_procesadas)}")
    logging.info(f"   • Total celdas con datos originales: {total_celdas_procesadas:,}")
    logging.info(f"   • Total celdas limpiadas por validación: {total_celdas_limpiadas:,}")
    logging.info(f"   • Total duplicados eliminados en filas: {duplicados_eliminados:,}")
    if total_celdas_procesadas > 0:
        porcentaje_total = ((total_celdas_limpiadas + duplicados_eliminados) / total_celdas_procesadas * 100)
        logging.info(f"   • Porcentaje de limpieza global: {porcentaje_total:.2f}%")
    logging.info("="*80)


# --- Procesar archivo ---
def procesar_archivo(ruta_archivo):
    nombre_archivo = os.path.basename(ruta_archivo)
    logging.info("="*80)
    logging.info(f"🚀 LIMPIEZA DE TELÉFONOS + ELIMINACIÓN DE DUPLICADOS POR FILA")
    logging.info("="*80)
    logging.info(f"📂 Archivo: {nombre_archivo}")
    logging.info(f"📁 Salida: {CARPETA_SALIDA}")
    logging.info(f"📝 Log: {LOG_LOCAL}")
    
    # Verificar que el archivo existe
    if not os.path.exists(ruta_archivo):
        logging.error(f"❌ El archivo no existe: {ruta_archivo}")
        return
    
    # Leer archivo
    try:
        logging.info(f"\n📖 Leyendo archivo CSV con separador '~'...")
        df_original = pd.read_csv(
            ruta_archivo, 
            sep="~", 
            dtype=str, 
            encoding="latin1", 
            low_memory=False,
            on_bad_lines='skip'
        )
        logging.info(f"✅ Archivo leído correctamente")
        logging.info(f"📊 Dimensiones: {len(df_original):,} filas x {len(df_original.columns)} columnas")
    except Exception as e:
        logging.error(f"❌ Error leyendo archivo: {e}")
        import traceback
        logging.error(traceback.format_exc())
        return
    
    if df_original.empty:
        logging.warning(f"⚠️ Archivo vacío")
        return
    
    # Mostrar primeras columnas para referencia
    logging.info(f"\n📋 Primeras 15 columnas del archivo:")
    for idx, col in enumerate(df_original.columns[:15]):
        excel_col = excel_column_name(idx)
        logging.info(f"   {idx:2d} ({excel_col:3s}): {col}")
    
    # Obtener SOLO las columnas específicas por índice
    logging.info(f"\n🎯 Procesando SOLO las {len(INDICES_COLUMNAS_TELEFONO)} columnas especificadas:")
    columnas_telefono = obtener_columnas_por_indices(df_original, INDICES_COLUMNAS_TELEFONO)
    
    if not columnas_telefono:
        logging.error("❌ No se pudieron identificar las columnas especificadas")
        return
    
    logging.info(f"✅ {len(columnas_telefono)} columnas identificadas para limpieza")
    
    # Crear copia para limpieza (esto preserva TODAS las demás columnas)
    df_limpio = df_original.copy()
    
    # PASO 1: Limpiar y validar números de teléfono
    logging.info(f"\n🧹 PASO 1: Aplicando validación de números de teléfono...")
    
    for idx, col in enumerate(columnas_telefono, 1):
        idx_col = df_original.columns.get_loc(col)
        excel_col = excel_column_name(idx_col)
        logging.info(f"   [{idx}/{len(columnas_telefono)}] Validando {excel_col} ({col})...")
        df_limpio[col] = df_limpio[col].apply(validar_numero)
    
    logging.info(f"✅ Validación completada")
    
    # PASO 2: Eliminar duplicados dentro de cada fila
    logging.info(f"\n🔄 PASO 2: Eliminando números duplicados por fila...")
    
    # Guardar estado antes de eliminar duplicados
    df_antes_duplicados = df_limpio.copy()
    
    # Aplicar eliminación de duplicados fila por fila
    contador_duplicados = 0
    for idx in range(len(df_limpio)):
        fila_original = df_limpio.iloc[idx]
        fila_limpia = eliminar_duplicados_fila(fila_original, columnas_telefono)
        
        # Contar cuántos valores cambiaron en esta fila
        for col in columnas_telefono:
            if fila_original[col] != fila_limpia[col] and fila_original[col] != "":
                contador_duplicados += 1
        
        # Actualizar la fila
        df_limpio.iloc[idx] = fila_limpia
        
        # Log de progreso cada 10000 filas
        if (idx + 1) % 10000 == 0:
            logging.info(f"   Procesadas {idx + 1:,} filas...")
    
    logging.info(f"✅ Eliminación de duplicados completada")
    logging.info(f"📊 Total de duplicados eliminados: {contador_duplicados:,}")
    
    # Mostrar ejemplos de filas con duplicados eliminados
    if contador_duplicados > 0:
        logging.info(f"\n📋 Ejemplos de duplicados eliminados:")
        ejemplos_mostrados = 0
        for idx in range(len(df_antes_duplicados)):
            if ejemplos_mostrados >= 5:
                break
            
            fila_antes = df_antes_duplicados.iloc[idx]
            fila_despues = df_limpio.iloc[idx]
            
            # Verificar si hubo cambios en esta fila
            cambios = []
            for col in columnas_telefono:
                if fila_antes[col] != fila_despues[col] and fila_antes[col] != "":
                    cambios.append(f"{col}: '{fila_antes[col]}' → '{fila_despues[col]}'")
            
            if cambios:
                logging.info(f"   Fila {idx + 1}: {' | '.join(cambios)}")
                ejemplos_mostrados += 1
    
    # Generar reporte detallado
    generar_reporte_limpieza(df_original, df_limpio, columnas_telefono, contador_duplicados)
    
    # Guardar archivo limpio
    base_name = os.path.splitext(nombre_archivo)[0]
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    nombre_salida = f"{base_name}_LIMPIO_{timestamp}.csv"
    ruta_salida = os.path.join(CARPETA_SALIDA, nombre_salida)
    
    try:
        logging.info(f"\n💾 Guardando archivo limpio...")
        df_limpio.to_csv(ruta_salida, sep="|", index=False, encoding="utf-8-sig")
        
        # Verificar que se guardó correctamente
        tamano_mb = os.path.getsize(ruta_salida) / (1024 * 1024)
        logging.info(f"✅ Archivo guardado exitosamente")
        logging.info(f"📁 Ubicación: {ruta_salida}")
        logging.info(f"📏 Tamaño: {tamano_mb:.2f} MB")
        logging.info(f"📊 Filas: {len(df_limpio):,}")
        logging.info(f"📊 Columnas: {len(df_limpio.columns)} (sin cambios)")
        
    except Exception as e:
        logging.error(f"❌ Error guardando archivo: {e}")
        import traceback
        logging.error(traceback.format_exc())
        return
    
    logging.info("\n" + "="*80)
    logging.info("🎉 PROCESO COMPLETADO EXITOSAMENTE")
    logging.info("="*80)
    logging.info("📌 IMPORTANTE:")
    logging.info("   ✅ Solo se limpiaron las 13 columnas especificadas")
    logging.info("   ✅ Se eliminaron números duplicados por fila")
    logging.info("   ✅ Todas las demás columnas permanecen SIN CAMBIOS")


# --- MAIN ---
if __name__ == "__main__":
    try:
        procesar_archivo(ARCHIVO_ENTRADA)
    except Exception as e:
        logging.error(f"❌ Error crítico: {e}")
        import traceback
        logging.error(traceback.format_exc())