-- =============================================================================
-- DogTrips · 02_roles_privilegios.sql — modelo de seguridad de PostgreSQL.
--
-- Dos niveles, como en clase:
--   ROLES (grupos, sin login)  -> tienen los privilegios.
--   USUARIOS (con login)       -> heredan los privilegios de su rol.
-- Asi, si manana entra otro administrador, se crea su usuario y se mete al
-- rol; no se repiten GRANTs.
--
--   rol_api     el API de Django: solo lo que la app necesita.
--   rol_admin   la interfaz Streamlit: administra datos, pero NO cambia la
--               estructura (no puede crear ni borrar tablas).
--   rol_lector  reportes/consultas: solo SELECT.
--
-- Las contrasenas NO estan en este archivo: llegan como variables de psql.
--   psql "$DATABASE_URL_ADMIN" -v pass_api=... -v pass_admin=... -v pass_lector=... \
--        -f bd/postgres/02_roles_privilegios.sql
-- (bd/postgres/aplicar.py lo hace leyendo el .env).
--
-- Se corre DESPUES de 01_esquema.sql: si el esquema se recrea, los permisos
-- sobre las tablas viejas se pierden y hay que volver a otorgarlos.
-- =============================================================================

\set ON_ERROR_STOP on

-- 1. Roles y usuarios (se crean solo si no existen: el script es repetible).
DO $$
DECLARE
    r text;
BEGIN
    FOREACH r IN ARRAY ARRAY['rol_api', 'rol_admin', 'rol_lector'] LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('CREATE ROLE %I NOLOGIN', r);
        END IF;
    END LOOP;
    FOREACH r IN ARRAY ARRAY['dogtrips_api', 'dogtrips_admin', 'dogtrips_lector'] LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('CREATE ROLE %I LOGIN', r);
        END IF;
    END LOOP;
END
$$;

ALTER ROLE dogtrips_api    PASSWORD :'pass_api'    CONNECTION LIMIT 20;
ALTER ROLE dogtrips_admin  PASSWORD :'pass_admin'  CONNECTION LIMIT 5;
ALTER ROLE dogtrips_lector PASSWORD :'pass_lector' CONNECTION LIMIT 5;

GRANT rol_api    TO dogtrips_api;
GRANT rol_admin  TO dogtrips_admin;
GRANT rol_lector TO dogtrips_lector;

-- Una consulta descontrolada no debe tumbar la base: tope de tiempo por rol.
ALTER ROLE dogtrips_api    SET statement_timeout = '10s';
ALTER ROLE dogtrips_lector SET statement_timeout = '30s';
-- Si una transaccion se queda abierta (y con candados), se corta sola.
ALTER ROLE dogtrips_api    SET idle_in_transaction_session_timeout = '15s';

-- 2. Se parte de cero: nadie tiene nada que no se le de explicitamente.
REVOKE ALL ON ALL TABLES    IN SCHEMA public FROM PUBLIC, rol_api, rol_admin, rol_lector;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC, rol_api, rol_admin, rol_lector;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

GRANT CONNECT ON DATABASE neondb TO rol_api, rol_admin, rol_lector;
GRANT USAGE   ON SCHEMA public   TO rol_api, rol_admin, rol_lector;

-- 3. rol_api: minimo privilegio.
GRANT SELECT, INSERT, UPDATE         ON dueno           TO rol_api;
GRANT SELECT, INSERT, UPDATE, DELETE ON mascota         TO rol_api;
-- Reservas: se crean y se cancelan (UPDATE), nunca se borran: quedan como historial.
GRANT SELECT, INSERT, UPDATE         ON reserva         TO rol_api;
GRANT SELECT, INSERT                 ON reserva_mascota TO rol_api;
-- Paseadores: solo lectura... salvo UNA columna. SELECT ... FOR UPDATE (el
-- candado que evita la doble reserva) exige permiso UPDATE en al menos una
-- columna; se da solo sobre el contador de paseos, no sobre tarifa ni nombre.
GRANT SELECT                         ON paseador        TO rol_api;
GRANT UPDATE (paseos_hechos)         ON paseador        TO rol_api;

-- 4. rol_admin: todos los datos, ninguna estructura (no tiene CREATE ni es duenio).
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO rol_admin;

-- 5. rol_lector: solo consultar.
GRANT SELECT ON ALL TABLES IN SCHEMA public TO rol_lector;

-- 6. Las columnas id son IDENTITY: insertar pide la siguiente cifra a su secuencia.
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO rol_api, rol_admin;

-- Comprobacion rapida: que puede hacer cada rol.
SELECT grantee, table_name, string_agg(privilege_type, ', ' ORDER BY privilege_type) AS privilegios
FROM information_schema.role_table_grants
WHERE grantee IN ('rol_api', 'rol_admin', 'rol_lector')
GROUP BY grantee, table_name
ORDER BY grantee, table_name;
