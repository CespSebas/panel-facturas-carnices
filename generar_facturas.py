import os
import sys
import io
import xml.etree.ElementTree as ET
import subprocess
from datetime import datetime
import re
import base64


class _NullWriter(io.TextIOBase):
    """Sustituto de stdout/stderr cuando no existen (build .exe sin consola)."""
    def write(self, s):
        return len(s)
    def flush(self):
        pass
    def reconfigure(self, *args, **kwargs):
        pass


# En un .exe empacado con --windowed no hay consola: sys.stdout/stderr son None.
if sys.stdout is None:
    sys.stdout = _NullWriter()
else:
    sys.stdout.reconfigure(encoding="utf-8")

if sys.stderr is None:
    sys.stderr = _NullWriter()
else:
    sys.stderr.reconfigure(encoding="utf-8")

# ================= CONFIG =================
# Cuando corre empacado como .exe (PyInstaller), __file__ apunta a la carpeta
# temporal donde se descomprime el programa, no a donde vive el .exe real.
# Por eso la carpeta base se calcula distinto según el caso.
if getattr(sys, "frozen", False):
    ruta_base = os.path.dirname(sys.executable)
else:
    ruta_base = os.path.dirname(os.path.abspath(__file__))

carpeta_xml = os.path.join(ruta_base, "XML")
carpeta_pdf = os.path.join(ruta_base, "PDF")
ruta_wkhtml = r"C:\Program Files\wkhtmltopdf\bin\wkhtmltopdf.exe"
ruta_plantilla = os.path.join(ruta_base, "PLANTILLA PERSONALIZADOS", "plantilla.html")
ruta_imagen_marca_agua = os.path.join(ruta_base, "PLANTILLA PERSONALIZADOS", "carnicesLogoWatermark.png")

ns = {
    'fe': 'https://cdn.comprobanteselectronicos.go.cr/xml-schemas/v4.4/facturaElectronica'
}

# ================= HELPERS =================

def imagen_a_base64(ruta):
    try:
        with open(ruta, "rb") as img:
            return base64.b64encode(img.read()).decode("utf-8")
    except Exception as e:
        print("⚠ Error cargando imagen:", e)
        return ""

def formatear_monto(monto):
    try:
        return f"{float(monto):,.2f}"
    except:
        return "0.00"

def obtener_texto(elemento, ruta, default=""):
    encontrado = elemento.find(ruta, ns)
    return encontrado.text.strip() if encontrado is not None and encontrado.text else default

def limpiar_texto(texto):
    if not texto:
        return ""
    return re.sub(r'\s+', ' ', texto).strip()

def limpiar_nombre_archivo(nombre):
    nombre = re.sub(r'[<>:"/\\|?*]', '', nombre)
    nombre = re.sub(r'\s+', '_', nombre)
    return nombre[:120]

# ================= EXTRACCIÓN =================

def extraer_datos(root):
    datos = {}

    datos['clave'] = obtener_texto(root, ".//fe:Clave")
    datos['numero_consecutivo'] = obtener_texto(root, ".//fe:NumeroConsecutivo")
    datos['fecha_emision'] = obtener_texto(root, ".//fe:FechaEmision")

    emisor = root.find(".//fe:Emisor", ns)
    if emisor is not None:
        datos['emisor_nombre'] = limpiar_texto(obtener_texto(emisor, "fe:Nombre"))
        datos['emisor_comercial'] = limpiar_texto(obtener_texto(emisor, "fe:NombreComercial"))
        datos['emisor_id'] = f"{obtener_texto(emisor, 'fe:Identificacion/fe:Tipo')}-{obtener_texto(emisor, 'fe:Identificacion/fe:Numero')}"
        datos['emisor_correo'] = obtener_texto(emisor, "fe:CorreoElectronico")
        datos['emisor_direccion'] = limpiar_texto(obtener_texto(emisor, "fe:Ubicacion/fe:OtrasSenas"))

    receptor = root.find(".//fe:Receptor", ns)
    if receptor is not None:
        datos['receptor_nombre'] = limpiar_texto(obtener_texto(receptor, "fe:Nombre"))
        datos['receptor_id'] = f"{obtener_texto(receptor, 'fe:Identificacion/fe:Tipo')}-{obtener_texto(receptor, 'fe:Identificacion/fe:Numero')}"
        datos['receptor_correo'] = obtener_texto(receptor, "fe:CorreoElectronico")
        datos['receptor_direccion'] = limpiar_texto(obtener_texto(receptor, "fe:Ubicacion/fe:OtrasSenas"))

    resumen = root.find(".//fe:ResumenFactura", ns)
    if resumen is not None:
        datos['total_gravado'] = formatear_monto(obtener_texto(resumen, "fe:TotalGravado", "0"))
        datos['total_exento'] = formatear_monto(obtener_texto(resumen, "fe:TotalExento", "0"))
        datos['total_impuesto'] = formatear_monto(obtener_texto(resumen, "fe:TotalImpuesto", "0"))
        datos['total_comprobante'] = formatear_monto(obtener_texto(resumen, "fe:TotalComprobante", "0"))

    datos['otro_texto'] = obtener_texto(root, ".//fe:Otros/fe:OtroTexto")

    return datos

# ================= LÍNEAS =================

def generar_lineas(root):
    html = ""

    for linea in root.findall(".//fe:LineaDetalle", ns):

        descripcion = limpiar_texto(obtener_texto(linea, "fe:Detalle"))
        cantidad = obtener_texto(linea, "fe:Cantidad")
        precio = formatear_monto(obtener_texto(linea, "fe:PrecioUnitario"))
        subtotal = formatear_monto(obtener_texto(linea, "fe:SubTotal"))

        impuesto = obtener_texto(linea, "fe:Impuesto/fe:Monto") or obtener_texto(linea, "fe:ImpuestoNeto")
        impuesto = formatear_monto(impuesto)

        total = formatear_monto(obtener_texto(linea, "fe:MontoTotalLinea"))

        html += f"""
        <tr>
            <td>{descripcion}</td>
            <td class="num">{cantidad}</td>
            <td class="num">{precio}</td>
            <td class="num">{subtotal}</td>
            <td class="num">{impuesto}</td>
            <td class="num">{total}</td>
        </tr>
        """

    return html if html else "<tr><td colspan='6'>Sin productos</td></tr>"

# ================= NOMBRE =================

def generar_nombre(datos):

    fecha = datos.get('fecha_emision', '')
    if 'T' in fecha:
        fecha = fecha.split('T')[0].replace('-', '')

    consecutivo = datos.get('numero_consecutivo', '')[-8:]

    receptor = datos.get('receptor_nombre', '')[:20]
    receptor_cedula = datos.get('receptor_id', '').split('-')[-1]

    total = datos.get('total_comprobante', '').replace(',', '').replace('.', '')

    # Código de seguridad: últimos 8 dígitos de la clave (únicos por comprobante)
    cod_seguridad = datos.get('clave', '')[-8:]

    nombre = f"FACTURA_{consecutivo}_{receptor}_{receptor_cedula}_{fecha}_CRC{total}_{cod_seguridad}"

    return limpiar_nombre_archivo(nombre)

# ================= RUTAS DE SALIDA =================

def calcular_ruta_salida(datos):
    fecha = datos.get('fecha_emision', '')
    try:
        fecha_obj = datetime.fromisoformat(fecha.split('.')[0])
    except:
        fecha_obj = datetime.now()

    destino = os.path.join(carpeta_pdf, str(fecha_obj.year), str(fecha_obj.month).zfill(2))
    os.makedirs(destino, exist_ok=True)

    nombre = generar_nombre(datos)

    ruta_html = os.path.abspath(os.path.join(destino, f"{nombre}.html"))
    ruta_pdf = os.path.abspath(os.path.join(destino, f"{nombre}.pdf"))

    return nombre, ruta_html, ruta_pdf


def leer_datos_xml(archivo_xml):
    ruta_xml = os.path.join(carpeta_xml, archivo_xml)
    tree = ET.parse(ruta_xml)
    root = tree.getroot()
    return root, extraer_datos(root)


def listar_facturas():
    """Devuelve un resumen de cada factura: datos + si ya tiene PDF generado.

    Puede haber más de un XML representando la misma factura (el mismo
    comprobante bajado dos veces, una vez a mano y otra por el vigilante
    de correo, etc.) — se deduplica por 'nombre', que es el identificador
    único real (consecutivo + cédula + clave), no por nombre de archivo.
    """
    vistos = {}
    con_error = []
    os.makedirs(carpeta_xml, exist_ok=True)
    archivos = [f for f in os.listdir(carpeta_xml) if f.endswith(".xml")]

    for archivo in archivos:
        try:
            _, datos = leer_datos_xml(archivo)
        except Exception as e:
            con_error.append({
                "archivo_xml": archivo,
                "error": str(e),
            })
            continue

        nombre, ruta_html, ruta_pdf = calcular_ruta_salida(datos)

        if nombre in vistos:
            continue

        vistos[nombre] = {
            "archivo_xml": archivo,
            "consecutivo": datos.get("numero_consecutivo", ""),
            "cliente": datos.get("receptor_nombre", ""),
            "cedula": datos.get("receptor_id", ""),
            "receptor_correo": datos.get("receptor_correo", ""),
            "fecha": datos.get("fecha_emision", ""),
            "total": datos.get("total_comprobante", ""),
            "nombre": nombre,
            "ruta_pdf": ruta_pdf,
            "generada": os.path.exists(ruta_pdf),
        }

    return list(vistos.values()) + con_error

# ================= PROCESO =================

def procesar_factura(archivo_xml, plantilla):

    print(f"\n▶ {archivo_xml}")

    try:
        root, datos = leer_datos_xml(archivo_xml)
    except Exception as e:
        print("❌ Error XML:", e)
        return

    nombre, ruta_html, ruta_pdf = calcular_ruta_salida(datos)

    if os.path.exists(ruta_pdf):
        print(f"⏭ Ya generada, se omite: {nombre}.pdf")
        return

    html = plantilla

    for k, v in datos.items():
        html = html.replace(f"{{{{{k}}}}}", str(v))

    html = html.replace("{{lineas_productos}}", generar_lineas(root))

    # BASE64 LOGO (marca de agua)
    logo_base64 = imagen_a_base64(ruta_imagen_marca_agua)
    html = html.replace(
        "carnicesLogoWatermark.png",
        f"data:image/png;base64,{logo_base64}"
    )

    with open(ruta_html, "w", encoding="utf8") as f:
        f.write(html)

    print("✅ HTML listo")

    if os.path.exists(ruta_wkhtml):
        try:
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            subprocess.run(
                [
                    ruta_wkhtml,
                    "--enable-local-file-access",
                    "--images",
                    "--dpi", "300",
                    ruta_html,
                    ruta_pdf
                ],
                capture_output=True,
                creationflags=flags,
            )
            print("✅ PDF listo")
        except Exception as e:
            print("❌ Error PDF:", e)

# ================= MAIN =================

def main():

    print("=== GENERADOR FACTURAS PRO ===")

    os.makedirs(carpeta_xml, exist_ok=True)

    with open(ruta_plantilla, encoding="utf8") as f:
        plantilla = f.read()

    archivos = [f for f in os.listdir(carpeta_xml) if f.endswith(".xml")]

    for archivo in archivos:
        procesar_factura(archivo, plantilla)

    print("\n✅ TODO TERMINADO")

if __name__ == "__main__":
    main()