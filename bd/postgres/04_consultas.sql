-- =============================================================================
-- DogTrips · PostgreSQL · Consultas principales y su plan de ejecucion
--
-- Cada consulta es una que de verdad hace el sistema (API o Streamlit). Con
-- EXPLAIN (ANALYZE, BUFFERS) PostgreSQL la ejecuta y dice COMO la resolvio:
-- si uso un indice ("Index Scan") o tuvo que leer toda la tabla ("Seq Scan").
--
-- Ejecutar:  psql "$DATABASE_URL_LECTOR" -f bd/postgres/04_consultas.sql
-- (solo lectura: basta el usuario dogtrips_lector)
-- =============================================================================

-- En tablas tan chicas PostgreSQL a veces prefiere leer todo (es mas barato
-- que abrir el indice). Para VER que el indice sirve, se le pide que no use
-- lecturas completas en esta sesion. En produccion no se toca.
SET enable_seqscan = off;

-- 1. "Mis reservas" (app): las reservas de un dueno, de la mas nueva a la mas
--    vieja. Usa reserva_dueno_inicio_idx (dueno_id, inicio DESC): el indice ya
--    viene ordenado, no hay paso de ordenamiento.
EXPLAIN (ANALYZE, BUFFERS)
SELECT r.id, r.inicio, r.estado, r.costo, p.nombre AS paseador
FROM reserva r
JOIN paseador p ON p.id = r.paseador_id
WHERE r.dueno_id = 5
ORDER BY r.inicio DESC;

-- 2. Revision de choque al reservar (services.crear_reserva): reservas activas
--    del paseador que se traslapan con el horario pedido. La resuelve el
--    indice GiST que crea la restriccion reserva_sin_traslape.
EXPLAIN (ANALYZE, BUFFERS)
SELECT 1
FROM reserva
WHERE paseador_id = 1
  AND estado IN ('pendiente', 'confirmada')
  AND tstzrange(inicio, fin, '[)') && tstzrange('2026-12-02 10:30-06', '2026-12-02 11:30-06', '[)');

-- 3. Borrar una mascota: ¿tiene paseos? Usa reserva_mascota_mascota_idx.
EXPLAIN (ANALYZE, BUFFERS)
SELECT EXISTS (SELECT 1 FROM reserva_mascota WHERE mascota_id = 10);

-- 4. Mapa de la app: paseadores activos. Usa el indice parcial
--    paseador_activos_idx, que solo contiene a los activos.
EXPLAIN (ANALYZE, BUFFERS)
SELECT id, nombre, latitud, longitud, tarifa_hora
FROM paseador
WHERE activo
ORDER BY id;

-- 5. Reporte de administracion (Streamlit): ingresos y paseos por paseador.
--    Aqui SI lee toda la tabla reserva (Seq Scan) y es lo correcto: casi
--    todas las reservas estan completadas, asi que un indice por estado no
--    ahorraria lecturas. Un indice ayuda cuando filtra pocas filas de muchas.
EXPLAIN (ANALYZE, BUFFERS)
SELECT p.nombre, count(*) AS paseos, sum(r.costo) AS ingresos
FROM reserva r
JOIN paseador p ON p.id = r.paseador_id
WHERE r.estado = 'completada'
GROUP BY p.nombre
ORDER BY ingresos DESC;

RESET enable_seqscan;
