from typing import List, Literal
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import CasoUsuarioDB, SolucionDB
from app.text_safety import defang_indicators
from app.web import templates, wants_html

router = APIRouter(prefix="/ia", tags=["Análisis heurístico y conocimiento comunitario"])



class AnalisisRequest(BaseModel):
    experiencia_usuario: str = Field(min_length=10, max_length=5000)


class CasoRelacionado(BaseModel):
    id: int
    titulo: str
    etiquetas: list[str]
    severidad: str


class SolucionComunidad(BaseModel):
    id: int
    id_caso: int
    titulo_caso: str
    consejo: str
    votos_utiles: int
    es_verificada: bool = False


class ConocimientoComunidad(BaseModel):
    reportes_relacionados: int = 0
    casos: list[CasoRelacionado] = Field(default_factory=list)
    soluciones_utiles: list[SolucionComunidad] = Field(default_factory=list)
    metodo: str = "Consulta de casos y soluciones activos con etiquetas coincidentes."


class AnalisisResponse(BaseModel):
    etiquetas_detectadas: List[str]
    severidad: Literal["Alta", "Media", "Baja"]
    recomendacion_automatica: str
    fuente_sugerida: str
    tecnicas_mitre: list[str]
    marco_nist: str
    conocimiento_comunidad: ConocimientoComunidad = Field(default_factory=ConocimientoComunidad)
    indicadores_clave: list[dict[str, str]] = Field(default_factory=list)
    aporte_estandares_pct: int = 100
    aporte_comunidad_pct: int = 0


def extraer_indicadores(texto: str) -> list[dict[str, str]]:
    dominios = re.findall(
        r"(?i)\b(?:hxxps?://)?(?:www\.)?[a-z0-9-]+(?:\[\.\][a-z0-9-]+)+",
        texto,
    )
    urgencia = sorted({
        termino for termino in (
            "urgente", "inmediato", "última oportunidad", "bloqueo", "suspensión",
            "verifique ahora", "en 24 horas", "acción requerida",
        )
        if termino in texto.casefold()
    })
    bajo = texto.casefold()
    vector = (
        "Suplantación por correo o enlace" if any(x in bajo for x in ("correo", "enlace", "phishing"))
        else "Solicitud financiera" if any(x in bajo for x in ("banco", "tarjeta", "transferencia"))
        else "Ingeniería social / urgencia" if any(x in bajo for x in ("llamada", "urgencia", "soporte técnico"))
        else "No identificado con las señales disponibles"
    )
    return [
        {"tipo": "Dominio neutralizado", "valor": ", ".join(sorted(set(dominios))) or "No detectado"},
        {"tipo": "Lenguaje de urgencia", "valor": ", ".join(urgencia) or "No detectado"},
        {"tipo": "Vector probable", "valor": vector},
    ]


def clasificar_incidente(texto: str) -> AnalisisResponse:
    texto = texto.casefold()
    etiquetas: list[str] = []
    recomendaciones: list[str] = []
    tecnicas: list[str] = []
    if any(term in texto for term in ("correo", "enlace", "phishing", "adjunto", "suplantación", "suplantacion")):
        etiquetas.append("Phishing")
        recomendaciones.append(
            "No abras enlaces ni adjuntos; verifica la solicitud por un canal oficial, reporta el mensaje "
            "y restablece credenciales si fueron expuestas."
        )
        tecnicas.append("MITRE ATT&CK T1566 - Phishing")
    if any(term in texto for term in ("tarjeta", "banco", "transferencia", "fraude")):
        etiquetas.append("Fraude Financiero")
        recomendaciones.append(
            "Contacta inmediatamente a la entidad financiera usando su canal oficial, bloquea el medio "
            "de pago y conserva comprobantes y comunicaciones."
        )
        tecnicas.append("MITRE ATT&CK T1598 - Phishing for Information")
    if any(term in texto for term in ("ransomware", "rescate", "cifrado", "malware", "troyano", "virus")):
        etiquetas.append("Malware / Ransomware")
        recomendaciones.append(
            "Aísla el dispositivo de la red, no pagues ni alteres evidencias y activa respuesta a incidentes; "
            "restaura únicamente desde copias verificadas y desconectadas."
        )
        tecnicas.append("MITRE ATT&CK T1486 - Data Encrypted for Impact")
    if any(term in texto for term in ("ingeniería social", "ingenieria social", "llamada", "urgencia", "soporte técnico")):
        etiquetas.append("Ingeniería Social")
        recomendaciones.append(
            "Finaliza la interacción, verifica la identidad mediante un canal independiente y reporta el intento."
        )
        tecnicas.append("MITRE ATT&CK T1566 - Phishing (social engineering)")
    if not etiquetas:
        etiquetas.append("Amenaza Genérica")
        recomendaciones.append(
            "Registra hora, origen y síntomas; evita interactuar con contenido sospechoso y escala el caso "
            "al equipo de seguridad para triage."
        )
        tecnicas.append("MITRE ATT&CK: requiere más indicadores para mapear una técnica")
    severidad = "Alta" if any(
        etiqueta in etiquetas for etiqueta in ("Malware / Ransomware", "Fraude Financiero")
    ) else "Media" if etiquetas != ["Amenaza Genérica"] else "Baja"
    return AnalisisResponse(
        etiquetas_detectadas=etiquetas,
        severidad=severidad,
        recomendacion_automatica=" ".join(recomendaciones),
        fuente_sugerida="MITRE ATT&CK v15; NIST CSF 2.0; NIST SP 800-61 Rev. 2",
        tecnicas_mitre=tecnicas,
        marco_nist=(
            "NIST CSF 2.0: Govern, Identify, Protect, Detect, Respond y Recover. "
            "NIST SP 800-61 Rev. 2: preparación, detección y análisis, contención, erradicación y recuperación."
        ),
    )


def consultar_conocimiento_comunidad(
    db: Session, etiquetas: list[str]
) -> ConocimientoComunidad:
    etiquetas_conocidas = [etiqueta for etiqueta in etiquetas if etiqueta != "Amenaza Genérica"]
    if not etiquetas_conocidas:
        return ConocimientoComunidad()

    condiciones = [
        CasoUsuarioDB.etiquetas_ia.ilike(f"%{etiqueta}%")
        for etiqueta in etiquetas_conocidas
    ]
    filtros = [CasoUsuarioDB.estado == "Activo", or_(*condiciones)]
    cantidad = db.scalar(
        select(func.count()).select_from(CasoUsuarioDB).where(*filtros)
    ) or 0
    casos = db.scalars(
        select(CasoUsuarioDB)
        .where(*filtros)
        .order_by(CasoUsuarioDB.fecha_creacion.desc(), CasoUsuarioDB.id.desc())
        .limit(3)
    ).all()
    soluciones = db.execute(
        select(SolucionDB, CasoUsuarioDB.titulo)
        .join(CasoUsuarioDB, SolucionDB.id_caso == CasoUsuarioDB.id)
        .where(
            SolucionDB.estado == "Activo",
            *filtros,
        )
        .order_by(SolucionDB.es_verificada.desc(), SolucionDB.votos_utiles.desc(), SolucionDB.id.desc())
        .limit(3)
    ).all()

    return ConocimientoComunidad(
        reportes_relacionados=cantidad,
        casos=[
            CasoRelacionado(
                id=caso.id,
                titulo=caso.titulo,
                etiquetas=[etiqueta.strip() for etiqueta in caso.etiquetas_ia.split(",")],
                severidad=caso.severidad,
            )
            for caso in casos
        ],
        soluciones_utiles=[
            SolucionComunidad(
                id=solucion.id,
                id_caso=solucion.id_caso,
                titulo_caso=titulo,
                consejo=solucion.consejo_o_solucion,
                votos_utiles=solucion.votos_utiles,
                es_verificada=solucion.es_verificada,
            )
            for solucion, titulo in soluciones
        ],
    )


@router.post("/analizar-incidente", response_model=AnalisisResponse)
async def analizar_incidente(request: Request, db: Session = Depends(get_db)):
    if "application/json" in request.headers.get("content-type", ""):
        try:
            data = await request.json()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="El cuerpo JSON no es válido.") from exc
    else:
        data = dict(await request.form())
    try:
        payload = AnalisisRequest.model_validate(data)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc
    texto_seguro = defang_indicators(payload.experiencia_usuario)
    resultado = clasificar_incidente(texto_seguro)
    resultado.conocimiento_comunidad = consultar_conocimiento_comunidad(
        db, resultado.etiquetas_detectadas
    )
    resultado.indicadores_clave = extraer_indicadores(texto_seguro)
    if any(solucion.es_verificada for solucion in resultado.conocimiento_comunidad.soluciones_utiles):
        resultado.aporte_estandares_pct = 70
        resultado.aporte_comunidad_pct = 30
    if wants_html(request):
        return templates.TemplateResponse(
            request=request, name="ia.html", context={"resultado": resultado, "texto": texto_seguro}
        )
    return resultado
