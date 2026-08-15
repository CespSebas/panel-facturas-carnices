# Envío de facturas por correo. Credenciales en config_correo.json
# (no se sube a git, ver .gitignore). Si no existe, se crea vacío.

import os
import sys
import json
import smtplib
from email.message import EmailMessage

import generar_facturas as gf

RUTA_CONFIG = os.path.join(gf.ruta_base, "config_correo.json")

CONFIG_PLANTILLA = {
    "remitente": "sc163876@gmail.com",
    "password_app": "",
    "servidor_smtp": "smtp.gmail.com",
    "puerto": 587,
    "nombre_remitente": "CARNICES",
    # --- Para leer el correo (vigilar_correo.py) ---
    "servidor_imap": "imap.gmail.com",
    "puerto_imap": 993,
    # Filtro de remitente para vigilar_correo.py. Hacienda manda esta
    # notificación con cada factura validada, sin importar qué plataforma
    # se usó para facturar (TicoFacturas u otra) — por eso es el default.
    "remitente_tico_facturas": "hacienda.go.cr",
}


class ConfigCorreoIncompleta(Exception):
    pass


def cargar_config():
    if not os.path.exists(RUTA_CONFIG):
        with open(RUTA_CONFIG, "w", encoding="utf8") as f:
            json.dump(CONFIG_PLANTILLA, f, indent=2, ensure_ascii=False)
        raise ConfigCorreoIncompleta(
            f"Se creó {RUTA_CONFIG} — completá 'password_app' con una "
            "contraseña de aplicación de Gmail y volvé a intentar."
        )

    with open(RUTA_CONFIG, encoding="utf8") as f:
        config = json.load(f)

    # Si el archivo es de una versión anterior, se completan las claves
    # nuevas que falten (sin pisar lo que el usuario ya configuró).
    faltantes = {k: v for k, v in CONFIG_PLANTILLA.items() if k not in config}
    if faltantes:
        config.update(faltantes)
        with open(RUTA_CONFIG, "w", encoding="utf8") as f:
            json.dump(config, f, indent=2, ensure_ascii=False)

    if not config.get("password_app"):
        raise ConfigCorreoIncompleta(
            f"Falta la contraseña de aplicación en {RUTA_CONFIG}."
        )

    return config


def enviar_pdf_por_correo(destinatario, asunto, cuerpo, ruta_pdf=None, config=None):
    """Envía un correo (con PDF adjunto opcional) usando SMTP + STARTTLS."""
    config = config or cargar_config()

    msg = EmailMessage()
    msg["Subject"] = asunto
    msg["From"] = f'{config.get("nombre_remitente", "CARNICES")} <{config["remitente"]}>'
    msg["To"] = destinatario
    msg.set_content(cuerpo)

    if ruta_pdf and os.path.exists(ruta_pdf):
        with open(ruta_pdf, "rb") as f:
            datos_pdf = f.read()
        msg.add_attachment(
            datos_pdf,
            maintype="application",
            subtype="pdf",
            filename=os.path.basename(ruta_pdf),
        )

    with smtplib.SMTP(config["servidor_smtp"], config["puerto"]) as servidor:
        servidor.starttls()
        servidor.login(config["remitente"], config["password_app"])
        servidor.send_message(msg)


def enviar_factura(factura, config=None):
    """factura: uno de los dicts que devuelve generar_facturas.listar_facturas()."""
    if not factura.get("generada"):
        raise ValueError("Esta factura todavía no tiene PDF generado.")

    destinatario = factura.get("receptor_correo")
    if not destinatario:
        raise ValueError("La factura no tiene correo de receptor en el XML.")

    asunto = f"Factura Electrónica No. {factura['consecutivo']} - CARNICES"
    cuerpo = (
        f"Estimado(a) {factura['cliente']},\n\n"
        f"Adjuntamos la factura electrónica No. {factura['consecutivo']} "
        f"por un monto de ₡{factura['total']}.\n\n"
        "Gracias por confiar en CARNICES.\n"
    )

    enviar_pdf_por_correo(destinatario, asunto, cuerpo, factura["ruta_pdf"], config=config)


if __name__ == "__main__":
    print("Este módulo se usa importado. Para una prueba, correr probar_correo.py")
