-- =============================================================================
-- DogTrips · Base de datos relacional (PostgreSQL en Neon)
-- 01_esquema.sql — crea las tablas, restricciones e indices.
--
-- Se puede correr varias veces: borra y vuelve a crear todo.
--   psql "$DATABASE_URL_ADMIN" -f bd/postgres/01_esquema.sql
-- =============================================================================

BEGIN;

-- btree_gist permite mezclar en un mismo indice GiST una igualdad normal
-- (paseador_id =) con un traslape de rangos de tiempo (&&). Sin esta extension
-- no se puede escribir la restriccion anti-doble-reserva de la tabla reserva.
CREATE EXTENSION IF NOT EXISTS btree_gist;

DROP TABLE IF EXISTS reserva_mascota CASCADE;
DROP TABLE IF EXISTS reserva         CASCADE;
DROP TABLE IF EXISTS mascota         CASCADE;
DROP TABLE IF EXISTS paseador        CASCADE;
DROP TABLE IF EXISTS dueno           CASCADE;

-- -----------------------------------------------------------------------------
-- dueno: la persona que reserva paseos desde la app.
-- La app no manda contrasena: al registrarse recibe un token al azar. Aqui se
-- guarda solo su hash SHA-256, igual que el PIN en el telefono: si alguien roba
-- la base, no obtiene tokens que funcionen.
-- -----------------------------------------------------------------------------
CREATE TABLE dueno (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre      varchar(80)  NOT NULL CHECK (length(trim(nombre)) > 0),
    token_hash  char(64)     NOT NULL UNIQUE,
    creado_en   timestamptz  NOT NULL DEFAULT now()
);

-- -----------------------------------------------------------------------------
-- paseador: quien ofrece paseos. Lo administra DogTrips (Streamlit), no la app.
-- -----------------------------------------------------------------------------
CREATE TABLE paseador (
    id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nombre             varchar(80)   NOT NULL,
    zona               varchar(60)   NOT NULL,
    latitud            numeric(9,6)  NOT NULL CHECK (latitud  BETWEEN -90  AND 90),
    longitud           numeric(9,6)  NOT NULL CHECK (longitud BETWEEN -180 AND 180),
    calificacion       numeric(2,1)  NOT NULL DEFAULT 0 CHECK (calificacion BETWEEN 0 AND 5),
    paseos_hechos      integer       NOT NULL DEFAULT 0 CHECK (paseos_hechos >= 0),
    tarifa_hora        numeric(8,2)  NOT NULL CHECK (tarifa_hora > 0),
    experiencia_meses  integer       NOT NULL DEFAULT 0 CHECK (experiencia_meses >= 0),
    verificado         boolean       NOT NULL DEFAULT false,
    -- Lista de textos. jsonb y no una tabla aparte porque solo se muestra,
    -- nunca se filtra ni se une por habilidad.
    habilidades        jsonb         NOT NULL DEFAULT '[]'::jsonb
                                     CHECK (jsonb_typeof(habilidades) = 'array'),
    activo             boolean       NOT NULL DEFAULT true
);

-- -----------------------------------------------------------------------------
-- mascota: un perro de un dueno. La foto NO se guarda aqui: se queda en el
-- telefono. El servidor solo necesita lo que afecta la tarifa y al paseador.
-- -----------------------------------------------------------------------------
CREATE TABLE mascota (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dueno_id    bigint       NOT NULL REFERENCES dueno(id) ON DELETE CASCADE,
    nombre      varchar(40)  NOT NULL CHECK (length(trim(nombre)) > 0),
    raza        varchar(60)  NOT NULL,
    tamano      varchar(10)  NOT NULL CHECK (tamano IN ('pequeno', 'mediano', 'grande')),
    edad_meses  integer      NOT NULL CHECK (edad_meses BETWEEN 0 AND 360),
    notas       text         NOT NULL DEFAULT '',
    creado_en   timestamptz  NOT NULL DEFAULT now()
);

-- -----------------------------------------------------------------------------
-- reserva: un paseo solicitado.
-- -----------------------------------------------------------------------------
CREATE TABLE reserva (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dueno_id       bigint        NOT NULL REFERENCES dueno(id)    ON DELETE CASCADE,
    paseador_id    bigint        NOT NULL REFERENCES paseador(id) ON DELETE RESTRICT,
    inicio         timestamptz   NOT NULL,
    duracion_min   smallint      NOT NULL CHECK (duracion_min IN (30, 60, 90)),
    -- fin se guarda (no se calcula) porque la restriccion de abajo lo necesita
    -- como columna. El servicio lo llena: fin = inicio + duracion_min.
    fin            timestamptz   NOT NULL,
    instrucciones  text          NOT NULL DEFAULT '',
    estado         varchar(12)   NOT NULL DEFAULT 'confirmada'
                                 CHECK (estado IN ('pendiente', 'confirmada', 'completada', 'cancelada')),
    costo          numeric(10,2) NOT NULL CHECK (costo >= 0),
    creado_en      timestamptz   NOT NULL DEFAULT now(),
    version        integer       NOT NULL DEFAULT 1,

    CONSTRAINT reserva_fin_valido CHECK (fin > inicio),

    -- CONTROL DE CONCURRENCIA (nivel base de datos).
    -- "No pueden existir dos reservas activas del MISMO paseador cuyos
    -- horarios se traslapen". La base lo garantiza aunque dos peticiones
    -- lleguen en el mismo milisegundo: la segunda falla con el error 23P01
    -- (exclusion_violation) y el API responde 409.
    -- '[)' = el rango incluye el inicio y excluye el fin, asi un paseo de
    -- 10:00-11:00 y otro de 11:00-12:00 NO chocan.
    -- Las canceladas no cuentan: liberan el horario.
    CONSTRAINT reserva_sin_traslape EXCLUDE USING gist (
        paseador_id                    WITH =,
        tstzrange(inicio, fin, '[)')   WITH &&
    ) WHERE (estado IN ('pendiente', 'confirmada'))
);

-- -----------------------------------------------------------------------------
-- reserva_mascota: tabla intermedia. Una reserva lleva 1..n perros.
-- Guarda lo que pago cada perro (con su descuento) para que el desglose no
-- cambie si despues cambia la tarifa del paseador.
-- -----------------------------------------------------------------------------
CREATE TABLE reserva_mascota (
    reserva_id   bigint        NOT NULL REFERENCES reserva(id) ON DELETE CASCADE,
    mascota_id   bigint        NOT NULL REFERENCES mascota(id) ON DELETE RESTRICT,
    costo_perro  numeric(10,2) NOT NULL CHECK (costo_perro >= 0),
    PRIMARY KEY (reserva_id, mascota_id)
);

-- -----------------------------------------------------------------------------
-- Indices para las consultas que hace el API (ver 04_consultas.sql).
-- -----------------------------------------------------------------------------
-- "Mis mascotas" y "Mis reservas": siempre se filtra por dueno.
CREATE INDEX mascota_dueno_idx        ON mascota (dueno_id);
CREATE INDEX reserva_dueno_inicio_idx ON reserva (dueno_id, inicio DESC);
-- Borrar una mascota revisa si tiene reservas: sin este indice seria un
-- recorrido completo de reserva_mascota.
CREATE INDEX reserva_mascota_mascota_idx ON reserva_mascota (mascota_id);
-- El mapa solo pide paseadores activos.
CREATE INDEX paseador_activos_idx ON paseador (id) WHERE activo;

COMMIT;
