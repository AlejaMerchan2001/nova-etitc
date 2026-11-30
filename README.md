# Nova: asistente virtual de la ETITC

Chatbot con respuestas predefinidas, disponible 24/7, con botón de urgencias, chat en vivo con un asesor en horario administrativo (lunes a viernes, 8:00 a.m. a 5:00 p.m., hora Colombia) y un panel de administración para los asesores.

## Tecnologías
- **Python + Flask**: servidor, API REST, condición de horario y sesiones del panel.
- **PostgreSQL** (en Render) o **SQLite** (en local, sin instalar nada): estudiantes, solicitudes, conversaciones y mensajes.
- **HTML + Jinja**: páginas del chat y del panel (`templates/`).
- **CSS**: diseño (`static/css/`).
- **JavaScript**: interacción del chat y del panel con `fetch` (`static/js/`).

## Cómo ejecutarlo en local
```bash
pip install -r requirements.txt
python app.py
```
- Chat: http://127.0.0.1:5000
- Panel de asesores: http://127.0.0.1:5000/admin

Sin la variable `DATABASE_URL` se usa el archivo `nova.db` (SQLite). Con `DATABASE_URL=postgresql://…` se usa PostgreSQL.

## Credenciales del panel
| Usuario | Contraseña |
|---|---|
| `admin` | `Nova2026*` |

Están escritas en `app.py` (`USUARIO_ADMIN` y `CLAVE_ADMIN`) porque es un prototipo académico. En un sistema real irían cifradas en la base de datos.

## Base de datos
El DDL está en `schema.sql`. La aplicación lo ejecuta cada vez que arranca (`crearEsquema()` en `baseDatos.py`). Como usa `CREATE TABLE IF NOT EXISTS`, crea las tablas la primera vez y después no cambia nada. La primera vez también carga unos casos de demostración para que el panel no esté vacío.

```
estudiantes ──┬──< solicitudes          (radicados del formulario y urgencias)
              └──< conversaciones >── asesores
                        └──< mensajes   (estudiante, asesor o sistema)
```

| Tabla | Qué guarda |
|---|---|
| `estudiantes` | Nombre, correo (único) y documento. Un mismo correo agrupa todos sus casos. |
| `solicitudes` | Radicado, tema, mensaje, prioridad y estado (Pendiente, En proceso, Resuelta). |
| `asesores` | Usuario y nombre del asesor que atiende. |
| `conversaciones` | Chat en vivo: estudiante, asesor, tema y estado (En espera, En atención, Cerrada). |
| `mensajes` | Cada mensaje de una conversación, con su autor y hora. |

## Cómo funciona
1. El estudiante elige un tema del menú o escribe su pregunta; Python busca palabras clave en `respuestas.json`.
2. El botón rojo de urgencias funciona en cualquier momento.
3. Si pide asesor, Python revisa la hora de Bogotá:
   - **En horario**: pide nombre, correo y tema, crea una conversación y la pone en fila. El chat del estudiante consulta cada 3 segundos si hay respuestas.
   - **Fuera de horario**: muestra el formulario y entrega un radicado.
4. En el panel, el asesor ve la fila, abre la conversación, responde (también con respuestas rápidas) y la cierra. El estudiante ve todo en vivo.
5. En el dashboard se cambian los estados de las solicitudes y se ven los indicadores, que se actualizan cada 10 segundos.

## Endpoints (API)
| Método | Ruta | Qué hace |
|---|---|---|
| GET | `/api/nodo/<id>` | Devuelve una respuesta y sus opciones |
| POST | `/api/mensaje` | Busca palabras clave en el texto escrito |
| GET | `/api/horario?simular=enHorario\|fueraHorario` | Dice si hay asesores disponibles |
| POST | `/api/solicitud` | Valida y guarda una solicitud, devuelve el radicado |
| POST | `/api/conversacion` | Abre un chat con asesor (solo en horario) |
| GET | `/api/conversacion/<codigo>?desde=<id>` | Estado del chat y mensajes nuevos |
| POST | `/api/conversacion/<codigo>/mensajes` | El estudiante envía un mensaje |
| GET/POST | `/admin/login` | Ingreso al panel |
| GET | `/admin` | Dashboard |
| GET | `/admin/conversacion/<codigo>` | Vista del asesor para un chat |
| POST | `/api/admin/conversacion/<codigo>/mensajes` | El asesor responde |
| POST | `/api/admin/conversacion/<codigo>/cerrar` | El asesor cierra el chat |
| POST | `/api/admin/solicitud/<id>/estado` | Cambia el estado de una solicitud |

Las rutas `/admin` y `/api/admin/…` exigen haber iniciado sesión.

## Estructura
```
nova-etitc/
├── app.py               # Servidor Flask: rutas del chat y del panel
├── baseDatos.py         # Conexión a PostgreSQL o SQLite y ejecución del DDL
├── schema.sql           # DDL: tablas, relaciones e índices
├── respuestas.json      # Árbol de preguntas y respuestas (editable)
├── requirements.txt
├── render.yaml          # Servicio web + base de datos PostgreSQL en Render
├── templates/
│   ├── index.html       # Chat del estudiante
│   ├── login.html       # Ingreso al panel
│   ├── admin.html       # Dashboard
│   ├── conversacion.html# Chat del asesor
│   └── _barra.html      # Barra superior del panel
└── static/
    ├── css/style.css    # Chat
    ├── css/admin.css    # Panel
    ├── js/chat.js       # Chat del estudiante
    ├── js/admin.js      # Dashboard
    ├── js/asesor.js     # Chat del asesor
    └── img/nova.svg     # Ícono de Nova
```

## Publicación en Render
`render.yaml` describe el servicio web y una base de datos PostgreSQL gratuita (`nova-db`). Render pasa la conexión en `DATABASE_URL` y, al arrancar, la aplicación crea las tablas sola. La base de datos gratuita de Render vence a los 30 días; después hay que crear otra o pasar a un plan pago.
