import os
import zipfile
import pandas as pd
import time
from datetime import datetime


# --- Rutas ---

CARPETA_FULLSTACK = r"\\172.16.11.173\Telefonica\COLOMBIA\BI\FULLSTACK\12. Diciembre"
ARCHIVO_CUENTAS = r"C:\Users\cadeavila\Downloads\CUENTAS DICIEMBRE 2025 14.xlsx"

# --- Cargar cuentas ---

cuentas_df = pd.read_excel(ARCHIVO_CUENTAS, dtype=str)
cuentas_lista = cuentas_df["CUENTA"].astype(str).str.strip().unique().tolist()
cuentas_set = set(cuentas_lista)

# --- Detectar separador ---
def detectar_separador(ruta_txt):
    separadores = ["|", "~", ",", ";", "\t"]
    with open(ruta_txt, "r", encoding="latin1", errors="ignore") as f:
        linea = f.readline()
    counts = {sep: linea.count(sep) for sep in separadores}
    return max(counts, key=counts.get)

# --- Buscar el ZIP más reciente ---
zip_files = [os.path.join(CARPETA_FULLSTACK, f) for f in os.listdir(CARPETA_FULLSTACK) if f.lower().endswith(".zip")]
if not zip_files:
    raise FileNotFoundError("❌ No hay archivos ZIP en la carpeta")

zip_files.sort(key=os.path.getmtime, reverse=True)
zip_path = zip_files[0]  # solo el más reciente
print(f"📦 Procesando ZIP más reciente: {os.path.basename(zip_path)}")

# --- Carpeta de salida ---
carpeta_salida = r"C:\Users\cadeavila\Downloads"
os.makedirs(carpeta_salida, exist_ok=True)

# --- Procesar TXT dentro del ZIP ---
with zipfile.ZipFile(zip_path, "r") as z:
    txt_files = [f for f in z.namelist() if f.lower().endswith(".txt")]
    if not txt_files:
        raise FileNotFoundError("❌ No hay TXT dentro del ZIP")

    for txt_file in txt_files:
        print(f"📂 Leyendo TXT: {txt_file}")
        z.extract(txt_file, "./temp")
        ruta_txt = os.path.join("./temp", txt_file)

        sep = detectar_separador(ruta_txt)
        total_lineas = sum(1 for _ in open(ruta_txt, "r", encoding="latin1", errors="ignore"))
        print(f"📊 Total de filas en TXT: {total_lineas:,}")

        chunksize = 5000000
        procesadas = 0
        total_filtradas = 0
        inicio = time.time()
        lista_chunks = []

        for i, chunk in enumerate(pd.read_csv(ruta_txt, sep=sep, dtype=str, encoding="latin1", chunksize=chunksize, engine="python")):
            # Buscar columna de cuenta
            col_cuenta = None
            for col in chunk.columns:
                if "cuenta" in col.lower():
                    col_cuenta = col
                    break

            if not col_cuenta:
                raise ValueError("❌ No se encontró columna con 'cuenta' en el TXT.")

            filtrado = chunk[chunk[col_cuenta].astype(str).isin(cuentas_set)]
            lista_chunks.append(filtrado)

            procesadas += len(chunk)
            total_filtradas += len(filtrado)
            elapsed = time.time() - inicio
            faltan = total_lineas - procesadas
            if procesadas > 0:
                t_rest = (elapsed / procesadas) * faltan / 60
                print(f"⏳ {procesadas:,}/{total_lineas:,} filas procesadas - {total_filtradas:,} entregadas - falta aprox {t_rest:.1f} min")

        # --- Combinar todo y guardar en Excel ---
        if lista_chunks:
            df_final = pd.concat(lista_chunks, ignore_index=True)

            fecha_actual = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            nombre_salida = f"FULLSTACK_CAC_TELEFONICA_{fecha_actual}.xlsx"
            ruta_salida = os.path.join(carpeta_salida, nombre_salida)

            df_final.to_excel(ruta_salida, index=False, engine="openpyxl")
            print(f"✅ Archivo Excel guardado en: {ruta_salida}")
            print(f"🏁 Terminado en {(time.time()-inicio)/60:.2f} min. Total filas entregadas: {total_filtradas:,}\n")
        else:
            print("⚠️ No se encontraron coincidencias con las cuentas en este archivo.\n")
            
            
            
            