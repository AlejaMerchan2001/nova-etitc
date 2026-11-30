"""
Nova, asistente virtual de la ETITC: chatbot con respuestas predefinidas 24/7,
chat con asesor en horario administrativo y panel de administración.

Ejecutar en local (usa SQLite):
    pip install -r requirements.txt
    python app.py
    Abrir http://127.0.0.1:5000 (chat) y http://127.0.0.1:5000/admin (panel)

En Render se define DATABASE_URL y la aplicación usa PostgreSQL.
"""

import json
import os
import random
import re
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, redirect, render_template, request, session, url_for

from baseDatos import consultarTodos, consultarUno, conectar, crearEsquema, ejecutar, motorActual

ZONA_HORARIA = ZoneInfo("America/Bogota")
DIAS_HABILES = [0, 1, 2, 3, 4]  # 0 = lunes, 4 = viernes
HORA_INICIO = 8
HORA_FIN = 17
CONTACTO_BIENESTAR = "Bienestar Universitario: bienestar@itc.edu.co, PBX 601 344 3000 ext. 283"

# Credenciales del panel (prototipo académico: quemadas en el código a propósito).
USUARIO_ADMIN = "admin"
CLAVE_ADMIN = "Nova2026*"

TEMAS = ["Pagos y matrícula", "Certificados", "Plataformas", "Admisiones", "Otro"]
ESTADOS_SOLICITUD = ["Pendiente", "En proceso", "Resuelta"]
PATRON_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
RUTA_BASE = Path(__file__).parent

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "nova-etitc-clave-de-desarrollo")
app.permanent_session_lifetime = timedelta(hours=8)

with open(RUTA_BASE / "respuestas.json", encoding="utf-8") as archivo:
    datosChatbot = json.load(archivo)

nodos = datosChatbot["nodos"]
palabrasClave = [(re.compile(patron), idNodo) for patron, idNodo in datosChatbot["palabrasClave"]]


def ahora():
    return datetime.now(ZONA_HORARIA)


def horaActual(simular=None):
    """'simular' permite mostrar las dos ramas de la condición de horario en la sustentación."""
    if simular == "enHorario":
        return datetime(2026, 10, 13, 10, 0, tzinfo=ZONA_HORARIA)
    if simular == "fueraHorario":
        return datetime(2026, 10, 17, 21, 30, tzinfo=ZONA_HORARIA)
    return ahora()


def hayAsesores(fechaHora):
    return fechaHora.weekday() in DIAS_HABILES and HORA_INICIO <= fechaHora.hour < HORA_FIN


def generarCodigo(prefijo):
    return f"{prefijo}-{ahora():%Y%m%d}-{random.randint(1000, 9999)}"


def armarNodo(idNodo):
    nodo = nodos[idNodo]
    return {
        "id": idNodo,
        "texto": nodo["texto"].replace("{BIENESTAR}", CONTACTO_BIENESTAR),
        "tipo": nodo.get("tipo", "normal"),
        "opciones": nodo.get("opciones", []),
        "enlaces": nodo.get("enlaces", []),
    }


def guardarEstudiante(conexion, correo, nombre="", documento=""):
    """Crea el estudiante o completa sus datos si ya existía (se identifica por el correo)."""
    fila = consultarUno(
        conexion,
        """INSERT INTO estudiantes (nombre, correo, documento, creado_en) VALUES (%s, %s, %s, %s)
           ON CONFLICT (correo) DO UPDATE SET
               nombre = COALESCE(NULLIF(EXCLUDED.nombre, ''), estudiantes.nombre),
               documento = COALESCE(NULLIF(EXCLUDED.documento, ''), estudiantes.documento)
           RETURNING id""",
        (nombre, correo.lower(), documento, ahora()),
    )
    return fila["id"]


def agregarMensaje(conexion, conversacionId, autor, texto):
    momento = ahora()
    fila = consultarUno(
        conexion,
        "INSERT INTO mensajes (conversacion_id, autor, texto, enviado_en) VALUES (%s, %s, %s, %s) RETURNING id",
        (conversacionId, autor, texto, momento),
    )
    ejecutar(conexion, "UPDATE conversaciones SET actualizada_en = %s WHERE id = %s", (momento, conversacionId))
    return fila["id"]


def buscarConversacion(conexion, codigo):
    return consultarUno(
        conexion,
        """SELECT c.*, e.nombre AS estudiante, e.correo, a.nombre AS asesor
           FROM conversaciones c
           JOIN estudiantes e ON e.id = c.estudiante_id
           LEFT JOIN asesores a ON a.id = c.asesor_id
           WHERE c.codigo = %s""",
        (codigo,),
    )


def listarMensajes(conexion, conversacionId, desde=0):
    filas = consultarTodos(
        conexion,
        "SELECT id, autor, texto, enviado_en FROM mensajes WHERE conversacion_id = %s AND id > %s ORDER BY id",
        (conversacionId, desde),
    )
    return [{**fila, "enviado_en": fila["enviado_en"].astimezone(ZONA_HORARIA).strftime("%H:%M")} for fila in filas]


def posicionEnFila(conexion, conversacion):
    if conversacion["estado"] != "En espera":
        return 0
    fila = consultarUno(
        conexion,
        "SELECT COUNT(*) AS total FROM conversaciones WHERE estado = 'En espera' AND id <= %s",
        (conversacion["id"],),
    )
    return fila["total"]


def requiereAdmin(vista):
    @wraps(vista)
    def envoltura(*args, **kwargs):
        if not session.get("admin"):
            if request.path.startswith("/api/"):
                return jsonify({"error": "Inicia sesión en el panel."}), 401
            return redirect(url_for("iniciarSesion", siguiente=request.path))
        return vista(*args, **kwargs)
    return envoltura


@app.template_filter("fechaCorta")
def fechaCorta(valor):
    if not valor:
        return ""
    return valor.astimezone(ZONA_HORARIA).strftime("%d/%m %H:%M")


@app.template_filter("claseEstado")
def claseEstado(estado):
    return {"En espera": "espera", "En atención": "atencion", "Cerrada": "cerrada"}.get(estado, "")


# ---------- Chat del estudiante ----------

@app.route("/")
def inicio():
    return render_template("index.html")


@app.get("/api/nodo/<idNodo>")
def obtenerNodo(idNodo):
    if idNodo not in nodos:
        return jsonify({"error": "Esa opción no existe."}), 404
    return jsonify(armarNodo(idNodo))


@app.post("/api/mensaje")
def responderMensaje():
    texto = (request.get_json(silent=True) or {}).get("texto", "").lower()
    for patron, idNodo in palabrasClave:
        if patron.search(texto):
            if idNodo == "asesor":
                return jsonify({"accion": "asesor"})
            return jsonify({"accion": "nodo", "nodo": armarNodo(idNodo)})
    return jsonify({
        "accion": "nodo",
        "nodo": {
            "id": "sinRespuesta",
            "texto": "No encontré una respuesta exacta para eso. Elige un tema o habla con un asesor:",
            "tipo": "normal",
            "opciones": nodos["inicio"]["opciones"],
        },
    })


@app.get("/api/horario")
def consultarHorario():
    fechaHora = horaActual(request.args.get("simular"))
    return jsonify({"disponible": hayAsesores(fechaHora), "hora": fechaHora.strftime("%A %H:%M")})


@app.post("/api/solicitud")
def crearSolicitud():
    datos = request.get_json(silent=True) or {}
    campos = {clave: str(datos.get(clave, "")).strip() for clave in ("nombre", "correo", "documento", "tema", "mensaje")}
    esUrgente = bool(datos.get("urgente"))
    esConflicto = datos.get("tipo") == "conflicto"

    if esConflicto:
        if not campos["mensaje"]:
            return jsonify({"error": "Cuéntanos qué pasó para poder registrar el caso."}), 400
    elif not campos["nombre"] or not campos["documento"] or not campos["mensaje"]:
        return jsonify({"error": "Completa todos los campos para poder radicar."}), 400
    if not PATRON_CORREO.match(campos["correo"]):
        return jsonify({"error": "Revisa el correo: debe tener el formato nombre@dominio.com."}), 400

    if esConflicto:
        tema = "Conflicto con profesor"
    elif esUrgente:
        tema = "Urgencia"
    else:
        tema = campos["tema"] or "Otro"

    radicado = generarCodigo("URG" if esUrgente else "SOL")
    with conectar() as conexion:
        estudianteId = guardarEstudiante(conexion, campos["correo"], campos["nombre"], campos["documento"])
        ejecutar(
            conexion,
            """INSERT INTO solicitudes (radicado, estudiante_id, tema, mensaje, urgente, creada_en)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (radicado, estudianteId, tema, campos["mensaje"], esUrgente, ahora()),
        )
    return jsonify({"radicado": radicado, "correo": campos["correo"], "urgente": esUrgente}), 201


@app.post("/api/conversacion")
def crearConversacion():
    datos = request.get_json(silent=True) or {}
    nombre = str(datos.get("nombre", "")).strip()
    correo = str(datos.get("correo", "")).strip()
    tema = datos.get("tema") if datos.get("tema") in TEMAS else "Otro"

    if not hayAsesores(horaActual(datos.get("simular"))):
        return jsonify({"error": "Fuera del horario administrativo. Deja tu solicitud en el formulario."}), 409
    if len(nombre) < 3:
        return jsonify({"error": "Escribe tu nombre para que el asesor sepa con quién habla."}), 400
    if not PATRON_CORREO.match(correo):
        return jsonify({"error": "Revisa el correo: debe tener el formato nombre@dominio.com."}), 400

    codigo = generarCodigo("CHAT")
    with conectar() as conexion:
        estudianteId = guardarEstudiante(conexion, correo, nombre)
        momento = ahora()
        conversacion = consultarUno(
            conexion,
            """INSERT INTO conversaciones (codigo, estudiante_id, tema, creada_en, actualizada_en)
               VALUES (%s, %s, %s, %s, %s) RETURNING id, estado""",
            (codigo, estudianteId, tema, momento, momento),
        )
        agregarMensaje(conexion, conversacion["id"], "sistema", f"{nombre} entró a la fila. Tema: {tema}.")
        posicion = posicionEnFila(conexion, conversacion)
    return jsonify({"codigo": codigo, "posicion": posicion, "esperaMin": posicion * 3}), 201


@app.get("/api/conversacion/<codigo>")
def consultarConversacion(codigo):
    desde = request.args.get("desde", 0, type=int)
    with conectar() as conexion:
        conversacion = buscarConversacion(conexion, codigo)
        if not conversacion:
            return jsonify({"error": "No encontré esa conversación."}), 404
        return jsonify({
            "estado": conversacion["estado"],
            "asesor": conversacion["asesor"] if conversacion["asesor_id"] else None,
            "posicion": posicionEnFila(conexion, conversacion),
            "mensajes": listarMensajes(conexion, conversacion["id"], desde),
        })


@app.post("/api/conversacion/<codigo>/mensajes")
def enviarMensajeEstudiante(codigo):
    texto = str((request.get_json(silent=True) or {}).get("texto", "")).strip()
    if not texto:
        return jsonify({"error": "Escribe un mensaje."}), 400
    with conectar() as conexion:
        conversacion = buscarConversacion(conexion, codigo)
        if not conversacion:
            return jsonify({"error": "No encontré esa conversación."}), 404
        if conversacion["estado"] == "Cerrada":
            return jsonify({"error": "Esta conversación ya fue cerrada por el asesor."}), 409
        idMensaje = agregarMensaje(conexion, conversacion["id"], "estudiante", texto[:2000])
    return jsonify({"id": idMensaje}), 201


# ---------- Panel de administración ----------

@app.route("/admin/login", methods=["GET", "POST"])
def iniciarSesion():
    error = None
    if request.method == "POST":
        if request.form.get("usuario") == USUARIO_ADMIN and request.form.get("clave") == CLAVE_ADMIN:
            session.permanent = True
            session["admin"] = USUARIO_ADMIN
            siguiente = request.args.get("siguiente", "")
            return redirect(siguiente if siguiente.startswith("/admin") else url_for("verPanel"))
        error = "Usuario o contraseña incorrectos."
    return render_template("login.html", error=error)


@app.get("/admin/salir")
def cerrarSesion():
    session.clear()
    return redirect(url_for("iniciarSesion"))


def calcularResumen(conexion):
    inicioDia = ahora().replace(hour=0, minute=0, second=0, microsecond=0)
    conteo = lambda sql, parametros=(): consultarUno(conexion, sql, parametros)["total"]
    return {
        "enEspera": conteo("SELECT COUNT(*) AS total FROM conversaciones WHERE estado = 'En espera'"),
        "enAtencion": conteo("SELECT COUNT(*) AS total FROM conversaciones WHERE estado = 'En atención'"),
        "cerradasHoy": conteo(
            "SELECT COUNT(*) AS total FROM conversaciones WHERE estado = 'Cerrada' AND actualizada_en >= %s", (inicioDia,)),
        "pendientes": conteo("SELECT COUNT(*) AS total FROM solicitudes WHERE estado <> 'Resuelta'"),
        "urgentes": conteo("SELECT COUNT(*) AS total FROM solicitudes WHERE urgente AND estado <> 'Resuelta'"),
        "estudiantes": conteo("SELECT COUNT(*) AS total FROM estudiantes"),
        "mensajesHoy": conteo("SELECT COUNT(*) AS total FROM mensajes WHERE enviado_en >= %s", (inicioDia,)),
    }


def listarConversaciones(conexion):
    filas = consultarTodos(
        conexion,
        """SELECT c.codigo, c.tema, c.estado, c.creada_en, c.actualizada_en,
                  e.nombre AS estudiante, e.correo,
                  (SELECT COUNT(*) FROM mensajes m WHERE m.conversacion_id = c.id) AS total_mensajes,
                  (SELECT m.texto FROM mensajes m WHERE m.conversacion_id = c.id ORDER BY m.id DESC LIMIT 1) AS ultimo_mensaje
           FROM conversaciones c
           JOIN estudiantes e ON e.id = c.estudiante_id
           ORDER BY CASE c.estado WHEN 'En espera' THEN 0 WHEN 'En atención' THEN 1 ELSE 2 END, c.actualizada_en DESC
           LIMIT 50""",
    )
    return [{**fila, "actualizada": fechaCorta(fila["actualizada_en"])} for fila in filas]


@app.get("/admin")
@requiereAdmin
def verPanel():
    with conectar() as conexion:
        resumen = calcularResumen(conexion)
        conversaciones = listarConversaciones(conexion)
        solicitudes = consultarTodos(
            conexion,
            """SELECT s.*, e.nombre, e.correo, e.documento
               FROM solicitudes s JOIN estudiantes e ON e.id = s.estudiante_id
               ORDER BY CASE s.estado WHEN 'Resuelta' THEN 1 ELSE 0 END, s.urgente DESC, s.id DESC""",
        )
        porTema = consultarTodos(
            conexion,
            "SELECT tema, COUNT(*) AS total FROM solicitudes GROUP BY tema ORDER BY total DESC, tema",
        )
    return render_template(
        "admin.html", resumen=resumen, conversaciones=conversaciones, solicitudes=solicitudes,
        porTema=porTema, estados=ESTADOS_SOLICITUD, motor=motorActual(),
    )


@app.get("/api/admin/resumen")
@requiereAdmin
def consultarResumen():
    with conectar() as conexion:
        return jsonify({"resumen": calcularResumen(conexion), "conversaciones": listarConversaciones(conexion)})


@app.post("/api/admin/solicitud/<int:idSolicitud>/estado")
@requiereAdmin
def cambiarEstadoSolicitud(idSolicitud):
    estado = (request.get_json(silent=True) or {}).get("estado")
    if estado not in ESTADOS_SOLICITUD:
        return jsonify({"error": "Estado no válido."}), 400
    with conectar() as conexion:
        ejecutar(conexion, "UPDATE solicitudes SET estado = %s WHERE id = %s", (estado, idSolicitud))
    return jsonify({"estado": estado})


@app.get("/admin/conversacion/<codigo>")
@requiereAdmin
def verConversacion(codigo):
    with conectar() as conexion:
        conversacion = buscarConversacion(conexion, codigo)
        if not conversacion:
            return redirect(url_for("verPanel"))
        historial = consultarTodos(
            conexion,
            """SELECT codigo, tema, estado, creada_en FROM conversaciones
               WHERE estudiante_id = %s AND codigo <> %s ORDER BY id DESC""",
            (conversacion["estudiante_id"], codigo),
        )
        solicitudes = consultarTodos(
            conexion,
            "SELECT radicado, tema, estado, creada_en FROM solicitudes WHERE estudiante_id = %s ORDER BY id DESC",
            (conversacion["estudiante_id"],),
        )
    return render_template("conversacion.html", conversacion=conversacion, historial=historial, solicitudes=solicitudes)


@app.get("/api/admin/conversacion/<codigo>")
@requiereAdmin
def consultarConversacionAdmin(codigo):
    desde = request.args.get("desde", 0, type=int)
    with conectar() as conexion:
        conversacion = buscarConversacion(conexion, codigo)
        if not conversacion:
            return jsonify({"error": "No encontré esa conversación."}), 404
        return jsonify({"estado": conversacion["estado"], "mensajes": listarMensajes(conexion, conversacion["id"], desde)})


@app.post("/api/admin/conversacion/<codigo>/mensajes")
@requiereAdmin
def responderComoAsesor(codigo):
    texto = str((request.get_json(silent=True) or {}).get("texto", "")).strip()
    if not texto:
        return jsonify({"error": "Escribe una respuesta."}), 400
    with conectar() as conexion:
        conversacion = buscarConversacion(conexion, codigo)
        if not conversacion:
            return jsonify({"error": "No encontré esa conversación."}), 404
        if conversacion["estado"] == "Cerrada":
            return jsonify({"error": "La conversación está cerrada."}), 409
        if conversacion["estado"] == "En espera":
            asesor = consultarUno(conexion, "SELECT id, nombre FROM asesores WHERE usuario = %s", (session["admin"],))
            ejecutar(conexion, "UPDATE conversaciones SET estado = 'En atención', asesor_id = %s WHERE id = %s",
                     (asesor["id"], conversacion["id"]))
            agregarMensaje(conexion, conversacion["id"], "sistema", f"{asesor['nombre']} se unió a la conversación.")
        idMensaje = agregarMensaje(conexion, conversacion["id"], "asesor", texto[:2000])
    return jsonify({"id": idMensaje}), 201


@app.post("/api/admin/conversacion/<codigo>/cerrar")
@requiereAdmin
def cerrarConversacion(codigo):
    with conectar() as conexion:
        conversacion = buscarConversacion(conexion, codigo)
        if not conversacion:
            return jsonify({"error": "No encontré esa conversación."}), 404
        if conversacion["estado"] != "Cerrada":
            ejecutar(conexion, "UPDATE conversaciones SET estado = 'Cerrada' WHERE id = %s", (conversacion["id"],))
            agregarMensaje(conexion, conversacion["id"], "sistema", "El asesor cerró la conversación. ¡Gracias por escribirnos!")
    return jsonify({"estado": "Cerrada"})


def sembrarDatosDemo():
    """Carga algunos casos de ejemplo la primera vez, para que el panel no arranque vacío."""
    with conectar() as conexion:
        if consultarUno(conexion, "SELECT COUNT(*) AS total FROM estudiantes")["total"]:
            return
        base = ahora() - timedelta(hours=3)
        laura = guardarEstudiante(conexion, "laura.gomez@itc.edu.co", "Laura Gómez", "1012345678")
        andres = guardarEstudiante(conexion, "andres.rojas@itc.edu.co", "Andrés Rojas", "1023456789")
        camila = guardarEstudiante(conexion, "camila.diaz@gmail.com", "Camila Díaz", "1034567890")

        solicitudesDemo = [
            ("SOL", laura, "Certificados", "Necesito un certificado de notas para una beca. ¿Cuánto se demora?", False, "En proceso"),
            ("SOL", camila, "Admisiones", "Quiero homologar materias de otra institución. ¿Qué documentos necesito?", False, "Pendiente"),
            ("URG", andres, "Urgencia", "No puedo entrar a la plataforma y mañana tengo el parcial final.", True, "Pendiente"),
            ("SOL", andres, "Pagos y matrícula", "Pagué la matrícula pero en Academusoft sigue pendiente.", False, "Resuelta"),
        ]
        for indice, (prefijo, estudianteId, tema, mensaje, urgente, estado) in enumerate(solicitudesDemo):
            ejecutar(
                conexion,
                """INSERT INTO solicitudes (radicado, estudiante_id, tema, mensaje, urgente, estado, creada_en)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                (f"{prefijo}-DEMO-{indice + 1:04d}", estudianteId, tema, mensaje, urgente, estado,
                 base + timedelta(minutes=20 * indice)),
            )

        asesor = consultarUno(conexion, "SELECT id, nombre FROM asesores WHERE usuario = %s", (USUARIO_ADMIN,))
        conversacionesDemo = [
            ("CHAT-DEMO-0001", laura, "Certificados", "Cerrada", asesor["id"], [
                ("sistema", "Laura Gómez entró a la fila. Tema: Certificados."),
                ("estudiante", "Hola, ¿el certificado de notas tiene costo?"),
                ("sistema", f"{asesor['nombre']} se unió a la conversación."),
                ("asesor", "Hola, Laura. Sí, se paga en el portal de pagos y luego llenas el formulario oficial."),
                ("estudiante", "Perfecto, muchas gracias."),
                ("sistema", "El asesor cerró la conversación. ¡Gracias por escribirnos!"),
            ]),
            ("CHAT-DEMO-0002", andres, "Plataformas", "En espera", None, [
                ("sistema", "Andrés Rojas entró a la fila. Tema: Plataformas."),
                ("estudiante", "Buenas, no me deja entrar al aula virtual con mi correo institucional."),
            ]),
        ]
        for codigo, estudianteId, tema, estado, asesorId, mensajesDemo in conversacionesDemo:
            momento = base + timedelta(minutes=90)
            conversacion = consultarUno(
                conexion,
                """INSERT INTO conversaciones (codigo, estudiante_id, asesor_id, tema, estado, creada_en, actualizada_en)
                   VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id""",
                (codigo, estudianteId, asesorId, tema, estado, momento, momento),
            )
            for autor, texto in mensajesDemo:
                momento += timedelta(minutes=2)
                ejecutar(
                    conexion,
                    "INSERT INTO mensajes (conversacion_id, autor, texto, enviado_en) VALUES (%s, %s, %s, %s)",
                    (conversacion["id"], autor, texto, momento),
                )
            ejecutar(conexion, "UPDATE conversaciones SET actualizada_en = %s WHERE id = %s", (momento, conversacion["id"]))


crearEsquema()
sembrarDatosDemo()

if __name__ == "__main__":
    app.run(debug=True)
