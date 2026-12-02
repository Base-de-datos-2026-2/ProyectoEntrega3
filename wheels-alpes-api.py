from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pymongo import MongoClient
from datetime import datetime
import os

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"]
)

# La cadena de conexión NO va en el código: se lee de la variable de entorno MONGO_URI (Render)
client = MongoClient(os.environ["MONGO_URI"])
db = client["wheels_alpes"]


def rango(anio: int):
    return {"$gte": datetime(anio, 1, 1), "$lt": datetime(anio + 1, 1, 1)}


@app.get("/")
def inicio():
    return {"estado": "API Wheels Alpes funcionando correctamente"}


# ---------- RF1 y RF2: escritura (el esquema de validación de Mongo valida el documento) ----------
@app.post("/resenas")
def post_resena(datos: dict):
    datos["fecha_creacion"] = datetime.now()
    datos["estado"] = "publicada"
    db["resenas_conductores"].insert_one(datos)
    return {"mensaje": "Reseña guardada"}


@app.post("/calificaciones")
def post_calificacion(datos: dict):
    datos["fecha_creacion"] = datetime.now()
    db["calificaciones_pasajeros"].insert_one(datos)
    return {"mensaje": "Calificación guardada"}


# ---------- RFC1: top 10 conductores ----------
@app.get("/rfc1")
def rfc1(anio: int = 2026, zona: str = None):
    filtro = {"estado": "publicada", "fecha_creacion": rango(anio)}
    if zona:
        filtro["zona_origen"] = zona
    pipeline = [
        {"$match": filtro},
        {"$group": {
            "_id": "$id_conductor",
            "promedio": {"$avg": "$calificacion"},
            "total_resenas": {"$sum": 1},
            "viajes": {"$addToSet": "$id_viaje"}
        }},
        {"$project": {
            "_id": 0,
            "id_conductor": "$_id",
            "promedio": 1,
            "total_resenas": 1,
            "total_viajes": {"$size": "$viajes"}
        }},
        {"$sort": {"promedio": -1}},
        {"$limit": 10}
    ]
    return list(db["resenas_conductores"].aggregate(pipeline))


# ---------- RFC2: evolución mensual de un conductor ----------
@app.get("/rfc2/{id_conductor}")
def rfc2(id_conductor: int, anio: int = 2026):
    pipeline = [
        {"$match": {"id_conductor": id_conductor, "estado": "publicada",
                    "fecha_creacion": rango(anio)}},
        {"$group": {"_id": {"$month": "$fecha_creacion"},
                    "promedio": {"$avg": "$calificacion"},
                    "total_resenas": {"$sum": 1}}},
        {"$sort": {"_id": 1}},
        {"$project": {"_id": 0, "mes": "$_id", "promedio": 1, "total_resenas": 1}}
    ]
    return list(db["resenas_conductores"].aggregate(pipeline))


# ---------- RFC3: comparativo de un grupo de conductores (ids separados por coma) ----------
@app.get("/rfc3")
def rfc3(ids: str, anio: int = 2026):
    lista = [int(i) for i in ids.split(",")]
    conductores = list(db["resenas_conductores"].aggregate([
        {"$match": {"id_conductor": {"$in": lista}, "estado": "publicada"}},
        {"$group": {
            "_id": "$id_conductor",
            "promedio": {"$avg": "$calificacion"},
            "total_resenas": {"$sum": 1},
            "con_respuesta": {"$sum": {"$cond": [{"$eq": [{"$type": "$respuesta_conductor"}, "object"]}, 1, 0]}}
        }},
        {"$project": {
            "_id": 0,
            "id_conductor": "$_id",
            "promedio": 1,
            "total_resenas": 1,
            "porcentaje_con_respuesta": {"$multiply": [{"$divide": ["$con_respuesta", "$total_resenas"]}, 100]}
        }},
        {"$sort": {"promedio": -1}}
    ]))
    zonas = list(db["resenas_conductores"].aggregate([
        {"$match": {"id_conductor": {"$in": lista}, "estado": "publicada",
                    "fecha_creacion": rango(anio)}},
        {"$group": {"_id": "$zona_origen",
                    "promedio": {"$avg": "$calificacion"},
                    "total_resenas": {"$sum": 1}}},
        {"$project": {"_id": 0, "zona_origen": "$_id", "promedio": 1, "total_resenas": 1}},
        {"$sort": {"promedio": -1}}
    ]))
    return {"conductores": conductores, "zonas": zonas}


# ---------- RFA1: tablero del conductor ----------
@app.get("/rfa1/{id_conductor}")
def rfa1(id_conductor: int, anio: int = 2026):
    resumen = list(db["resenas_conductores"].aggregate([
        {"$match": {"id_conductor": id_conductor, "estado": "publicada"}},
        {"$group": {
            "_id": "$id_conductor",
            "promedio": {"$avg": "$calificacion"},
            "total_resenas": {"$sum": 1},
            "con_respuesta": {"$sum": {"$cond": [{"$eq": [{"$type": "$respuesta_conductor"}, "object"]}, 1, 0]}}
        }},
        {"$project": {
            "_id": 0,
            "id_conductor": "$_id",
            "promedio": 1,
            "total_resenas": 1,
            "con_respuesta": 1,
            "porcentaje_con_respuesta": {"$multiply": [{"$divide": ["$con_respuesta", "$total_resenas"]}, 100]}
        }}
    ]))
    eliminadas = db["resenas_conductores"].count_documents({
        "id_conductor": id_conductor, "estado": "eliminada",
        "fecha_eliminacion": rango(anio)})
    mensual = list(db["resenas_conductores"].aggregate([
        {"$match": {"id_conductor": id_conductor, "estado": "publicada"}},
        {"$group": {
            "_id": {"anio": {"$year": "$fecha_creacion"}, "mes": {"$month": "$fecha_creacion"}},
            "promedio": {"$avg": "$calificacion"},
            "total_resenas": {"$sum": 1}}},
        {"$sort": {"_id.anio": 1, "_id.mes": 1}},
        {"$project": {"_id": 0, "anio": "$_id.anio", "mes": "$_id.mes",
                      "promedio": 1, "total_resenas": 1}}
    ]))
    return {"resumen": resumen[0] if resumen else None,
            "eliminadas": eliminadas,
            "mensual": mensual}


# ---------- RFA2: tablero del pasajero ----------
@app.get("/rfa2/{id_pasajero}")
def rfa2(id_pasajero: int):
    escritas = list(db["resenas_conductores"].find(
        {"id_pasajero": id_pasajero},
        {"_id": 0, "id_viaje": 1, "id_conductor": 1, "calificacion": 1,
         "comentario": 1, "estado": 1, "fecha_creacion": 1}
    ).sort("fecha_creacion", -1))
    recibido = list(db["calificaciones_pasajeros"].aggregate([
        {"$match": {"id_pasajero": id_pasajero}},
        {"$group": {"_id": "$id_pasajero",
                    "promedio": {"$avg": "$calificacion"},
                    "total_calificaciones": {"$sum": 1}}},
        {"$project": {"_id": 0, "id_pasajero": "$_id", "promedio": 1,
                      "total_calificaciones": 1}}
    ]))
    return {"resenas_escritas": escritas,
            "promedio_recibido": recibido[0] if recibido else None}


# ---------- Endpoints planos (cada bloque es una lista simple, para las fuentes REST de APEX) ----------
@app.get("/rfa1/{id_conductor}/resumen")
def rfa1_resumen(id_conductor: int, anio: int = 2026):
    r = rfa1(id_conductor, anio)
    if not r["resumen"]:
        return []
    return [{**r["resumen"], "eliminadas": r["eliminadas"]}]


@app.get("/rfa1/{id_conductor}/mensual")
def rfa1_mensual(id_conductor: int, anio: int = 2026):
    return rfa1(id_conductor, anio)["mensual"]


@app.get("/rfa2/{id_pasajero}/escritas")
def rfa2_escritas(id_pasajero: int):
    return rfa2(id_pasajero)["resenas_escritas"]


@app.get("/rfa2/{id_pasajero}/recibido")
def rfa2_recibido(id_pasajero: int):
    r = rfa2(id_pasajero)["promedio_recibido"]
    return [r] if r else []
