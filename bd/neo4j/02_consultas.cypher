// =============================================================================
// DogTrips · Neo4j · Las 5 consultas del sistema con su plan de ejecucion
//
// PROFILE ejecuta la consulta y muestra el plan: que operadores uso y cuantos
// accesos a la base (db hits) hizo cada uno. Lo que se busca es que el punto
// de partida sea un NodeUniqueIndexSeek (gracias a las restricciones de
// 01_esquema.cypher) y no un AllNodesScan, que recorreria todo el grafo.
//
// Ejecutar en la consola de Aura (Query) o en Neo4j Browser. Primero los
// parametros de ejemplo (ids de la semilla compartida):
// =============================================================================

:param perro => 'dog-105';
:param minimo => 4;
:param limite => 10;
:param tamano => 3;
:param dueno => 'own-55';
:param paseador => 'wlk-1';
:param minimoCasos => 15;

// -----------------------------------------------------------------------------
// 1. Que paseador le conviene a este perro (red de vecinos de 1 a 3 saltos)
// -----------------------------------------------------------------------------
PROFILE
MATCH (p:Dog {id: $perro})<-[:OWNS]-(yo:Owner)
MATCH (yo)-[:LIVES_IN|REFERRED*1..3]-(vecino:Owner)
WHERE vecino <> yo
WITH DISTINCT p, vecino
MATCH (vecino)-[:OWNS]->(suyo:Dog)-[:JOINED]->(k:Walk)<-[:PERFORMED]-(w:Walker)
WHERE k.rating >= $minimo AND suyo <> p
WITH w, suyo, k,
     EXISTS { (p)-[:HAS_TRAIT]->(:Trait)<-[:HAS_TRAIT]-(suyo) } AS seParece
RETURN w.id                                          AS id,
       w.name                                        AS paseador,
       count(DISTINCT suyo)                          AS perrosDeVecinos,
       count(DISTINCT CASE WHEN seParece THEN suyo END) AS parecidosAlMio,
       round(avg(k.rating), 2)                       AS calificacionConVecinos,
       w.ratingAvg                                   AS promedioGeneral,
       w.verified                                    AS verificado
ORDER BY parecidosAlMio DESC, perrosDeVecinos DESC, calificacionConVecinos DESC
LIMIT $limite;

// -----------------------------------------------------------------------------
// 2. Que perros pueden salir juntos (clique: todos compatibles con todos)
// -----------------------------------------------------------------------------
PROFILE
// 1. Candidatos: perros compatibles con el perro base
MATCH (base:Dog {id: $perro})-[:JOINED]->(w:Walk)<-[:JOINED]-(c:Dog)
WHERE w.rating >= $minimo AND NOT (base)-[:CONFLICTED_WITH]-(c)
WITH base, collect(DISTINCT c) AS candidatos

// 2. Cada combinacion posible de companeros
UNWIND apoc.coll.combinations(candidatos, $tamano - 1) AS grupo

// 3. Clique: todos los pares del grupo tambien son compatibles entre si
WITH base, grupo
WHERE ALL(x IN grupo WHERE ALL(y IN grupo WHERE
        elementId(x) >= elementId(y)          // cada par se revisa una sola vez
        OR (NOT (x)-[:CONFLICTED_WITH]-(y)
            AND EXISTS { (x)-[:JOINED]->(k:Walk)<-[:JOINED]-(y) WHERE k.rating >= $minimo })))

RETURN base.name                                       AS base,
       [d IN grupo | d.name]                           AS companeros,
       [base.sizeCategory] + [d IN grupo | d.sizeCategory] AS tamanos,
       [base.energyLevel]  + [d IN grupo | d.energyLevel]  AS energias
ORDER BY companeros
LIMIT $limite;

// -----------------------------------------------------------------------------
// 3. Cadena de confianza: camino mas corto entre un dueno y un paseador
// -----------------------------------------------------------------------------
PROFILE
MATCH (o:Owner {id: $dueno}), (w:Walker {id: $paseador})
MATCH ruta = shortestPath(
    (o)-[:OWNS|JOINED|PERFORMED|RATED|REFERRED*..6]-(w)
)
RETURN [n IN nodes(ruta) | coalesce(n.name, n.id)] AS nodos,
       [r IN relationships(ruta) |
            CASE WHEN type(r) = 'RATED'
                 THEN 'RATED ' + toString(r.score) + '/5'
                 ELSE type(r) END]                  AS relaciones,
       length(ruta)                                 AS saltos;

// -----------------------------------------------------------------------------
// 4. Paseadores acreditados para los rasgos de este perro
// -----------------------------------------------------------------------------
PROFILE
MATCH (d:Dog {id: $perro})-[:HAS_TRAIT]->(t:Trait)
MATCH (t)<-[:QUALIFIES_FOR]-(:Skill)<-[:HAS_SKILL]-(w:Walker)
MATCH (d)<-[:OWNS]-(:Owner)-[:LIVES_IN]->(z:Zone)
WITH w, z, collect(DISTINCT t.name) AS rasgos
// Un paseador sin calificaciones tiene ratingAvg nulo, no 0: "nadie lo ha
// calificado" y "lo calificaron con 0" son cosas distintas. Para ordenar se usa
// coalesce(..., -1), que lo manda al final sin inventarle una nota.
RETURN w.name             AS paseador,
       rasgos             AS rasgosQueCubre,
       size(rasgos)       AS cuantosCubre,
       EXISTS { (w)-[:SERVES]->(z) } AS cubreZona,
       z.name             AS zonaDelPerro,
       w.experienceMonths AS mesesExperiencia,
       w.strengthLevel    AS fuerza,
       w.ratingAvg        AS calificacion,
       COUNT { (:Owner)-[:RATED]->(w) } AS numCalificaciones
ORDER BY cubreZona DESC, cuantosCubre DESC, coalesce(w.ratingAvg, -1) DESC
LIMIT $limite;

// -----------------------------------------------------------------------------
// 5. Combinaciones de rasgos que terminan mal
// -----------------------------------------------------------------------------
PROFILE
MATCH (base:Walk {type: 'grupal'})
WITH avg(CASE WHEN base.rating <= 3 THEN 1.0 ELSE 0.0 END) AS media

MATCH (k:Walk {type: 'grupal'})<-[:JOINED]-(a:Dog)-[:HAS_TRAIT]->(r1:Trait)
MATCH (k)<-[:JOINED]-(b:Dog)-[:HAS_TRAIT]->(r2:Trait)
WHERE a <> b AND r1.name <= r2.name
WITH DISTINCT media, k, r1.name AS rasgoA, r2.name AS rasgoB
WITH media, rasgoA, rasgoB,
     sum(CASE WHEN k.rating <= 3 THEN 1 ELSE 0 END) AS malos,
     count(k)                                       AS total
WHERE total >= $minimoCasos AND media > 0
RETURN rasgoA, rasgoB, malos, total,
       round(100.0 * malos / total, 1)        AS porcentajeMalos,
       round(100.0 * media, 1)                AS promedioGlobal,
       round((1.0 * malos / total) / media, 2) AS lift
ORDER BY lift DESC, total DESC
LIMIT $limite;
