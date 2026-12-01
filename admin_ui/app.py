"""DogTrips · Administracion de las dos bases (PostgreSQL + Neo4j).

Interfaz web en Streamlit. Desde aqui se consultan y actualizan las dos bases.

  - El login es de PostgreSQL de verdad: se escribe el usuario y la contrasena
    de la base (dogtrips_admin o dogtrips_lector) y es PostgreSQL quien acepta o
    rechaza. Lo que cada uno puede hacer lo deciden los GRANT de
    02_roles_privilegios.sql, no esta pantalla.
  - Todo cambio que se hace en Postgres se copia al grafo despues del commit,
    igual que en el API (ver api/grafo/sincronizar.py).

Correr:  uv run streamlit run admin_ui/app.py
"""

from __future__ import annotations

import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier
from urllib.parse import quote, urlsplit

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "api"))
sys.path.insert(0, str(RAIZ / "bd" / "respaldo"))

import pandas as pd  # noqa: E402
import psycopg  # noqa: E402
import streamlit as st  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

load_dotenv(RAIZ / ".env")

from grafo import concurrencia  # noqa: E402
from grafo import consultas as q  # noqa: E402
from grafo import grafo as g  # noqa: E402
from grafo import sincronizar as sinc  # noqa: E402
from grafo.conexion import escribir, leer, obtener_driver  # noqa: E402
from grafo.dibujo import html_grafo, resalte_todo  # noqa: E402

st.set_page_config(page_title="DogTrips · Administración", page_icon="🐕", layout="wide")
ZONA_MX = timezone(timedelta(hours=-6))
HOST_PG = urlsplit(os.environ["DATABASE_URL_ADMINUI"]).hostname


# ─────────────────────────────────────────────────────────────────────────────
# Login: PostgreSQL decide quien entra
# ─────────────────────────────────────────────────────────────────────────────

def url_de(usuario: str, contrasena: str) -> str:
    # options: la sesion usa la hora de Merida, asi las fechas se ven como en la app.
    return (f"postgresql://{quote(usuario)}:{quote(contrasena)}@{HOST_PG}/neondb"
            "?sslmode=require&channel_binding=require&options=-c%20TimeZone%3DAmerica/Merida")


def pg():
    """Conexion nueva con el usuario que inicio sesion."""
    return psycopg.connect(st.session_state.url, connect_timeout=10)


if "url" not in st.session_state:
    st.title("🐕 DogTrips · Administración")
    st.write("Entra con un usuario de **PostgreSQL**. La base valida la contraseña y sus "
             "privilegios deciden qué puedes hacer.")
    with st.form("login"):
        usuario = st.selectbox("Usuario", ["dogtrips_admin", "dogtrips_lector"])
        contrasena = st.text_input("Contraseña", type="password")
        if st.form_submit_button("Entrar"):
            try:
                url = url_de(usuario, contrasena)
                with psycopg.connect(url, connect_timeout=10) as c:
                    roles = [r[0] for r in c.execute(
                        "SELECT b.rolname FROM pg_auth_members m JOIN pg_roles b ON b.oid = m.roleid "
                        "JOIN pg_roles u ON u.oid = m.member WHERE u.rolname = current_user")]
                st.session_state.update(url=url, usuario=usuario, roles=roles)
                st.rerun()
            except psycopg.OperationalError:
                st.error("PostgreSQL rechazó el usuario o la contraseña.")
    st.stop()


def ejecutar(funcion, exito: str):
    """Corre una accion y muestra el error de la base tal cual (p. ej. permisos)."""
    try:
        resultado = funcion()
        st.success(exito)
        return resultado
    except psycopg.errors.InsufficientPrivilege as e:
        st.error(f"PostgreSQL negó la operación al usuario **{st.session_state.usuario}**: {e.diag.message_primary}")
    except psycopg.Error as e:
        st.error(f"PostgreSQL: {e.diag.message_primary if e.diag else e}")


def dibujar(sub: dict, alto: int = 520, **kw) -> None:
    if not sub["nodos"]:
        st.info("La consulta no devolvió nodos para dibujar.")
        return
    st.iframe(html_grafo(sub, alto=alto, **kw), height=alto + 10)


def tabla(sql: str, params=()) -> pd.DataFrame:
    with pg() as c:
        cur = c.execute(sql, params)
        return pd.DataFrame(cur.fetchall(), columns=[d.name for d in cur.description])


# ─────────────────────────────────────────────────────────────────────────────
# Barra lateral
# ─────────────────────────────────────────────────────────────────────────────

st.sidebar.title("🐕 DogTrips")
st.sidebar.caption("Bases de Datos Avanzadas · Tomás Altamirano")
st.sidebar.success(f"PostgreSQL: **{st.session_state.usuario}**\n\nrol: {', '.join(st.session_state.roles)}")
seccion = st.sidebar.radio("Sección", ["Las dos bases", "PostgreSQL", "Neo4j", "Concurrencia",
                                        "Respaldo", "Conexiones"])
if st.sidebar.button("Salir"):
    st.session_state.clear()
    st.rerun()


# ═════════════════════════════════════════════════════════════════════════════
# 1. Las dos bases: mismas entidades, mismos ids
# ═════════════════════════════════════════════════════════════════════════════
if seccion == "Las dos bases":
    st.header("Las dos bases comparten las mismas entidades")
    st.write("PostgreSQL es la fuente de verdad. El grafo tiene a los mismos dueños, perros, "
             "paseadores y paseos con el mismo id (`own-5`, `dog-7`, `wlk-1`, `res-12`) y agrega "
             "lo que solo él guarda: rasgos, habilidades, colonias, referidos, calificaciones e incidentes.")
    with pg() as c:
        st.dataframe(pd.DataFrame(sinc.comparar(c)), hide_index=True, width="stretch")
    st.write("**Reconciliar** vuelve a copiar a Neo4j todo lo que haya en PostgreSQL. Usa `MERGE`: "
             "se puede repetir sin duplicar nada. Sirve si Neo4j estuvo caído cuando se hizo un cambio.")
    if st.button("Reconciliar ahora"):
        with pg() as c:
            st.success(f"Copiado al grafo: {sinc.reconciliar(c)}")

    st.subheader("Un mismo dueño visto desde las dos bases")
    duenos = tabla("SELECT id, nombre FROM dueno ORDER BY id DESC")
    eleccion = st.selectbox("Dueño", [f"{r.nombre} (own-{r.id})" for r in duenos.itertuples()])
    pk = int(eleccion.rsplit("own-", 1)[1].rstrip(")"))
    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**PostgreSQL** · sus perros y reservas")
        st.dataframe(tabla("""
            SELECT r.id AS reserva, r.inicio, r.estado, r.costo, p.nombre AS paseador,
                   string_agg(m.nombre, ', ') AS perros
            FROM reserva r JOIN paseador p ON p.id = r.paseador_id
            JOIN reserva_mascota rm ON rm.reserva_id = r.id JOIN mascota m ON m.id = rm.mascota_id
            WHERE r.dueno_id = %s GROUP BY r.id, p.nombre ORDER BY r.inicio DESC""", (pk,)),
            hide_index=True, width="stretch")
    with c2:
        st.markdown("**Neo4j** · el mismo dueño y lo que lo rodea")
        dibujar(g.vecindario(sinc.id_dueno(pk), 2), alto=420)


# ═════════════════════════════════════════════════════════════════════════════
# 2. PostgreSQL: consultas y actualizaciones
# ═════════════════════════════════════════════════════════════════════════════
elif seccion == "PostgreSQL":
    st.header("PostgreSQL · Neon")
    t1, t2, t3 = st.tabs(["Reservas", "Paseadores", "Dueños y perros"])

    with t1:
        st.dataframe(tabla("""
            SELECT r.id, d.nombre AS dueno, p.nombre AS paseador, r.inicio, r.duracion_min AS min,
                   r.estado, r.costo, r.version
            FROM reserva r JOIN dueno d ON d.id = r.dueno_id JOIN paseador p ON p.id = r.paseador_id
            ORDER BY r.inicio DESC LIMIT 40"""), hide_index=True, width="stretch")

        activas = tabla("""SELECT r.id, p.nombre, r.inicio FROM reserva r
                           JOIN paseador p ON p.id = r.paseador_id
                           WHERE r.estado = 'confirmada' ORDER BY r.inicio""")
        if activas.empty:
            st.info("No hay reservas confirmadas.")
        else:
            opciones = {f"#{r.id} · {r.nombre} · {r.inicio:%d %b %H:%M}": int(r.id) for r in activas.itertuples()}
            rid = opciones[st.selectbox("Reserva confirmada", list(opciones))]
            c1, c2 = st.columns(2)
            with c1:
                st.markdown("**Cancelar** (libera el horario)")
                if st.button("Cancelar reserva"):
                    def cancelar():
                        # FOR UPDATE: si la app la cancela al mismo tiempo, una espera a la otra.
                        with pg() as c, c.transaction():
                            c.execute("SELECT 1 FROM reserva WHERE id = %s FOR UPDATE", (rid,))
                            return c.execute("""
                                UPDATE reserva SET estado = 'cancelada', version = version + 1
                                WHERE id = %s RETURNING paseador_id, inicio, duracion_min, estado, costo,
                                  (SELECT array_agg(mascota_id) FROM reserva_mascota WHERE reserva_id = %s)""",
                                (rid, rid)).fetchone()
                    f = ejecutar(cancelar, f"Reserva #{rid} cancelada en PostgreSQL.")
                    if f:  # solo si Postgres acepto: despues del commit, al grafo
                        sinc.paseo(rid, f[0], f[1].isoformat(), f[2], f[3], float(f[4]), f[5])
                        st.info(f"Neo4j: {leer('MATCH (k:Walk {id: $id}) RETURN k.id AS paseo, k.status AS estado', id=sinc.id_paseo(rid))}")
            with c2:
                st.markdown("**Completar y calificar** (toca las dos bases)")
                estrellas = st.slider("Calificación del paseo", 1, 5, 5)
                incidente = st.checkbox("Hubo un incidente entre dos perros del paseo")
                if st.button("Completar paseo"):
                    def completar():
                        # 1. PostgreSQL: la reserva pasa a completada, en una transaccion.
                        with pg() as c, c.transaction():
                            fila = c.execute("SELECT dueno_id, paseador_id FROM reserva WHERE id = %s "
                                             "AND estado = 'confirmada' FOR UPDATE", (rid,)).fetchone()
                            c.execute("UPDATE reserva SET estado = 'completada', version = version + 1 "
                                      "WHERE id = %s", (rid,))
                        return fila
                    fila = ejecutar(completar, f"Reserva #{rid} completada en PostgreSQL.")
                    if fila:
                        # 2. Neo4j: calificacion, incidente y nuevo promedio en UNA transaccion.
                        def en_grafo(tx):
                            tx.run("""MATCH (k:Walk {id: $k}) SET k.status = 'completada', k.rating = $r
                                      WITH k MATCH (o:Owner {id: $o}), (w:Walker {id: $w})
                                      MERGE (o)-[x:RATED]->(w) SET x.score = $r, x.date = date()""",
                                   k=sinc.id_paseo(rid), r=estrellas, o=sinc.id_dueno(fila[0]),
                                   w=sinc.id_paseador(fila[1]))
                            if incidente:
                                tx.run("""MATCH (a:Dog)-[:JOINED]->(:Walk {id: $k})<-[:JOINED]-(b:Dog)
                                          WHERE elementId(a) < elementId(b)
                                          WITH a, b LIMIT 1
                                          MERGE (a)-[c:CONFLICTED_WITH]->(b)
                                          SET c.reason = 'Reportado al completar', c.date = date()""",
                                       k=sinc.id_paseo(rid))
                            return tx.run("""MATCH (w:Walker {id: $w})<-[r:RATED]-()
                                             WITH w, round(avg(r.score), 2) AS m SET w.ratingAvg = m
                                             RETURN m""", w=sinc.id_paseador(fila[1])).single()["m"]
                        with obtener_driver().session(database=os.getenv("NEO4J_DATABASE") or None) as s:
                            media = s.execute_write(en_grafo)
                        st.success(f"Neo4j: calificación guardada. Nuevo promedio del paseador: {media}")

    with t2:
        st.dataframe(tabla("""SELECT id, nombre, zona, calificacion, paseos_hechos, tarifa_hora,
                                     verificado, activo FROM paseador ORDER BY id"""),
                     hide_index=True, width="stretch")
        pas = tabla("SELECT id, nombre, tarifa_hora FROM paseador ORDER BY id")
        eleg = st.selectbox("Paseador", [f"{r.nombre} (wlk-{r.id})" for r in pas.itertuples()])
        wid = int(eleg.rsplit("wlk-", 1)[1].rstrip(")"))
        nueva = st.number_input("Nueva tarifa por hora", 50.0, 500.0,
                                float(pas[pas.id == wid].tarifa_hora.iloc[0]), 5.0)
        if st.button("Guardar tarifa"):
            def tarifa():
                with pg() as c, c.transaction():
                    c.execute("UPDATE paseador SET tarifa_hora = %s WHERE id = %s", (nueva, wid))
                    return True
            if ejecutar(tarifa, "Tarifa actualizada en PostgreSQL."):
                escribir("MATCH (w:Walker {id: $id}) SET w.rateMxn = $t", id=f"wlk-{wid}", t=float(nueva))
                st.info(f"Neo4j: {leer('MATCH (w:Walker {id: $id}) RETURN w.name AS paseador, w.rateMxn AS tarifa', id=f'wlk-{wid}')}")

    with t3:
        st.dataframe(tabla("""SELECT d.id, d.nombre, count(m.id) AS perros, d.creado_en
                              FROM dueno d LEFT JOIN mascota m ON m.dueno_id = d.id
                              GROUP BY d.id ORDER BY d.id DESC"""), hide_index=True, width="stretch")
        duenos = tabla("SELECT id, nombre FROM dueno ORDER BY nombre")
        with st.form("perro"):
            st.markdown("**Registrar un perro**")
            due = st.selectbox("Dueño", [f"{r.nombre} (own-{r.id})" for r in duenos.itertuples()])
            c1, c2, c3, c4 = st.columns(4)
            nombre = c1.text_input("Nombre")
            raza = c2.text_input("Raza", "Criollo")
            tamano = c3.selectbox("Tamaño", ["pequeno", "mediano", "grande"])
            edad = c4.number_input("Edad (meses)", 0, 360, 24)
            if st.form_submit_button("Registrar"):
                did = int(due.rsplit("own-", 1)[1].rstrip(")"))

                def crear():
                    with pg() as c, c.transaction():
                        return c.execute("INSERT INTO mascota (dueno_id, nombre, raza, tamano, edad_meses) "
                                         "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                                         (did, nombre, raza, tamano, edad)).fetchone()[0]
                nuevo = ejecutar(crear, f"{nombre} registrado en PostgreSQL.")
                if nuevo:
                    sinc.perro(nuevo, did, nombre, raza, tamano, int(edad))
                    st.info(f"Neo4j: {leer('MATCH (o:Owner)-[:OWNS]->(d:Dog {id: $id}) RETURN o.name AS dueno, d.id AS id, d.name AS perro', id=f'dog-{nuevo}')}")


# ═════════════════════════════════════════════════════════════════════════════
# 3. Neo4j: las 5 consultas
# ═════════════════════════════════════════════════════════════════════════════
elif seccion == "Neo4j":
    st.header("Neo4j · AuraDB")
    perros = {f"{p['n']} ({p['id']})": p["id"] for p in leer(
        "MATCH (d:Dog) RETURN d.id AS id, d.name AS n ORDER BY COUNT { (d)-[:JOINED]->() } DESC, n")}
    perro_lbl = st.selectbox("Perro", list(perros))
    perro, nombre = perros[perro_lbl], perro_lbl.split(" (")[0]
    t1, t2, t3, t4, t5 = st.tabs(["1 · Recomendar paseador", "2 · Armar grupo", "3 · Cadena de confianza",
                                  "4 · Paseadores acreditados", "5 · Combinaciones que salen mal"])
    with t1:
        st.write(f"Paseadores que atendieron bien a perros de los vecinos del dueño de {nombre}, "
                 "primero los que pasearon perros parecidos al suyo.")
        filas = q.recomendar_paseadores(perro)
        if filas:
            st.dataframe(pd.DataFrame(filas), hide_index=True, width="stretch")
            quien = st.selectbox("Dibujar el camino hacia", [f["paseador"] for f in filas])
            sub = g.explica_recomendacion(perro, next(f["id"] for f in filas if f["paseador"] == quien))
            dibujar(sub, resalte=resalte_todo(sub, "hl"))
        else:
            st.info("Nadie en la red de vecinos tiene paseos bien calificados.")
        with st.expander("Cypher"):
            st.code(q.Q_RECOMENDAR.strip(), language="cypher")
    with t2:
        st.write("Un grupo sirve solo si **todos** los pares son compatibles (un *clique*): ya "
                 "coincidieron en un paseo de 4 estrellas o más y no tienen incidentes.")
        tam = st.number_input("Tamaño del grupo", 2, 6, 3)
        grupos = q.armar_grupo(perro, tamano=int(tam))
        if grupos:
            sel = st.selectbox("Dibujar", [f"{x['base']} + {' + '.join(x['companeros'])}" for x in grupos])
            ids = [v for k, v in perros.items() if k.split(" (")[0] in sel.split(" + ")]
            sub = g.explica_grupo(ids)
            dibujar(sub, resalte={f"{a['s']}|{a['tipo']}|{a['d']}": ("no" if a["tipo"] == "CONFLICTED_WITH" else "ok")
                                  for a in sub["aristas"]})
        else:
            st.warning(f"No hay grupos de {tam} donde todos sean compatibles.")
        with st.expander("Cypher"):
            st.code(q.Q_GRUPO.strip(), language="cypher")
    with t3:
        par = q.par_para_explicar()
        if par:
            camino = q.cadena_de_confianza(par["dueno"], par["paseador"])
            st.info(f"**{par['nombreDueno']} → {par['nombrePaseador']}**, {camino['saltos']} saltos: "
                    f"{q.explicar_camino(camino)}")
            sub = g.explica_camino(par["dueno"], par["paseador"])
            dibujar(sub, alto=320, resalte=resalte_todo(sub, "ok"))
        with st.expander("Cypher"):
            st.code(q.Q_CAMINO.strip(), language="cypher")
    with t4:
        acr = q.acreditados_para(perro)
        if acr:
            st.dataframe(pd.DataFrame(acr), hide_index=True, width="stretch")
            sub = g.explica_acreditados(perro, [a["paseador"] for a in acr])
            dibujar(sub, alto=440, resalte=resalte_todo(sub, "hl"))
        with st.expander("Cypher"):
            st.code(q.Q_ACREDITADOS.strip(), language="cypher")
    with t5:
        combos = q.combinaciones_problematicas()
        if combos:
            df = pd.DataFrame(combos)
            df["combinación"] = df["rasgoA"] + " + " + df["rasgoB"]
            st.bar_chart(df.set_index("combinación")["lift"], horizontal=True)
            st.dataframe(df[["combinación", "malos", "total", "porcentajeMalos", "lift"]], hide_index=True)
        with st.expander("Cypher"):
            st.code(q.Q_COMBINACIONES.strip(), language="cypher")


# ═════════════════════════════════════════════════════════════════════════════
# 4. Concurrencia
# ═════════════════════════════════════════════════════════════════════════════
elif seccion == "Concurrencia":
    st.header("Concurrencia")
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("PostgreSQL · dos reservas al mismo tiempo")
        st.write("Dos conexiones intentan reservar al **mismo paseador** en el **mismo horario**, "
                 "en el mismo instante. La restricción `EXCLUDE USING gist` acepta una y rechaza la "
                 "otra con el error `23P01`, aunque la app no haya revisado nada.")
        if st.button("Lanzar las dos reservas"):
            inicio = datetime(2026, 12, 20, 10, tzinfo=ZONA_MX)
            with pg() as c:
                dueno = c.execute("SELECT id FROM dueno ORDER BY id LIMIT 1").fetchone()[0]
            salida = Barrier(2)
            url = st.session_state.url  # los hilos no pueden leer session_state

            def intento(n):
                try:
                    with psycopg.connect(url) as c, c.transaction():
                        salida.wait()
                        rid = c.execute("""INSERT INTO reserva (dueno_id, paseador_id, inicio,
                                           duracion_min, fin, estado, costo)
                                           VALUES (%s, 4, %s, 60, %s, 'confirmada', 90) RETURNING id""",
                                        (dueno, inicio, inicio + timedelta(minutes=60))).fetchone()[0]
                    return f"Conexión {n}: aceptada (reserva #{rid})", rid
                except psycopg.Error as e:
                    return f"Conexión {n}: rechazada · {e.sqlstate} · {e.diag.message_primary}", None

            with ThreadPoolExecutor(2) as pool:
                res = list(pool.map(intento, [1, 2]))
            for texto, rid in res:
                (st.success if rid else st.error)(texto)
            creadas = [rid for _, rid in res if rid]
            if creadas:
                with pg() as c, c.transaction():
                    c.execute("DELETE FROM reserva WHERE id = ANY(%s)", (creadas,))
                st.caption("La reserva de prueba se borró para poder repetir la demostración.")
        st.caption("En la app, además, `services.crear_reserva` bloquea al paseador con "
                   "`SELECT … FOR UPDATE`; la prueba por el API es `bd/pruebas/doble_reserva.py` (201 y 409).")
    with c2:
        st.subheader("Neo4j · 20 calificaciones al mismo tiempo")
        st.write("Veinte dueños califican al mismo paseador a la vez. Leer el contador en una "
                 "transacción y escribirlo en otra **pierde** calificaciones; hacerlo en la misma "
                 "transacción no, porque Neo4j bloquea el nodo mientras escribe.")
        hilos = st.slider("Calificaciones simultáneas", 5, 40, 20)
        if st.button("Lanzar las calificaciones"):
            r = concurrencia.probar("wlk-1", hilos)
            m1, m2, m3 = st.columns(3)
            m1.metric("Enviadas", r["calificaciones enviadas"])
            m2.metric("Forma ingenua", r["forma ingenua"], r["forma ingenua"] - hilos)
            m3.metric("Con transacción", r["con transacción"], r["con transacción"] - hilos)


# ═════════════════════════════════════════════════════════════════════════════
# 5. Respaldo
# ═════════════════════════════════════════════════════════════════════════════
elif seccion == "Respaldo":
    import respaldar as rsp
    import restaurar as rst

    st.header("Respaldo remoto de las dos bases")
    if "rol_admin" not in st.session_state.roles:
        st.error("Solo un usuario con rol_admin puede respaldar o restaurar.")
        st.stop()
    st.write("Un solo respaldo guarda las dos bases con la misma hora: `pg_dump` (cliente 18) "
             "para Neon y una exportación completa del grafo para AuraDB.")
    if st.button("Respaldar ahora"):
        with st.spinner("Respaldando..."):
            r = rsp.respaldar()
        st.success(f"Respaldo en `{Path(r['carpeta']).name}`: PostgreSQL {r['postgres']['bytes']:,} bytes · "
                   f"grafo {r['neo4j']['nodos']} nodos y {r['neo4j']['relaciones']} relaciones")
    carpetas = sorted((p for p in rsp.CARPETA.iterdir() if p.is_dir()), reverse=True)
    if carpetas:
        st.dataframe(pd.DataFrame([{"respaldo": p.name,
                                    **{f.name: f"{f.stat().st_size:,} bytes" for f in p.iterdir()
                                       if f.suffix in (".dump", ".json") and f.name != "manifiesto.json"}}
                                   for p in carpetas]), hide_index=True, width="stretch")
        elegido = st.selectbox("Respaldo a probar", [p.name for p in carpetas])
        c1, c2 = st.columns(2)
        with c1:
            st.write("**Probar la restauración de PostgreSQL** en una base aparte "
                     f"(`{rst.BASE_DE_PRUEBA}`) y comparar contra la real.")
            if st.button("Restaurar en base de prueba"):
                with st.spinner("Restaurando..."):
                    r = rst.restaurar_postgres(rsp.CARPETA / elegido / "postgres.dump", produccion=False)
                st.dataframe(pd.DataFrame({"tabla": rst.TABLAS,
                                           "restaurada": [r["restaurada"][t] for t in rst.TABLAS],
                                           "real": [r["real"][t] for t in rst.TABLAS]}), hide_index=True)
        with c2:
            st.write("**Restaurar el grafo**: reemplaza TODO el grafo actual por el del respaldo.")
            seguro = st.checkbox("Entiendo que reemplaza el grafo actual")
            if st.button("Restaurar grafo", disabled=not seguro):
                from grafo.respaldo import restaurar as restaurar_grafo
                with st.spinner("Restaurando el grafo..."):
                    r = restaurar_grafo(rsp.CARPETA / elegido / "grafo.json")
                st.success(f"Grafo restaurado: {r['nodos']} nodos y {r['relaciones']} relaciones.")


# ═════════════════════════════════════════════════════════════════════════════
# 6. Conexiones remotas
# ═════════════════════════════════════════════════════════════════════════════
elif seccion == "Conexiones":
    st.header("Conexiones remotas")
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("PostgreSQL · Neon (AWS us-east-1)")
        t0 = time.perf_counter()
        with pg() as c:
            fila = c.execute("""SELECT version(), current_user, s.ssl, s.version, s.cipher,
                                       inet_server_addr()
                                FROM pg_stat_ssl s WHERE s.pid = pg_backend_pid()""").fetchone()
        ms = (time.perf_counter() - t0) * 1000
        st.dataframe(pd.DataFrame({"dato": ["Servidor", "Host", "Usuario", "Cifrado (TLS)", "Protocolo",
                                            "Algoritmo", "Tiempo de conexión + consulta"],
                                   "valor": [fila[0].split(" on ")[0], HOST_PG, fila[1],
                                             "sí" if fila[2] else "no", fila[3], fila[4], f"{ms:.0f} ms"]}),
                     hide_index=True, width="stretch")
    with c2:
        st.subheader("Neo4j · AuraDB (GCP)")
        t0 = time.perf_counter()
        comp = leer("CALL dbms.components() YIELD name, versions, edition "
                    "RETURN name, versions[0] AS version, edition")[0]
        ms = (time.perf_counter() - t0) * 1000
        uri = os.environ["NEO4J_URI"]
        st.dataframe(pd.DataFrame({"dato": ["Servidor", "Host", "Esquema", "Cifrado (TLS)", "Edición",
                                            "Tiempo de consulta"],
                                   "valor": [f"{comp['name']} {comp['version']}", urlsplit(uri).hostname,
                                             urlsplit(uri).scheme, "sí (neo4j+s verifica el certificado)",
                                             comp["edition"], f"{ms:.0f} ms"]}),
                     hide_index=True, width="stretch")
    st.caption("Las credenciales viven solo en `.env` (excluido de Git). Ninguna contraseña está en el código.")
