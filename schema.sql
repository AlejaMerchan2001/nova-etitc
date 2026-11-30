-- Esquema de Nova (PostgreSQL). La aplicación lo ejecuta al iniciar:
-- todas las sentencias usan IF NOT EXISTS / ON CONFLICT, así que se puede correr varias veces.

CREATE TABLE IF NOT EXISTS asesores (
    id          SERIAL PRIMARY KEY,
    usuario     VARCHAR(40)  NOT NULL UNIQUE,
    nombre      VARCHAR(120) NOT NULL,
    dependencia VARCHAR(120) NOT NULL
);

CREATE TABLE IF NOT EXISTS estudiantes (
    id        SERIAL PRIMARY KEY,
    nombre    VARCHAR(120),
    correo    VARCHAR(160) NOT NULL UNIQUE,
    documento VARCHAR(30),
    creado_en  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS solicitudes (
    id           SERIAL PRIMARY KEY,
    radicado     VARCHAR(30)  NOT NULL UNIQUE,
    estudiante_id INTEGER      NOT NULL REFERENCES estudiantes(id),
    tema         VARCHAR(60)  NOT NULL,
    mensaje      TEXT         NOT NULL,
    urgente      BOOLEAN      NOT NULL DEFAULT FALSE,
    estado       VARCHAR(20)  NOT NULL DEFAULT 'Pendiente'
                 CHECK (estado IN ('Pendiente', 'En proceso', 'Resuelta')),
    creada_en     TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS conversaciones (
    id            SERIAL PRIMARY KEY,
    codigo        VARCHAR(30)  NOT NULL UNIQUE,
    estudiante_id  INTEGER      NOT NULL REFERENCES estudiantes(id),
    asesor_id      INTEGER      REFERENCES asesores(id),
    tema          VARCHAR(60)  NOT NULL,
    estado        VARCHAR(20)  NOT NULL DEFAULT 'En espera'
                  CHECK (estado IN ('En espera', 'En atención', 'Cerrada')),
    creada_en      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    actualizada_en TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS mensajes (
    id             SERIAL PRIMARY KEY,
    conversacion_id INTEGER     NOT NULL REFERENCES conversaciones(id) ON DELETE CASCADE,
    autor          VARCHAR(15) NOT NULL CHECK (autor IN ('estudiante', 'asesor', 'sistema')),
    texto          TEXT        NOT NULL,
    enviado_en      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_solicitudes_estado ON solicitudes (estado);
CREATE INDEX IF NOT EXISTS idx_conversaciones_estado ON conversaciones (estado);
CREATE INDEX IF NOT EXISTS idx_mensajes_conversacion ON mensajes (conversacion_id, id);

INSERT INTO asesores (usuario, nombre, dependencia)
VALUES ('admin', 'Asesor de Atención al Ciudadano', 'Atención al Ciudadano')
ON CONFLICT (usuario) DO NOTHING;
