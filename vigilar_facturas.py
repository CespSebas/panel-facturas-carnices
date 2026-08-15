import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import generar_facturas as gf

from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler

# generar_facturas ya deja sys.stdout/stderr en un estado seguro (ver ahí el porqué)

CARPETA_XML = gf.carpeta_xml


def cargar_plantilla():
    with open(gf.ruta_plantilla, encoding="utf8") as f:
        return f.read()


def esperar_archivo_estable(ruta, intentos=10, espera=0.5):
    """Espera a que el archivo termine de copiarse (tamaño ya no cambia)."""
    ultimo_tamano = -1
    for _ in range(intentos):
        try:
            tamano = os.path.getsize(ruta)
        except OSError:
            return False
        if tamano == ultimo_tamano and tamano > 0:
            return True
        ultimo_tamano = tamano
        time.sleep(espera)
    return os.path.exists(ruta)


class ManejadorXML(FileSystemEventHandler):

    def __init__(self, plantilla, on_procesada=None):
        self.plantilla = plantilla
        self.on_procesada = on_procesada

    def _procesar(self, ruta):
        if not ruta.lower().endswith(".xml"):
            return

        nombre_archivo = os.path.basename(ruta)

        if not esperar_archivo_estable(ruta):
            print(f"⚠ No se pudo leer (archivo inestable): {nombre_archivo}")
            return

        print(f"\n📄 Nuevo XML detectado: {nombre_archivo}")
        try:
            gf.procesar_factura(nombre_archivo, self.plantilla)
        except Exception as e:
            print(f"❌ Error procesando {nombre_archivo}: {e}")
        finally:
            if self.on_procesada:
                self.on_procesada(nombre_archivo)

    def on_created(self, event):
        if not event.is_directory:
            self._procesar(event.src_path)

    def on_moved(self, event):
        if not event.is_directory:
            self._procesar(event.dest_path)


def iniciar_vigilancia(plantilla, on_procesada=None):
    """Arranca el observer en un hilo propio y lo devuelve para poder detenerlo."""
    os.makedirs(CARPETA_XML, exist_ok=True)
    handler = ManejadorXML(plantilla, on_procesada)
    observer = Observer()
    observer.schedule(handler, CARPETA_XML, recursive=False)
    observer.start()
    return observer


def detener_vigilancia(observer):
    if observer is None:
        return
    observer.stop()
    observer.join()


def main():
    print("=== VIGILANTE DE FACTURAS ===")
    print(f"Carpeta observada: {CARPETA_XML}")

    plantilla = cargar_plantilla()

    print("\nRevisando XML pendientes...")
    gf.main()

    observer = iniciar_vigilancia(plantilla)

    print("\n👀 Vigilando carpeta XML. Deja esta ventana abierta.")
    print("   Presiona Ctrl+C para detener.\n")

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n🛑 Vigilante detenido.")
    detener_vigilancia(observer)


if __name__ == "__main__":
    main()
