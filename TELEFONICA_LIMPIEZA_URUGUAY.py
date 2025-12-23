import pandas as pd
import re
import os
from datetime import datetime

# Configuración de rutas
RUTA_ENTRADA = r"C:\Users\cadeavila\Desktop\URUGUAY_ASIGNACION_BI"
RUTA_SALIDA = r"C:\Users\cadeavila\Downloads"

def limpiar_numero(valor):
    """Limpia un valor y verifica si es un número válido de 8 dígitos"""
    if pd.isna(valor) or valor == '':
        return None
    
    # Convertir a string y eliminar espacios en blanco
    valor_str = str(valor).strip()
    
    # Remover ABSOLUTAMENTE TODOS los espacios y separadores
    valor_limpio = valor_str.replace(' ', '')  # Espacios
    valor_limpio = valor_limpio.replace('\t', '')  # Tabulaciones
    valor_limpio = valor_limpio.replace('\n', '')  # Saltos de línea
    valor_limpio = valor_limpio.replace(',', '')
    valor_limpio = valor_limpio.replace('.', '')
    valor_limpio = valor_limpio.replace('-', '')
    valor_limpio = valor_limpio.replace('/', '')
    valor_limpio = valor_limpio.replace('\\', '')
    valor_limpio = valor_limpio.replace('|', '')
    valor_limpio = valor_limpio.replace(';', '')
    valor_limpio = valor_limpio.replace(':', '')
    valor_limpio = valor_limpio.replace('(', '')
    valor_limpio = valor_limpio.replace(')', '')
    valor_limpio = valor_limpio.replace('_', '')
    valor_limpio = valor_limpio.replace('+', '')
    
    # Verificar si solo contiene dígitos y tiene exactamente 8
    if valor_limpio.isdigit() and len(valor_limpio) == 8:
        return valor_limpio
    
    return None

def buscar_telefono_valido(fila, columnas_indices):
    """Busca un teléfono válido en las columnas especificadas por índice"""
    for idx in columnas_indices:
        if idx < len(fila):
            telefono = limpiar_numero(fila.iloc[idx])
            if telefono:
                return telefono
    return None

def procesar_datos():
    """Unifica archivos y limpia datos según reglas de teléfono"""
    
    print(f"\n{'='*70}")
    print(f"UNIFICADOR Y LIMPIADOR - URUGUAY")
    print(f"{'='*70}\n")
    print(f"📁 Carpeta de entrada: {RUTA_ENTRADA}")
    print(f"💾 Carpeta de salida: {RUTA_SALIDA}\n")
    
    # Verificar que existe la carpeta
    if not os.path.exists(RUTA_ENTRADA):
        print(f"❌ Error: La carpeta de entrada no existe")
        return
    
    # Obtener todos los archivos Excel
    archivos = []
    for archivo in os.listdir(RUTA_ENTRADA):
        if archivo.endswith(('.xlsx', '.xls')):
            ruta_completa = os.path.join(RUTA_ENTRADA, archivo)
            archivos.append(ruta_completa)
    
    if not archivos:
        print("❌ No se encontraron archivos Excel en la carpeta")
        return
    
    print(f"📊 Archivos encontrados: {len(archivos)}\n")
    print("-" * 70)
    
    # Leer y unificar archivos
    dataframes = []
    
    for archivo in archivos:
        try:
            df = pd.read_excel(archivo)
            print(f"✓ Leído: {os.path.basename(archivo)} ({len(df):,} registros)")
            dataframes.append(df)
        except Exception as e:
            print(f"✗ Error al leer {os.path.basename(archivo)}: {str(e)}")
    
    if not dataframes:
        print("\n❌ No se pudieron leer archivos válidos")
        return
    
    # Unificar todos los DataFrames
    df_unificado = pd.concat(dataframes, ignore_index=True)
    
    registros_iniciales = len(df_unificado)
    print("-" * 70)
    print(f"\n✓ Total de registros unificados: {registros_iniciales:,}")
    print(f"✓ Total de columnas: {len(df_unificado.columns)}")
    
    # Columnas a validar (índices: O=14, P=15, Q=16, R=17, AF=31)
    columnas_validar = [14, 15, 16, 17, 31]  # O, P, Q, R, AF
    
    print(f"\n📞 Validando teléfonos en columnas: O, P, Q, R, AF")
    print(f"   (Índices: {columnas_validar})")
    print(f"   ⚠️  Se eliminarán TODOS los espacios y separadores")
    print(f"   ⚠️  Solo números de exactamente 8 dígitos son válidos")
    
    # Obtener nombres de columnas para referencia
    nombres_columnas = []
    for idx in columnas_validar:
        if idx < len(df_unificado.columns):
            nombres_columnas.append(df_unificado.columns[idx])
    print(f"   Nombres: {', '.join(nombres_columnas)}\n")
    
    print("🔄 Procesando datos...")
    
    # Procesar cada fila
    filas_validas = []
    filas_eliminadas = 0
    
    for idx, fila in df_unificado.iterrows():
        # Buscar teléfono válido en las columnas especificadas
        telefono_valido = buscar_telefono_valido(fila, columnas_validar)
        
        if telefono_valido:
            # Crear copia de la fila
            fila_nueva = fila.copy()
            
            # Actualizar PHONE_NUMBER (columna O, índice 14)
            fila_nueva.iloc[14] = telefono_valido
            
            # Limpiar las otras columnas de teléfono (P, Q, R, AF)
            for col_idx in [15, 16, 17, 31]:
                if col_idx < len(fila_nueva):
                    valor_limpio = limpiar_numero(fila_nueva.iloc[col_idx])
                    if valor_limpio:
                        fila_nueva.iloc[col_idx] = valor_limpio
                    # Si no es válido, dejar como está
            
            filas_validas.append(fila_nueva)
        else:
            # No hay teléfono válido, eliminar fila
            filas_eliminadas += 1
    
    # Crear DataFrame limpio
    if not filas_validas:
        print("\n❌ No se encontraron registros válidos")
        return
    
    df_limpio = pd.DataFrame(filas_validas)
    
    # Convertir las columnas de teléfono a TEXTO (muy importante para preservar ceros)
    print("\n🔄 Convirtiendo columnas de teléfono a TEXTO...")
    for idx in columnas_validar:
        if idx < len(df_limpio.columns):
            # Convertir a string manteniendo los valores
            df_limpio.iloc[:, idx] = df_limpio.iloc[:, idx].apply(
                lambda x: str(x) if pd.notna(x) and str(x) not in ['nan', 'None', ''] else ''
            )
    print("✓ Columnas O, P, Q, R, AF convertidas a TEXTO")
    
    registros_finales = len(df_limpio)
    
    # Guardar archivo limpio
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    archivo_salida = os.path.join(RUTA_SALIDA, f"URUGUAY_PROCESADO_{timestamp}.csv")
    
    # Guardar sin perder formato de texto
    df_limpio.to_csv(archivo_salida, index=False, encoding='utf-8-sig')
    
    print("-" * 70)
    print(f"\n📊 RESUMEN:")
    print(f"   • Registros iniciales: {registros_iniciales:,}")
    print(f"   • Registros válidos: {registros_finales:,}")
    print(f"   • Filas eliminadas: {filas_eliminadas:,}")
    print(f"   • Tasa de aprobación: {(registros_finales/registros_iniciales*100):.2f}%")
    
    print(f"\n💾 Archivo guardado: {archivo_salida}")
    
    # Mostrar muestra de teléfonos de todas las columnas
    print(f"\n📞 Muestra de datos en columnas de teléfono (primeros 5 registros):")
    for i in range(min(5, len(df_limpio))):
        print(f"\nRegistro {i+1}:")
        for idx, nombre_col in zip(columnas_validar, nombres_columnas):
            if idx < len(df_limpio.columns):
                valor = df_limpio.iloc[i, idx]
                print(f"   {nombre_col}: {valor}")
    
    print(f"\n{'='*70}")
    print("✅ PROCESO COMPLETADO EXITOSAMENTE")
    print(f"{'='*70}\n")

if __name__ == "__main__":
    try:
        procesar_datos()
    except Exception as e:
        print(f"\n❌ Error general: {str(e)}")
        import traceback
        traceback.print_exc()
    
    input("\nPresiona ENTER para cerrar...")
    
    
    
    
    
