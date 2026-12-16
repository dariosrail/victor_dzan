# -*- coding: utf-8 -*-
"""
Lecturas para VENTAS EN EL CELULAR (SOADIN · VEARMA01 / VEARMO01). Solo consulta.

Base de control (variables DB_*): ahí vive VEARSU01, el catálogo de sucursales (se crea sola y
la primera vez trae 01 ALMACEN, 02 CENTRAL, 03 YOHBUT, 04 PIC y 05 SACALUM INACTIVAS: el dueño
les pone su base y las activa desde la app).

Reglas de las sumas:
  * Documento cancelado = VEARMA01.bandera = 1: se cuenta aparte, NO suma en la venta.
  * Cotizaciones (folio C...) no son venta: se cuentan aparte.
  * Crédito = credito - abono (lo que quedó pendiente). Tarjeta y transferencia, como vienen.
    Efectivo = neto - tarjeta - transferencia - crédito (así el cambio no se cuenta como venta).
  * Productos: VEARMO01 del día, sin los documentos cancelados ni cotizaciones.
"""
import hmac
import os
import threading
from datetime import date, datetime, timedelta

import pymysql

try:
    from zoneinfo import ZoneInfo
except ImportError:            # Python viejo
    ZoneInfo = None

TZ = os.getenv("TZ_NEGOCIO", "America/Merida")
TABLA_SUC = "VEARSU01"
SUCURSALES_INICIALES = [("01", "ALMACEN"), ("02", "CENTRAL"), ("03", "YOHBUT"), ("04", "PIC"), ("05", "SACALUM")]
TIPOS = {"F": "Facturas", "R": "Remisiones", "N": "Notas de venta"}

_listo = {"tabla": False}
_candado = threading.Lock()


def ahora():
    if ZoneInfo:
        try:
            return datetime.now(ZoneInfo(TZ)).replace(tzinfo=None)
        except Exception:
            pass
    return datetime.now()


def num(v):
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def cancelado(v):
    return str(v if v is not None else "").strip() in ("1", "1.0")


# ───────────────────────── conexiones ─────────────────────────
def conf_control():
    return {"host": os.getenv("DB_HOST", "127.0.0.1"), "port": int(os.getenv("DB_PORT", "3306") or 3306),
            "user": os.getenv("DB_USER", "root"), "password": os.getenv("DB_PASSWORD", ""),
            "database": os.getenv("DB_NAME", "")}


def conf_sucursal(s):
    """None = la base de control. Vacíos de la sucursal = los de control."""
    base = conf_control()
    if not s:
        return base
    return {"host": (s.get("host") or "").strip() or base["host"],
            "port": int(num(s.get("puerto")) or base["port"]),
            "user": (s.get("usuario_db") or "").strip() or base["user"],
            "password": s.get("clave_db") if (s.get("usuario_db") or "").strip() else base["password"],
            "database": (s.get("base") or "").strip() or base["database"]}


def conectar(cfg):
    return pymysql.connect(**cfg, charset="utf8mb4", connect_timeout=10, read_timeout=90,
                           autocommit=True, cursorclass=pymysql.cursors.DictCursor)


# ───────────────────────── sucursales (VEARSU01) ─────────────────────────
def asegurar_tabla():
    with _candado:
        if _listo["tabla"]:
            return
        c = conectar(conf_control())
        try:
            with c.cursor() as cur:
                cur.execute(f"""CREATE TABLE IF NOT EXISTS {TABLA_SUC} (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    clave VARCHAR(10) NOT NULL, nombre VARCHAR(60) NOT NULL,
                    host VARCHAR(120) NULL, puerto INT NULL, usuario_db VARCHAR(60) NULL,
                    clave_db VARCHAR(120) NULL, base VARCHAR(60) NULL,
                    usuario_app VARCHAR(60) NULL, clave_app VARCHAR(120) NULL,
                    zona VARCHAR(60) NULL, activo CHAR(1) NOT NULL DEFAULT '1',
                    bitacora DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    UNIQUE KEY uk_clave (clave)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4""")
                cur.execute(f"SELECT COUNT(*) n FROM {TABLA_SUC}")
                if not cur.fetchone()["n"]:
                    cur.executemany(f"INSERT INTO {TABLA_SUC} (clave, nombre, puerto, activo) VALUES (%s, %s, 3306, '0')",
                                    SUCURSALES_INICIALES)
        finally:
            c.close()
        _listo["tabla"] = True


def sucursales(solo_activas=False):
    asegurar_tabla()
    c = conectar(conf_control())
    try:
        with c.cursor() as cur:
            cur.execute(f"SELECT * FROM {TABLA_SUC}" + (" WHERE activo = '1'" if solo_activas else "") + " ORDER BY clave")
            return list(cur.fetchall())
    finally:
        c.close()


def validar_usuario(usuario, clave):
    """Sucursales activas cuyo gerente es este usuario y clave."""
    usuario = (usuario or "").strip().lower()
    if not usuario or not clave:
        return []
    return [s for s in sucursales(solo_activas=True)
            if (s.get("usuario_app") or "").strip().lower() == usuario
            and hmac.compare_digest(str(s.get("clave_app") or ""), str(clave))]


def guardar_sucursal(d, id_=None):
    asegurar_tabla()
    clave, nombre = (d.get("clave") or "").strip().upper(), (d.get("nombre") or "").strip().upper()
    if not clave or not nombre:
        raise ValueError("Clave y nombre son obligatorios.")
    campos = ("clave", "nombre", "host", "puerto", "usuario_db", "clave_db", "base", "usuario_app", "clave_app",
              "zona", "activo")
    vals = [clave, nombre, (d.get("host") or "").strip() or None, int(num(d.get("puerto")) or 3306),
            (d.get("usuario_db") or "").strip() or None, d.get("clave_db") or None,
            (d.get("base") or "").strip() or None, (d.get("usuario_app") or "").strip() or None,
            d.get("clave_app") or None, d.get("zona") or TZ, "1" if d.get("activo") == "1" else "0"]
    c = conectar(conf_control())
    try:
        with c.cursor() as cur:
            if id_:
                cur.execute(f"UPDATE {TABLA_SUC} SET " + ", ".join(f"{x} = %s" for x in campos) + " WHERE id = %s",
                            (*vals, id_))
            else:
                cur.execute(f"INSERT INTO {TABLA_SUC} ({', '.join(campos)}) VALUES ({', '.join(['%s'] * len(campos))})",
                            vals)
    except pymysql.err.IntegrityError:
        raise ValueError(f"Ya existe otra sucursal con la clave {clave}.")
    finally:
        c.close()


def borrar_sucursal(id_):
    c = conectar(conf_control())
    try:
        with c.cursor() as cur:
            cur.execute(f"DELETE FROM {TABLA_SUC} WHERE id = %s", (id_,))
    finally:
        c.close()


def probar_sucursal(d):
    try:
        c = conectar(conf_sucursal(d))
        try:
            with c.cursor() as cur:
                cur.execute("SELECT COUNT(*) n, MAX(fechat) ult FROM VEARMA01")
                r = cur.fetchone()
        finally:
            c.close()
        ult = f" · última venta {r['ult']:%d/%m/%Y %H:%M}" if r["ult"] else ""
        return True, f"Conecta. VEARMA01 con {int(r['n']):,} documentos{ult}."
    except Exception as e:
        return False, str(e)


# ───────────────────────── lecturas de una sucursal ─────────────────────────
def dia_en_curso(cur):
    """Día operativo abierto (VEARDI01); si no hay, hoy."""
    try:
        cur.execute("SELECT dia_abrio FROM VEARDI01 WHERE status = 'ABIERTO' ORDER BY id DESC LIMIT 1")
        r = cur.fetchone()
        if r and r["dia_abrio"]:
            v = r["dia_abrio"]
            return v.date() if isinstance(v, datetime) else v if isinstance(v, date) else \
                datetime.strptime(str(v)[:10], "%Y-%m-%d").date()
    except Exception:
        pass
    return ahora().date()


def _resumen_vacio():
    return {"venta": 0.0, "docs": 0, "ticket": 0.0, "importe": 0.0, "descuentos": 0.0, "impuestos": 0.0,
            "efectivo": 0.0, "tarjeta": 0.0, "transferencia": 0.0, "credito": 0.0,
            "por_tipo": {k: [0, 0.0] for k in TIPOS}, "canc_n": 0, "canc_imp": 0.0,
            "coti_n": 0, "coti_imp": 0.0, "por_hora": {}, "por_vendedor": {}, "por_cajero": {}, "clientes": 0}


def _sumar_doc(t, d):
    folio = str(d["folio"] or "")
    neto = num(d["neto"])
    tipo = folio[:1].upper()
    if tipo == "C":
        t["coti_n"] += 1
        t["coti_imp"] += neto
        return
    if cancelado(d["bandera"]):
        t["canc_n"] += 1
        t["canc_imp"] += neto
        return
    cred = max(0.0, num(d["credito"]) - num(d["abono"]))
    tar, tra = num(d["tarjeta"]), num(d["transferencia"])
    t["venta"] += neto
    t["docs"] += 1
    t["importe"] += num(d["importe"])
    t["descuentos"] += num(d["descuentos"])
    t["impuestos"] += num(d["impuestos"])
    t["tarjeta"] += tar
    t["transferencia"] += tra
    t["credito"] += cred
    t["efectivo"] += max(0.0, neto - tar - tra - cred)
    if tipo in t["por_tipo"]:
        t["por_tipo"][tipo][0] += 1
        t["por_tipo"][tipo][1] += neto
    if d["fechat"]:
        h = d["fechat"].hour
        t["por_hora"][h] = t["por_hora"].get(h, 0.0) + neto
    for llave, campo in (("por_vendedor", "vendedor"), ("por_cajero", "cajero")):
        k = str(d[campo] or "").strip() or "—"
        x = t[llave].setdefault(k, [0, 0.0])
        x[0] += 1
        x[1] += neto


def _cerrar_resumen(t):
    t["ticket"] = t["venta"] / t["docs"] if t["docs"] else 0.0
    return t


def leer_resumen(s, fecha=None):
    c = conectar(conf_sucursal(s))
    avisos = []
    try:
        with c.cursor() as cur:
            corte = dia_en_curso(cur)
            fecha = fecha or corte
            f1 = datetime.combine(fecha, datetime.min.time())
            f2 = f1 + timedelta(days=1)
            cur.execute("""SELECT folio, fechat, importe, descuentos, impuestos, neto, tarjeta, transferencia,
                                  credito, abono, cliente, nombre_cliente, vendedor, cajero, caja, turno,
                                  bandera, formapago
                           FROM VEARMA01 WHERE fechat >= %s AND fechat < %s ORDER BY fechat, folio""", (f1, f2))
            docs = list(cur.fetchall())
            productos, error_prod = {}, None
            try:
                cur.execute("""SELECT LEFT(folio_mov, 10) folio, codigo, descripcion, cantidad, precio
                               FROM VEARMO01 WHERE fechat >= %s AND fechat < %s""", (f1, f2))
                detalle = cur.fetchall()
                fuera = {str(d["folio"] or "") for d in docs
                         if cancelado(d["bandera"]) or str(d["folio"] or "")[:1].upper() == "C"}
                for m in detalle:
                    fol = str(m["folio"] or "")
                    if fol in fuera or fol[:1].upper() == "C":
                        continue
                    cod = str(m["codigo"] or "").strip()
                    x = productos.setdefault(cod, {"codigo": cod, "descripcion": str(m["descripcion"] or cod).strip(),
                                                   "cantidad": 0.0, "importe": 0.0, "docs": set()})
                    x["cantidad"] += num(m["cantidad"])
                    x["importe"] += num(m["cantidad"]) * num(m["precio"])
                    x["docs"].add(fol)
            except Exception as e:
                error_prod = str(e)
    finally:
        c.close()

    t = _resumen_vacio()
    for d in docs:
        _sumar_doc(t, d)
    t["clientes"] = len({str(d["cliente"] or "") for d in docs
                         if not cancelado(d["bandera"]) and str(d["folio"] or "")[:1] != "C"})
    _cerrar_resumen(t)
    lista_docs = [{"folio": str(d["folio"] or ""), "fecha": d["fechat"], "neto": num(d["neto"]),
                   "cliente": f"{str(d['cliente'] or '').strip()} {str(d['nombre_cliente'] or '').strip()}".strip(),
                   "vendedor": str(d["vendedor"] or "").strip(), "cajero": str(d["cajero"] or "").strip(),
                   "credito": max(0.0, num(d["credito"]) - num(d["abono"])), "tarjeta": num(d["tarjeta"]),
                   "cancelado": cancelado(d["bandera"]), "sucursal": ""} for d in docs]
    prods = sorted(({**x, "docs": len(x["docs"])} for x in productos.values()),
                   key=lambda x: -x["importe"])
    if fecha != corte:
        avisos.append(f"Viendo el {fecha:%d/%m/%Y}; el día abierto es el {corte:%d/%m/%Y}.")
    return {"t": t, "docs": lista_docs, "productos": prods, "error_productos": error_prod, "fecha": fecha,
            "corte": corte, "es_corte": fecha == corte, "hora": ahora(), "avisos": avisos, "consolidado": False}


def leer_documento(s, folio):
    c = conectar(conf_sucursal(s))
    try:
        with c.cursor() as cur:
            cur.execute("""SELECT codigo, descripcion, cantidad, precio, hora FROM VEARMO01
                           WHERE folio_mov LIKE %s ORDER BY folio_mov""", (folio + "%",))
            filas = cur.fetchall()
            cur.execute("SELECT neto, bandera, nombre_cliente, vendedor, fechat FROM VEARMA01 WHERE folio = %s LIMIT 1",
                        (folio,))
            enc = cur.fetchone() or {}
    finally:
        c.close()
    partidas = [{"codigo": str(f["codigo"] or "").strip(), "descripcion": str(f["descripcion"] or "").strip(),
                 "cantidad": num(f["cantidad"]), "importe": num(f["cantidad"]) * num(f["precio"]),
                 "hora": str(f["hora"] or "")[:5]} for f in filas]
    return {"partidas": partidas, "neto": num(enc.get("neto")), "cancelado": cancelado(enc.get("bandera")),
            "cliente": str(enc.get("nombre_cliente") or "").strip(), "vendedor": str(enc.get("vendedor") or "").strip(),
            "fecha": enc.get("fechat")}


# ───────────────────────── consolidado ─────────────────────────
def leer_consolidado(lista, fecha=None):
    resultados = {}

    def uno(s):
        try:
            resultados[s["clave"]] = leer_resumen(s, fecha)
        except Exception as e:
            resultados[s["clave"]] = e

    hilos = [threading.Thread(target=uno, args=(s,), daemon=True) for s in lista]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(120)

    t = _resumen_vacio()
    filas, docs, prods, avisos, fechas = [], [], {}, [], set()
    for s in lista:
        r = resultados.get(s["clave"])
        nombre = f"{s['clave']} {s['nombre']}"
        if not isinstance(r, dict):
            filas.append({"sucursal": nombre, "error": str(r or "sin respuesta")})
            avisos.append(f"{nombre}: no respondió")
            continue
        rt = r["t"]
        fechas.add(r["fecha"])
        for k in ("venta", "docs", "importe", "descuentos", "impuestos", "efectivo", "tarjeta", "transferencia",
                  "credito", "canc_n", "canc_imp", "coti_n", "coti_imp", "clientes"):
            t[k] += rt[k]
        for k, (n, imp) in rt["por_tipo"].items():
            t["por_tipo"][k][0] += n
            t["por_tipo"][k][1] += imp
        for h, imp in rt["por_hora"].items():
            t["por_hora"][h] = t["por_hora"].get(h, 0.0) + imp
        for llave in ("por_vendedor", "por_cajero"):
            for k, (n, imp) in rt[llave].items():
                x = t[llave].setdefault(f"{s['clave']}·{k}", [0, 0.0])
                x[0] += n
                x[1] += imp
        filas.append({"sucursal": nombre, "error": None, "fecha": r["fecha"], **_cerrar_resumen(dict(rt))})
        for d in r["docs"]:
            docs.append({**d, "sucursal": s["clave"]})
        for p in r["productos"]:
            k = p["descripcion"].upper()
            x = prods.setdefault(k, {"codigo": "", "descripcion": p["descripcion"], "cantidad": 0.0,
                                     "importe": 0.0, "docs": 0, "sucursales": set()})
            x["cantidad"] += p["cantidad"]
            x["importe"] += p["importe"]
            x["docs"] += p["docs"]
            x["sucursales"].add(s["clave"])
    _cerrar_resumen(t)
    docs.sort(key=lambda d: d["fecha"] or datetime.min)
    lista_prods = sorted(({**x, "codigo": "Suc. " + ", ".join(sorted(x["sucursales"]))} for x in prods.values()),
                         key=lambda x: -x["importe"])
    for p in lista_prods:
        p.pop("sucursales", None)
    return {"t": t, "filas": filas, "docs": docs, "productos": lista_prods, "fechas": sorted(fechas),
            "fecha": fecha or (min(fechas) if fechas else ahora().date()), "hora": ahora(),
            "avisos": avisos, "consolidado": True}


# ───────────────────────── existencias (INARMA01 + INARAR01) ─────────────────────────
SQL_EXIST = """
    SELECT A.codigo, A.descripcion, A.unidad, A.lista1,
           (IFNULL(B.saldoinicial,0) + IFNULL(B.entradas,0) - IFNULL(B.salidas,0)) AS existencia,
           (IFNULL(B.impocostoinic,0) + IFNULL(B.impoentradas,0) - IFNULL(B.imposalidas,0)) AS valor,
           IFNULL(B.ultimo_costo,0) AS ultimo_costo, B.ultima_venta
    FROM INARMA01 A
    LEFT JOIN INARAR01 B ON A.codigo = B.codigo
"""


def leer_existencias(s, texto="", filtro="todos", limite=300):
    """Busca por código o descripción (todas las palabras). filtro: todos · con · sin · negativos."""
    where, params = [], []
    for palabra in (texto or "").upper().split()[:5]:
        where.append("(A.codigo LIKE %s OR UPPER(A.descripcion) LIKE %s)")
        params += [f"%{palabra}%", f"%{palabra}%"]
    exist = "(IFNULL(B.saldoinicial,0) + IFNULL(B.entradas,0) - IFNULL(B.salidas,0))"
    if filtro == "con":
        where.append(f"{exist} > 0.0005")
    elif filtro == "sin":
        where.append(f"ABS({exist}) <= 0.0005")
    elif filtro == "negativos":
        where.append(f"{exist} < -0.0005")
    sql = SQL_EXIST + (" WHERE " + " AND ".join(where) if where else "") + \
        f" ORDER BY A.descripcion LIMIT {int(limite) + 1}"
    c = conectar(conf_sucursal(s))
    try:
        with c.cursor() as cur:
            cur.execute(sql, params)
            filas = cur.fetchall()
    finally:
        c.close()
    res = []
    for f in filas[:limite]:
        ex = num(f["existencia"])
        res.append({"codigo": str(f["codigo"] or "").strip(), "descripcion": str(f["descripcion"] or "").strip(),
                    "unidad": str(f["unidad"] or "").strip(), "precio": num(f["lista1"]), "existencia": ex,
                    "costo_prom": num(f["valor"]) / ex if ex > 0.0005 else num(f["ultimo_costo"]),
                    "ultima_venta": f["ultima_venta"]})
    return res, len(filas) > limite


def leer_existencias_todas(lista, texto="", filtro="todos", limite=200):
    """Consolidado: un renglón por código con la existencia de cada sucursal."""
    resultados = {}

    def uno(s):
        try:
            resultados[s["clave"]] = leer_existencias(s, texto, "todos" if filtro != "todos" else filtro, limite)
        except Exception as e:
            resultados[s["clave"]] = e

    hilos = [threading.Thread(target=uno, args=(s,), daemon=True) for s in lista]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(90)
    por_codigo, errores, cortado = {}, [], False
    for s in lista:
        r = resultados.get(s["clave"])
        if not isinstance(r, tuple):
            errores.append(f"{s['clave']} {s['nombre']}: {r or 'sin respuesta'}")
            continue
        filas, mas = r
        cortado = cortado or mas
        for f in filas:
            x = por_codigo.setdefault(f["codigo"], {"codigo": f["codigo"], "descripcion": f["descripcion"],
                                                    "unidad": f["unidad"], "precio": f["precio"],
                                                    "por_suc": {}, "existencia": 0.0})
            x["por_suc"][s["clave"]] = f["existencia"]
            x["existencia"] += f["existencia"]
    filas = sorted(por_codigo.values(), key=lambda x: x["descripcion"])
    if filtro == "con":
        filas = [x for x in filas if x["existencia"] > 0.0005]
    elif filtro == "sin":
        filas = [x for x in filas if abs(x["existencia"]) <= 0.0005]
    elif filtro == "negativos":
        filas = [x for x in filas if any(v < -0.0005 for v in x["por_suc"].values())]
    return filas, cortado, errores
