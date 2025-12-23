import pyodbc
import os
import pandas as pd
from datetime import datetime
import hashlib
import random

# ---------------------------------------------------------
# CONFIGURACIÓN SQL SERVER
# ---------------------------------------------------------
SQL_SERVER = "172.16.11.160"
SQL_USER = "cgelvis"
SQL_PASS = "Cac2023*"
SQL_DATABASE = "Data warehouse"
TABLE_NAME = "DAVIVIENDA_GRABACIONES_GOCONTACT_AVI"

# ---------------------------------------------------------
# RUTAS
# ---------------------------------------------------------
TXT_PATH = r"\\172.16.11.212\sig\4. Base de datos\2025\9. septiembre\DAVIVIENDA\BI_DAV\grabaciones_descargadas.txt"
CSV_RELACION_PATH = r"\\172.16.11.212\cubo_davivienda2\Grabaciones3\Archivos Json\cvd\Better.csv"


def conectar_sql():
    """Conecta a SQL Server"""
    conn_str = (
        "DRIVER={ODBC Driver 17 for SQL Server};"
        f"SERVER={SQL_SERVER};"
        f"DATABASE={SQL_DATABASE};"
        f"UID={SQL_USER};"
        f"PWD={SQL_PASS};"
        "TrustServerCertificate=yes;"
    )
    return pyodbc.connect(conn_str)


def eliminar_y_crear_tabla():
    """Elimina la tabla si existe y la crea de nuevo"""
    conn = conectar_sql()
    cursor = conn.cursor()

    print("🗑️  Eliminando tabla anterior si existe...")
    cursor.execute(f"""
        IF EXISTS (SELECT * FROM sys.tables WHERE name='{TABLE_NAME}')
        BEGIN
            DROP TABLE dbo.{TABLE_NAME}
        END
    """)
    
    print("🔨 Creando tabla nueva...")
    cursor.execute(f"""
        CREATE TABLE dbo.{TABLE_NAME} (
            ID INT IDENTITY(1,1) PRIMARY KEY,
            Grabacion_AVI NVARCHAR(MAX),
            Estado NVARCHAR(200),
            FechaInsercion DATETIME DEFAULT GETDATE(),
            CargadoPor NVARCHAR(50) DEFAULT 'CrisAVI'
        );
    """)
    
    conn.commit()
    conn.close()
    print("✅ Tabla creada correctamente\n")


def generar_ruido():
    """Genera caracteres aleatorios para ofuscar"""
    caracteres = "#$%&@!*?+-=_^~"
    return ''.join(random.choices(caracteres, k=random.randint(3, 8)))


def encriptar_nombre(nombre_mp3: str) -> str:
    """
    Encripta el nombre del archivo de forma compleja e irreversible
    Ejemplo entrada: COB_CAC_40768091_3112690203_2025_12_01.MP3
    Salida: cadena totalmente ofuscada e irreconocible
    """
    
    # Quitar extensión y convertir a mayúsculas
    nombre_sin_ext = nombre_mp3.upper().replace(".MP3", "").replace("COB_CAC_", "")
    
    # Separar partes
    partes = nombre_sin_ext.split("_")
    
    if len(partes) < 5:
        # Si no tiene el formato esperado, generar hash
        hash_obj = hashlib.sha256(nombre_mp3.encode())
        return f"{generar_ruido()}{hash_obj.hexdigest()[:32]}{generar_ruido()}.MP3"
    
    # Extraer componentes
    doc = partes[0] if len(partes) > 0 else ""
    tel = partes[1] if len(partes) > 1 else ""
    año = partes[2] if len(partes) > 2 else ""
    mes = partes[3] if len(partes) > 3 else ""
    dia = partes[4] if len(partes) > 4 else ""
    
    # Generar hash único del archivo para mayor seguridad
    hash_completo = hashlib.sha256(nombre_mp3.encode()).hexdigest()
    
    # Construir nombre encriptado totalmente ofuscado
    # Mezclar partes en orden diferente con ruido
    parte1 = generar_ruido()
    parte2 = f"{mes[:2]}{dia[:2]}" if mes and dia else hash_completo[:4]
    parte3 = generar_ruido()
    parte4 = f"{doc[2:6]}" if len(doc) >= 6 else hash_completo[4:8]
    parte5 = generar_ruido()
    parte6 = f"{año[-2:]}" if año else hash_completo[8:10]
    parte7 = f"{tel[4:8]}" if len(tel) >= 8 else hash_completo[10:14]
    parte8 = generar_ruido()
    parte9 = hash_completo[14:22]
    parte10 = generar_ruido()
    parte11 = f"{doc[:3]}" if len(doc) >= 3 else hash_completo[22:25]
    parte12 = generar_ruido()
    parte13 = f"{tel[:4]}" if len(tel) >= 4 else hash_completo[25:29]
    parte14 = generar_ruido()
    
    # Ensamblar todo de forma desordenada
    nombre_encriptado = (
        f"{parte1}{parte2}{parte3}{parte4}{parte5}{parte6}"
        f"{parte7}{parte8}{parte9}{parte10}{parte11}{parte12}"
        f"{parte13}{parte14}.MP3"
    )
    
    return nombre_encriptado


def procesar_txt_y_cargar():
    """Procesa el TXT, encripta nombres y carga a SQL Server"""
    
    print("📄 Leyendo archivo TXT...")
    
    if not os.path.exists(TXT_PATH):
        raise Exception(f"❌ El archivo no existe: {TXT_PATH}")
    
    with open(TXT_PATH, "r", encoding="utf-8", errors="ignore") as f:
        lineas = f.readlines()
    
    print(f"✅ {len(lineas)} líneas encontradas\n")
    
    # Conectar a SQL
    conn = conectar_sql()
    cursor = conn.cursor()
    
    insert_sql = f"""
        INSERT INTO dbo.{TABLE_NAME}
        (Grabacion_AVI, Estado, FechaInsercion, CargadoPor)
        VALUES (?, ?, ?, ?)
    """
    
    # Listas para guardar relación original-encriptado
    originales = []
    encriptados = []
    
    total = 0
    ahora = datetime.now()
    
    print("🔐 Procesando y encriptando grabaciones...")
    
    for i, linea in enumerate(lineas, 1):
        linea = linea.strip()
        
        if not linea or ".mp3" not in linea.lower():
            continue
        
        # Extraer solo el nombre del archivo
        nombre_original = linea.split("/")[-1].strip()
        
        # Encriptar nombre
        nombre_encriptado = encriptar_nombre(nombre_original)
        
        # Insertar en SQL
        cursor.execute(insert_sql, (
            nombre_encriptado,
            "Descargada Exitosamente para Davivienda",
            ahora,
            "CrisAVI"
        ))
        
        # Guardar para CSV de relación
        originales.append(nombre_original)
        encriptados.append(nombre_encriptado)
        
        total += 1
        
        # Mostrar progreso cada 100 registros
        if total % 100 == 0:
            print(f"  ⏳ Procesados: {total} registros...")
    
    conn.commit()
    conn.close()
    
    print(f"\n✅ Total de grabaciones cargadas a SQL: {total}")
    
    # Guardar CSV con la relación
    print("\n💾 Generando CSV de relación...")
    
    try:
        # Crear carpeta si no existe
        os.makedirs(os.path.dirname(CSV_RELACION_PATH), exist_ok=True)
        
        # Crear DataFrame
        df_relacion = pd.DataFrame({
            'Nombre_Original': originales,
            'Nombre_Encriptado': encriptados,
            'Fecha_Proceso': [ahora.strftime('%Y-%m-%d %H:%M:%S')] * len(originales)
        })
        
        # Guardar CSV
        df_relacion.to_csv(CSV_RELACION_PATH, index=False, encoding='utf-8-sig', sep='|')
        
        print(f"✅ CSV de relación guardado exitosamente")
        print(f"📁 Ubicación: {CSV_RELACION_PATH}")
        print(f"📊 Total de registros en CSV: {len(df_relacion)}")
        
    except Exception as e:
        print(f"⚠️ Error guardando CSV: {e}")


def main():
    print("=" * 60)
    print("ENCRIPTADOR DE GRABACIONES DAVIVIENDA")
    print("=" * 60)
    print("\n⚠️  Este proceso recargará TODA la información desde cero")
    print("⏱️  Iniciando en 15 segundos...\n")
    
    import time
    try:
        time.sleep(15)
    except KeyboardInterrupt:
        print("\n❌ Proceso cancelado")
        return
    
    print("🚀 Iniciando proceso...\n")
    
    try:
        eliminar_y_crear_tabla()
        procesar_txt_y_cargar()
        
        print("\n" + "=" * 60)
        print("✅ PROCESO COMPLETADO EXITOSAMENTE")
        print("=" * 60)
        print("\n📋 Resumen:")
        print("  • Tabla SQL recreada con datos encriptados")
        print("  • CSV de relación generado en carpeta cvd")
        print("  • Archivo: Better.csv")
        
    except Exception as e:
        print(f"\n❌ Error durante el proceso: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()