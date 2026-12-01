// =============================================================================
// DogTrips · Neo4j AuraDB · Creacion de la base no relacional
//
// Neo4j no tiene "tablas": los nodos se crean al insertarlos. Lo que si se
// declara antes es lo que la base debe GARANTIZAR (restricciones) y lo que
// debe encontrar rapido (indices).
//
// Ejecutar: uv run python bd/neo4j/aplicar.py  (corre este archivo sentencia
// por sentencia). Tambien se puede pegar en la consola de Aura (Query).
// =============================================================================

// --- Restricciones de unicidad -----------------------------------------------
// Cada una crea tambien un indice. Son las que permiten usar MERGE sin
// duplicar: dos sincronizaciones al mismo tiempo del mismo dueno no pueden
// crear dos nodos, porque la base rechaza el segundo.
// Los ids son los mismos que en PostgreSQL: own-<id>, dog-<id>, wlk-<id>, res-<id>.

CREATE CONSTRAINT owner_id  IF NOT EXISTS FOR (o:Owner)  REQUIRE o.id   IS UNIQUE;
CREATE CONSTRAINT dog_id    IF NOT EXISTS FOR (d:Dog)    REQUIRE d.id   IS UNIQUE;
CREATE CONSTRAINT walker_id IF NOT EXISTS FOR (w:Walker) REQUIRE w.id   IS UNIQUE;
CREATE CONSTRAINT walk_id   IF NOT EXISTS FOR (k:Walk)   REQUIRE k.id   IS UNIQUE;
CREATE CONSTRAINT zone_name IF NOT EXISTS FOR (z:Zone)   REQUIRE z.name IS UNIQUE;
CREATE CONSTRAINT trait_name IF NOT EXISTS FOR (t:Trait) REQUIRE t.name IS UNIQUE;
CREATE CONSTRAINT skill_name IF NOT EXISTS FOR (s:Skill) REQUIRE s.name IS UNIQUE;

// --- Indices para las consultas ----------------------------------------------
// Las consultas de compatibilidad filtran paseos por calificacion
// (k.rating >= 4) y la vista de administracion por estado.
CREATE INDEX walk_rating IF NOT EXISTS FOR (k:Walk) ON (k.rating);
CREATE INDEX walk_status IF NOT EXISTS FOR (k:Walk) ON (k.status);
// Buscar perros y paseadores por nombre desde la interfaz.
CREATE INDEX dog_name    IF NOT EXISTS FOR (d:Dog)    ON (d.name);
CREATE INDEX walker_name IF NOT EXISTS FOR (w:Walker) ON (w.name);

// --- Modelo (referencia) -----------------------------------------------------
// (:Owner)-[:OWNS]->(:Dog)              mismo dueno y perro que en Postgres
// (:Owner)-[:LIVES_IN]->(:Zone)         colonia del dueno
// (:Owner)-[:REFERRED]->(:Owner)        quien recomendo a quien
// (:Owner)-[:RATED {score}]->(:Walker)  calificacion del dueno al paseador
// (:Dog)-[:HAS_TRAIT]->(:Trait)         caracter declarado por el dueno
// (:Dog)-[:JOINED]->(:Walk)             perros de cada paseo (reserva_mascota)
// (:Dog)-[:CONFLICTED_WITH]->(:Dog)     incidente observado por el paseador
// (:Walker)-[:PERFORMED]->(:Walk)       paseador de cada paseo (reserva)
// (:Walker)-[:SERVES]->(:Zone)          colonias que cubre
// (:Walker)-[:HAS_SKILL]->(:Skill)      habilidades acreditadas
// (:Walker)-[:MENTORED_BY]->(:Walker)   novato y su mentor
// (:Skill)-[:QUALIFIES_FOR]->(:Trait)   que habilidad permite manejar que rasgo
