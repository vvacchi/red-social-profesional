# Red Social Profesional — Capa Poliglota

Capa de persistencia poliglota que integra **MongoDB + Neo4j + Cassandra** en 5 operaciones de negocio cohesivas.

---

## Arquitectura

| Motor | Responsabilidad | Datos que gestiona |
|---|---|---|
| **MongoDB** | Fuente de verdad histórica | Perfiles, ofertas, postulaciones, publicaciones |
| **Neo4j Aura** | Red de relaciones y grafos | Conexiones, grados de separación, recomendaciones |
| **Cassandra** | Alta escritura y series temporales | Feed, notificaciones, mensajes privados |

---

## Requisitos previos

- Python 3.10+
- MongoDB corriendo localmente con la base de datos cargada
- Neo4j Aura con la instancia activa
- Docker con Cassandra corriendo (ver instrucciones abajo)

---

## Instalación

```bash
# 1. Clonar el repositorio
git clone <url-del-repositorio>
cd <nombre-del-repositorio>

# 2. Crear entorno virtual
python -m venv .venv
source .venv/Scripts/activate   # Windows
# source .venv/bin/activate     # Linux/Mac

# 3. Instalar dependencias
pip install -r requirements.txt

# 4. Configurar variables de entorno
cp .env.example .env
# Editar .env con las credenciales reales
```

---

## Levantar Cassandra con Docker

```bash
# Iniciar el contenedor (solo la primera vez)
docker run --name cassandra-tp2 -p 9042:9042 -d cassandra:latest

# Esperar ~60 segundos y verificar que este listo
docker exec -it cassandra-tp2 cqlsh

# Cargar el schema (solo la primera vez, en PowerShell)
Get-Content cassandra\schema.cql | docker exec -i cassandra-tp2 cqlsh

# En bash/Linux:
# docker exec -i cassandra-tp2 cqlsh < cassandra/schema.cql
```

---

## Ejecutar la aplicacion

```bash
python menu.py
```

La aplicacion presenta un menu interactivo con las 5 operaciones poliglotas.

---

## Las 5 operaciones

| Operacion | Motores | Descripcion |
|---|---|---|
| **OP-1** Timeline del usuario | MongoDB + Neo4j + Cassandra | Feed, perfil, postulaciones, conexiones recientes y sugerencias |
| **OP-2** Publicar contenido | MongoDB + Neo4j + Cassandra | Registra en MongoDB, fan-out al feed de conexiones via Cassandra |
| **OP-3** Busqueda de candidatos | MongoDB + Neo4j | Busca por habilidades y sector, filtra por grado de red |
| **OP-4** Mensajes privados | MongoDB + Cassandra | Verifica conexion en MongoDB, almacena mensaje en Cassandra |
| **OP-5** Reporte de engagement | MongoDB + Neo4j + Cassandra | Publicaciones, reacciones y alcance en la red |

---

## Estructura del proyecto

```
tp2/
├── menu.py              # Interfaz interactiva - punto de entrada
├── operaciones.py       # Las 5 operaciones poliglotas (Refactorizar a futuro separando operaciones por archivos)
├── conexiones.py        # Conexiones a los 3 motores (singletons)
├── requirements.txt     # Dependencias Python
├── .env.example         # Template de variables de entorno
├── cassandra/
│   └── schema.cql       # Esquema de tablas Cassandra (ejecutar una vez)
└── README.md
```

---

## Variables de entorno

Copiar `.env.example` como `.env` y completar con las credenciales reales:

```
MONGO_URI=mongodb://localhost:27017/
MONGO_DB=nombre_de_tu_base

NEO4J_URI=neo4j+s://tu_instancia.databases.neo4j.io
NEO4J_USER=neo4j
NEO4J_PASS=tu_password_de_aura

CASSANDRA_HOST=127.0.0.1
CASSANDRA_PORT=9042
CASSANDRA_KEYSPACE=nombre_de_tu_keyspace
```

---

## Bibliografia

- Harrison, G. (2015). *Next Generation Databases*. Apress.
- Pivert, O. (2018). *NoSQL Data Models*. ISTE.
- Apache Software Foundation. (s/f). *Apache Cassandra Documentation*. https://cassandra.apache.org/doc/
- MongoDB, Inc. (s/f). *MongoDB Documentation*. https://www.mongodb.com/docs/
- Neo4j, Inc. (s/f). *Neo4j Documentation*. https://neo4j.com/docs/