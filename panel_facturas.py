# Panel de Facturas CARNICES: interfaz de escritorio para generar, vigilar
# y previsualizar las facturas. El motor real vive en generar_facturas.py /
# vigilar_facturas.py / vigilar_correo.py, esto solo los orquesta.

import os
import sys
import io
import queue
import threading
import subprocess

if not getattr(sys, "frozen", False):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import customtkinter as ctk
from tkinter import ttk
from PIL import Image
import fitz  # PyMuPDF

import generar_facturas as gf
import vigilar_facturas as vf
import enviar_correo as ec
import vigilar_correo as vc

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")

COLOR_OK = "#2fa84f"
COLOR_PENDIENTE = "#c9862b"


class PanelFacturas(ctk.CTk):

    def __init__(self):
        super().__init__()

        self.title("Panel de Facturas — CARNICES")
        self.geometry("1300x780")
        self.minsize(1000, 620)

        self.log_queue = queue.Queue()
        self.observer = None
        self.vigilante_correo = None
        self.plantilla = None

        self.facturas = []
        self.factura_actual = None
        self.pdf_doc = None
        self.pdf_pagina = 0
        self.pdf_zoom = 1.6

        self._construir_layout()

        # A partir de acá, todo print() de generar_facturas.py / vigilar_facturas.py
        # (venga del botón "Generar" o del vigilante en segundo plano) cae en este log.
        sys.stdout = self._EscritorLog(self._log)
        sys.stderr = self._EscritorLog(self._log)

        self._cargar_plantilla()
        self.after(150, self._drenar_log)
        self.actualizar_lista()

        self.protocol("WM_DELETE_WINDOW", self._al_cerrar)

    # ---------------------------------------------------------- LAYOUT ----

    def _construir_layout(self):
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._construir_panel_izquierdo()
        self._construir_panel_derecho()

    def _construir_panel_izquierdo(self):
        panel = ctk.CTkFrame(self, width=460, corner_radius=0)
        panel.grid(row=0, column=0, sticky="nsew")
        panel.grid_propagate(False)
        panel.grid_rowconfigure(2, weight=1)
        panel.grid_columnconfigure(0, weight=1)

        titulo = ctk.CTkLabel(
            panel, text="CARNICES · Facturas",
            font=ctk.CTkFont(size=18, weight="bold")
        )
        titulo.grid(row=0, column=0, padx=16, pady=(16, 8), sticky="w")

        botones = ctk.CTkFrame(panel, fg_color="transparent")
        botones.grid(row=1, column=0, padx=12, pady=(0, 8), sticky="ew")
        botones.grid_columnconfigure((0, 1), weight=1)

        self.btn_generar = ctk.CTkButton(
            botones, text="Generar pendientes", command=self.generar_pendientes
        )
        self.btn_generar.grid(row=0, column=0, padx=4, pady=4, sticky="ew")

        self.btn_vigilar = ctk.CTkButton(
            botones, text="Vigilar carpeta", command=self.alternar_vigilancia
        )
        self.btn_vigilar.grid(row=0, column=1, padx=4, pady=4, sticky="ew")

        self.btn_vigilar_correo = ctk.CTkButton(
            botones, text="Vigilar correo", command=self.alternar_vigilancia_correo
        )
        self.btn_vigilar_correo.grid(row=1, column=0, padx=4, pady=4, sticky="ew")

        self.btn_actualizar = ctk.CTkButton(
            botones, text="Actualizar lista", command=self.actualizar_lista
        )
        self.btn_actualizar.grid(row=1, column=1, padx=4, pady=4, sticky="ew")

        self.btn_abrir_carpeta = ctk.CTkButton(
            botones, text="Abrir carpeta PDF", command=self.abrir_carpeta_pdf
        )
        self.btn_abrir_carpeta.grid(row=2, column=0, columnspan=2, padx=4, pady=4, sticky="ew")

        # --- Tabla de facturas ---
        estilo = ttk.Style()
        estilo.theme_use("default")
        estilo.configure(
            "Facturas.Treeview",
            background="#1f1f1f", fieldbackground="#1f1f1f",
            foreground="#e6e6e6", rowheight=26, borderwidth=0
        )
        estilo.configure(
            "Facturas.Treeview.Heading",
            background="#2b2b2b", foreground="#ffffff", borderwidth=0
        )
        estilo.map("Facturas.Treeview", background=[("selected", "#3a6ea5")])

        columnas = ("consecutivo", "cliente", "fecha", "total", "estado")
        self.tabla = ttk.Treeview(
            panel, columns=columnas, show="headings",
            style="Facturas.Treeview", selectmode="browse"
        )
        self.tabla.heading("consecutivo", text="No.")
        self.tabla.heading("cliente", text="Cliente")
        self.tabla.heading("fecha", text="Fecha")
        self.tabla.heading("total", text="Total ₡")
        self.tabla.heading("estado", text="Estado")

        self.tabla.column("consecutivo", width=60, anchor="center")
        self.tabla.column("cliente", width=170, anchor="w")
        self.tabla.column("fecha", width=80, anchor="center")
        self.tabla.column("total", width=90, anchor="e")
        self.tabla.column("estado", width=70, anchor="center")

        self.tabla.grid(row=2, column=0, padx=12, pady=(4, 8), sticky="nsew")
        self.tabla.bind("<<TreeviewSelect>>", self._al_seleccionar_factura)

        # --- Log ---
        ctk.CTkLabel(panel, text="Registro de actividad", font=ctk.CTkFont(size=12)).grid(
            row=3, column=0, padx=16, pady=(0, 2), sticky="w"
        )
        self.log_text = ctk.CTkTextbox(panel, height=150, font=ctk.CTkFont(size=11))
        self.log_text.grid(row=4, column=0, padx=12, pady=(0, 12), sticky="ew")
        self.log_text.configure(state="disabled")

    def _construir_panel_derecho(self):
        panel = ctk.CTkFrame(self, corner_radius=0, fg_color="#111111")
        panel.grid(row=0, column=1, sticky="nsew")
        panel.grid_rowconfigure(1, weight=1)
        panel.grid_columnconfigure(0, weight=1)

        barra = ctk.CTkFrame(panel, fg_color="transparent")
        barra.grid(row=0, column=0, sticky="ew", padx=16, pady=12)

        self.lbl_titulo_preview = ctk.CTkLabel(
            barra, text="Seleccioná una factura de la lista",
            font=ctk.CTkFont(size=15, weight="bold")
        )
        self.lbl_titulo_preview.pack(side="left")

        self.btn_pagina_prev = ctk.CTkButton(
            barra, text="◀", width=36, command=lambda: self.cambiar_pagina(-1)
        )
        self.btn_pagina_prev.pack(side="right", padx=2)

        self.lbl_pagina = ctk.CTkLabel(barra, text="")
        self.lbl_pagina.pack(side="right", padx=6)

        self.btn_pagina_next = ctk.CTkButton(
            barra, text="▶", width=36, command=lambda: self.cambiar_pagina(1)
        )
        self.btn_pagina_next.pack(side="right", padx=2)

        self.btn_abrir_externo = ctk.CTkButton(
            barra, text="Abrir con visor de Windows", command=self.abrir_pdf_externo
        )
        self.btn_abrir_externo.pack(side="right", padx=12)

        self.btn_enviar_correo = ctk.CTkButton(
            barra, text="Enviar por correo", command=self.enviar_por_correo,
            fg_color="#2d6a4f", hover_color="#1b4332"
        )
        self.btn_enviar_correo.pack(side="right", padx=(0, 4))

        contenedor_preview = ctk.CTkScrollableFrame(panel, fg_color="#0a0a0a")
        contenedor_preview.grid(row=1, column=0, sticky="nsew", padx=16, pady=(0, 16))

        self.lbl_preview = ctk.CTkLabel(contenedor_preview, text="", image=None)
        self.lbl_preview.pack(expand=True, pady=20)

    # ------------------------------------------------------------ LOG -----

    def _log(self, mensaje):
        self.log_queue.put(mensaje)

    def _drenar_log(self):
        hubo_mensajes = False
        while True:
            try:
                mensaje = self.log_queue.get_nowait()
            except queue.Empty:
                break
            self.log_text.configure(state="normal")
            self.log_text.insert("end", mensaje + "\n")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
            hubo_mensajes = True
        self.after(150, self._drenar_log)

    class _EscritorLog(io.TextIOBase):
        def __init__(self, callback):
            self.callback = callback
            self._buffer = ""

        def write(self, texto):
            self._buffer += texto
            while "\n" in self._buffer:
                linea, self._buffer = self._buffer.split("\n", 1)
                if linea.strip():
                    self.callback(linea)
            return len(texto)

        def flush(self):
            pass

    # -------------------------------------------------------- PLANTILLA --

    def _cargar_plantilla(self):
        try:
            self.plantilla = vf.cargar_plantilla()
        except Exception as e:
            self._log(f"❌ No se pudo cargar la plantilla: {e}")

    # --------------------------------------------------------- LISTADO ---

    def actualizar_lista(self):
        try:
            self.facturas = gf.listar_facturas()
        except Exception as e:
            self._log(f"❌ Error listando facturas: {e}")
            self.facturas = []

        # Ordenar por consecutivo, más reciente primero
        self.facturas.sort(key=lambda f: f.get("consecutivo", ""), reverse=True)

        seleccion_anterior = self.factura_actual

        for fila in self.tabla.get_children():
            self.tabla.delete(fila)

        for idx, f in enumerate(self.facturas):
            if "error" in f:
                self.tabla.insert(
                    "", "end", iid=str(idx),
                    values=("?", f["archivo_xml"], "-", "-", "ERROR"),
                    tags=("pendiente",)
                )
                continue

            consecutivo_corto = f["consecutivo"][-4:] if f["consecutivo"] else "?"
            fecha_corta = f["fecha"].split("T")[0] if f["fecha"] else "-"
            estado = "✅ Lista" if f["generada"] else "⏳ Falta"

            self.tabla.insert(
                "", "end", iid=str(idx),
                values=(consecutivo_corto, f["cliente"], fecha_corta, f["total"], estado),
                tags=("generada" if f["generada"] else "pendiente",)
            )

        self.tabla.tag_configure("generada", foreground=COLOR_OK)
        self.tabla.tag_configure("pendiente", foreground=COLOR_PENDIENTE)

        total = len(self.facturas)
        listas = sum(1 for f in self.facturas if f.get("generada"))
        self._log(f"Lista actualizada: {listas}/{total} facturas generadas")

    def _al_seleccionar_factura(self, _event=None):
        seleccion = self.tabla.selection()
        if not seleccion:
            return
        idx = int(seleccion[0])
        if idx >= len(self.facturas):
            return
        factura = self.facturas[idx]
        if "error" in factura:
            self.lbl_titulo_preview.configure(text=f"⚠ {factura['archivo_xml']}: {factura['error']}")
            return
        self.factura_actual = factura
        self.pdf_pagina = 0
        self.lbl_titulo_preview.configure(
            text=f"{factura['cliente']}  ·  No. {factura['consecutivo']}  ·  ₡{factura['total']}"
        )
        self._mostrar_pdf(factura["ruta_pdf"])

    # --------------------------------------------------- VISTA PREVIA ----

    def _mostrar_pdf(self, ruta_pdf):
        if self.pdf_doc:
            self.pdf_doc.close()
            self.pdf_doc = None

        if not os.path.exists(ruta_pdf):
            self.lbl_preview.configure(image=None, text="Esta factura todavía no tiene PDF generado.")
            self.lbl_preview.image = None
            self.lbl_pagina.configure(text="")
            return

        try:
            self.pdf_doc = fitz.open(ruta_pdf)
        except Exception as e:
            self.lbl_preview.configure(image=None, text=f"No se pudo abrir el PDF: {e}")
            self.lbl_preview.image = None
            return

        self._renderizar_pagina()

    def _renderizar_pagina(self):
        if not self.pdf_doc:
            return

        pagina = self.pdf_doc[self.pdf_pagina]
        matriz = fitz.Matrix(self.pdf_zoom, self.pdf_zoom)
        pix = pagina.get_pixmap(matrix=matriz)

        modo = "RGB" if pix.alpha == 0 else "RGBA"
        img = Image.frombytes(modo, (pix.width, pix.height), pix.samples)

        ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=(pix.width, pix.height))
        self.lbl_preview.configure(image=ctk_img, text="")
        self.lbl_preview.image = ctk_img

        total_paginas = len(self.pdf_doc)
        self.lbl_pagina.configure(text=f"{self.pdf_pagina + 1} / {total_paginas}")

    def cambiar_pagina(self, delta):
        if not self.pdf_doc:
            return
        nueva = self.pdf_pagina + delta
        if 0 <= nueva < len(self.pdf_doc):
            self.pdf_pagina = nueva
            self._renderizar_pagina()

    def abrir_pdf_externo(self):
        if not self.factura_actual:
            return
        ruta = self.factura_actual["ruta_pdf"]
        if os.path.exists(ruta):
            os.startfile(ruta)
        else:
            self._log("⚠ Esta factura aún no tiene PDF generado.")

    def enviar_por_correo(self):
        if not self.factura_actual:
            self._log("⚠ Seleccioná una factura primero.")
            return

        factura = self.factura_actual

        if not factura.get("generada"):
            self._log("⚠ Esta factura todavía no tiene PDF generado.")
            return

        if not factura.get("receptor_correo"):
            self._log(f"⚠ {factura['cliente']} no tiene correo en el XML, no se puede enviar.")
            return

        self.btn_enviar_correo.configure(state="disabled", text="Enviando...")

        def tarea():
            try:
                config = ec.cargar_config()
                ec.enviar_factura(factura, config=config)
                self._log(f"✅ Correo enviado a {factura['receptor_correo']}")
            except ec.ConfigCorreoIncompleta as e:
                self._log(f"⚠ {e}")
            except Exception as e:
                self._log(f"❌ Error enviando correo: {e}")
            self.after(0, lambda: self.btn_enviar_correo.configure(
                state="normal", text="Enviar por correo"
            ))

        threading.Thread(target=tarea, daemon=True).start()

    def abrir_carpeta_pdf(self):
        os.makedirs(gf.carpeta_pdf, exist_ok=True)
        os.startfile(gf.carpeta_pdf)

    # ------------------------------------------------------- ACCIONES ----

    def generar_pendientes(self):
        self.btn_generar.configure(state="disabled", text="Generando...")

        def tarea():
            try:
                gf.main()
            except Exception as e:
                self._log(f"❌ Error generando facturas: {e}")
            self.after(0, self._al_terminar_generar)

        threading.Thread(target=tarea, daemon=True).start()

    def _al_terminar_generar(self):
        self.btn_generar.configure(state="normal", text="Generar pendientes")
        self.actualizar_lista()

    def alternar_vigilancia(self):
        if self.observer is None:
            self._log("Vigilando carpeta XML...")
            self.observer = vf.iniciar_vigilancia(
                self.plantilla,
                on_procesada=lambda archivo: self.after(0, self.actualizar_lista)
            )
            self.btn_vigilar.configure(text="Detener vigilancia (carpeta)", fg_color="#a03737")
        else:
            vf.detener_vigilancia(self.observer)
            self.observer = None
            self._log("Vigilante de carpeta detenido.")
            self.btn_vigilar.configure(text="Vigilar carpeta", fg_color=ctk.ThemeManager.theme["CTkButton"]["fg_color"])

    def alternar_vigilancia_correo(self):
        if self.vigilante_correo is None:
            try:
                config = ec.cargar_config()
            except ec.ConfigCorreoIncompleta as e:
                self._log(f"⚠ {e}")
                return

            self._log("Vigilando bandeja de correo (revisa cada 90s)...")
            self.vigilante_correo = vc.iniciar_vigilancia_correo(
                config, self.plantilla, intervalo=90,
                on_procesada=lambda archivo: self.after(0, self.actualizar_lista)
            )
            self.btn_vigilar_correo.configure(text="Detener vigilancia (correo)", fg_color="#a03737")
        else:
            vc.detener_vigilancia_correo(self.vigilante_correo)
            self.vigilante_correo = None
            self._log("Vigilante de correo detenido.")
            self.btn_vigilar_correo.configure(text="Vigilar correo", fg_color=ctk.ThemeManager.theme["CTkButton"]["fg_color"])

    # --------------------------------------------------------- CIERRE ----

    def _al_cerrar(self):
        if self.observer is not None:
            vf.detener_vigilancia(self.observer)
        if self.vigilante_correo is not None:
            vc.detener_vigilancia_correo(self.vigilante_correo)
        if self.pdf_doc:
            self.pdf_doc.close()
        self.destroy()


if __name__ == "__main__":
    app = PanelFacturas()
    app.mainloop()
