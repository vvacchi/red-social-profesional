-- ============================================================
-- RED SOCIAL PROFESIONAL — Esquema Cassandra
-- TP2 Tema 6 — Ingeniería de Datos II — Grupo 7
-- ============================================================
-- Ejecutar una sola vez:
--   docker exec -i cassandra-red-social cqlsh < cassandra/schema.cql

CREATE KEYSPACE IF NOT EXISTS red_social
    WITH replication = {
        'class': 'SimpleStrategy',
        'replication_factor': 1
    };

USE red_social;

-- ------------------------------------------------------------
-- TABLA 1: feed_usuario
-- Partition key : usuario_id  → cada usuario tiene su propio "buzón"
-- Clustering key: timestamp DESC, publicacion_id ASC
-- Justificación : leer el feed de cualquier usuario es O(1) sobre
--                 su partición. El fan-out on write escribe una fila
--                 por seguidor en el momento de la publicación.
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS feed_usuario (
    usuario_id      UUID,
    timestamp       TIMESTAMP,
    publicacion_id  UUID,
    autor_id        UUID,
    autor_nombre    TEXT,
    titulo          TEXT,
    contenido       TEXT,
    tipo            TEXT,
    PRIMARY KEY (usuario_id, timestamp, publicacion_id)
) WITH CLUSTERING ORDER BY (timestamp DESC, publicacion_id ASC);

-- ------------------------------------------------------------
-- TABLA 2: notificaciones
-- Partition key : usuario_id
-- Clustering key: timestamp DESC, notif_id ASC
-- TTL           : se aplica por fila al momento del INSERT
--                 conexion=30d, reaccion=7d, mensaje=90d, oferta=14d
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS notificaciones (
    usuario_id      UUID,
    timestamp       TIMESTAMP,
    notif_id        UUID,
    tipo            TEXT,
    origen_id       UUID,
    origen_nombre   TEXT,
    mensaje         TEXT,
    leida           BOOLEAN,
    PRIMARY KEY (usuario_id, timestamp, notif_id)
) WITH CLUSTERING ORDER BY (timestamp DESC, notif_id ASC);

-- ------------------------------------------------------------
-- TABLA 3: publicaciones_autor
-- Partition key : autor_id
-- Clustering key: timestamp DESC
-- Justificación : ver todas las publicaciones de un autor sin scan global.
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS publicaciones_autor (
    autor_id        UUID,
    timestamp       TIMESTAMP,
    publicacion_id  UUID,
    titulo          TEXT,
    contenido       TEXT,
    tipo            TEXT,
    PRIMARY KEY (autor_id, timestamp, publicacion_id)
) WITH CLUSTERING ORDER BY (timestamp DESC, publicacion_id ASC);

-- ------------------------------------------------------------
-- TABLA 4: reacciones_publicacion
-- Partition key : publicacion_id
-- Clustering key: usuario_id
-- Justificación : contar y listar reacciones sin scan global.
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS reacciones_publicacion (
    publicacion_id  UUID,
    usuario_id      UUID,
    tipo_reaccion   TEXT,
    timestamp       TIMESTAMP,
    PRIMARY KEY (publicacion_id, usuario_id)
);

-- ------------------------------------------------------------
-- TABLA 5: mensajes_conversacion
-- Partition key : conversacion_id  → todos los mensajes del par A↔B juntos
-- Clustering key: timestamp ASC    → orden cronológico natural de chat
-- Justificación : leer los últimos 50 mensajes es O(1) sobre una sola partición.
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS mensajes_conversacion (
    conversacion_id UUID,
    timestamp       TIMESTAMP,
    mensaje_id      UUID,
    emisor_id       UUID,
    emisor_nombre   TEXT,
    contenido       TEXT,
    leido           BOOLEAN,
    PRIMARY KEY (conversacion_id, timestamp, mensaje_id)
) WITH CLUSTERING ORDER BY (timestamp ASC, mensaje_id ASC);

-- ------------------------------------------------------------
-- TABLA 6: conversaciones_usuario  (tabla auxiliar)
-- Partition key : usuario_id
-- Clustering key: ultimo_mensaje DESC
-- Justificación : sin esta tabla no se puede listar las conversaciones
--                 de un usuario (Cassandra no tiene joins ni scans globales).
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS conversaciones_usuario (
    usuario_id          UUID,
    ultimo_mensaje      TIMESTAMP,
    conversacion_id     UUID,
    otro_usuario_id     UUID,
    otro_usuario_nombre TEXT,
    ultimo_texto        TEXT,
    PRIMARY KEY (usuario_id, ultimo_mensaje, conversacion_id)
) WITH CLUSTERING ORDER BY (ultimo_mensaje DESC, conversacion_id ASC);
