# Panel de Facturas CARNICES

**Sistema de facturación electrónica automatizada** para Costa Rica, integrado con los comprobantes XML oficiales de Hacienda.

## Qué hace

Automatiza todo el ciclo de una factura electrónica de Hacienda: detecta el comprobante validado (por correo o carpeta local), extrae los datos del XML oficial, genera un PDF con diseño propio de marca, y opcionalmente lo envía al cliente — todo sin intervención manual.

## Problema que resuelve

Hacienda entrega los comprobantes como XML crudo, ilegible para un cliente. Este sistema los convierte en documentos profesionales listos para enviar, y elimina el trabajo repetitivo de armar cada factura a mano.

## Funcionalidades clave

- Parseo del esquema XML v4.4 de comprobantes electrónicos de Hacienda
- Generación de PDF con plantilla HTML/CSS propia (logo, marca de agua, formato de moneda local)
- Detección automática de nuevas facturas — por carpeta vigilada (`watchdog`) y por correo (IMAP, filtrando notificaciones de Hacienda)
- Envío automático del PDF al cliente por SMTP
- Deduplicación inteligente (no repite trabajo si la factura ya existe, sin importar la fuente)
- Interfaz de escritorio (`customtkinter` + `PyMuPDF`) con vista previa de PDF integrada
- Empaquetado como `.exe` standalone con PyInstaller — no requiere Python instalado

## Stack

Python · HTML/CSS · wkhtmltopdf · customtkinter · PyMuPDF · watchdog · IMAP/SMTP · PyInstaller

## Estructura

```
generar_facturas.py                        → motor: XML → HTML → PDF
vigilar_facturas.py                        → vigilante de carpeta
vigilar_correo.py                          → vigilante de correo (Hacienda)
enviar_correo.py                           → envío del PDF por correo
panel_facturas.py                          → interfaz de escritorio
leer_factura.py                            → utilidad de lectura de XML
PLANTILLA PERSONALIZADOS/plantilla.html    → diseño de la factura
```

## Configuración

Copia `config_correo.example.json` a `config_correo.json` y completa tus propios datos de correo (no se sube al repo).

---

> Nota: este repositorio contiene únicamente el código fuente. Las facturas, XML de Hacienda y datos de clientes procesados por el sistema en producción no se incluyen ni se versionan aquí.
