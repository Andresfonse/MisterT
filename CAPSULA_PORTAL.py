import os
import threading
import webview
from flask import Flask, send_from_directory, abort

# --- Configuración ---
UNC_PATH = r"\\172.16.11.212\sig\4. Base de datos\2025\9. septiembre\TELEFONICA\COCO.html"

# BASE_DIR será la carpeta donde esté el exe en tiempo de ejecución (útil para --onefile)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Si se ejecuta como --onefile (PyInstaller), los datos adicionales suelen extraerse a
# un path temporal disponible en sys._MEIPASS. Comprobamos y lo usamos como fallback.
import sys
if getattr(sys, "frozen", False):
    # cuando está empacado con --onefile, los datos añadidos se extraen a _MEIPASS
    MEI_PATH = getattr(sys, "_MEIPASS", BASE_DIR)
else:
    MEI_PATH = BASE_DIR

# Carpeta base donde buscaremos COCO.html cuando esté empacado (fallback)
FALLBACK_DIR = MEI_PATH

app = Flask(__name__, static_folder=FALLBACK_DIR)

@app.route('/')
def home():
    # 1) Intentar servir desde la ruta UNC si existe y es accesible
    if os.path.exists(UNC_PATH):
        folder = os.path.dirname(UNC_PATH)
        filename = os.path.basename(UNC_PATH)
        try:
            return send_from_directory(folder, filename)
        except Exception:
            # si por alguna razón send_from_directory falla, seguimos al fallback
            pass

    # 2) Fallback: servir COCO.html que se encuentre en el mismo directorio del exe
    fallback_file = os.path.join(FALLBACK_DIR, 'COCO.html')
    if os.path.exists(fallback_file):
        return send_from_directory(FALLBACK_DIR, 'COCO.html')

    # 3) Si no se encontró ninguna copia, devolver 404 con mensaje claro
    abort(404, description="COCO.html no encontrado en la red ni en el ejecutable.")

def start_flask():
    # binding a localhost para que webview lo consuma
    app.run(host='127.0.0.1', port=5000, debug=False)

if __name__ == '__main__':
    # arrancar servidor Flask en hilo y luego abrir la ventana embebida
    threading.Thread(target=start_flask, daemon=True).start()
    webview.create_window('Portal BI Protegido', 'http://127.0.0.1:5000', width=1200, height=800)
    webview.start(debug=False)
