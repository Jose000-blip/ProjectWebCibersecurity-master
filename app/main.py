from contextlib import asynccontextmanager
from datetime import datetime, timedelta

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.database import get_db, seed_database
from app.models.entities import CasoUsuarioDB, InfoItemDB, SolucionDB
from app.routers import auditoria, comunidad, estadisticas, ia, informacion
from app.web import ROOT_DIR, templates, wants_html


@asynccontextmanager
async def lifespan(_: FastAPI):
    seed_database()
    yield


app = FastAPI(
    title="Plataforma Web Interactiva de Ciberseguridad",
    description="Comunidad, conocimiento y análisis preventivo de incidentes de ciberseguridad.",
    version="2.0.0",
    lifespan=lifespan,
)
app.mount("/static", StaticFiles(directory=str(ROOT_DIR / "static")), name="static")
app.include_router(comunidad.router)
app.include_router(informacion.router)
app.include_router(estadisticas.router)
app.include_router(ia.router)
app.include_router(auditoria.router)


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    if wants_html(request):
        return templates.TemplateResponse(
            request=request,
            name="error.html",
            context={"status_code": exc.status_code, "message": exc.detail},
            status_code=exc.status_code,
        )
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    if wants_html(request):
        return templates.TemplateResponse(
            request=request,
            name="error.html",
            context={"status_code": 422, "message": "Los datos enviados no superan la validación."},
            status_code=422,
        )
    return JSONResponse(status_code=422, content={"detail": exc.errors()})


@app.get("/", tags=["Inicio"])
def root(request: Request, db: Session = Depends(get_db)):
    if wants_html(request):
        casos = db.scalars(
            select(CasoUsuarioDB)
            .where(CasoUsuarioDB.estado == "Activo")
            .order_by(CasoUsuarioDB.fecha_creacion.desc(), CasoUsuarioDB.id.desc())
            .limit(3)
        ).all()
        alertas_criticas = db.scalars(
            select(CasoUsuarioDB)
            .where(CasoUsuarioDB.estado == "Activo", CasoUsuarioDB.severidad == "Alta")
            .order_by(CasoUsuarioDB.fecha_creacion.desc(), CasoUsuarioDB.id.desc())
            .limit(4)
        ).all()
        soluciones_destacadas = db.execute(
            select(CasoUsuarioDB, SolucionDB)
            .join(SolucionDB, SolucionDB.id_caso == CasoUsuarioDB.id)
            .where(
                CasoUsuarioDB.estado == "Activo",
                SolucionDB.estado == "Activo",
                SolucionDB.es_verificada.is_(True),
                CasoUsuarioDB.fecha_creacion >= datetime.now() - timedelta(days=7),
            )
            .order_by(
                (CasoUsuarioDB.votos_positivos - CasoUsuarioDB.votos_negativos).desc(),
                CasoUsuarioDB.fecha_creacion.desc(),
            )
            .limit(4)
        ).all()
        metrics = estadisticas.construir_metricas(db)
        return templates.TemplateResponse(
            request=request, name="index.html",
            context={
                "casos": casos,
                "alertas_criticas": alertas_criticas,
                "soluciones_destacadas": soluciones_destacadas,
                "metricas": metrics,
            },
        )
    return {
        "sistema": "Operativo",
        "persistencia": "SQLAlchemy (DATABASE_URL; SQLite local por defecto)",
        "mensaje": "Plataforma de ciberseguridad en línea. Visita /docs para la API.",
    }


@app.get("/comunidad", include_in_schema=False)
def pagina_comunidad(
    request: Request,
    q: str | None = Query(None, max_length=100),
    orden: str = Query("hot", pattern="^(hot|top|new|sin_resolver)$"),
    estado: str = Query("Activo", pattern="^(Activo|Inactivo)$"),
    sort: str | None = Query(None, pattern="^(new|discussed)$"),
    subcomunidad: str | None = Query(None),
    db: Session = Depends(get_db),
):
    if subcomunidad and subcomunidad not in comunidad.SUBCOMUNIDADES:
        raise HTTPException(status_code=422, detail="Subcomunidad no válida.")
    if sort:
        orden = "new" if sort == "new" else "hot"
    casos = comunidad.construir_feed(
        db, palabra_clave=q, orden=orden, subcomunidad=subcomunidad, estado=estado, limit=50
    )
    karma = estadisticas.construir_karma(db)
    return templates.TemplateResponse(
        request=request, name="comunidad.html",
        context={
            "casos": casos,
            "historico": estado == "Inactivo",
            "filtros": {"palabra_clave": q or "", "categoria": "", "estado": estado},
            "sort": orden,
            "orden": orden,
            "subcomunidades": comunidad.SUBCOMUNIDADES,
            "subcomunidad_activa": subcomunidad or "",
            "karma_usuarios": karma,
            "hilos": {
                caso.id: comunidad._construir_hilos(db, caso.id, karma)
                for caso in casos
            },
            "respuestas_totales": {
                caso.id: db.scalar(
                    select(func.count())
                    .select_from(SolucionDB)
                    .where(
                        SolucionDB.id_caso == caso.id,
                        SolucionDB.estado == "Activo",
                    )
                )
                or 0
                for caso in casos
            },
            "metricas": estadisticas.construir_metricas(db)["resumen_general"],
            **comunidad.contexto_lateral(db, subcomunidad),
        },
    )


@app.get("/dashboard", include_in_schema=False)
def pagina_dashboard(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse(
        request=request, name="dashboard.html",
        context={"metricas": estadisticas.construir_metricas(db)},
    )


@app.get("/ia", include_in_schema=False)
def pagina_ia(request: Request):
    return templates.TemplateResponse(request=request, name="ia.html", context={"resultado": None, "texto": ""})


@app.get("/buscar", include_in_schema=False)
def buscar(
    q: str,
    request: Request,
    tipo: str = Query("todos", pattern="^(todos|casos|soluciones|ataques|herramientas|auditorias)$"),
    subcomunidad: str | None = Query(None),
    estado: str = Query("Activo", pattern="^(Activo|Inactivo)$"),
    votos_min: int = Query(0, ge=0),
    usuario: str | None = Query(None, max_length=80),
    db: Session = Depends(get_db),
):
    search_term = q.strip()
    if not search_term:
        raise HTTPException(status_code=422, detail="Escribe un término para buscar.")
    pattern = f"%{search_term}%"
    casos = []
    if tipo in {"todos", "casos"}:
        db_query = select(CasoUsuarioDB).where(
            CasoUsuarioDB.estado == estado,
            or_(
                CasoUsuarioDB.titulo.ilike(pattern),
                CasoUsuarioDB.experiencia.ilike(pattern),
                CasoUsuarioDB.etiquetas_ia.ilike(pattern),
                CasoUsuarioDB.usuario.ilike(pattern),
            ),
            (CasoUsuarioDB.votos_positivos - CasoUsuarioDB.votos_negativos) >= votos_min,
        )
        if subcomunidad:
            db_query = db_query.where(CasoUsuarioDB.subcomunidad == subcomunidad)
        if usuario:
            db_query = db_query.where(CasoUsuarioDB.usuario == usuario)
        casos = db.scalars(db_query).all()
    items = []
    if tipo in {"todos", "ataques", "herramientas"}:
        categoria = "ataques" if tipo == "ataques" else "herramientas" if tipo == "herramientas" else None
        db_query = select(InfoItemDB).where(
            or_(InfoItemDB.titulo.ilike(pattern), InfoItemDB.descripcion.ilike(pattern))
        )
        if categoria:
            db_query = db_query.where(InfoItemDB.categoria == categoria)
        items = db.scalars(db_query).all()
    if tipo == "auditorias":
        items = []
    solutions = []
    if tipo in {"todos", "soluciones"}:
        db_query = (
            select(SolucionDB)
            .join(CasoUsuarioDB, SolucionDB.id_caso == CasoUsuarioDB.id)
            .where(
                SolucionDB.estado == "Activo",
                CasoUsuarioDB.estado == estado,
                or_(
                    SolucionDB.consejo_o_solucion.ilike(pattern),
                    SolucionDB.usuario.ilike(pattern),
                ),
                (SolucionDB.votos_positivos - SolucionDB.votos_negativos) >= votos_min,
            )
        )
        if subcomunidad:
            db_query = db_query.where(CasoUsuarioDB.subcomunidad == subcomunidad)
        if usuario:
            db_query = db_query.where(SolucionDB.usuario == usuario)
        solutions = db.scalars(db_query).all()
    auditorias = []
    if tipo in {"todos", "auditorias"}:
        from app.models.entities import AuditoriaDB
        auditorias = db.scalars(
            select(AuditoriaDB).where(
                or_(
                    AuditoriaDB.normativa.ilike(pattern),
                    AuditoriaDB.descripcion.ilike(pattern),
                    AuditoriaDB.pasos_clave.ilike(pattern),
                )
            )
        ).all()
    if wants_html(request):
        return templates.TemplateResponse(
            request=request, name="buscar.html",
            context={
                "q": search_term, "casos": casos, "items": items, "soluciones": solutions,
                "auditorias": auditorias, "tipo": tipo, "subcomunidad": subcomunidad or "",
                "estado": estado, "votos_min": votos_min, "usuario": usuario or "",
                "subcomunidades": comunidad.SUBCOMUNIDADES,
            },
        )
    return {
        "consulta": search_term,
        "casos": [dict(id=c.id, titulo=c.titulo, etiquetas_ia=c.etiquetas_ia) for c in casos],
        "soluciones": [
            dict(id=s.id, id_caso=s.id_caso, usuario=s.usuario, consejo_o_solucion=s.consejo_o_solucion)
            for s in solutions
        ],
        "articulos": [dict(id=i.id, titulo=i.titulo, categoria=i.categoria) for i in items],
        "auditorias": [
            dict(id=a.id, normativa=a.normativa, descripcion=a.descripcion) for a in auditorias
        ],
    }
