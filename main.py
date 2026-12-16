# -*- coding: utf-8 -*-
"""
VENTAS EN EL CELULAR (Flet web) - SOADIN, solo consulta.  VEARMA01 / VEARMO01 / INARMA01 / INARAR01

* Dueño (APP_USUARIO / APP_CLAVE): ve el CONSOLIDADO y cada sucursal; da de alta / edita sucursales.
* Gerente (usuario y clave de su sucursal en VEARSU01): solo ve su sucursal.
* Sucursales: 01 ALMACEN · 02 CENTRAL · 03 YOHBUT · 04 PIC · 05 SACALUM (se crean solas, INACTIVAS:
  el dueño les pone su base y las activa).

Por sucursal: venta del día, documentos y ticket promedio, contado / crédito, formas de pago,
por tipo (facturas / remisiones / notas), por vendedor, por hora, cancelados (se ven, NO suman),
productos vendidos (VEARMO01), documentos del día (toca uno para ver sus partidas) y EXISTENCIAS.
Consolidado: lo mismo sumado + tabla por sucursal + existencias lado a lado.

Variables de Railway:
  DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME   base de control (donde vive VEARSU01)
  APP_USUARIO, APP_CLAVE                            el dueño
  NEGOCIO        nombre que sale arriba (opcional)
  TZ_NEGOCIO     zona horaria (opcional, America/Merida)
  REFRESCO_SEG   cada cuántos segundos se actualiza sola (opcional, 60)
"""
import os
import threading
import time
from datetime import timedelta

import flet as ft

import datos_ventas as dat

NEGOCIO = os.getenv("NEGOCIO", "Ventas")
APP_USUARIO = os.getenv("APP_USUARIO", "admin")
APP_CLAVE = os.getenv("APP_CLAVE", "")
CADA_SEGUNDOS = max(15, int(os.getenv("REFRESCO_SEG", "60") or 60))

AZUL, VERDE, AMBAR, TEAL, ROJO, GRIS, MORADO = ("#1E3A8A", "#15803D", "#B7791F", "#0E7C7B",
                                                 "#B42323", "#5B6B82", "#6A1B9A")
CONSOLIDADO = "__CONSOLIDADO__"
VERSION = "2026-12-16 a"


def dinero(v):
    return f"$ {float(v or 0):,.2f}"


def cant(v):
    t = f"{float(v or 0):,.3f}".rstrip("0").rstrip(".")
    return t if t not in ("", "-", "-0") else "0"


def main(page: ft.Page):
    page.title = NEGOCIO
    page.theme_mode = ft.ThemeMode.LIGHT
    page.bgcolor = "#EEF2F7"
    page.padding = 0
    page.theme = ft.Theme(color_scheme_seed=AZUL)

    estado = {"vista": None, "fecha": None, "datos": None, "admin": False, "opciones": [],
              "vivo": True, "hilo": False, "ultimo_ok": time.time(), "suc_por_clave": {}}
    candado = threading.Lock()

    def aviso(texto, error=False):
        try:
            page.open(ft.SnackBar(ft.Text(texto), bgcolor=ROJO if error else None))
        except Exception:
            pass

    def actualizar():
        try:
            page.update()
            estado["ultimo_ok"] = time.time()
        except Exception as ex:
            print(f"[ventas] page.update falló: {ex}", flush=True)

    # ───────────────────────── piezas ─────────────────────────
    def hero(titulo, valor, sub, color):
        return ft.Container(
            col={"xs": 6, "md": 3}, bgcolor="white", border_radius=12, padding=12,
            border=ft.border.only(top=ft.BorderSide(5, color)),
            content=ft.Column([
                ft.Text(titulo, size=11, color=GRIS, weight=ft.FontWeight.W_800),
                ft.Text(valor, size=22, weight=ft.FontWeight.W_900, color=color),
                ft.Text(sub, size=11, color=GRIS),
            ], spacing=2))

    def renglon(nombre, valor, color=None, negrita=False):
        return ft.Row([ft.Text(nombre, size=13, color="#4A5868", expand=True),
                       ft.Text(valor, size=14 if not negrita else 16, color=color or "#1B2430",
                               weight=ft.FontWeight.W_900 if negrita else ft.FontWeight.BOLD)])

    def panel(titulo, filas):
        return ft.Container(
            col={"xs": 12, "sm": 6, "lg": 3}, bgcolor="white", border_radius=10, padding=14,
            content=ft.Column([ft.Text(titulo, size=14, weight=ft.FontWeight.W_800, color=AZUL),
                               ft.Divider(height=4, color="#D8E5FC")] + filas, spacing=6))

    def pct(v, total):
        return f"  ({v * 100 / total:.0f}%)" if total > 0.005 else ""

    def etiqueta_suc(texto):
        return ft.Container(ft.Text(texto, size=11, color="white", weight=ft.FontWeight.BOLD),
                            bgcolor=MORADO, border_radius=8, padding=ft.padding.symmetric(2, 7))

    # ───────────────────────── contenedores ─────────────────────────
    fila_heroes = ft.ResponsiveRow(spacing=10, run_spacing=10)
    vista_resumen = ft.ListView(expand=True, spacing=10, padding=10)
    vista_sucursales = ft.ListView(expand=True, spacing=6, padding=10)
    lista_docs = ft.ListView(expand=True, spacing=4, padding=ft.padding.only(left=10, right=10, bottom=10))
    lista_prod = ft.ListView(expand=True, spacing=4, padding=ft.padding.only(left=10, right=10, bottom=10))
    lista_exist = ft.ListView(expand=True, spacing=4, padding=ft.padding.only(left=10, right=10, bottom=10))
    tabs = ft.Tabs(selected_index=0, expand=1, animation_duration=150, scrollable=True)
    lb_titulo = ft.Text(NEGOCIO, size=18, weight=ft.FontWeight.BOLD, color="white")
    lb_dia = ft.Text("", size=13, color="white", weight=ft.FontWeight.W_700)
    lb_hora = ft.Text("", size=11, color="#C5CAE9", tooltip=f"versión {VERSION}")
    lb_avisos = ft.Text("", size=11, color=ROJO)
    barra = ft.ProgressBar(visible=False, color=AMBAR, bgcolor="#C5CAE9")

    # ── productos vendidos ──
    def filtro_cambio(e=None):
        pintar_productos()
        pintar_docs()
        actualizar()

    tx_prod = ft.TextField(hint_text="Buscar producto…", prefix_icon=ft.Icons.SEARCH, dense=True, bgcolor="white",
                           border_radius=10, on_change=filtro_cambio)
    lb_prod = ft.Text("", size=12, color=GRIS)
    vista_productos = ft.Column([
        ft.Container(padding=ft.padding.only(left=10, right=10, top=10),
                     content=ft.Column([tx_prod, lb_prod], spacing=6)),
        lista_prod], expand=True, spacing=4)

    def pintar_productos():
        d = estado["datos"]
        if not d:
            return
        txt = (tx_prod.value or "").strip().lower()
        vis = [x for x in d["productos"] if not txt or txt in x["descripcion"].lower() or txt in x["codigo"].lower()]
        lb_prod.value = (f"{len(vis):,} producto(s) · {cant(sum(x['cantidad'] for x in vis))} unidades · "
                         f"{dinero(sum(x['importe'] for x in vis))}   (sin cancelados ni cotizaciones)")
        filas = []
        for x in vis[:400]:
            filas.append(ft.Container(
                bgcolor="white", border_radius=8, padding=ft.padding.symmetric(8, 10),
                content=ft.Row([
                    ft.Column([ft.Text(x["descripcion"], size=14, weight=ft.FontWeight.BOLD),
                               ft.Text(f"{x['codigo']}  ·  en {x['docs']} documento(s)", size=11, color=GRIS)],
                              spacing=1, expand=True),
                    ft.Column([ft.Text(cant(x["cantidad"]), size=15, weight=ft.FontWeight.BOLD, color=AZUL),
                               ft.Text(dinero(x["importe"]), size=13, weight=ft.FontWeight.BOLD, color=VERDE)],
                              spacing=0, horizontal_alignment=ft.CrossAxisAlignment.END, width=110),
                ], vertical_alignment=ft.CrossAxisAlignment.CENTER)))
        vacio = f"⚠ No pude leer los productos: {d['error_productos']}" if d.get("error_productos") else \
            ("Sin productos vendidos." if not txt else "Sin coincidencias.")
        lista_prod.controls = filas or [ft.Text(vacio, color=ROJO if vacio.startswith("⚠") else GRIS)]

    # ── documentos del día ──
    sw_canc = ft.Switch(label="Solo cancelados", value=False, on_change=filtro_cambio)
    tx_doc = ft.TextField(hint_text="Folio, cliente o vendedor…", prefix_icon=ft.Icons.SEARCH, dense=True,
                          bgcolor="white", border_radius=10, expand=True, on_change=filtro_cambio)
    lb_docs = ft.Text("", size=12, color=GRIS)
    vista_docs = ft.Column([
        ft.Container(padding=ft.padding.only(left=10, right=10, top=10),
                     content=ft.Column([ft.Row([tx_doc, sw_canc], spacing=8), lb_docs], spacing=6)),
        lista_docs], expand=True, spacing=4)

    def pintar_docs():
        d = estado["datos"]
        if not d:
            return
        es_cons = d.get("consolidado")
        txt = (tx_doc.value or "").strip().lower()
        vis = [x for x in d["docs"] if (not sw_canc.value or x["cancelado"])
               and (not txt or txt in x["folio"].lower() or txt in x["cliente"].lower()
                    or txt in x["vendedor"].lower())]
        vis = vis[::-1]          # lo más nuevo arriba
        lb_docs.value = f"{len(vis):,} documento(s) · cotizaciones y cancelados NO suman en la venta"
        filas = []
        for x in vis[:400]:
            coti = x["folio"][:1].upper() == "C"
            color = ROJO if x["cancelado"] else GRIS if coti else VERDE
            extra = "CANCELADO" if x["cancelado"] else "COTIZACIÓN" if coti else \
                ("crédito " + dinero(x["credito"]) if x["credito"] > 0.005 else
                 "tarjeta" if x["tarjeta"] > 0.005 else "contado")
            filas.append(ft.Container(
                bgcolor="#FDECEC" if x["cancelado"] else "white", border_radius=8, ink=True,
                padding=ft.padding.symmetric(8, 10), on_click=lambda e, y=x: ver_documento(y),
                content=ft.Row([
                    ft.Column([ft.Row(([etiqueta_suc(x["sucursal"])] if es_cons else []) +
                                      [ft.Text(x["folio"], size=14, weight=ft.FontWeight.BOLD),
                                       ft.Text(f"{x['fecha']:%H:%M}" if x["fecha"] else "", size=12, color=GRIS)],
                                      spacing=6, wrap=True),
                               ft.Text(f"{x['cliente']}  ·  vend. {x['vendedor']}", size=11, color=GRIS)],
                              spacing=1, expand=True),
                    ft.Column([ft.Text(dinero(x["neto"]), size=15, weight=ft.FontWeight.BOLD, color=color),
                               ft.Text(extra, size=11, color=color)],
                              spacing=0, horizontal_alignment=ft.CrossAxisAlignment.END),
                    ft.Icon(ft.Icons.CHEVRON_RIGHT, color=GRIS),
                ], vertical_alignment=ft.CrossAxisAlignment.CENTER)))
        lista_docs.controls = filas or [ft.Text("Sin documentos." if not txt else "Sin coincidencias.", color=GRIS)]

    def ver_documento(x):
        vista = estado["vista"]
        if vista == CONSOLIDADO:
            vista = estado["suc_por_clave"].get(x.get("sucursal"))
        cuerpo_dlg = ft.Column([ft.ProgressRing(width=28, height=28)], tight=True,
                               horizontal_alignment=ft.CrossAxisAlignment.CENTER)
        titulo = (f"{x['sucursal']} · " if x.get("sucursal") else "") + x["folio"]
        dlg = ft.AlertDialog(title=ft.Text(titulo, size=17, weight=ft.FontWeight.BOLD),
                             content=ft.Container(cuerpo_dlg, width=460),
                             actions=[ft.TextButton("Cerrar", on_click=lambda e: page.close(dlg))])
        page.open(dlg)

        def leer():
            try:
                c = dat.leer_documento(vista, x["folio"])
            except Exception as ex:
                cuerpo_dlg.controls = [ft.Text(f"No pude leer el documento: {ex}", color=ROJO)]
                actualizar()
                return
            filas = [ft.Container(
                padding=ft.padding.symmetric(6, 4), border=ft.border.only(bottom=ft.BorderSide(1, "#E5E9F0")),
                content=ft.Row([
                    ft.Text(cant(p["cantidad"]), width=44, size=14, weight=ft.FontWeight.BOLD,
                            text_align=ft.TextAlign.RIGHT),
                    ft.Column([ft.Text(p["descripcion"], size=14),
                               ft.Text(p["codigo"], size=11, color=GRIS)], spacing=0, expand=True),
                    ft.Text(dinero(p["importe"]), size=14, weight=ft.FontWeight.BOLD),
                ], vertical_alignment=ft.CrossAxisAlignment.START)) for p in c["partidas"]]
            cab = [ft.Text(f"{c['cliente']}  ·  vend. {c['vendedor']}" +
                           (f"  ·  {c['fecha']:%d/%m/%Y %H:%M}" if c["fecha"] else ""), size=12, color=GRIS)]
            if c["cancelado"]:
                cab.append(ft.Text("❌ DOCUMENTO CANCELADO: no suma en la venta.", color=ROJO,
                                   weight=ft.FontWeight.BOLD))
            cuerpo_dlg.controls = cab + [
                ft.Container(ft.Column(filas or [ft.Text("Sin partidas.", color=GRIS)], spacing=0,
                                       scroll=ft.ScrollMode.AUTO), height=min(420, 60 + 52 * len(filas))),
                ft.Row([ft.Text("NETO", size=15, weight=ft.FontWeight.W_900, expand=True),
                        ft.Text(dinero(c["neto"]), size=17, weight=ft.FontWeight.W_900,
                                color=ROJO if c["cancelado"] else VERDE)]),
                ft.Text("Las partidas van sin IVA; el neto es el del documento.", size=11, color=GRIS)]
            cuerpo_dlg.horizontal_alignment = ft.CrossAxisAlignment.STRETCH
            actualizar()
        threading.Thread(target=leer, daemon=True).start()

    # ── existencias (bajo pedido) ──
    tx_exist = ft.TextField(hint_text="Código o descripción (ej. PARAQUAT 900)…", prefix_icon=ft.Icons.INVENTORY_2,
                            dense=True, bgcolor="white", border_radius=10, expand=True)
    dd_exist = ft.Dropdown(value="todos", dense=True, bgcolor="white", border_radius=10, width=170,
                           options=[ft.dropdown.Option("todos", "Todos"), ft.dropdown.Option("con", "Con existencia"),
                                    ft.dropdown.Option("sin", "En cero"),
                                    ft.dropdown.Option("negativos", "Negativos")])
    lb_exist = ft.Text("Escribe y busca. Las existencias se leen al momento.", size=12, color=GRIS)

    def buscar_existencias(e=None):
        vista = estado["vista"]
        if vista is None and APP_CLAVE:
            return
        lb_exist.value, lb_exist.color = "Buscando…", GRIS
        lista_exist.controls = [ft.ProgressRing(width=28, height=28)]
        actualizar()

        def leer():
            texto, filtro = tx_exist.value or "", dd_exist.value or "todos"
            try:
                if vista == CONSOLIDADO:
                    lista = dat.sucursales(solo_activas=True)
                    filas, cortado, errores = dat.leer_existencias_todas(lista, texto, filtro)
                    claves = [s["clave"] for s in lista]
                    lista_exist.controls = [renglon_exist_cons(x, claves) for x in filas] or [
                        ft.Text("Sin productos.", color=GRIS)]
                    lb_exist.value = (f"{len(filas):,} producto(s)" + (" · hay más: afina la búsqueda" if cortado else "")
                                      + ("   ⚠ " + " | ".join(errores) if errores else ""))
                    lb_exist.color = ROJO if errores else GRIS
                else:
                    filas, cortado = dat.leer_existencias(vista, texto, filtro)
                    lista_exist.controls = [renglon_exist(x) for x in filas] or [ft.Text("Sin productos.", color=GRIS)]
                    valor = sum(max(0.0, x["existencia"]) * x["costo_prom"] for x in filas)
                    lb_exist.value = (f"{len(filas):,} producto(s) · valor a costo {dinero(valor)}"
                                      + (" · hay más: afina la búsqueda" if cortado else ""))
                    lb_exist.color = GRIS
            except Exception as ex:
                lista_exist.controls = []
                lb_exist.value, lb_exist.color = f"⚠ No pude leer las existencias: {ex}", ROJO
            actualizar()
        threading.Thread(target=leer, daemon=True).start()

    tx_exist.on_submit = buscar_existencias
    dd_exist.on_change = buscar_existencias

    def color_exist(v):
        return ROJO if v < -0.0005 else GRIS if abs(v) <= 0.0005 else VERDE

    def renglon_exist(x):
        return ft.Container(
            bgcolor="white", border_radius=8, padding=ft.padding.symmetric(8, 10),
            content=ft.Row([
                ft.Column([ft.Text(x["descripcion"], size=14, weight=ft.FontWeight.BOLD),
                           ft.Text("  ·  ".join(v for v in (x["codigo"], x["unidad"], f"precio {dinero(x['precio'])}",
                                                            f"últ. venta {x['ultima_venta']:%d/%m/%Y}"
                                                            if x["ultima_venta"] else "") if v),
                                   size=11, color=GRIS)], spacing=1, expand=True),
                ft.Column([ft.Text(cant(x["existencia"]), size=17, weight=ft.FontWeight.W_900,
                                   color=color_exist(x["existencia"])),
                           ft.Text(f"costo {dinero(x['costo_prom'])}", size=11, color=GRIS)],
                          spacing=0, horizontal_alignment=ft.CrossAxisAlignment.END, width=110),
            ], vertical_alignment=ft.CrossAxisAlignment.CENTER))

    def renglon_exist_cons(x, claves):
        chips = [ft.Container(ft.Text(f"{k}: {cant(x['por_suc'][k])}", size=12, weight=ft.FontWeight.BOLD,
                                      color=color_exist(x["por_suc"][k])),
                              bgcolor="#F1F5F9", border_radius=6, padding=ft.padding.symmetric(2, 6))
                 for k in claves if k in x["por_suc"]]
        return ft.Container(
            bgcolor="white", border_radius=8, padding=ft.padding.symmetric(8, 10),
            content=ft.Column([
                ft.Row([ft.Text(x["descripcion"], size=14, weight=ft.FontWeight.BOLD, expand=True),
                        ft.Text(cant(x["existencia"]), size=17, weight=ft.FontWeight.W_900,
                                color=color_exist(x["existencia"]))]),
                ft.Text(f"{x['codigo']}  ·  {x['unidad']}", size=11, color=GRIS),
                ft.Row(chips, wrap=True, spacing=6, run_spacing=4),
            ], spacing=3))

    vista_exist = ft.Column([
        ft.Container(padding=ft.padding.only(left=10, right=10, top=10), content=ft.Column([
            ft.Row([tx_exist, dd_exist], spacing=8, wrap=True),
            ft.Row([ft.FilledButton("Buscar", icon=ft.Icons.SEARCH, on_click=buscar_existencias), lb_exist],
                   spacing=10, wrap=True)], spacing=6)),
        lista_exist], expand=True, spacing=4)

    # ───────────────────────── pintar ─────────────────────────
    def pintar():
        d = estado["datos"]
        if not d:
            return
        t = d["t"]
        es_cons = d.get("consolidado", False)
        contado = t["efectivo"] + t["tarjeta"] + t["transferencia"]
        fila_heroes.controls = [
            hero("VENTA DEL DÍA", dinero(t["venta"]), "sin cancelados ni cotizaciones", AZUL),
            hero("DOCUMENTOS", f"{t['docs']:,}", f"ticket promedio {dinero(t['ticket'])}", TEAL),
            hero("CONTADO", dinero(contado), "efectivo + tarjeta + transferencia", VERDE),
            hero("A CRÉDITO", dinero(t["credito"]), "pendiente de cobro", AMBAR),
        ]
        v = t["venta"]
        horas = sorted(t["por_hora"].items())
        pico = max(horas, key=lambda h: h[1]) if horas else None
        vend = sorted(t["por_vendedor"].items(), key=lambda kv: -kv[1][1])[:8]
        vista_resumen.controls = [ft.ResponsiveRow([
            panel("💳  Formas de pago", [
                renglon("Efectivo", dinero(t["efectivo"]) + pct(t["efectivo"], v)),
                renglon("Tarjeta", dinero(t["tarjeta"]) + pct(t["tarjeta"], v)),
                renglon("Transferencia", dinero(t["transferencia"]) + pct(t["transferencia"], v)),
                renglon("Crédito", dinero(t["credito"]) + pct(t["credito"], v), AMBAR if t["credito"] > 0.005 else None),
                renglon("= Venta", dinero(v), AZUL, True),
                renglon("Descuentos", dinero(t["descuentos"]), ROJO if t["descuentos"] > 0.005 else None),
                renglon("Impuestos", dinero(t["impuestos"])),
            ]),
            panel("🧾  Por tipo de documento", [
                renglon(dat.TIPOS[k], f"{n:,} · {dinero(imp)}") for k, (n, imp) in t["por_tipo"].items()
            ] + [renglon("Clientes distintos", f"{t['clientes']:,}"),
                 renglon("Cotizaciones (no suman)", f"{t['coti_n']:,} · {dinero(t['coti_imp'])}", GRIS)]),
            panel("👤  Por vendedor", [renglon(k, f"{n:,} · {dinero(imp)}") for k, (n, imp) in vend]
                  or [ft.Text("Sin ventas.", color=GRIS)]),
            panel("⚠  Alertas y horario", [
                renglon("Documentos cancelados", f"{t['canc_n']:,}" + (f" · {dinero(t['canc_imp'])}" if t["canc_n"] else ""),
                        ROJO if t["canc_n"] else None),
                renglon("Hora más fuerte", f"{pico[0]:02d}:00 · {dinero(pico[1])}" if pico else "—"),
            ] + [renglon(f"{h:02d}:00", dinero(imp)) for h, imp in horas]),
        ], spacing=10, run_spacing=10)]

        pintar_productos()
        pintar_docs()
        lista_tabs = [ft.Tab(text="📊 Resumen", content=vista_resumen),
                      ft.Tab(text=f"📦 Productos ({len(d['productos'])})", content=vista_productos),
                      ft.Tab(text=f"🧾 Documentos ({len(d['docs'])})", content=vista_docs),
                      ft.Tab(text="🏷 Existencias", content=vista_exist)]
        if es_cons:
            vista_sucursales.controls = [tarjeta_sucursal(f) for f in d["filas"]] + [
                tarjeta_sucursal({"sucursal": "TOTAL", "error": None, **t}, total=True)]
            lista_tabs.insert(0, ft.Tab(text="🏪 Sucursales", content=vista_sucursales))
        if len(tabs.tabs) != len(lista_tabs):
            tabs.tabs = lista_tabs
            tabs.selected_index = 0
        else:
            for viejo, nuevo in zip(tabs.tabs, lista_tabs):
                viejo.text, viejo.content = nuevo.text, nuevo.content

        if es_cons:
            fechas = d["fechas"]
            lb_dia.value = ("Día " + (f"{fechas[0]:%d/%m/%Y}" if len(fechas) == 1 else "distinto por sucursal")) \
                if fechas else ""
        else:
            lb_dia.value = f"Día {d['fecha']:%d/%m/%Y}" + ("" if d.get("es_corte") else
                                                         f"  (abierto: {d['corte']:%d/%m/%Y})")
        lb_hora.value = f"Actualizado {d['hora']:%H:%M:%S}  ·  v{VERSION}"
        lb_avisos.value = ("⚠ " + " | ".join(d["avisos"])) if d["avisos"] else ""
        actualizar()

    def tarjeta_sucursal(f, total=False):
        if f.get("error"):
            return ft.Container(bgcolor="white", border_radius=10, padding=12, content=ft.Column([
                ft.Text(f["sucursal"], size=15, weight=ft.FontWeight.BOLD),
                ft.Text(f"❌ No pude leerla: {f['error']}", size=12, color=ROJO)], spacing=2))
        dato = lambda tit, val, col=None: ft.Column([ft.Text(tit, size=10, color=GRIS),
                                                     ft.Text(val, size=13, weight=ft.FontWeight.BOLD, color=col)],
                                                    spacing=0)
        return ft.Container(
            bgcolor="#D8E5FC" if total else "white", border_radius=10, padding=12,
            content=ft.Column([
                ft.Row([ft.Text(f["sucursal"], size=15, weight=ft.FontWeight.W_900 if total else ft.FontWeight.BOLD,
                                expand=True),
                        ft.Text(dinero(f["venta"]), size=17, weight=ft.FontWeight.W_900, color=AZUL)]),
                ft.Row([dato("Documentos", f"{f['docs']:,}"),
                        dato("Ticket prom.", dinero(f["ticket"])),
                        dato("Efectivo", dinero(f["efectivo"]), VERDE),
                        dato("Tarjeta", dinero(f["tarjeta"]), AZUL),
                        dato("Crédito", dinero(f["credito"]), AMBAR),
                        dato("Cancelados", f"{f['canc_n']:,}", ROJO if f["canc_n"] else None)],
                       wrap=True, spacing=18, run_spacing=6),
                ft.Text(f"Día {f['fecha']:%d/%m/%Y}", size=11, color=GRIS)
                if f.get("fecha") and not total else ft.Container(height=0),
            ], spacing=6))

    # ───────────────────────── cargar ─────────────────────────
    def cargar(e=None, auto=False):
        if not (candado.acquire(blocking=False) if auto else candado.acquire(timeout=30)):
            return
        try:
            barra.visible = True
            actualizar()
            vista = estado["vista"]
            if vista == CONSOLIDADO:
                lista = dat.sucursales(solo_activas=True)
                estado["suc_por_clave"] = {x["clave"]: x for x in lista}
                estado["datos"] = dat.leer_consolidado(lista, estado["fecha"])
            else:
                estado["datos"] = dat.leer_resumen(vista, estado["fecha"])
            pintar()
        except Exception as ex:
            print(f"[ventas] no pude leer: {ex}", flush=True)
            aviso(f"No pude leer la base: {ex}", True)
        finally:
            barra.visible = False
            candado.release()
            actualizar()

    # ───────────────────────── periodo ─────────────────────────
    lb_fecha = ft.Text("", size=12, color=GRIS)

    def cambiar_periodo(e):
        if periodo.value == "corte":
            estado["fecha"] = None
        elif periodo.value == "ayer":
            estado["fecha"] = dat.ahora().date() - timedelta(days=1)
        else:
            elegir_fecha()
            return
        lb_fecha.value = ""
        threading.Thread(target=cargar, daemon=True).start()

    def elegir_fecha():
        def cambio(e):
            if e.control.value:
                estado["fecha"] = e.control.value.date()
                lb_fecha.value = f"{estado['fecha']:%d/%m/%Y}"
                threading.Thread(target=cargar, daemon=True).start()
        hoy = dat.ahora()
        page.open(ft.DatePicker(first_date=hoy - timedelta(days=5 * 365), last_date=hoy,
                                value=hoy, on_change=cambio, help_text="Día",
                                cancel_text="Cancelar", confirm_text="Aceptar"))

    periodo = ft.Dropdown(value="corte", dense=True, bgcolor="white", border_radius=10, width=250,
                          options=[ft.dropdown.Option("corte", "Día abierto"),
                                   ft.dropdown.Option("ayer", "Ayer"),
                                   ft.dropdown.Option("fecha", "Otra fecha…")],
                          on_change=cambiar_periodo)

    bt_cambiar = ft.IconButton(ft.Icons.STOREFRONT, icon_color="white", tooltip="Cambiar sucursal",
                               on_click=lambda e: elegir_vista(), visible=False)
    cuerpo = ft.Column([
        ft.Container(bgcolor=AZUL, padding=ft.padding.only(left=14, top=10, right=4, bottom=8),
                     content=ft.Row([
                         ft.Column([lb_titulo, lb_dia, lb_hora], spacing=1, expand=True),
                         bt_cambiar,
                         ft.IconButton(ft.Icons.REFRESH, icon_color="white", tooltip="Actualizar",
                                       on_click=lambda e: cargar(e)),
                         ft.IconButton(ft.Icons.LOGOUT, icon_color="white", tooltip="Salir",
                                       on_click=lambda e: salir()),
                     ], spacing=0)),
        barra,
        ft.Container(padding=ft.padding.only(left=10, top=10, right=10), content=ft.Column([
            ft.Row([periodo, lb_fecha], spacing=10, wrap=True),
            fila_heroes, lb_avisos], spacing=8)),
        tabs,
    ], expand=True, spacing=0)

    # ───────────────────────── abrir una vista ─────────────────────────
    def mostrar(vista):
        estado.update(vista=vista, datos=None, fecha=None)
        periodo.value, lb_fecha.value = "corte", ""
        tx_prod.value = tx_doc.value = tx_exist.value = ""
        sw_canc.value = False
        lista_exist.controls = []
        lb_exist.value, lb_exist.color = "Escribe y busca. Las existencias se leen al momento.", GRIS
        if vista == CONSOLIDADO:
            lb_titulo.value = f"📊 {NEGOCIO} · CONSOLIDADO"
        elif vista:
            lb_titulo.value = f"📊 {vista['clave']} {vista['nombre']}"
        else:
            lb_titulo.value = f"📊 {NEGOCIO}"
        bt_cambiar.visible = estado["admin"] or len(estado["opciones"]) > 1
        tabs.tabs = []
        fila_heroes.controls.clear()
        page.controls.clear()
        page.add(ft.SafeArea(cuerpo, expand=True))
        actualizar()
        threading.Thread(target=cargar, daemon=True).start()

        def refresco():
            while estado["vivo"]:
                time.sleep(CADA_SEGUNDOS)
                if estado["datos"] is None:
                    continue
                if time.time() - estado["ultimo_ok"] > 7200:
                    break
                try:
                    cargar(auto=True)
                except Exception as ex:
                    print(f"[ventas] refresco: {ex}", flush=True)
        if not estado["hilo"]:
            estado["hilo"] = True
            threading.Thread(target=refresco, daemon=True).start()

    def pantalla(contenido, ancho=420):
        estado["datos"] = None
        page.controls.clear()
        page.add(ft.SafeArea(ft.Container(
            alignment=ft.alignment.top_center, expand=True, padding=12,
            content=ft.Container(width=ancho, bgcolor="white", border_radius=16, padding=20,
                                 content=contenido)), expand=True))
        actualizar()

    def salir():
        page.session.clear()
        estado.update(admin=False, opciones=[], vista=None, datos=None)
        login()

    # ───────────────────────── elegir sucursal ─────────────────────────
    def elegir_vista():
        try:
            lista = dat.sucursales() if estado["admin"] else estado["opciones"]
        except Exception as ex:
            aviso(f"No pude leer las sucursales: {ex}", True)
            return
        filas = []
        if estado["admin"]:
            filas.append(ft.ListTile(
                leading=ft.Icon(ft.Icons.INSIGHTS, color=MORADO),
                title=ft.Text("CONSOLIDADO", weight=ft.FontWeight.W_900, color=MORADO),
                subtitle=ft.Text("Todas las sucursales activas sumadas", size=12),
                on_click=lambda e: mostrar(CONSOLIDADO)))
        for s in lista:
            activa = (s.get("activo") or "1") == "1"
            filas.append(ft.ListTile(
                leading=ft.Icon(ft.Icons.STORE, color=AZUL if activa else GRIS),
                title=ft.Text(f"{s['clave']}  {s['nombre']}", weight=ft.FontWeight.BOLD,
                              color=None if activa else GRIS),
                subtitle=ft.Text((s.get("base") or "base de control") + ("" if activa else " · INACTIVA"), size=12),
                trailing=ft.IconButton(ft.Icons.EDIT, tooltip="Editar",
                                       on_click=lambda e, x=s: editar(x)) if estado["admin"] else None,
                on_click=(lambda e, x=s: mostrar(x)) if activa else
                (lambda e, x=s: editar(x)) if estado["admin"] else None))
        pantalla(ft.Column([
            ft.Row([ft.Text("Sucursales", size=20, weight=ft.FontWeight.BOLD, color=AZUL, expand=True),
                    ft.IconButton(ft.Icons.LOGOUT, tooltip="Salir", on_click=lambda e: salir())]),
            ft.Text("Las INACTIVAS no entran al consolidado: tócalas para ponerles su base y activarlas.",
                    size=12, color=GRIS, visible=estado["admin"]),
            ft.Column(filas or [ft.Text("Todavía no hay sucursales.", color=GRIS)], spacing=0),
            ft.FilledButton("➕ Nueva sucursal", on_click=lambda e: editar(None),
                            visible=estado["admin"], width=300),
        ], spacing=8, scroll=ft.ScrollMode.AUTO))

    # ───────────────────────── alta / cambio (dueño) ─────────────────────────
    ZONAS = ["America/Merida", "America/Cancun", "America/Mexico_City", "America/Monterrey",
             "America/Chihuahua", "America/Mazatlan", "America/Hermosillo", "America/Tijuana"]

    def editar(s):
        s = s or {}

        def campo(nombre, etiqueta, **kw):
            v = s.get(nombre)
            return ft.TextField(label=etiqueta, value="" if v is None else str(v), dense=True, **kw)
        c = {
            "clave": campo("clave", "Clave (ej. 01)", capitalization=ft.TextCapitalization.CHARACTERS),
            "nombre": campo("nombre", "Nombre (ej. CENTRAL)", capitalization=ft.TextCapitalization.CHARACTERS),
            "host": campo("host", "Servidor MySQL (vacío = el de control)"),
            "puerto": campo("puerto", "Puerto", keyboard_type=ft.KeyboardType.NUMBER),
            "usuario_db": campo("usuario_db", "Usuario MySQL (vacío = el de control)"),
            "clave_db": campo("clave_db", "Contraseña MySQL", password=True, can_reveal_password=True),
            "base": campo("base", "Base de la sucursal (ej. central)"),
            "usuario_app": campo("usuario_app", "Usuario del gerente"),
            "clave_app": campo("clave_app", "Contraseña del gerente", password=True, can_reveal_password=True),
        }
        if not c["puerto"].value:
            c["puerto"].value = "3306"
        dd_zona = ft.Dropdown(label="Zona horaria", dense=True, value=s.get("zona") or ZONAS[0],
                              options=[ft.dropdown.Option(z) for z in ZONAS])
        sw = ft.Switch(label="Activa", value=(s.get("activo") or "1") == "1")
        lb = ft.Text("", size=12)

        def datos():
            d = {k: v.value for k, v in c.items()}
            d.update(zona=dd_zona.value, activo="1" if sw.value else "0")
            return d

        def probar(e):
            lb.value, lb.color = "Probando…", GRIS
            actualizar()
            ok, msg = dat.probar_sucursal(datos())
            lb.value, lb.color = ("✅ " if ok else "❌ ") + msg, VERDE if ok else ROJO
            actualizar()

        def guardar(e):
            try:
                dat.guardar_sucursal(datos(), s.get("id"))
            except Exception as ex:
                lb.value, lb.color = f"❌ {ex}", ROJO
                actualizar()
                return
            aviso("Sucursal guardada.")
            elegir_vista()

        def borrar(e):
            def si(ev):
                page.close(dlg)
                dat.borrar_sucursal(s["id"])
                aviso("Sucursal borrada.")
                elegir_vista()
            dlg = ft.AlertDialog(title=ft.Text("¿Borrar sucursal?"),
                                 content=ft.Text(f"{s.get('nombre')} — solo se quita de la app; su base no se toca."),
                                 actions=[ft.TextButton("Cancelar", on_click=lambda ev: page.close(dlg)),
                                          ft.TextButton("Borrar", on_click=si)])
            page.open(dlg)

        pantalla(ft.Column([
            ft.Text("Editar sucursal" if s else "Nueva sucursal", size=20, weight=ft.FontWeight.BOLD, color=AZUL),
            c["clave"], c["nombre"],
            ft.Text("Conexión a su base", size=12, color=GRIS, weight=ft.FontWeight.BOLD),
            c["host"], c["puerto"], c["usuario_db"], c["clave_db"], c["base"],
            ft.Text("Acceso del gerente (solo ve esta sucursal)", size=12, color=GRIS, weight=ft.FontWeight.BOLD),
            c["usuario_app"], c["clave_app"], dd_zona, sw, lb,
            ft.Row([ft.OutlinedButton("Probar conexión", icon=ft.Icons.WIFI_TETHERING, on_click=probar),
                    ft.FilledButton("Guardar", icon=ft.Icons.SAVE, on_click=guardar)], wrap=True),
            ft.Row([ft.TextButton("← Regresar", on_click=lambda e: elegir_vista()),
                    ft.TextButton("Borrar", icon=ft.Icons.DELETE, icon_color=ROJO, on_click=borrar,
                                  visible=bool(s.get("id")))],
                   alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
        ], spacing=10, scroll=ft.ScrollMode.AUTO))

    # ───────────────────────── login ─────────────────────────
    def login():
        tx_user = ft.TextField(label="Usuario", autofocus=True, width=280)
        tx_pass = ft.TextField(label="Contraseña", password=True, can_reveal_password=True, width=280)
        lb_err = ft.Text("", color=ROJO)

        def entrar(e):
            usuario, clave = tx_user.value.strip(), tx_pass.value
            if APP_CLAVE and usuario.lower() == APP_USUARIO.lower() and clave == APP_CLAVE:
                estado["admin"] = True
                page.session.set("admin", True)
                elegir_vista()
                return
            try:
                encontradas = dat.validar_usuario(usuario, clave)
            except Exception as ex:
                encontradas = []
                lb_err.value = f"No pude revisar: {ex}"
            if len(encontradas) == 1:
                estado["opciones"] = encontradas
                mostrar(encontradas[0])
            elif encontradas:
                estado["opciones"] = encontradas
                elegir_vista()
            else:
                lb_err.value = lb_err.value or "Usuario o contraseña incorrectos."
                tx_pass.value = ""
                actualizar()
                lb_err.value = ""

        tx_pass.on_submit = entrar
        pantalla(ft.Column([
            ft.Text(f"📊 {NEGOCIO}", size=22, weight=ft.FontWeight.BOLD, color=AZUL),
            ft.Text("Ventas y existencias del momento", color=GRIS),
            tx_user, tx_pass, lb_err,
            ft.FilledButton("Entrar", width=280, height=46, on_click=entrar),
        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=12), ancho=340)

    # ───────────────────────── arranque ─────────────────────────
    if page.session.get("admin"):
        estado["admin"] = True
        elegir_vista()
    elif not APP_CLAVE:
        mostrar(None)                     # sin clave: una sola base (la de control), sin login
    else:
        login()


# Servidor web (Railway): FastAPI + uvicorn en 0.0.0.0:$PORT
try:
    import flet_web.fastapi as flet_fastapi
except ImportError:
    import flet.fastapi as flet_fastapi

app = flet_fastapi.app(main)

if __name__ == "__main__":
    import uvicorn
    puerto = int(os.getenv("PORT", "8550"))
    print(f"Ventas cel escuchando en 0.0.0.0:{puerto}", flush=True)
    uvicorn.run(app, host="0.0.0.0", port=puerto, proxy_headers=True, forwarded_allow_ips="*")
