# menu.py
# ============================================================
# Interfaz de menu interactivo - Capa Poliglota
# TP2 Tema 6 - Ingenieria de Datos II - Grupo 7
#
# Justificacion de la modalidad elegida (menu interactivo):
#   Se eligio menu interactivo en consola por sobre CLI o API REST porque:
#   - No requiere levantar un servidor HTTP ni instalar frameworks adicionales.
#   - Las 5 operaciones son invocables sin modificar el codigo fuente.
#   - Es facil de demostrar en vivo durante la defensa oral.
#   - Cumple todos los requisitos minimos del enunciado (seccion 5).
# ============================================================

import sys
from conexiones import get_mongo, cerrar_todo
from operaciones import (
    op1_timeline,
    op2_publicar,
    op3_buscar_candidatos,
    op4_enviar_mensaje,
    op4_leer_mensajes,
    op4_paginar_feed,
    op4_notificaciones,
    op4_marcar_leida,
    op4_conversaciones_activas,
    op5_reporte_engagement
)

SECTORES = [
    "Tecnologia", "Finanzas", "Salud", "Educacion", "Marketing",
    "Ingenieria", "Recursos Humanos", "Legal", "Consultoria", "Manufactura",
    "Logistica", "Energia", "Farmaceutica", "Retail", "Agroindustria"
]

SECTORES_REALES = [
    "Tecnologia", "Finanzas", "Salud", "Educacion", "Marketing",
    "Ingenieria", "Recursos Humanos", "Legal", "Consultoria", "Manufactura",
    "Logistica", "Energia", "Farmaceutica", "Retail", "Agroindustria"
]


# ── Utilidades ────────────────────────────────────────────────

def sep(titulo=""):
    linea = "=" * 65
    if titulo:
        print(f"\n{linea}\n  {titulo}\n{linea}")
    else:
        print(linea)


def elegir_usuario(prompt="Elegi un usuario", excluir_id=None):
    """Muestra los primeros 20 usuarios de MongoDB para elegir por numero."""
    db = get_mongo()
    query = {}
    if excluir_id:
        from bson import ObjectId
        query = {"_id": {"$ne": ObjectId(excluir_id)}}

    usuarios = list(db.usuarios.find(
        query, {"nombre": 1, "titular": 1, "sector": 1}
    ).limit(20))

    print(f"\n  {prompt}:")
    for i, u in enumerate(usuarios, 1):
        nombre = u.get("nombre") or "(sin nombre)"
        print(f"    {i:2}. {nombre} - {u.get('titular', '')} ({u.get('sector', '')})")

    while True:
        try:
            op = int(input("\n  Numero: ").strip())
            if 1 <= op <= len(usuarios):
                u = usuarios[op - 1]
                print(f"  -> {u.get('nombre', '(sin nombre)')}")
                return str(u["_id"]), u.get("nombre", "(sin nombre)")
        except (ValueError, KeyboardInterrupt):
            pass
        print("  Opcion invalida.")


# ── Operaciones ───────────────────────────────────────────────

def menu_op1():
    sep("OP-1 - Timeline del usuario  [MongoDB + Neo4j + Cassandra]")
    print("  Feed, perfil, postulaciones, conexiones recientes y sugerencias.\n")

    uid, nombre = elegir_usuario("De quien queres ver el timeline?")
    print(f"\n  Consultando los 3 motores para {nombre}...")

    try:
        r = op1_timeline(uid)
    except Exception as e:
        print(f"\n  Error: {e}")
        return

    sep("RESULTADO")

    p = r["perfil"]
    print(f"\n  {p['nombre']} | {p['titular']}")
    print(f"  Sector: {p['sector']} | Pais: {p['pais']}")
    habs = ", ".join(p["habilidades"][:5])
    print(f"  Habilidades: {habs}")

    print(f"\n  Notificaciones no leidas: {r['notificaciones_no_leidas']}")

    print(f"\n  Feed ({len(r['feed'])} publicaciones recientes):")
    for pub in r["feed"][:3]:
        texto = pub["titulo"] or pub["contenido"]
        print(f"     [{pub['tipo']}] {pub['autor_nombre']}: {texto[:65]}")
    if not r["feed"]:
        print("     (sin publicaciones en el feed - publica algo con OP-2)")

    print(f"\n  Postulaciones activas ({len(r['postulaciones_activas'])}):")
    for post in r["postulaciones_activas"]:
        print(f"     {post['oferta']} en {post['empresa']} -> {post['estado']}")
    if not r["postulaciones_activas"]:
        print("     (sin postulaciones activas)")

    print(f"\n  Conexiones recientes ({len(r['conexiones_recientes'])}):")
    for c in r["conexiones_recientes"]:
        print(f"     {c['nombre']} ({c['titular']})")
    if not r["conexiones_recientes"]:
        print("     (sin conexiones en los ultimos 7 dias)")

    print(f"\n  Sugerencias para conectar:")
    for s in r["sugerencias"]:
        print(f"     {s['nombre']} - {s['titular']} | {s['conexiones_comunes']} en comun")
    if not r["sugerencias"]:
        print("     (sin sugerencias disponibles)")

    if len(r["feed"]) >= 3:
        print(f"\n  Ver mas publicaciones anteriores?  1) Si   2) No")
        if input("  Elegir (1-2): ").strip() == "1":
            ultimo_ts = r["feed"][-1]["timestamp"]
            mas = op4_paginar_feed(uid, ultimo_ts)
            if mas:
                print(f"\n  Publicaciones anteriores ({len(mas)}):")
                for pub in mas:
                    texto = pub["titulo"] or pub["contenido"]
                    print(f"     [{pub['tipo']}] {pub['autor_nombre']}: {texto[:65]}")
            else:
                print("  No hay mas publicaciones en el feed.")


def menu_op2():
    sep("OP-2 - Publicar contenido  [MongoDB + Neo4j + Cassandra]")
    print("  Registra en MongoDB y distribuye al feed de las conexiones (fan-out).\n")

    uid, nombre = elegir_usuario("Quien publica?")

    print("\n  Datos de la publicacion:")
    titulo    = input("  Titulo (Enter para omitir): ").strip()
    contenido = input("  Contenido: ").strip()
    if not contenido:
        print("  Operacion cancelada.")
        return

    print("  Tipo:  1) post   2) articulo   3) compartido")
    tipos = {"1": "post", "2": "articulo", "3": "compartido"}
    tipo  = tipos.get(input("  Elegir (1-3): ").strip(), "post")

    print(f"\n  Publicando y distribuyendo al feed...")
    try:
        r = op2_publicar(uid, titulo, contenido, tipo)
    except Exception as e:
        print(f"\n  Error: {e}")
        return

    sep("RESULTADO")
    print(f"\n  Publicacion creada exitosamente")
    print(f"     ID MongoDB:             {r['publicacion_id']}")
    print(f"     Autor:                  {r['autor']}")
    print(f"     Tipo:                   {r['tipo']}")
    print(f"     Conexiones notificadas: {r['seguidores_notificados']}")


def menu_op3():
    sep("OP-3 - Busqueda de candidatos  [MongoDB + Neo4j]")
    print("  Busca por habilidades en MongoDB y filtra por cercania en la red.\n")

    recruiter_id, recruiter_nombre = elegir_usuario("Quien es el recruiter?")

    print("\n  Habilidades a buscar (separadas por coma):")
    print("  Ejemplos: Python,MongoDB | JavaScript,React | AutoCAD,BIM | SQL,Excel")
    entrada = input("  Habilidades: ").strip()
    habilidades = [h.strip() for h in entrada.split(",") if h.strip()]
    if not habilidades:
        habilidades = ["Python"]

    print("\n  Sectores disponibles:")
    for i, s in enumerate(SECTORES_REALES, 1):
        print(f"    {i:2}. {s}")
    try:
        idx    = int(input("  Elegir sector (numero): ").strip()) - 1
        sector = SECTORES_REALES[idx] if 0 <= idx < len(SECTORES_REALES) else "Tecnologia"
    except (ValueError, IndexError):
        sector = "Tecnologia"

    print(f"\n  Buscando candidatos con {habilidades} en {sector}...")
    try:
        r = op3_buscar_candidatos(recruiter_id, habilidades, sector)
    except Exception as e:
        print(f"\n  Error: {e}")
        return

    sep("RESULTADO")
    print(f"\n  Encontrados en MongoDB:         {r['total_mongo']}")
    print(f"  Dentro de la red del recruiter: {r['en_red_del_recruiter']}")

    if r["candidatos"]:
        print(f"\n  Candidatos en la red (por grado de conexion):")
        for c in r["candidatos"][:8]:
            print(f"     {c['nombre']} ({c['titular']}) - {c['pais']} - Grado {c['grado']}")
            print(f"     Match: {', '.join(c['habilidades_match'])}")
    else:
        print("\n  No se encontraron candidatos en la red del recruiter.")

    if r.get("fuera_de_red"):
        print(f"\n  Candidatos fuera de la red (sin conexion detectada):")
        for c in r["fuera_de_red"][:3]:
            print(f"     {c['nombre']} ({c['titular']})")


def menu_op4():
    sep("OP-4 - Mensajes privados  [MongoDB + Cassandra]")
    print("  Verifica conexion en MongoDB y almacena mensajes en Cassandra.\n")

    print("  Que queres hacer?")
    print("    1. Enviar un mensaje")
    print("    2. Leer una conversacion")
    print("    3. Ver notificaciones no leidas")
    print("    4. Ver conversaciones activas")
    sub = input("\n  Elegir (1-4): ").strip()

    if sub == "1":
        emisor_id,   emisor_nombre   = elegir_usuario("Quien envia?")
        receptor_id, receptor_nombre = elegir_usuario("A quien le escribe?", excluir_id=emisor_id)

        contenido = input("\n  Mensaje: ").strip()
        if not contenido:
            print("  Operacion cancelada.")
            return

        print(f"\n  Verificando conexion y enviando mensaje...")
        try:
            r = op4_enviar_mensaje(emisor_id, receptor_id, contenido)
            sep("RESULTADO")
            print(f"\n  Mensaje enviado")
            print(f"     De:   {r['emisor']}")
            print(f"     Para: {r['receptor']}")
            print(f"     Hora: {r['timestamp'][:19]}")
        except PermissionError as e:
            print(f"\n  Aviso: {e}")
        except Exception as e:
            print(f"\n  Error: {e}")

    elif sub == "2":
        uid1, nombre1 = elegir_usuario("Primer participante")
        uid2, nombre2 = elegir_usuario("Segundo participante", excluir_id=uid1)

        print(f"\n  Leyendo conversacion entre {nombre1} y {nombre2}...")
        try:
            mensajes = op4_leer_mensajes(uid1, uid2)
            sep("RESULTADO")
            if not mensajes:
                print("\n  No hay mensajes en esta conversacion todavia.")
                print("  Podes enviar uno con la opcion 1.")
            else:
                print(f"\n  Ultimos {len(mensajes)} mensajes:\n")
                for m in mensajes:
                    leido = "[leido]" if m["leido"] else "[no leido]"
                    print(f"  [{m['timestamp'][:16]}] {leido} {m['emisor']}: {m['contenido']}")
        except Exception as e:
            print(f"\n  Error: {e}")

    elif sub == "3":
        uid, nombre = elegir_usuario("De quien queres ver las notificaciones?")
        print(f"\n  Cargando notificaciones no leidas de {nombre}...")
        try:
            notifs = op4_notificaciones(uid)
            sep("RESULTADO")
            if not notifs:
                print(f"\n  {nombre} no tiene notificaciones no leidas.")
            else:
                print(f"\n  Ultimas {len(notifs)} notificaciones no leidas de {nombre}:\n")
                for i, n in enumerate(notifs, 1):
                    print(f"  {i}. [{n['tipo'].upper()}] {n['mensaje']}")
                    print(f"     Origen: {n['origen']} | {n['timestamp'][:16]}")

                print(f"\n  Marcar una como leida?  1) Si   2) No")
                if input("  Elegir (1-2): ").strip() == "1":
                    try:
                        idx = int(input("  Numero de notificacion: ").strip()) - 1
                        if 0 <= idx < len(notifs):
                            ok = op4_marcar_leida(uid, notifs[idx]["notif_id"])
                            if ok:
                                print(f"  Notificacion marcada como leida.")
                            else:
                                print(f"  No se pudo marcar la notificacion.")
                    except ValueError:
                        print("  Opcion invalida.")
        except Exception as e:
            print(f"\n  Error: {e}")

    elif sub == "4":
        uid, nombre = elegir_usuario("De quien queres ver las conversaciones?")
        print(f"\n  Cargando conversaciones activas de {nombre}...")
        try:
            convs = op4_conversaciones_activas(uid)
            sep("RESULTADO")
            if not convs:
                print(f"\n  {nombre} no tiene conversaciones activas.")
                print("  Podes iniciar una con la opcion 1.")
            else:
                print(f"\n  Conversaciones activas de {nombre} ({len(convs)}):\n")
                for i, c in enumerate(convs, 1):
                    ultimo = c["ultimo_mensaje"][:16]
                    texto  = c["ultimo_texto"][:55] if c["ultimo_texto"] else "(sin texto)"
                    print(f"  {i}. Con {c['otro_usuario']} - {ultimo}")
                    print(f"     Ultimo mensaje: {texto}")
        except Exception as e:
            print(f"\n  Error: {e}")

    else:
        print("  Opcion invalida.")


def menu_op5():
    sep("OP-5 - Reporte de engagement  [MongoDB + Neo4j + Cassandra]")
    print("  Muestra el rendimiento de publicaciones y alcance en la red.\n")

    uid, nombre = elegir_usuario("De que autor queres el reporte?")
    print(f"\n  Generando reporte para {nombre}...")

    try:
        r = op5_reporte_engagement(uid)
    except Exception as e:
        print(f"\n  Error: {e}")
        return

    sep("RESULTADO")
    print(f"\n  Reporte de {r['autor']}\n")

    if not r.get("publicaciones"):
        print(f"  {r.get('mensaje', 'Sin publicaciones')}")
    else:
        print(f"  Ultimas {len(r['publicaciones'])} publicaciones:")
        for p in r["publicaciones"]:
            titulo = (p["titulo"] or "(sin titulo)")[:55]
            print(f"\n  [{p['tipo']}] {titulo} - {p['fecha']}")
            print(f"     Reacciones: {p['reacciones']} | Total: {p['total_reacciones']}")

    alcance = r.get("alcance_en_red", {})
    print(f"\n  Alcance potencial en la red:")
    print(f"     1er grado: {alcance.get('grado_1', 0):>6} personas")
    print(f"     2do grado: {alcance.get('grado_2', 0):>6} personas")
    print(f"     3er grado: {alcance.get('grado_3', 0):>6} personas")
    print(f"     Total:     {alcance.get('total', 0):>6} personas alcanzables")


# ── Menu principal ────────────────────────────────────────────

MENU = {
    "1": ("OP-1 - Timeline del usuario        [3 motores]", menu_op1),
    "2": ("OP-2 - Publicar contenido           [3 motores]", menu_op2),
    "3": ("OP-3 - Busqueda de candidatos       [2 motores]", menu_op3),
    "4": ("OP-4 - Mensajes privados            [2 motores]", menu_op4),
    "5": ("OP-5 - Reporte de engagement        [3 motores]", menu_op5),
    "0": ("Salir", None),
}


def main():
    sep("RED SOCIAL PROFESIONAL - Capa Poliglota")
    print("  TP2 Tema 6 - Ingenieria de Datos II - Grupo 7")
    print("  Motores: MongoDB (local) + Neo4j Aura + Cassandra (Docker)\n")

    while True:
        print("\n  Que operacion queres ejecutar?\n")
        for k, (desc, _) in MENU.items():
            print(f"    {k}. {desc}")

        op = input("\n  Ingresa el numero: ").strip()

        if op == "0":
            print("\n  Cerrando conexiones...")
            cerrar_todo()
            print("  Hasta luego!\n")
            sys.exit(0)

        if op not in MENU:
            print("  Opcion invalida.")
            continue

        _, fn = MENU[op]
        try:
            fn()
        except KeyboardInterrupt:
            print("\n  Operacion cancelada.")
        except Exception as e:
            print(f"\n  Error inesperado: {e}")
            print("  Verifica que los tres motores esten corriendo.")

        input("\n  Presiona Enter para volver al menu...")


if __name__ == "__main__":
    main()