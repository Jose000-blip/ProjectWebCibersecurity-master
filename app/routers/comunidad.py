import uuid
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import quote_plus

from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy import exists, func, or_, select, update
from sqlalchemy.orm import Session, selectinload
from starlette.datastructures import UploadFile as StarletteUploadFile

from app.database import get_db
from app.models.comunidad import (
    CasoCrear,
    CasoUsuario,
    Solucion,
    SolucionActualizar,
    SolucionCrear,
    Voto,
)
from app.models.entities import AuditoriaDB, CasoUsuarioDB, InfoItemDB, SolucionDB
from app.routers.estadisticas import construir_karma, construir_metricas
from app.text_safety import defang_indicators
from app.web import templates, wants_html

router = APIRouter(prefix="/comunidad", tags=["Comunidad y Participación"])
UPLOAD_DIR = Path(__file__).resolve().parents[1] / "static" / "uploads"
MAX_IMAGE_SIZE = 5 * 1024 * 1024
ALLOWED_IMAGES = {
    "image/jpeg": (".jpg", ".jpeg", {b"\xff\xd8\xff"}),
    "image/png": (".png", {b"\x89PNG\r\n\x1a\n"}),
    "image/gif": (".gif", {b"GIF87a", b"GIF89a"}),
    "image/webp": (".webp", {b"RIFF"}),
}
SUBCOMUNIDADES = (
    "r/Phishing",
    "r/Ransomware",
    "r/FraudeBancario",
    "r/IngenieriaSocial",
    "r/General",
)


def contexto_lateral(db: Session, subcomunidad: str | None = None) -> dict:
    casos_activos = db.scalars(
        select(CasoUsuarioDB).where(CasoUsuarioDB.estado == "Activo")
    ).all()
    conteos = Counter(caso.subcomunidad for caso in casos_activos)
    recientes = [
        caso for caso in casos_activos
        if caso.fecha_creacion and caso.fecha_creacion >= datetime.now() - timedelta(days=7)
    ]
    amenazas_semana = Counter(
        etiqueta.strip()
        for caso in recientes
        for etiqueta in (caso.etiquetas_ia or "").split(",")
        if etiqueta.strip() and etiqueta.strip() != "Amenaza Genérica"
    )
    tema = {
        "r/Phishing": "phishing",
        "r/Ransomware": "ransomware",
        "r/FraudeBancario": "fraude",
        "r/IngenieriaSocial": "ingeniería social",
        "r/General": "defensa",
    }.get(subcomunidad or "r/General", "defensa")
    playbooks = db.scalars(
        select(InfoItemDB)
        .where(
            or_(
                InfoItemDB.titulo.ilike(f"%{tema}%"),
                InfoItemDB.descripcion.ilike(f"%{tema}%"),
                InfoItemDB.categoria == "defensas",
            )
        )
        .order_by(InfoItemDB.id)
        .limit(3)
    ).all()
    auditorias = db.scalars(
        select(AuditoriaDB)
        .where(
            or_(
                AuditoriaDB.normativa.ilike(f"%{tema}%"),
                AuditoriaDB.descripcion.ilike(f"%{tema}%"),
                AuditoriaDB.pasos_clave.ilike(f"%{tema}%"),
            )
        )
        .order_by(AuditoriaDB.id)
        .limit(2)
    ).all()
    return {
        "conteo_subcomunidades": conteos,
        "ranking_colaboradores": construir_karma(db)["ranking"],
        "amenaza_semanal": amenazas_semana.most_common(1)[0] if amenazas_semana else None,
        "playbooks": playbooks,
        "auditorias_relacionadas": auditorias,
    }


def _subcomunidad_para(etiquetas: str) -> str:
    if "Ransomware" in etiquetas:
        return "r/Ransomware"
    if "Phishing" in etiquetas:
        return "r/Phishing"
    if "Fraude Financiero" in etiquetas:
        return "r/FraudeBancario"
    if "Ingeniería Social" in etiquetas:
        return "r/IngenieriaSocial"
    return "r/General"


def _puntaje(votos_positivos: int, votos_negativos: int) -> int:
    return votos_positivos - votos_negativos


def _construir_hilos(db: Session, caso_id: int, karma: dict) -> list[Solucion]:
    filas = db.scalars(
        select(SolucionDB)
        .where(
            SolucionDB.id_caso == caso_id,
            SolucionDB.estado == "Activo",
        )
        .order_by(
            SolucionDB.es_verificada.desc(),
            SolucionDB.votos_positivos.desc(),
            SolucionDB.votos_negativos.asc(),
            SolucionDB.fecha_creacion.asc(),
        )
    ).all()
    nodos = {
        fila.id: Solucion(
            id=fila.id,
            id_caso=fila.id_caso,
            parent_id=fila.parent_id,
            usuario=fila.usuario,
            consejo_o_solucion=fila.consejo_o_solucion,
            votos_utiles=fila.votos_utiles,
            votos_positivos=fila.votos_positivos,
            votos_negativos=fila.votos_negativos,
            es_verificada=fila.es_verificada,
            estado=fila.estado,
            fecha_creacion=fila.fecha_creacion,
            karma=karma.get(fila.usuario, {}).get("karma", 0),
            rango=karma.get(fila.usuario, {}).get("rango", "Novato"),
        )
        for fila in filas
    }
    roots: list[Solucion] = []
    for fila in filas:
        nodo = nodos[fila.id]
        if fila.parent_id in nodos:
            nodos[fila.parent_id].respuestas.append(nodo)
        else:
            roots.append(nodo)
    return roots


def _ordenar_casos(query, orden: str, dialect_name: str):
    child_count = (
        select(func.count(SolucionDB.id))
        .where(
            SolucionDB.id_caso == CasoUsuarioDB.id,
            SolucionDB.estado == "Activo",
        )
        .correlate(CasoUsuarioDB)
        .scalar_subquery()
    )
    net_score = CasoUsuarioDB.votos_positivos - CasoUsuarioDB.votos_negativos
    if orden == "top":
        return query.order_by(net_score.desc(), CasoUsuarioDB.fecha_creacion.desc())
    if orden == "new":
        return query.order_by(CasoUsuarioDB.fecha_creacion.desc(), CasoUsuarioDB.id.desc())
    if orden == "sin_resolver":
        verified_solution = exists(
            select(SolucionDB.id).where(
                SolucionDB.id_caso == CasoUsuarioDB.id,
                SolucionDB.estado == "Activo",
                SolucionDB.es_verificada.is_(True),
            )
        )
        return query.where(~verified_solution).order_by(
            CasoUsuarioDB.fecha_creacion.desc(), CasoUsuarioDB.id.desc()
        )
    recency = (
        func.extract("epoch", func.current_timestamp() - CasoUsuarioDB.fecha_creacion)
        if dialect_name == "postgresql"
        else func.abs(
            func.julianday(func.current_timestamp()) - func.julianday(CasoUsuarioDB.fecha_creacion)
        )
    )
    hot_score = (
        net_score * 5
        + child_count * 3
        + 1 / (1 + recency)
    )
    return query.order_by(
        hot_score.desc(), CasoUsuarioDB.fecha_creacion.desc(), CasoUsuarioDB.id.desc()
    )


def construir_feed(
    db: Session,
    *,
    palabra_clave: str | None = None,
    subcomunidad: str | None = None,
    orden: str = "hot",
    estado: str = "Activo",
    skip: int = 0,
    limit: int = 50,
) -> list[CasoUsuarioDB]:
    query = select(CasoUsuarioDB).where(CasoUsuarioDB.estado == estado)
    if palabra_clave and palabra_clave.strip():
        pattern = f"%{palabra_clave.strip()}%"
        query = query.where(
            or_(
                CasoUsuarioDB.titulo.ilike(pattern),
                CasoUsuarioDB.experiencia.ilike(pattern),
                CasoUsuarioDB.etiquetas_ia.ilike(pattern),
            )
        )
    if subcomunidad:
        query = query.where(CasoUsuarioDB.subcomunidad == subcomunidad)
    query = _ordenar_casos(query, orden, db.bind.dialect.name)
    return db.scalars(
        query.options(selectinload(CasoUsuarioDB.soluciones)).offset(skip).limit(limit)
    ).all()


def _leer_direccion(data: dict) -> Voto:
    try:
        return Voto.model_validate(data)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc


async def _leer_voto(request: Request) -> Voto:
    data, _ = await _payload(request)
    return _leer_direccion(data)


async def _payload(request: Request) -> tuple[dict, UploadFile | None]:
    if "application/json" in request.headers.get("content-type", ""):
        try:
            return await request.json(), None
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="El cuerpo JSON no es válido.") from exc
    form = await request.form()
    upload = form.get("imagen_evidencia")
    data = dict(form)
    if isinstance(upload, StarletteUploadFile):
        data.pop("imagen_evidencia", None)
    if data.get("subcomunidad") == "":
        data["subcomunidad"] = None
    if data.get("parent_id") == "":
        data["parent_id"] = None
    if isinstance(upload, StarletteUploadFile):
        return data, upload
    return data, None


async def _payload_y_archivo(request: Request) -> tuple[dict, UploadFile | None]:
    raw, upload = await _payload(request)
    if upload is not None and not upload.filename:
        upload = None
    return raw, upload


async def _save_image(upload: UploadFile | None) -> str | None:
    if upload is None or not upload.filename:
        return None
    content_type = upload.content_type or ""
    allowed_extensions, signatures = ALLOWED_IMAGES.get(content_type, ((), set()))
    extension = Path(upload.filename).suffix.casefold()
    if not allowed_extensions or extension not in allowed_extensions:
        raise HTTPException(status_code=422, detail="Formato de imagen no permitido.")
    content = await upload.read(MAX_IMAGE_SIZE + 1)
    if len(content) > MAX_IMAGE_SIZE:
        raise HTTPException(status_code=422, detail="La imagen supera el límite de 5 MB.")
    if not any(content.startswith(signature) for signature in signatures):
        raise HTTPException(status_code=422, detail="El contenido no coincide con una imagen válida.")
    suffix = ".jpg" if content_type == "image/jpeg" else extension
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex}{suffix}"
    (UPLOAD_DIR / filename).write_bytes(content)
    return f"/static/uploads/{filename}"


def _clasificar(texto: str) -> str:
    texto = texto.casefold()
    etiquetas = []
    if any(term in texto for term in ("correo", "enlace", "phishing", "suplantación", "suplantacion")):
        etiquetas.append("Phishing")
    if any(term in texto for term in ("tarjeta", "banco", "transferencia", "fraude")):
        etiquetas.append("Fraude Financiero")
    if any(term in texto for term in ("ransomware", "rescate", "cifrado", "malware", "troyano", "virus")):
        etiquetas.append("Malware / Ransomware")
    if any(term in texto for term in ("ingeniería social", "ingenieria social", "llamada", "urgencia", "soporte técnico", "soporte tecnico")):
        etiquetas.append("Ingeniería Social")
    return ", ".join(dict.fromkeys(etiquetas)) if etiquetas else "Amenaza Genérica"


def _severidad(etiquetas: str, indicada: str) -> str:
    if "Ransomware" in etiquetas or "Fraude Financiero" in etiquetas:
        return "Alta"
    return indicada


@router.post("/casos", response_model=CasoUsuario, summary="Publicar un nuevo caso")
async def publicar_experiencia(request: Request, db: Session = Depends(get_db)):
    raw, upload = await _payload_y_archivo(request)
    try:
        payload = CasoCrear.model_validate(raw)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    etiquetas = _clasificar(f"{payload.titulo} {payload.experiencia}")
    imagen = await _save_image(upload)
    case_data = payload.model_dump()
    case_data.update(
        experiencia=defang_indicators(payload.experiencia),
        subcomunidad=payload.subcomunidad or _subcomunidad_para(etiquetas),
        etiquetas_ia=etiquetas,
        severidad=_severidad(etiquetas, payload.severidad),
        imagen_evidencia=imagen,
    )
    caso = CasoUsuarioDB(**case_data)
    db.add(caso)
    db.commit()
    db.refresh(caso)
    if wants_html(request):
        return RedirectResponse("/comunidad", status_code=303)
    return caso


@router.get("/casos", response_model=list[CasoUsuario], summary="Listar y buscar casos")
def listar_casos(
    request: Request,
    palabra_clave: str | None = Query(None, description="Filtrar por palabra"),
    categoria: str | None = Query(None),
    subcomunidad: Literal[
        "r/Phishing", "r/Ransomware", "r/FraudeBancario", "r/IngenieriaSocial", "r/General"
    ] | None = Query(None),
    orden: Literal["hot", "top", "new", "sin_resolver"] = Query("hot"),
    estado: str = Query("Activo", pattern="^(Activo|Inactivo)$"),
    historico: bool = Query(False),
    skip: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
):
    estado_consulta = "Inactivo" if historico else estado
    query = select(CasoUsuarioDB).where(CasoUsuarioDB.estado == estado_consulta)
    if palabra_clave:
        pattern = f"%{palabra_clave}%"
        query = query.where(or_(CasoUsuarioDB.titulo.ilike(pattern), CasoUsuarioDB.experiencia.ilike(pattern)))
    if categoria:
        query = query.where(CasoUsuarioDB.etiquetas_ia.ilike(f"%{categoria}%"))
    if subcomunidad:
        query = query.where(CasoUsuarioDB.subcomunidad == subcomunidad)
    casos = db.scalars(
        _ordenar_casos(
            query.options(selectinload(CasoUsuarioDB.soluciones)),
            orden,
            db.bind.dialect.name,
        )
        .offset(skip)
        .limit(limit)
    ).all()
    if wants_html(request):
        karma = construir_karma(db)
        return templates.TemplateResponse(
            request=request,
            name="comunidad.html",
            context={
                "casos": casos,
                "historico": estado_consulta == "Inactivo",
                "sort": orden,
                "orden": orden,
                "subcomunidades": SUBCOMUNIDADES,
                "subcomunidad_activa": subcomunidad or "",
                "karma_usuarios": karma,
                "hilos": {
                    caso.id: _construir_hilos(db, caso.id, karma)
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
                "metricas": construir_metricas(db)["resumen_general"],
                **contexto_lateral(db, subcomunidad),
                "filtros": {
                    "palabra_clave": palabra_clave or "",
                    "categoria": categoria or "",
                    "estado": estado_consulta,
                },
            },
        )
    karma = construir_karma(db)
    resultados = []
    for caso in casos:
        resultado = CasoUsuario.model_validate(caso)
        resultado.soluciones = []
        resultado.karma = karma.get(caso.usuario, {}).get("karma", 0)
        resultado.rango = karma.get(caso.usuario, {}).get("rango", "Novato")
        resultados.append(resultado)
    return resultados


@router.get("/casos/similares", include_in_schema=False)
def casos_similares(
    titulo: str = Query(..., min_length=4, max_length=160),
    db: Session = Depends(get_db),
):
    terms = [term for term in titulo.split() if len(term) >= 4][:6]
    if not terms:
        return []
    matching = or_(*[
        or_(CasoUsuarioDB.titulo.ilike(f"%{term}%"), CasoUsuarioDB.experiencia.ilike(f"%{term}%"))
        for term in terms
    ])
    resolved = exists(
        select(SolucionDB.id).where(
            SolucionDB.id_caso == CasoUsuarioDB.id,
            SolucionDB.estado == "Activo",
            SolucionDB.es_verificada.is_(True),
        )
    )
    rows = db.execute(
        select(CasoUsuarioDB, resolved.label("resuelto"))
        .where(CasoUsuarioDB.estado == "Activo", matching)
        .order_by(resolved.desc(), CasoUsuarioDB.fecha_creacion.desc())
        .limit(4)
    ).all()
    return [
        {
            "id": row.id,
            "titulo": row.titulo,
            "subcomunidad": row.subcomunidad,
            "resuelto": bool(is_resolved),
            "url": f"/comunidad/casos/{row.id}",
        }
        for row, is_resolved in rows
    ]


@router.get("/casos/{caso_id}", response_model=CasoUsuario, summary="Consultar un caso")
def obtener_caso(caso_id: int, request: Request, db: Session = Depends(get_db)):
    caso = db.scalar(
        select(CasoUsuarioDB)
        .options(selectinload(CasoUsuarioDB.soluciones))
        .where(CasoUsuarioDB.id == caso_id)
    )
    if caso is None:
        raise HTTPException(status_code=404, detail="Caso no encontrado")
    if caso.estado != "Activo" and not wants_html(request):
        raise HTTPException(status_code=404, detail="Caso no encontrado")
    karma = construir_karma(db)
    soluciones = _construir_hilos(db, caso.id, karma)
    if wants_html(request):
        return templates.TemplateResponse(
            request=request, name="caso_detalle.html",
            context={
                "caso": caso,
                "soluciones": soluciones,
                "karma_usuarios": karma,
                "respuestas_totales": db.scalar(
                    select(func.count())
                    .select_from(SolucionDB)
                    .where(SolucionDB.id_caso == caso.id, SolucionDB.estado == "Activo")
                ) or 0,
            },
        )
    response = CasoUsuario.model_validate(caso)
    response.karma = karma.get(caso.usuario, {}).get("karma", 0)
    response.rango = karma.get(caso.usuario, {}).get("rango", "Novato")
    response.soluciones = soluciones
    return response


@router.get("/perfil/{usuario}", summary="Consultar perfil comunitario de autor")
def perfil_comunitario(usuario: str, db: Session = Depends(get_db)):
    casos = db.scalars(
        select(CasoUsuarioDB).where(
            CasoUsuarioDB.usuario == usuario,
            CasoUsuarioDB.estado == "Activo",
        )
    ).all()
    soluciones = db.scalars(
        select(SolucionDB).where(
            SolucionDB.usuario == usuario,
            SolucionDB.estado == "Activo",
        )
    ).all()
    karma = construir_karma(db).get(usuario, {"karma": 0, "rango": "Novato"})
    especialidades = sorted({
        etiqueta.strip()
        for caso in casos
        for etiqueta in (caso.etiquetas_ia or "").split(",")
        if etiqueta.strip() and etiqueta.strip() != "Amenaza Genérica"
    })
    medallas = [f"Especialista · {item}" for item in especialidades[:4]]
    if casos or soluciones:
        medallas.append("Primer Reporte")
    verificadas = sum(solucion.es_verificada for solucion in soluciones)
    if verificadas:
        medallas.extend(["Respuesta verificada", "Auditor Certificado"])
    if any("phishing" in etiqueta.casefold() for etiqueta in especialidades) and karma.get("karma", 0) >= 10:
        medallas.append("Cazador de Phishing")
    return {
        "usuario": usuario,
        **karma,
        "casos": len(casos),
        "soluciones": len(soluciones),
        "soluciones_verificadas": verificadas,
        "medallas": medallas,
        "historial_url": f"/buscar?q={quote_plus(usuario)}&usuario={quote_plus(usuario)}",
    }


@router.put("/casos/{caso_id}", response_model=CasoUsuario, summary="Actualizar un caso")
@router.post("/casos/{caso_id}/editar", response_model=CasoUsuario, include_in_schema=False)
async def editar_caso(caso_id: int, request: Request, db: Session = Depends(get_db)):
    caso = db.get(CasoUsuarioDB, caso_id)
    if caso is None or caso.estado != "Activo":
        raise HTTPException(status_code=404, detail="Caso no encontrado o inactivo.")
    raw, upload = await _payload_y_archivo(request)
    try:
        payload = CasoCrear.model_validate(raw)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc

    etiquetas = _clasificar(f"{payload.titulo} {payload.experiencia}")
    imagen = await _save_image(upload)
    caso.usuario = payload.usuario
    caso.titulo = payload.titulo
    caso.experiencia = defang_indicators(payload.experiencia)
    caso.subcomunidad = payload.subcomunidad or _subcomunidad_para(etiquetas)
    caso.flair = payload.flair
    caso.etiquetas_ia = etiquetas
    caso.severidad = _severidad(etiquetas, payload.severidad)
    if imagen:
        caso.imagen_evidencia = imagen
    db.commit()
    db.refresh(caso)
    if wants_html(request):
        return RedirectResponse(f"/comunidad/casos/{caso.id}", status_code=303)
    return caso


@router.delete("/casos/{caso_id}", summary="Desactivar un caso (borrado lógico)")
def eliminar_caso(caso_id: int, db: Session = Depends(get_db)):
    caso = db.get(CasoUsuarioDB, caso_id)
    if not caso:
        raise HTTPException(status_code=404, detail="Caso no encontrado")
    caso.estado = "Inactivo"
    db.commit()
    return {"mensaje": f"Caso {caso_id} desactivado (mantenido en histórico)."}


@router.post("/soluciones", response_model=Solucion, summary="Aportar una solución")
async def aportar_solucion(request: Request, db: Session = Depends(get_db)):
    raw, _ = await _payload(request)
    try:
        payload = SolucionCrear.model_validate(raw)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    caso = db.get(CasoUsuarioDB, payload.id_caso)
    if not caso or caso.estado != "Activo":
        raise HTTPException(status_code=404, detail="El caso especificado no existe o está inactivo.")
    parent = None
    if payload.parent_id is not None:
        parent = db.get(SolucionDB, payload.parent_id)
        if (
            parent is None
            or parent.id_caso != caso.id
            or parent.estado != "Activo"
        ):
            raise HTTPException(status_code=422, detail="La respuesta padre no pertenece a este caso activo.")
        depth = 1
        ancestor = parent
        while ancestor is not None and ancestor.parent_id is not None:
            depth += 1
            ancestor = db.get(SolucionDB, ancestor.parent_id)
        if depth >= 8:
            raise HTTPException(status_code=422, detail="El hilo no puede superar ocho niveles.")
    solution_data = payload.model_dump()
    solution_data["consejo_o_solucion"] = defang_indicators(payload.consejo_o_solucion)
    solucion = SolucionDB(**solution_data)
    db.add(solucion)
    db.commit()
    db.refresh(solucion)
    if wants_html(request):
        return RedirectResponse(f"/comunidad/casos/{caso.id}", status_code=303)
    return solucion


@router.get("/casos/{caso_id}/soluciones", response_model=list[Solucion])
def ver_soluciones(caso_id: int, db: Session = Depends(get_db)):
    if not db.get(CasoUsuarioDB, caso_id):
        raise HTTPException(status_code=404, detail="Caso no encontrado")
    return _construir_hilos(db, caso_id, construir_karma(db))


@router.put("/soluciones/{solucion_id}", response_model=Solucion, summary="Actualizar una solución")
@router.post("/soluciones/{solucion_id}/editar", response_model=Solucion, include_in_schema=False)
async def editar_solucion(solucion_id: int, request: Request, db: Session = Depends(get_db)):
    solucion = db.get(SolucionDB, solucion_id)
    if solucion is None or solucion.estado != "Activo":
        raise HTTPException(status_code=404, detail="Solución no encontrada o inactiva.")
    raw, _ = await _payload(request)
    try:
        payload = SolucionActualizar.model_validate(raw)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    solucion.usuario = payload.usuario
    solucion.consejo_o_solucion = defang_indicators(payload.consejo_o_solucion)
    db.commit()
    db.refresh(solucion)
    if wants_html(request):
        return RedirectResponse(f"/comunidad/casos/{solucion.id_caso}", status_code=303)
    return solucion


@router.patch("/casos/{caso_id}/votar")
async def votar_caso(caso_id: int, request: Request, db: Session = Depends(get_db)):
    caso = db.get(CasoUsuarioDB, caso_id)
    if caso is None or caso.estado != "Activo":
        raise HTTPException(status_code=404, detail="Caso no encontrado o inactivo.")
    voto = await _leer_voto(request)
    column = CasoUsuarioDB.votos_positivos if voto.direccion == "up" else CasoUsuarioDB.votos_negativos
    db.execute(
        update(CasoUsuarioDB)
        .where(CasoUsuarioDB.id == caso_id)
        .values({column.key: column + 1})
    )
    db.commit()
    db.refresh(caso)
    return {
        "id": caso.id,
        "direccion": voto.direccion,
        "votos_positivos": caso.votos_positivos,
        "votos_negativos": caso.votos_negativos,
        "puntaje": _puntaje(caso.votos_positivos, caso.votos_negativos),
    }


@router.patch("/soluciones/{solucion_id}/votar")
async def votar_solucion(
    solucion_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    solucion = db.get(SolucionDB, solucion_id)
    if not solucion or solucion.estado != "Activo":
        raise HTTPException(status_code=404, detail="Solución no encontrada")
    voto = await _leer_voto(request)
    column = SolucionDB.votos_positivos if voto.direccion == "up" else SolucionDB.votos_negativos
    values = {column.key: column + 1}
    if voto.direccion == "up":
        values["votos_utiles"] = SolucionDB.votos_utiles + 1
    db.execute(update(SolucionDB).where(SolucionDB.id == solucion_id).values(values))
    db.commit()
    db.refresh(solucion)
    return {
        "mensaje": "Voto registrado exitosamente",
        "direccion": voto.direccion,
        "votos_positivos": solucion.votos_positivos,
        "votos_negativos": solucion.votos_negativos,
        "puntaje": _puntaje(solucion.votos_positivos, solucion.votos_negativos),
        "solucion": solucion,
    }


@router.patch("/soluciones/{solucion_id}/verificar")
def verificar_solucion(solucion_id: int, db: Session = Depends(get_db)):
    solucion = db.get(SolucionDB, solucion_id)
    if solucion is None or solucion.estado != "Activo":
        raise HTTPException(status_code=404, detail="Solución no encontrada o inactiva.")
    if solucion.parent_id is not None:
        raise HTTPException(status_code=422, detail="Solo una respuesta principal puede verificarse.")
    db.execute(
        update(SolucionDB)
        .where(SolucionDB.id_caso == solucion.id_caso)
        .values(es_verificada=False)
    )
    solucion.es_verificada = True
    db.commit()
    db.refresh(solucion)
    return {"mensaje": "Solución marcada como verificada.", "solucion": solucion}


@router.delete("/soluciones/{solucion_id}", summary="Desactivar solución (borrado lógico)")
def eliminar_solucion(solucion_id: int, db: Session = Depends(get_db)):
    solucion = db.get(SolucionDB, solucion_id)
    if not solucion:
        raise HTTPException(status_code=404, detail="Solución no encontrada")
    solucion.estado = "Inactivo"
    db.commit()
    return {"mensaje": f"Solución {solucion_id} desactivada (mantenida en histórico)."}
