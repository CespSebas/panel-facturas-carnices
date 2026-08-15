import xml.etree.ElementTree as ET

ruta_xml = r"XML\Factura electrónica enviada.xml"

tree = ET.parse(ruta_xml)
root = tree.getroot()

ns = {'fe': 'https://cdn.comprobanteselectronicos.go.cr/xml-schemas/v4.4/facturaElectronica'}

cliente = root.find(".//fe:Receptor/fe:Nombre",ns).text
clave = root.find(".//fe:Clave",ns).text
fecha = root.find(".//fe:FechaEmision",ns).text
total = root.find(".//fe:ResumenFactura/fe:TotalComprobante",ns).text

lineas_html = ""

for linea in root.findall(".//fe:LineaDetalle",ns):

    producto = linea.find("fe:Detalle",ns).text
    cantidad = linea.find("fe:Cantidad",ns).text
    precio = linea.find("fe:PrecioUnitario",ns).text
    monto = linea.find("fe:MontoTotal",ns).text

    lineas_html += f"""
<tr>
<td>{producto}</td>
<td>{cantidad}</td>
<td>{precio}</td>
<td>{monto}</td>
</tr>
"""

with open("PLANTILLA PERSONALIZADOS/plantilla.html", encoding="utf8") as f:
    html = f.read()

html = html.replace("{{cliente}}",cliente)
html = html.replace("{{clave}}",clave)
html = html.replace("{{fecha}}",fecha)
html = html.replace("{{total}}",total)
html = html.replace("{{lineas}}",lineas_html)

with open("HTML/factura.html","w",encoding="utf8") as f:
    f.write(html)

print("Factura HTML generada")