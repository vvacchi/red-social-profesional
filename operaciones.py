# operaciones.py
# ============================================================
# Las 5 operaciones poliglotas del TP2 - Grupo 7
# Cada operacion coordina multiples motores segun su fortaleza:
#   MongoDB   -> datos estructurados, perfiles, postulaciones
#   Neo4j     -> recorrido de red, grados de conexion
#   Cassandra -> alta escritura, feed, notificaciones, mensajes
# ============================================================

import uuid
from datetime import datetime, timezone, timedelta
from bson import ObjectId
from cassandra.concurrent import execute_concurrent_with_args

from conexiones import get_mongo, get_neo4j, get_cassandra

# TTL en segundos por tipo de notificacion (definido por el TP)
TTL_NOTIFICACION = {
    "conexion":    30 * 24 * 3600,   # 30 dias
    "reaccion":     7 * 24 * 3600,   # 7 dias
    "comentario":   7 * 24 * 3600,   # 7 dias
    "mensaje":     90 * 24 * 3600,   # 90 dias
    "oferta":      14 * 24 * 3600,   # 14 dias
    "publicacion":  7 * 24 * 3600,   # 7 dias
}


def _oid_a_uuid(objectid_str: str) -> uuid.UUID:
    """
    Convierte un ObjectId de MongoDB a UUID de forma consistente.
    Usa uuid5 con NAMESPACE_DNS para generar un UUID deterministico.
    El mismo ObjectId siempre produce el mismo UUID.
    """
    return uuid.uuid5(uuid.NAMESPACE_DNS, str(objectid_str))


def _par_a_conversacion_id(id_a: str, id_b: str) -> uuid.UUID:
    """
    Genera un conversacion_id deterministico para el par (A, B).
    Ordenar los IDs garantiza que (A,B) y (B,A) producen el mismo UUID,
    por lo que ambos usuarios leen y escriben en la misma particion.
    """
    par = "_".join(sorted([str(id_a), str(id_b)]))
    return uuid.uuid5(uuid.NAMESPACE_DNS, par)


# ════════════════════════════════════════════════════════════════
# OP-1: TIMELINE DEL USUARIO  (MongoDB + Neo4j + Cassandra)
# ════════════════════════════════════════════════════════════════

def op1_timeline(usuario_id: str) -> dict:
    """
    Genera la vista completa del homepage de un usuario.

    Orden de consultas optimizado para latencia percibida:
      1. Cassandra -> feed y notificaciones (lo primero que el usuario ve)
      2. MongoDB   -> perfil y postulaciones activas
      3. Neo4j     -> conexiones recientes y sugerencias de personas
    """
    db   = get_mongo()
    neo  = get_neo4j()
    cass = get_cassandra()

    usuario_uuid = _oid_a_uuid(usuario_id)

    # 1. CASSANDRA: feed y conteo de notificaciones
    try:
        filas_feed = cass.execute(
            """
            SELECT publicacion_id, autor_nombre, titulo, contenido, tipo, timestamp
            FROM feed_usuario
            WHERE usuario_id = %s
            LIMIT 20
            """,
            (usuario_uuid,)
        )
        feed = [
            {
                "publicacion_id": str(r.publicacion_id),
                "autor_nombre":   r.autor_nombre,
                "titulo":         r.titulo or "",
                "contenido":      (r.contenido[:150] + "...") if r.contenido and len(r.contenido) > 150 else (r.contenido or ""),
                "tipo":           r.tipo,
                "timestamp":      r.timestamp.isoformat()
            }
            for r in filas_feed
        ]

        # Publicaciones propias del autor (tabla publicaciones_autor)
        filas_propias = cass.execute(
            """
            SELECT publicacion_id, titulo, contenido, tipo, timestamp
            FROM publicaciones_autor
            WHERE autor_id = %s
            LIMIT 10
            """,
            (usuario_uuid,)
        )
        propias = [
            {
                "publicacion_id": str(r.publicacion_id),
                "autor_nombre":   "",
                "titulo":         r.titulo or "",
                "contenido":      (r.contenido[:150] + "...") if r.contenido and len(r.contenido) > 150 else (r.contenido or ""),
                "tipo":           r.tipo,
                "timestamp":      r.timestamp.isoformat(),
                "propia":         True
            }
            for r in filas_propias
        ]

        # Mezclar evitando duplicados, ordenar por timestamp DESC
        ids_en_feed = {item["publicacion_id"] for item in feed}
        propias_nuevas = [p for p in propias if p["publicacion_id"] not in ids_en_feed]
        feed = sorted(feed + propias_nuevas, key=lambda x: x["timestamp"], reverse=True)[:20]

        filas_notif = cass.execute(
            "SELECT leida FROM notificaciones WHERE usuario_id = %s LIMIT 200",
            (usuario_uuid,)
        )
        notif_no_leidas = sum(1 for r in filas_notif if not r.leida)

    except Exception as e:
        print(f"  [Cassandra] Error al leer feed/notificaciones: {e}")
        feed = []
        notif_no_leidas = 0

    # 2. MONGODB: perfil y postulaciones activas
    oid = ObjectId(usuario_id)

    perfil_raw = db.usuarios.find_one(
        {"_id": oid},
        {"nombre": 1, "titular": 1, "sector": 1, "pais": 1, "habilidades": 1, "resumen": 1}
    )
    if not perfil_raw:
        raise ValueError(f"Usuario {usuario_id} no encontrado en MongoDB")

    for p in feed:
        if p.get("propia") and not p["autor_nombre"]:
            p["autor_nombre"] = perfil_raw["nombre"]

    perfil = {
        "nombre":      perfil_raw["nombre"],
        "titular":     perfil_raw["titular"],
        "sector":      perfil_raw["sector"],
        "pais":        perfil_raw["pais"],
        "habilidades": perfil_raw.get("habilidades", []),
        "resumen":     perfil_raw.get("resumen", "")
    }

    pipeline_post = [
        {"$match": {"usuario_id": oid, "estado": {"$nin": ["rechazado", "contratado"]}}},
        {"$lookup": {"from": "ofertas", "localField": "oferta_id",
                     "foreignField": "_id", "as": "oferta"}},
        {"$unwind": "$oferta"},
        {"$project": {"estado": 1, "fecha": 1,
                      "oferta_titulo": "$oferta.titulo",
                      "empresa": "$oferta.empresa_nombre"}},
        {"$sort": {"fecha": -1}},
        {"$limit": 5}
    ]
    postulaciones = [
        {
            "oferta":  p["oferta_titulo"],
            "empresa": p["empresa"],
            "estado":  p["estado"],
            "fecha":   p["fecha"].strftime("%Y-%m-%d") if p.get("fecha") else ""
        }
        for p in db.postulaciones.aggregate(pipeline_post)
    ]

    # 3. NEO4J: conexiones recientes y sugerencias
    hace_7_dias = (datetime.now() - timedelta(days=7)).isoformat()

    with neo.session() as s:
        res_con = s.run(
            """
            MATCH (yo:Usuario {id: $uid})-[r:CONECTADO_CON]-(otro:Usuario)
            WHERE r.fecha >= $fecha
            RETURN otro.nombre AS nombre, otro.titular AS titular
            ORDER BY r.fecha DESC
            LIMIT 5
            """,
            uid=usuario_id, fecha=hace_7_dias
        )
        conexiones_recientes = [
            {"nombre": r["nombre"], "titular": r["titular"]}
            for r in res_con
        ]

        res_sug = s.run(
            """
            MATCH (yo:Usuario {id: $uid})-[:CONECTADO_CON]-(amigo)-[:CONECTADO_CON]-(sugerido:Usuario)
            WHERE yo <> sugerido
              AND NOT (yo)-[:CONECTADO_CON]-(sugerido)
            RETURN DISTINCT sugerido.nombre AS nombre,
                            sugerido.titular AS titular,
                            sugerido.sector AS sector,
                            COUNT(DISTINCT amigo) AS comunes
            ORDER BY comunes DESC
            LIMIT 3
            """,
            uid=usuario_id
        )
        sugerencias = [
            {"nombre": r["nombre"], "titular": r["titular"],
             "sector": r["sector"], "conexiones_comunes": r["comunes"]}
            for r in res_sug
        ]

    return {
        "perfil":                   perfil,
        "postulaciones_activas":    postulaciones,
        "feed":                     feed,
        "notificaciones_no_leidas": notif_no_leidas,
        "conexiones_recientes":     conexiones_recientes,
        "sugerencias":              sugerencias
    }


# ════════════════════════════════════════════════════════════════
# OP-2: PUBLICAR CONTENIDO CON FAN-OUT  (MongoDB + Neo4j + Cassandra)
# ════════════════════════════════════════════════════════════════

def op2_publicar(autor_id: str, titulo: str, contenido: str, tipo: str) -> dict:
    """
    Publica contenido coordinando los tres motores.

    Flujo:
      1. MongoDB   -> registra la publicacion como dato maestro
      2. Neo4j     -> obtiene la lista de conexiones del autor
      3. Cassandra -> fan-out al feed de cada seguidor + notificaciones

    Fan-out on write vs. fan-out on read:
      Se eligio fan-out on write porque la lectura del feed debe ser O(1).
      Para el celebrity user (500k+ seguidores), la mitigacion es procesar
      el fan-out de forma asincrona con una cola de mensajes (ej: Kafka).
    """
    db   = get_mongo()
    neo  = get_neo4j()
    cass = get_cassandra()

    # 1. MONGODB: registrar como dato maestro
    oid = ObjectId(autor_id)
    autor_raw = db.usuarios.find_one({"_id": oid}, {"nombre": 1})
    if not autor_raw:
        raise ValueError(f"Autor {autor_id} no encontrado en MongoDB")

    autor_nombre = autor_raw["nombre"]
    pub_doc = {
        "_id":         ObjectId(),
        "autor_id":    oid,
        "titulo":      titulo,
        "contenido":   contenido,
        "tipo":        tipo,
        "fecha":       datetime.now(),
        "reacciones":  {"like": 0, "celebrar": 0, "interesante": 0},
        "comentarios": []
    }
    db.publicaciones.insert_one(pub_doc)

    # 2. NEO4J: obtener seguidores (conexiones del autor)
    with neo.session() as s:
        res = s.run(
            """
            MATCH (autor:Usuario {id: $uid})-[:CONECTADO_CON]-(conexion:Usuario)
            RETURN conexion.id AS seguidor_id, conexion.nombre AS nombre
            """,
            uid=autor_id
        )
        seguidores = [{"id": r["seguidor_id"], "nombre": r["nombre"]} for r in res]

    # 3. CASSANDRA: fan-out al feed + notificaciones
    autor_uuid = _oid_a_uuid(autor_id)
    pub_uuid   = _oid_a_uuid(str(pub_doc["_id"]))
    ts         = datetime.now(timezone.utc)
    seguidores_validos = [s for s in seguidores if s["id"]]

    try:
        cass.execute(
            """
            INSERT INTO publicaciones_autor
                (autor_id, timestamp, publicacion_id, titulo, contenido, tipo)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (autor_uuid, ts, pub_uuid, titulo, contenido, tipo)
        )

        if seguidores_validos:
            stmt_feed = cass.prepare(
                """
                INSERT INTO feed_usuario
                    (usuario_id, timestamp, publicacion_id, autor_id,
                     autor_nombre, titulo, contenido, tipo)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """
            )
            params_feed = [
                (_oid_a_uuid(seg["id"]), ts, pub_uuid, autor_uuid,
                 autor_nombre, titulo, contenido, tipo)
                for seg in seguidores_validos
            ]
            resultados = execute_concurrent_with_args(
                cass, stmt_feed, params_feed, concurrency=50
            )
            fallidos = sum(1 for ok, _ in resultados if not ok)
            if fallidos:
                print(f"  [Cassandra] Advertencia: {fallidos}/{len(seguidores_validos)} escrituras de fan-out fallaron")

            stmt_notif = cass.prepare(
                """
                INSERT INTO notificaciones
                    (usuario_id, timestamp, notif_id, tipo, origen_id,
                     origen_nombre, mensaje, leida)
                VALUES (?, ?, ?, ?, ?, ?, ?, false)
                USING TTL 604800
                """
            )
            params_notif = [
                (_oid_a_uuid(seg["id"]), ts, uuid.uuid4(),
                 "publicacion", autor_uuid, autor_nombre,
                 f"{autor_nombre} publico: {(titulo or contenido)[:60]}")
                for seg in seguidores_validos
            ]
            execute_concurrent_with_args(cass, stmt_notif, params_notif, concurrency=50)

    except Exception as e:
        print(f"  [Cassandra] Error en fan-out: {e}")
        print(f"  La publicacion quedo guardada en MongoDB. Fan-out fallido.")

    return {
        "publicacion_id":         str(pub_doc["_id"]),
        "autor":                  autor_nombre,
        "tipo":                   tipo,
        "seguidores_notificados": len(seguidores_validos)
    }


# ════════════════════════════════════════════════════════════════
# OP-3: BUSQUEDA DE CANDIDATOS  (MongoDB + Neo4j)
# ════════════════════════════════════════════════════════════════

def op3_buscar_candidatos(recruiter_id: str, habilidades: list, sector: str) -> dict:
    """
    Busca candidatos por atributos en MongoDB y los filtra por grado de conexion en Neo4j.

    Cassandra NO participa porque:
      - Buscar por habilidades/sector es una consulta analitica -> MongoDB
      - Filtrar por grado de conexion es recorrido de grafo -> Neo4j
      - Cassandra solo puede filtrar por partition key, no por atributos arbitrarios
    """
    db  = get_mongo()
    neo = get_neo4j()

    # 1. MONGODB: buscar por habilidades + sector
    candidatos_raw = list(db.usuarios.find(
        {
            "habilidades": {"$all": habilidades},
            "sector":      sector,
            "_id":         {"$ne": ObjectId(recruiter_id)}
        },
        {"_id": 1, "nombre": 1, "titular": 1, "habilidades": 1, "pais": 1}
    ).limit(50))

    if not candidatos_raw:
        return {
            "candidatos":           [],
            "total_mongo":          0,
            "en_red_del_recruiter": 0,
            "mensaje":              f"No se encontraron candidatos con {habilidades} en sector '{sector}'"
        }

    ids_str = [str(c["_id"]) for c in candidatos_raw]
    mapa    = {str(c["_id"]): c for c in candidatos_raw}

    # 2. NEO4J: filtrar por grado de conexion
    with neo.session() as s:
        res = s.run(
            """
            MATCH path = (rec:Usuario {id: $recruiter_id})-[:CONECTADO_CON*1..3]-(cand:Usuario)
            WHERE cand.id IN $ids
            WITH cand, MIN(length(path)) AS grado
            RETURN cand.id AS id, grado
            ORDER BY grado ASC
            """,
            recruiter_id=recruiter_id,
            ids=ids_str
        )
        grados = {r["id"]: r["grado"] for r in res}

    en_red       = []
    fuera_de_red = []

    for cid in ids_str:
        c = mapa[cid]
        match_habs = [h for h in c.get("habilidades", []) if h in habilidades]
        entrada = {
            "id":                cid,
            "nombre":            c["nombre"],
            "titular":           c["titular"],
            "pais":              c.get("pais", ""),
            "habilidades_match": match_habs
        }
        if cid in grados:
            entrada["grado"] = grados[cid]
            en_red.append(entrada)
        else:
            fuera_de_red.append(entrada)

    en_red.sort(key=lambda x: x["grado"])

    return {
        "total_mongo":          len(candidatos_raw),
        "en_red_del_recruiter": len(en_red),
        "candidatos":           en_red,
        "fuera_de_red":         fuera_de_red[:5]
    }


# ════════════════════════════════════════════════════════════════
# OP-4: MENSAJES PRIVADOS  (MongoDB + Cassandra)
# ════════════════════════════════════════════════════════════════

def op4_enviar_mensaje(emisor_id: str, receptor_id: str, contenido: str) -> dict:
    """
    Envia un mensaje privado entre dos profesionales.

    Flujo:
      1. MongoDB   -> verifica que ambos usuarios existen y estan conectados
      2. Cassandra -> guarda el mensaje y genera notificacion al receptor

    Por que Cassandra y no MongoDB para mensajes:
      - conversacion_id como partition key agrupa todos los mensajes del par
        A-B en una sola particion -> leer 50 mensajes es O(1)
      - El TTL de notificaciones (90 dias) se maneja automaticamente sin jobs
    """
    db   = get_mongo()
    cass = get_cassandra()

    # 1. MONGODB: verificar usuarios y conexion
    emisor   = db.usuarios.find_one({"_id": ObjectId(emisor_id)},   {"nombre": 1})
    receptor = db.usuarios.find_one({"_id": ObjectId(receptor_id)}, {"nombre": 1})

    if not emisor:
        raise ValueError(f"Emisor {emisor_id} no encontrado en MongoDB")
    if not receptor:
        raise ValueError(f"Receptor {receptor_id} no encontrado en MongoDB")

    conexion = db.conexiones.find_one({
        "$or": [
            {"usuario_1_id": ObjectId(emisor_id),   "usuario_2_id": ObjectId(receptor_id)},
            {"usuario_1_id": ObjectId(receptor_id), "usuario_2_id": ObjectId(emisor_id)}
        ]
    })
    if not conexion:
        raise PermissionError(
            f"{emisor['nombre']} y {receptor['nombre']} no estan conectados. "
            "Solo usuarios conectados pueden enviarse mensajes."
        )

    emisor_nombre   = emisor["nombre"]
    receptor_nombre = receptor["nombre"]

    # 2. CASSANDRA: guardar mensaje y notificar
    conversacion_id = _par_a_conversacion_id(emisor_id, receptor_id)
    emisor_uuid     = _oid_a_uuid(emisor_id)
    receptor_uuid   = _oid_a_uuid(receptor_id)
    mensaje_id      = uuid.uuid4()
    ts              = datetime.now(timezone.utc)

    try:
        cass.execute(
            """
            INSERT INTO mensajes_conversacion
                (conversacion_id, timestamp, mensaje_id, emisor_id,
                 emisor_nombre, contenido, leido)
            VALUES (%s, %s, %s, %s, %s, %s, false)
            """,
            (conversacion_id, ts, mensaje_id, emisor_uuid, emisor_nombre, contenido)
        )

        for uid, otro_uid, otro_nombre in [
            (emisor_uuid,   receptor_uuid, receptor_nombre),
            (receptor_uuid, emisor_uuid,   emisor_nombre)
        ]:
            cass.execute(
                """
                INSERT INTO conversaciones_usuario
                    (usuario_id, ultimo_mensaje, conversacion_id,
                     otro_usuario_id, otro_usuario_nombre, ultimo_texto)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (uid, ts, conversacion_id, otro_uid, otro_nombre, contenido[:100])
            )

        ttl_mensaje = TTL_NOTIFICACION["mensaje"]
        cass.execute(
            f"""
            INSERT INTO notificaciones
                (usuario_id, timestamp, notif_id, tipo, origen_id,
                 origen_nombre, mensaje, leida)
            VALUES (%s, %s, %s, %s, %s, %s, %s, false)
            USING TTL {ttl_mensaje}
            """,
            (receptor_uuid, ts, uuid.uuid4(), "mensaje",
             emisor_uuid, emisor_nombre,
             f"{emisor_nombre} te envio un mensaje")
        )

    except Exception as e:
        raise RuntimeError(f"Error al guardar el mensaje en Cassandra: {e}")

    return {
        "mensaje_id":      str(mensaje_id),
        "conversacion_id": str(conversacion_id),
        "emisor":          emisor_nombre,
        "receptor":        receptor_nombre,
        "timestamp":       ts.isoformat()
    }


def op4_leer_mensajes(emisor_id: str, receptor_id: str, limite: int = 50) -> list:
    """Lee los ultimos N mensajes de una conversacion en orden cronologico."""
    cass = get_cassandra()
    conversacion_id = _par_a_conversacion_id(emisor_id, receptor_id)

    rows = list(cass.execute(
        """
        SELECT mensaje_id, emisor_nombre, contenido, leido, timestamp
        FROM mensajes_conversacion
        WHERE conversacion_id = %s
        LIMIT %s
        """,
        (conversacion_id, limite)
    ))
    rows = rows[-limite:]

    return [
        {
            "emisor":    r.emisor_nombre,
            "contenido": r.contenido,
            "leido":     r.leido,
            "timestamp": r.timestamp.isoformat()
        }
        for r in rows
    ]


def op4_paginar_feed(usuario_id: str, desde_timestamp: str, limite: int = 20) -> list:
    """
    Pagina el feed a partir de un timestamp de referencia.
    Devuelve las siguientes N publicaciones anteriores al timestamp dado.
    Implementa el requisito de paginacion del enunciado (seccion 3.1.c).
    """
    cass = get_cassandra()
    usuario_uuid = _oid_a_uuid(usuario_id)

    try:
        ts = datetime.fromisoformat(desde_timestamp.replace("Z", "+00:00"))
    except Exception:
        ts = datetime.now(timezone.utc)

    rows = cass.execute(
        """
        SELECT publicacion_id, autor_nombre, titulo, contenido, tipo, timestamp
        FROM feed_usuario
        WHERE usuario_id = %s AND timestamp < %s
        LIMIT %s
        """,
        (usuario_uuid, ts, limite)
    )

    return [
        {
            "publicacion_id": str(r.publicacion_id),
            "autor_nombre":   r.autor_nombre,
            "titulo":         r.titulo or "",
            "contenido":      (r.contenido[:150] + "...") if r.contenido and len(r.contenido) > 150 else (r.contenido or ""),
            "tipo":           r.tipo,
            "timestamp":      r.timestamp.isoformat()
        }
        for r in rows
    ]


def op4_notificaciones(usuario_id: str, limite: int = 10) -> list:
    """
    Devuelve las ultimas N notificaciones no leidas de un usuario.
    Implementa el requisito seccion 3.2.b del enunciado.
    """
    cass = get_cassandra()
    usuario_uuid = _oid_a_uuid(usuario_id)

    rows = list(cass.execute(
        """
        SELECT notif_id, tipo, origen_nombre, mensaje, leida, timestamp
        FROM notificaciones
        WHERE usuario_id = %s
        LIMIT 200
        """,
        (usuario_uuid,)
    ))

    no_leidas = [r for r in rows if not r.leida]
    no_leidas_sorted = sorted(no_leidas, key=lambda r: r.timestamp, reverse=True)[:limite]

    return [
        {
            "notif_id":  str(r.notif_id),
            "tipo":      r.tipo,
            "origen":    r.origen_nombre,
            "mensaje":   r.mensaje,
            "leida":     r.leida,
            "timestamp": r.timestamp.isoformat()
        }
        for r in no_leidas_sorted
    ]


def op4_marcar_leida(usuario_id: str, notif_id_str: str) -> bool:
    """
    Marca una notificacion como leida con UPDATE en Cassandra.
    Implementa el requisito seccion 3.2.c del enunciado.
    """
    cass = get_cassandra()
    usuario_uuid = _oid_a_uuid(usuario_id)

    try:
        notif_uuid = uuid.UUID(notif_id_str)
    except ValueError:
        return False

    notif_rows = list(cass.execute(
        "SELECT notif_id, timestamp FROM notificaciones WHERE usuario_id = %s LIMIT 200",
        (usuario_uuid,)
    ))

    ts = None
    for r in notif_rows:
        if r.notif_id == notif_uuid:
            ts = r.timestamp
            break

    if not ts:
        return False

    cass.execute(
        """
        UPDATE notificaciones SET leida = true
        WHERE usuario_id = %s AND timestamp = %s AND notif_id = %s
        """,
        (usuario_uuid, ts, notif_uuid)
    )
    return True


def op4_conversaciones_activas(usuario_id: str) -> list:
    """
    Lista las conversaciones activas de un usuario ordenadas por actividad reciente.
    Implementa el requisito seccion 3.3.c del enunciado.
    Usa la tabla auxiliar conversaciones_usuario para evitar scan global.
    """
    cass = get_cassandra()
    usuario_uuid = _oid_a_uuid(usuario_id)

    rows = cass.execute(
        """
        SELECT conversacion_id, otro_usuario_nombre, ultimo_mensaje, ultimo_texto
        FROM conversaciones_usuario
        WHERE usuario_id = %s
        LIMIT 20
        """,
        (usuario_uuid,)
    )

    return [
        {
            "conversacion_id": str(r.conversacion_id),
            "otro_usuario":    r.otro_usuario_nombre,
            "ultimo_mensaje":  r.ultimo_mensaje.isoformat(),
            "ultimo_texto":    r.ultimo_texto or ""
        }
        for r in rows
    ]


# ════════════════════════════════════════════════════════════════
# OP-5: REPORTE DE ENGAGEMENT  (MongoDB + Neo4j + Cassandra)
# ════════════════════════════════════════════════════════════════

def op5_reporte_engagement(autor_id: str, limite: int = 5) -> dict:
    """
    Reporte de rendimiento de las publicaciones de un usuario.

    Flujo:
      1. MongoDB   -> lista de publicaciones con datos maestros
      2. Cassandra -> reacciones por publicacion en tiempo real
      3. Neo4j     -> alcance en la red (usuarios a 1, 2 y 3 grados)

    Por que el alcance se calcula en Neo4j:
      Determinar cuantos usuarios estan a N grados del autor es un recorrido
      de grafo con BFS nativo. MongoDB requeriria joins recursivos con
      complejidad exponencial, y Cassandra no tiene el concepto de
      recorrido de grafo.
    """
    db   = get_mongo()
    neo  = get_neo4j()
    cass = get_cassandra()

    oid = ObjectId(autor_id)
    autor_raw = db.usuarios.find_one({"_id": oid}, {"nombre": 1})
    if not autor_raw:
        raise ValueError(f"Autor {autor_id} no encontrado en MongoDB")

    # 1. MONGODB: publicaciones del autor
    pubs_raw = list(db.publicaciones.find(
        {"autor_id": oid},
        {"_id": 1, "titulo": 1, "contenido": 1, "tipo": 1, "fecha": 1, "reacciones": 1}
    ).sort("fecha", -1).limit(limite))

    if not pubs_raw:
        return {
            "autor":         autor_raw["nombre"],
            "publicaciones": [],
            "mensaje":       "Este usuario no tiene publicaciones registradas"
        }

    # 2. CASSANDRA: reacciones por publicacion
    publicaciones = []
    for pub in pubs_raw:
        pub_id_str = str(pub["_id"])

        reacciones_cass = {}
        try:
            rows = cass.execute(
                "SELECT tipo_reaccion FROM reacciones_publicacion WHERE publicacion_id = %s",
                (_oid_a_uuid(pub_id_str),)
            )
            for r in rows:
                reacciones_cass[r.tipo_reaccion] = reacciones_cass.get(r.tipo_reaccion, 0) + 1
        except Exception:
            pass

        reacciones = reacciones_cass if reacciones_cass else pub.get("reacciones", {})
        total = sum(reacciones.values()) if isinstance(reacciones, dict) else 0

        publicaciones.append({
            "publicacion_id":   pub_id_str,
            "titulo":           pub.get("titulo") or (pub.get("contenido", "")[:60]),
            "tipo":             pub["tipo"],
            "fecha":            pub["fecha"].strftime("%Y-%m-%d") if pub.get("fecha") else "",
            "reacciones":       reacciones,
            "total_reacciones": total
        })

    # 3. NEO4J: alcance en la red del autor
    with neo.session() as s:
        res = s.run(
            """
            MATCH (autor:Usuario {id: $uid})-[:CONECTADO_CON*1..3]-(alcanzado:Usuario)
            WHERE alcanzado <> autor
            WITH alcanzado,
                 MIN(length(shortestPath((autor)-[:CONECTADO_CON*]-(alcanzado)))) AS grado
            RETURN grado, COUNT(DISTINCT alcanzado) AS cantidad
            ORDER BY grado
            """,
            uid=autor_id
        )
        alcance = {r["grado"]: r["cantidad"] for r in res}

    return {
        "autor":         autor_raw["nombre"],
        "publicaciones": publicaciones,
        "alcance_en_red": {
            "grado_1": alcance.get(1, 0),
            "grado_2": alcance.get(2, 0),
            "grado_3": alcance.get(3, 0),
            "total":   sum(alcance.values())
        }
    }