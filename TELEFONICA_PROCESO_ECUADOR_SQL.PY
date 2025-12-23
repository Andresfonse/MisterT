#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Script de carga COMPLETA a SQL Server con pyodbc.
- Elimina y recrea tablas en cada ejecución
- Carga TODOS los registros sin verificar duplicados
- Limpia y normaliza datos
- Máxima velocidad con fast_executemany
- Reporte consolidado al final
"""
import warnings
warnings.filterwarnings("ignore", category=UserWarning, module="openpyxl")
warnings.filterwarnings("ignore", category=FutureWarning, module="pandas")

import os
import re
import sys
import time
import pyodbc
import pandas as pd
from pathlib import Path
from datetime import datetime

# ==================== CONFIGURACIÓN  DE LA BASE DE DATOS PARA GENERAR EL LINKEO AL DATAWAREHOUSE NUEVO // CAMBIO SEGUN NECESIDAD TEST 1 ====================
SERVER = "172.16.11.160"
DATABASE = "Inventarios" 
USERNAME = "cgelvis"
PASSWORD = "Cac2023*"

TABLA_B2B = "EcuadorB2BBussines"
TABLA_EQ_SERV = "EcuadorBussinesequiposervicio"
TABLA_MARCA = "EcuadorMarcaClientes"

RUTA_B2B = r"\\172.16.11.173\Telefonica\ECUADOR\ASIGNACION\ACTUALIZACION INF POWER BI B2B"
RUTA_EQ_SERV = r"\\172.16.11.173\Telefonica\ECUADOR\ASIGNACION\ACTUALIZACION INF POWER BI"
ARCHIVO_MARCA = r"\\172.16.11.173\Telefonica\ECUADOR\ASIGNACION\MARCA Y GESTION\MARCA CLIENTES CHURN B2B Y B2C ECUADOR 26082025.xlsx"

# Optimización de performance
INSERT_CHUNK_SIZE = 10000
EXCEL_ENGINE = "openpyxl"

# Patrón para detectar filas corruptas
PATRON_MALO = re.compile(r"(?i)\bxx[_-]?\d{2,6}xx\b")

# ==================== UTILIDADES DE CONEXIÓN ====================
def conectar_sql():
    """Establecer la conexion a la base de CAC Abogados en SQL Selver"""
    conn_str = (
        f"DRIVER={{ODBC Driver 17 for SQL Server}};"
        f"SERVER={SERVER};"
        f"DATABASE={DATABASE};"
        f"UID={USERNAME};"
        f"PWD={PASSWORD};"
        f"TrustServerCertificate=yes;"
    )
    conn = pyodbc.connect(conn_str, autocommit=False)
    conn.timeout = 30
    return conn

# ==================== DECODIFICACIÓN Y LIMPIEZA ====================
_RE_X = re.compile(r"_x([0-9A-Fa-f]{4})_")

def decode_excel_escapes(s):
    """Decodifica secuencias _xNNNN_ a caracteres Unicode"""
    if s is None or s == "":
        return ""
    s = str(s)
    
    def _repl(m):
        try:
            code = int(m.group(1), 16)
            return chr(code)
        except:
            return m.group(0)
    
    return _RE_X.sub(_repl, s)

def clean_cell_value(v):
    """Limpia y normaliza valores de celda"""
    if pd.isna(v) or v == "" or str(v).lower() in ['nan', 'none', 'null']:
        return ""
    
    s = str(v)
    s = decode_excel_escapes(s)
    s = s.strip()
    s = re.sub(r"\s+", " ", s)
    
    return s

def limpiar_nombre_columna(col):
    """Normaliza nombres de columnas para SQL Server"""
    col = decode_excel_escapes(col)
    col = str(col).strip().lower()
    
    replacements = {
        " ": "_", "-": "_", ".": "_", "/": "_", "\\": "_",
        "á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u",
        "ñ": "n", "ü": "u"
    }
    
    for k, v in replacements.items():
        col = col.replace(k, v)
    
    col = re.sub(r"[^a-zA-Z0-9_]", "", col)
    
    if not col or col[0].isdigit():
        col = f"col_{col}"
    
    return col[:128]

def limpiar_columnas(df):
    """Procesa y deduplica nombres de columnas"""
    nuevas = []
    vistos = {}
    
    for col in df.columns:
        col_limpio = limpiar_nombre_columna(col)
        
        if col_limpio in vistos:
            vistos[col_limpio] += 1
            col_limpio = f"{col_limpio}_{vistos[col_limpio]}"
        else:
            vistos[col_limpio] = 0
        
        nuevas.append(col_limpio)
    
    df.columns = nuevas
    return df



# ==================== GESTIÓN DE ARCHIVOS ====================
def listar_archivos(carpeta, filtro=None):
    """Lista archivos Excel en carpeta con filtro opcional"""
    p = Path(carpeta)
    if not p.exists():
        print(f"⚠️ Carpeta no existe: {carpeta}")
        return []
    
    archivos = list(p.glob("*.xlsx"))
    archivos = [f for f in archivos if not f.name.startswith("~$")]
    
    if filtro:
        archivos = [f for f in archivos if filtro.lower() in f.name.lower()]
    
    return sorted(archivos, key=lambda x: x.name.lower())

def procesar_archivo(ruta_archivo):
    """Lee y preprocesa archivo Excel"""
    print(f"📂 Leyendo {ruta_archivo.name}...")
    
    try:
        df = pd.read_excel(
            ruta_archivo, 
            dtype=str, 
            engine=EXCEL_ENGINE,
            na_filter=False
        )
        
        df = df.fillna("")
        
        for col in df.columns:
            df[col] = df[col].map(clean_cell_value)
        
        df = limpiar_columnas(df)
        
        print(f"✅ {ruta_archivo.name}: {len(df)} filas leídas")
        return df
        
    except Exception as e:
        print(f"❌ Error leyendo {ruta_archivo.name}: {e}")
        raise

# ==================== GESTIÓN DE TABLAS ====================
def existe_tabla(cursor, nombre_tabla):
    """Verifica si tabla existe en el entorno de Ecuador"""
    cursor.execute("""
        SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES
        WHERE TABLE_NAME = ? AND TABLE_SCHEMA = 'dbo'
    """, nombre_tabla)
    return cursor.fetchone()[0] > 0

def drop_tabla(conn, nombre_tabla):
    """Elimina tabla si existe"""
    cursor = conn.cursor()
    
    if existe_tabla(cursor, nombre_tabla):
        print(f"🗑️ Eliminando tabla {nombre_tabla}...")
        try:
            cursor.execute(f"DROP TABLE [{nombre_tabla}]")
            conn.commit()
            print(f"✅ Tabla {nombre_tabla} eliminada")
            return True
        except Exception as e:
            conn.rollback()
            print(f"❌ Error eliminando tabla: {e}")
            return False
    else:
        print(f"ℹ️ La tabla {nombre_tabla} no existe")
        return False

def crear_tabla(cursor, nombre_tabla, df_muestra):
    """Crea tabla con estructura basada en DataFrame de muestra"""
    if df_muestra.empty:
        cols = ["col_default"]
    else:
        cols = df_muestra.columns.tolist()
    
    cols_def = []
    for col in cols:
        cols_def.append(f"[{col}] NVARCHAR(MAX)")
    
    # Columnas de control
    cols_def.append("[archivo_origen] NVARCHAR(500)")
    cols_def.append("[fecha_carga] DATETIME DEFAULT GETDATE()")
    
    sql = f"CREATE TABLE [{nombre_tabla}] ({', '.join(cols_def)})"
    
    print(f"🏗️ Creando tabla {nombre_tabla}...")
    cursor.execute(sql)
    print(f"✅ Tabla {nombre_tabla} creada con {len(cols)} columnas + columnas control")

# ==================== VALIDACIÓN DE DATOS ====================
def es_fila_mala(row_values):
    """Detecta filas corruptas con patrones no deseados"""
    for v in row_values:
        if not isinstance(v, str):
            v = str(v)
        if PATRON_MALO.search(v):
            return True
    return False

def preparar_datos(df, archivo_name):
    """Prepara datos para inserción: filtra filas corruptas y marca origen"""
    df_prep = df.copy()
    
    # Añadir columna de control
    df_prep["archivo_origen"] = archivo_name
    
    antes = len(df_prep)
    
    # Filtrar filas totalmente vacías
    mask_vacias = (df_prep == "").all(axis=1)
    df_prep = df_prep[~mask_vacias].reset_index(drop=True)
    vacias_eliminadas = antes - len(df_prep)
    
    # Filtrar filas corruptas
    mask_malas = df_prep.apply(lambda r: es_fila_mala(r.values), axis=1)
    malas_count = int(mask_malas.sum())
    df_prep = df_prep[~mask_malas].reset_index(drop=True)
    
    stats = {
        "filas_originales": antes,
        "filas_vacias": vacias_eliminadas,
        "filas_corruptas": malas_count,
        "filas_validas": len(df_prep)
    }
    
    return df_prep, stats

# ==================== INSERCIÓN DE DATOS ====================
def insertar_dataframe(conn, tabla, df):
    """Inserta DataFrame en tabla usando fast_executemany optimizado"""
    if df.empty:
        return 0, 0
    
    cursor = conn.cursor()
    cursor.fast_executemany = True
    
    cols = [c for c in df.columns if c != 'fecha_carga']
    placeholders = ", ".join(["?"] * len(cols))
    cols_sql = ", ".join([f"[{c}]" for c in cols])
    
    insert_sql = f"INSERT INTO [{tabla}] ({cols_sql}) VALUES ({placeholders})"
    
    data = [tuple(row) for row in df[cols].values]
    total = len(data)
    insertadas = 0
    
    print(f"📥 Insertando {total:,} filas en {tabla}...")
    
    for i in range(0, total, INSERT_CHUNK_SIZE):
        chunk = data[i:i + INSERT_CHUNK_SIZE]
        
        try:
            cursor.executemany(insert_sql, chunk)
            conn.commit()
            insertadas += len(chunk)
            
            if total > INSERT_CHUNK_SIZE:
                progreso = (i + len(chunk)) / total * 100
                print(f"  ⏳ Progreso: {progreso:.1f}% ({insertadas:,}/{total:,})", end="\r")
        
        except Exception as e:
            conn.rollback()
            print(f"\n⚠️ Error en chunk {i}-{i+len(chunk)}: {e}")
            print("  🔄 Reintentando fila por fila...")
            
            for j, fila in enumerate(chunk, start=i):
                try:
                    cursor.execute(insert_sql, fila)
                    conn.commit()
                    insertadas += 1
                except Exception as e2:
                    conn.rollback()
                    print(f"    ❌ Fila {j} falló: {e2}")
    
    if total > INSERT_CHUNK_SIZE:
        print()
    
    return total, insertadas

# ==================== PROCESAMIENTO PRINCIPAL ====================
def procesar_carpeta(conn, carpeta, tabla, filtro=None, marcar_tipo=None):
    """Procesa todos los archivos de una carpeta hacia una tabla"""
    
    inicio = time.perf_counter()
    
    resumen = {
        "tabla": tabla,
        "archivos_encontrados": 0,
        "archivos_procesados": [],
        "archivos_error": [],
        "filas_insertadas": 0,
        "filas_rechazadas": 0,
        "tiempo_segundos": 0.0
    }
    
    # Listar archivos
    archivos = listar_archivos(carpeta, filtro=filtro)
    resumen["archivos_encontrados"] = len(archivos)
    
    if not archivos:
        print(f"⚠️ No se encontraron archivos en {carpeta} (filtro={filtro})")
        return resumen
    
    print(f"\n📁 Encontrados {len(archivos)} archivo(s) para {tabla}")
    
    # Procesar cada archivo
    for idx, archivo in enumerate(archivos, 1):
        nombre = archivo.name
        print(f"\n[{idx}/{len(archivos)}] 📄 {nombre}")
        
        try:
            t0 = time.perf_counter()
            
            # Leer archivo
            df = procesar_archivo(archivo)
            
            # Marcar tipo si aplica
            if marcar_tipo:
                df["tipo"] = marcar_tipo
            
            # Preparar datos
            df_prep, stats = preparar_datos(df, nombre)
            
            # Insertar
            intentadas, insertadas = insertar_dataframe(conn, tabla, df_prep)
            
            t1 = time.perf_counter()
            tiempo = t1 - t0
            
            # Actualizar resumen
            resumen["filas_insertadas"] += insertadas
            resumen["filas_rechazadas"] += stats["filas_vacias"] + stats["filas_corruptas"]
            
            print(f"  ✅ Insertadas: {insertadas:,} | "
                  f"Rechazadas: {stats['filas_vacias'] + stats['filas_corruptas']:,} | "
                  f"Tiempo: {tiempo:.2f}s")
            
            resumen["archivos_procesados"].append(nombre)
        
        except Exception as e:
            conn.rollback()
            print(f"  ❌ Error: {e}")
            resumen["archivos_error"].append({"archivo": nombre, "error": str(e)})
    
    resumen["tiempo_segundos"] = time.perf_counter() - inicio
    return resumen

def procesar_archivo_unico(conn, ruta_archivo, tabla):
    """Procesa un archivo individual hacia una tabla"""
    
    nombre = Path(ruta_archivo).name
    
    resumen = {
        "tabla": tabla,
        "archivo": nombre,
        "archivos_encontrados": 1,
        "archivos_procesados": [],
        "archivos_error": [],
        "filas_insertadas": 0,
        "filas_rechazadas": 0,
        "tiempo_segundos": 0.0
    }
    
    if not Path(ruta_archivo).exists():
        resumen["archivos_error"].append({"archivo": nombre, "error": "Archivo no encontrado"})
        print(f"⚠️ No existe: {ruta_archivo}")
        return resumen
    
    print(f"\n📄 Procesando archivo único: {nombre}")
    
    try:
        t0 = time.perf_counter()
        
        df = procesar_archivo(Path(ruta_archivo))
        df_prep, stats = preparar_datos(df, nombre)
        intentadas, insertadas = insertar_dataframe(conn, tabla, df_prep)
        
        t1 = time.perf_counter()
        
        resumen.update({
            "filas_insertadas": insertadas,
            "filas_rechazadas": stats["filas_vacias"] + stats["filas_corruptas"],
            "tiempo_segundos": t1 - t0
        })
        
        resumen["archivos_procesados"].append(nombre)
        
        print(f"✅ Insertadas: {insertadas:,} | "
              f"Rechazadas: {resumen['filas_rechazadas']:,} | "
              f"Tiempo: {t1-t0:.2f}s")
    
    except Exception as e:
        conn.rollback()
        resumen["archivos_error"].append({"archivo": nombre, "error": str(e)})
        print(f"❌ Error: {e}")
    
    return resumen

def contar_registros(conn, tabla):
    """Cuenta registros totales en tabla"""
    try:
        cursor = conn.cursor()
        cursor.execute(f"SELECT COUNT(*) FROM [{tabla}]")
        return cursor.fetchone()[0]
    except:
        return None

# ==================== MAIN ====================
def main():
    print("=" * 70)
    print("  CARGA COMPLETA A SQL SERVER")
    print("  (Elimina y recrea tablas en cada ejecución)")
    print("=" * 70)
    
    conn = conectar_sql()
    resultados = {}
    
    try:
        # ===== 1. B2B =====
        print("\n" + "=" * 70)
        print("  1️⃣ PROCESANDO B2B")
        print("=" * 70)
        
        # Eliminar y recrear tabla
        drop_tabla(conn, TABLA_B2B)
        
        archivos_b2b = listar_archivos(RUTA_B2B)
        if archivos_b2b:
            df_muestra = procesar_archivo(archivos_b2b[0])
            cursor = conn.cursor()
            crear_tabla(cursor, TABLA_B2B, df_muestra)
            conn.commit()
        
        r_b2b = procesar_carpeta(conn, RUTA_B2B, TABLA_B2B)
        resultados["B2B"] = r_b2b
        
        # ===== 2. EQUIPO + SERVICIO =====
        print("\n" + "=" * 70)
        print("  2️⃣ PROCESANDO EQUIPO Y SERVICIO")
        print("=" * 70)
        
        # Eliminar y recrear tabla
        drop_tabla(conn, TABLA_EQ_SERV)
        
        archivos_eq = listar_archivos(RUTA_EQ_SERV, filtro="equipo")
        if archivos_eq:
            df_muestra = procesar_archivo(archivos_eq[0])
            df_muestra["tipo"] = ""
            cursor = conn.cursor()
            crear_tabla(cursor, TABLA_EQ_SERV, df_muestra)
            conn.commit()
        
        print("\n📦 EQUIPO:")
        r_eq = procesar_carpeta(
            conn, 
            RUTA_EQ_SERV, 
            TABLA_EQ_SERV,
            filtro="equipo",
            marcar_tipo="equipo"
        )
        
        print("\n🔧 SERVICIO:")
        r_srv = procesar_carpeta(
            conn,
            RUTA_EQ_SERV,
            TABLA_EQ_SERV,
            filtro="servicio",
            marcar_tipo="servicio"
        )
        
        # Combinar resultados
        resultados["EQ_SERV"] = {
            "tabla": TABLA_EQ_SERV,
            "archivos_encontrados": r_eq["archivos_encontrados"] + r_srv["archivos_encontrados"],
            "archivos_procesados": r_eq["archivos_procesados"] + r_srv["archivos_procesados"],
            "archivos_error": r_eq["archivos_error"] + r_srv["archivos_error"],
            "filas_insertadas": r_eq["filas_insertadas"] + r_srv["filas_insertadas"],
            "filas_rechazadas": r_eq["filas_rechazadas"] + r_srv["filas_rechazadas"],
            "tiempo_segundos": r_eq["tiempo_segundos"] + r_srv["tiempo_segundos"]
        }
        
        # ===== 3. MARCA =====
        print("\n" + "=" * 70)
        print("  3️⃣ PROCESANDO MARCA CLIENTES")
        print("=" * 70)
        
        # Eliminar y recrear tabla
        drop_tabla(conn, TABLA_MARCA)
        
        if Path(ARCHIVO_MARCA).exists():
            df_muestra = procesar_archivo(Path(ARCHIVO_MARCA))
            cursor = conn.cursor()
            crear_tabla(cursor, TABLA_MARCA, df_muestra)
            conn.commit()
        
        r_marca = procesar_archivo_unico(conn, ARCHIVO_MARCA, TABLA_MARCA)
        resultados["MARCA"] = r_marca
        
    finally:
        # Contar totales
        print("\n📊 Consultando totales finales...")
        total_b2b = contar_registros(conn, TABLA_B2B)
        total_eq = contar_registros(conn, TABLA_EQ_SERV)
        total_marca = contar_registros(conn, TABLA_MARCA)
        
        conn.close()
    
    # ===== RESUMEN FINAL =====
    print("\n" + "=" * 70)
    print("  📊 RESUMEN FINAL")
    print("=" * 70)
    
    total_archivos_leidos = 0
    total_registros_insertados = 0
    
    # B2B
    if "B2B" in resultados:
        r = resultados["B2B"]
        print(f"\n🔷 {TABLA_B2B}")
        print(f"   ✅ Archivos leídos: {len(r['archivos_procesados'])}")
        print(f"   ❌ Archivos con error: {len(r['archivos_error'])}")
        print(f"   📊 Registros insertados: {r['filas_insertadas']:,}")
        print(f"   🗑️ Filas rechazadas: {r['filas_rechazadas']:,}")
        print(f"   📈 Total en tabla: {total_b2b:,}" if total_b2b else "   ⚠️ No se pudo contar")
        print(f"   ⏱️ Tiempo: {r['tiempo_segundos']:.2f}s")
        
        total_archivos_leidos += len(r['archivos_procesados'])
        total_registros_insertados += r['filas_insertadas']
    
    # EQ_SERV
    if "EQ_SERV" in resultados:
        r = resultados["EQ_SERV"]
        print(f"\n🔷 {TABLA_EQ_SERV}")
        print(f"   ✅ Archivos leídos: {len(r['archivos_procesados'])}")
        print(f"   ❌ Archivos con error: {len(r['archivos_error'])}")
        print(f"   📊 Registros insertados: {r['filas_insertadas']:,}")
        print(f"   🗑️ Filas rechazadas: {r['filas_rechazadas']:,}")
        print(f"   📈 Total en tabla: {total_eq:,}" if total_eq else "   ⚠️ No se pudo contar")
        print(f"   ⏱️ Tiempo: {r['tiempo_segundos']:.2f}s")
        
        total_archivos_leidos += len(r['archivos_procesados'])
        total_registros_insertados += r['filas_insertadas']
    
    # MARCA
    if "MARCA" in resultados:
        r = resultados["MARCA"]
        print(f"\n🔷 {TABLA_MARCA}")
        if r["archivos_error"]:
            print(f"   ❌ Error: {r['archivos_error'][0]['error']}")
        else:
            print(f"   ✅ Archivos leídos: {len(r['archivos_procesados'])}")
            print(f"   📊 Registros insertados: {r['filas_insertadas']:,}")
            print(f"   🗑️ Filas rechazadas: {r['filas_rechazadas']:,}")
            print(f"   📈 Total en tabla: {total_marca:,}" if total_marca else "   ⚠️ No se pudo contar")
            print(f"   ⏱️ Tiempo: {r['tiempo_segundos']:.2f}s")
            
            total_archivos_leidos += len(r['archivos_procesados'])
            total_registros_insertados += r['filas_insertadas']
    
    # TOTALES GENERALES
    print("\n" + "=" * 70)
    print(f"  🎯 TOTALES GENERALES")
    print("=" * 70)
    print(f"   📁 Total archivos procesados: {total_archivos_leidos}")
    print(f"   💾 Total registros insertados: {total_registros_insertados:,}")
    print("\n" + "=" * 70)
    print("  🏁 PROCESO COMPLETADO")
    print("=" * 70)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n⚠️ Proceso interrumpido por el usuario")
        sys.exit(1)
    except Exception as e:
        print(f"\n\n❌ Error fatal: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
        
              