import os
import pandas as pd
from datetime import datetime



# === CONFIGURACIÓN ===
# 👉 Cambia esta ruta al archivo de entrada que desees limpiar
RUTA_ENTRADA = r"C:\Users\cadeavila\Downloads\unificado_20251120_121028.xlsx"
# 👉 Carpeta de salida (ya existe o se crea)
CARPETA_SALIDA = r"C:\Users\cadeavila\Desktop"
os.makedirs(CARPETA_SALIDA, exist_ok=True)

# === Columnas a limpiar ===
COLUMNAS_TELEFONOS = [
    "NUM_CELULAR", "TELEFONO", "TEL_1", "TEL_2", "TEL_3",
    "TELEFONO4", "TELEFONO5", "CELULAR1", "CELULAR2",
    "CELULAR3", "CELULAR4", "CELULAR5", "CELULAR11"
]

def limpiar_numero(valor):
    """Deja solo dígitos, quita ceros a la izquierda.
       Devuelve vacío si no es un celular válido de 10 dígitos que empiece en 3."""
    if pd.isna(valor):
        return ""
    valor = "".join(ch for ch in str(valor) if ch.isdigit()).lstrip("0")
    return valor if len(valor) == 10 and valor.startswith("3") else ""

def leer_archivo(ruta):
    """Detecta extensión y lee en DataFrame"""
    ext = os.path.splitext(ruta)[1].lower()
    if ext in [".xlsx", ".xls"]:
        return pd.read_excel(ruta, dtype=str, engine="openpyxl")
    elif ext == ".csv":
        # Detectar separador rápido
        with open(ruta, "r", encoding="latin-1") as f:
            primera = f.readline()
        sep = "|" if "|" in primera else ";"
        return pd.read_csv(ruta, dtype=str, sep=sep, engine="python")
    else:
        raise ValueError(f"Extensión no soportada: {ext}")

def main():
    print(f"📂 Leyendo archivo: {RUTA_ENTRADA}")
    df = leer_archivo(RUTA_ENTRADA).fillna("")

    # Limpiar solo las columnas que existan
    for col in COLUMNAS_TELEFONOS:
        if col in df.columns:
            df[col] = df[col].apply(limpiar_numero)

    # Guardar con fecha/hora
    nombre = os.path.splitext(os.path.basename(RUTA_ENTRADA))[0]
    fecha_hora = datetime.now().strftime("%Y%m%d_%H%M")
    salida = os.path.join(CARPETA_SALIDA, f"{nombre}_limpio_{fecha_hora}.xlsx")
    df.to_excel(salida, index=False, engine="openpyxl")

    print(f"✅ Archivo limpio guardado en:\n{salida}")
    print(f"📊 Dimensiones finales: {df.shape}")

if __name__ == "__main__":
    main()









