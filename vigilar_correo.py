# Revisa la bandeja buscando el correo de Hacienda ("Comprobante electrónico
# emitido") y le saca el XML de la factura para procesarlo solo.
# Ojo: ese correo trae también RespuestaFacturaElectronica.xml (la
# aceptación, no la factura) y un PDF de Hacienda, por eso se valida el
# contenido antes de guardar cualquier adjunto .xml.

import os
import re
import json
import time
import email
import imaplib
import threading
import xml.etree.ElementTree as ET
from email.header import decode_header

import generar_facturas as gf

RUTA_PROCESADOS = os.path.join(gf.ruta_base, "correo_procesados.json")


def _decodificar(valor):
    partes = decode_header(valor or "")
    resultado = ""
    for texto, codificacion in partes:
        if isinstance(texto, bytes):
            resultado += texto.decode(codificacion or "utf-8", errors="ignore")
        else:
            resultado += texto
    return resultado


def _nombre_archivo_seguro(nombre, id_correo):
    nombre = re.sub(r'[<>:"/\\|?*]', '', nombre or "adjunto.xml")
    base, ext = os.path.splitext(nombre)
    return f"{base}_{id_correo}{ext or '.xml'}"


def _es_factura_electronica(contenido_xml):
    """Valida que el adjunto sea realmente un nodo FacturaElectronica y no,
    por ejemplo, la respuesta/aceptación de Hacienda (mismo correo, mismo
    .xml, pero es otro documento)."""
    try:
        root = ET.fromstring(contenido_xml)
    except ET.ParseError:
        return False
    return root.tag.endswith("}FacturaElectronica") or root.tag == "FacturaElectronica"


def _cargar_procesados():
    if not os.path.exists(RUTA_PROCESADOS):
        return set()
    try:
        with open(RUTA_PROCESADOS, encoding="utf8") as f:
            return set(json.load(f))
    except (json.JSONDecodeError, OSError):
        return set()


def _guardar_procesados(procesados):
    with open(RUTA_PROCESADOS, "w", encoding="utf8") as f:
        json.dump(sorted(procesados), f, indent=2)


def revisar_correo_nuevo(config, on_xml_guardado=None):
    """Busca correos de Hacienda con la factura adjunta y los guarda en
    carpeta_xml. No depende de si el correo está leído o no en Gmail —
    lleva su propio registro (correo_procesados.json) por Message-ID,
    porque cualquier cosa (vos revisando el correo, el celular) puede
    marcarlo como leído antes de que este vigilante pase a verlo.
    Devuelve la cantidad de archivos nuevos guardados."""
    filtro_remitente = (config.get("remitente_tico_facturas") or "hacienda.go.cr").strip()
    procesados = _cargar_procesados()
    guardados = 0

    with imaplib.IMAP4_SSL(config["servidor_imap"], config["puerto_imap"]) as imap:
        imap.login(config["remitente"], config["password_app"])
        imap.select("INBOX")

        criterio = f'(FROM "{filtro_remitente}")' if filtro_remitente else "ALL"

        estado, datos = imap.search(None, criterio)
        if estado != "OK":
            return guardados

        for id_correo in datos[0].split():
            # Primero solo el Message-ID (liviano) para saber si ya se vio.
            estado, msg_data = imap.fetch(id_correo, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
            if estado != "OK" or not msg_data or not msg_data[0]:
                continue

            message_id = email.message_from_bytes(msg_data[0][1]).get("Message-ID", "").strip()
            if not message_id or message_id in procesados:
                continue

            estado, msg_data = imap.fetch(id_correo, "(RFC822)")
            if estado != "OK":
                continue

            mensaje = email.message_from_bytes(msg_data[0][1])
            hubo_adjunto_xml = False

            for parte in mensaje.walk():
                nombre_adjunto = parte.get_filename()
                if not nombre_adjunto:
                    continue

                nombre_adjunto = _decodificar(nombre_adjunto)
                if not nombre_adjunto.lower().endswith(".xml"):
                    continue

                contenido = parte.get_payload(decode=True)
                if not contenido:
                    continue

                if not _es_factura_electronica(contenido):
                    # Es el otro .xml del correo de Hacienda (la respuesta/
                    # aceptación), no la factura. Se ignora.
                    continue

                os.makedirs(gf.carpeta_xml, exist_ok=True)
                nombre_final = _nombre_archivo_seguro(nombre_adjunto, id_correo.decode())
                ruta_destino = os.path.join(gf.carpeta_xml, nombre_final)

                with open(ruta_destino, "wb") as f:
                    f.write(contenido)

                guardados += 1
                hubo_adjunto_xml = True
                print(f"📧 XML recibido por correo: {nombre_final}")

                if on_xml_guardado:
                    on_xml_guardado(nombre_final)

            # Se marca como procesado (y como leído en Gmail, de paso) solo
            # si de verdad se sacó el adjunto, para reintentar si algo falla.
            if hubo_adjunto_xml:
                procesados.add(message_id)
                imap.store(id_correo, "+FLAGS", "\\Seen")

    _guardar_procesados(procesados)
    return guardados


class VigilanteCorreo:
    """Hilo en segundo plano que revisa el correo cada `intervalo` segundos."""

    def __init__(self, config, plantilla, intervalo=90, on_procesada=None):
        self.config = config
        self.plantilla = plantilla
        self.intervalo = intervalo
        self.on_procesada = on_procesada
        self._detener = threading.Event()
        self._hilo = threading.Thread(target=self._loop, daemon=True)

    def iniciar(self):
        self._hilo.start()

    def detener(self):
        self._detener.set()
        self._hilo.join(timeout=5)

    def _procesar_nuevo(self, nombre_archivo):
        try:
            gf.procesar_factura(nombre_archivo, self.plantilla)
        except Exception as e:
            print(f"❌ Error procesando {nombre_archivo}: {e}")
        finally:
            if self.on_procesada:
                self.on_procesada(nombre_archivo)

    def _loop(self):
        while not self._detener.is_set():
            try:
                revisar_correo_nuevo(self.config, on_xml_guardado=self._procesar_nuevo)
            except Exception as e:
                print(f"❌ Error revisando correo: {e}")

            self._detener.wait(self.intervalo)


def iniciar_vigilancia_correo(config, plantilla, intervalo=90, on_procesada=None):
    vigilante = VigilanteCorreo(config, plantilla, intervalo, on_procesada)
    vigilante.iniciar()
    return vigilante


def detener_vigilancia_correo(vigilante):
    if vigilante is not None:
        vigilante.detener()


if __name__ == "__main__":
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import enviar_correo as ec
    import vigilar_facturas as vf

    config = ec.cargar_config()
    plantilla = vf.cargar_plantilla()
    print("Revisando correo una vez...")
    n = revisar_correo_nuevo(config)
    print(f"{n} XML nuevos encontrados y guardados.")
