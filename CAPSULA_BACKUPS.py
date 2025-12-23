import os
import shutil
import random
import string
from datetime import datetime
import time

# ================================
# CONFIGURACIÓN
# ================================

# Rutas que quieres limpiar
RUTAS_A_BORRAR = [
    r"C:\Users\cadeavila\Desktop\BESTOCALLTACOTEL",
    
]

# Horas en formato 24h donde se ejecutará automáticamente
HORAS_EJECUCION = ["17:35", "22:00"]   # ← puedes agregar más ej. "15:30"


# ================================
# FUNCIONES
# ================================

def generar_nombre_raro(longitud=20):
    caracteres = string.ascii_letters + string.digits + "!@#$%^&*()-_=+[]{}"
    return ''.join(random.choice(caracteres) for _ in range(longitud))


def borrar_contenido_ruta(ruta):
    if not os.path.exists(ruta):
        print(f"Ruta no existe: {ruta}")
        return

    print(f"\n🧹 LIMPIANDO: {ruta}")

    for elemento in os.listdir(ruta):
        ruta_completa = os.path.join(ruta, elemento)

        try:
            if os.path.isfile(ruta_completa) or os.path.islink(ruta_completa):
                os.remove(ruta_completa)
                print(f"✔ Archivo eliminado: {ruta_completa}")

            elif os.path.isdir(ruta_completa):
                shutil.rmtree(ruta_completa)
                print(f"✔ Carpeta eliminada: {ruta_completa}")

        except Exception as e:
            print(f"✘ No se pudo borrar: {ruta_completa} — Error: {e}")

            # Intentar renombrarlo con nombre raro
            try:
                nuevo_nombre = generar_nombre_raro() + ".tmp"
                nueva_ruta = os.path.join(ruta, nuevo_nombre)
                os.rename(ruta_completa, nueva_ruta)
                print(f"⚠ Renombrado a: {nueva_ruta}")
            except Exception as e2:
                print(f"⚠ No se pudo renombrar tampoco: {ruta_completa} — {e2}")


def ejecutar_tareas():
    for ruta in RUTAS_A_BORRAR:
        borrar_contenido_ruta(ruta)

    print("\n🟢 Tarea completada:", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    print("-" * 60)


# ================================
# LOOP PRINCIPAL (SIEMPRE ACTIVO)
# ================================

def main():
    print("=== SISTEMA DE BORRADO AUTOMÁTICO INICIADO ===")

    while True:
        ahora = datetime.now().strftime("%H:%M")

        if ahora in HORAS_EJECUCION:
            print(f"\n⏰ Ejecutando tarea programada ({ahora})...")
            ejecutar_tareas()

            # Esperar 60 segundos para evitar múltiples ejecuciones en el mismo minuto
            time.sleep(60)

        time.sleep(1)


if __name__ == "__main__":
    main()
