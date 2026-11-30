from collections import Counter
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import CasoUsuarioDB, DatasetAmenazaDB, InfoItemDB, SolucionDB
from app.web import templates, wants_html

router = APIRouter(prefix="/estadisticas", tags=["Métricas del Sistema"])


def coincide_vector(caso: CasoUsuarioDB, tipo_amenaza: str) -> bool:
    labels = caso.etiquetas_ia.casefold()
    threat = tipo_amenaza.casefold()
    if "malware / ransomware" in labels and threat in {"malware", "ransomware"}:
        narrative = f"{caso.titulo} {caso.experiencia}".casefold()
        ransomware_terms = ("ransomware", "rescate", "cifrado", "cifró", "cifrada")
        is_ransomware = any(term in narrative for term in ransomware_terms)
        return is_ransomware if threat == "ransomware" else not is_ransomware
    return threat in labels


def construir_metricas(db: Session) -> dict:
    casos = db.scalars(select(CasoUsuarioDB)).all()
    soluciones_activas = db.scalars(
        select(SolucionDB).where(SolucionDB.estado == "Activo")
    ).all()
    amenazas = [c.etiquetas_ia for c in casos if c.etiquetas_ia]
    top = Counter(
        etiqueta.strip()
        for etiquetas in amenazas
        for etiqueta in etiquetas.split(",")
        if etiqueta.strip() != "Amenaza Genérica"
    )
    dataset = db.scalars(select(DatasetAmenazaDB)).all()
    matched = [
        caso for caso in casos
        if any(coincide_vector(caso, row.tipo_amenaza) for row in dataset)
    ]
    latest_reference = {}
    for row in sorted(dataset, key=lambda item: item.anio):
        latest_reference[row.tipo_amenaza.casefold()] = row
    latest_total = sum(row.incidentes_reportados for row in latest_reference.values())
    vector_rows = []
    for threat, reference in sorted(latest_reference.items()):
        local_count = sum(coincide_vector(case, reference.tipo_amenaza) for case in casos)
        vector_rows.append(
            {
                "tipo_amenaza": reference.tipo_amenaza,
                "anio_referencia": reference.anio,
                "reportes_locales": local_count,
                "porcentaje_reportes_locales": round(100 * local_count / len(casos), 1) if casos else 0,
                "incidentes_historicos": reference.incidentes_reportados,
                "participacion_historica_pct": round(
                    100 * reference.incidentes_reportados / latest_total, 1
                ) if latest_total else 0,
                "costo_promedio_usd": reference.costo_promedio_usd,
                "impacto_estimado_usd": round(local_count * reference.costo_promedio_usd, 2),
                "fuente": reference.fuente,
            }
        )
    estimated_impact = sum(
        reference.costo_promedio_usd
        for caso in matched
        for threat, reference in latest_reference.items()
        if coincide_vector(caso, threat)
    )
    campaign_groups: dict[str, list[CasoUsuarioDB]] = {}
    cutoff = datetime.now() - timedelta(days=30)
    for caso in casos:
        if caso.estado != "Activo" or not caso.fecha_creacion or caso.fecha_creacion < cutoff:
            continue
        for label in (caso.etiquetas_ia or "Amenaza Genérica").split(","):
            key = label.strip()
            if key and key != "Amenaza Genérica":
                campaign_groups.setdefault(key, []).append(caso)
    campaigns = [
        {
            "modalidad": key,
            "casos": len(group),
            "desde": min(row.fecha_creacion for row in group).strftime("%d/%m %H:%M"),
            "hasta": max(row.fecha_creacion for row in group).strftime("%d/%m %H:%M"),
            "ids": [row.id for row in group],
        }
        for key, group in sorted(
            campaign_groups.items(),
            key=lambda item: min(row.fecha_creacion for row in item[1]),
            reverse=True,
        )
        if len(group) >= 2
    ][:8]
    collaborators = construir_karma(db)
    return {
        "resumen_general": {
            "total_casos_reportados": len(casos),
            "casos_activos": sum(c.estado == "Activo" for c in casos),
            "casos_historicos_inactivos": sum(c.estado == "Inactivo" for c in casos),
            "total_soluciones_comunidad": len(soluciones_activas),
            "articulos_informativos": db.scalar(select(func.count()).select_from(InfoItemDB)) or 0,
        },
        "top_amenazas_detectadas": dict(top.most_common(5)),
        "soluciones_mas_votadas": [
            {"id": s.id, "consejo_o_solucion": s.consejo_o_solucion, "votos_utiles": s.votos_utiles}
            for s in sorted(soluciones_activas, key=lambda row: row.votos_utiles, reverse=True)[:5]
        ],
        "contraste_dataset": {
            "reportes_coincidentes": len(matched),
            "porcentaje_coincidencia": round(100 * len(matched) / len(casos), 1) if casos else 0,
            "impacto_estimado_usd": round(estimated_impact, 2),
            "comparativo_vectores": vector_rows,
            "dataset": [
                {
                    "anio": row.anio,
                    "tipo_amenaza": row.tipo_amenaza,
                    "sector_afectado": row.sector_afectado,
                    "incidentes_reportados": row.incidentes_reportados,
                    "costo_promedio_usd": row.costo_promedio_usd,
                    "fuente": row.fuente,
                }
                for row in dataset
            ],
        },
        "salud_plataforma": "Operativa",
        "ranking_colaboradores": collaborators["ranking"],
        "linea_tiempo_campanas": campaigns,
    }


def construir_karma(db: Session) -> dict[str, dict]:
    karma: Counter[str] = Counter()
    casos = db.scalars(
        select(CasoUsuarioDB).where(CasoUsuarioDB.estado == "Activo")
    ).all()
    soluciones = db.scalars(
        select(SolucionDB).where(SolucionDB.estado == "Activo")
    ).all()
    for caso in casos:
        karma[caso.usuario] += caso.votos_positivos - caso.votos_negativos
    for solucion in soluciones:
        karma[solucion.usuario] += solucion.votos_positivos - solucion.votos_negativos

    def progreso(puntos: int) -> dict:
        if puntos >= 10:
            nivel, siguiente, meta = "Cazador de Phishing", "Auditor Certificado", 25
        elif puntos >= 3:
            nivel, siguiente, meta = "Analista", "Cazador de Phishing", 10
        else:
            nivel, siguiente, meta = "Novato", "Analista", 3
        actual = max(0, puntos)
        anterior = 10 if nivel == "Cazador de Phishing" else 3 if nivel == "Analista" else 0
        span = max(1, meta - anterior)
        return {
            "rango": nivel,
            "siguiente_rango": siguiente,
            "siguiente_meta": meta,
            "progreso_pct": min(100, max(0, round((actual - anterior) / span * 100))),
            "faltan": max(0, meta - actual),
        }

    def medallas(usuario: str, puntos: int) -> list[str]:
        authored_cases = [case for case in casos if case.usuario == usuario]
        authored_solutions = [solution for solution in soluciones if solution.usuario == usuario]
        badges = []
        if authored_cases or authored_solutions:
            badges.append("Primer Reporte")
        if puntos >= 10 and any(
            "phishing" in (case.etiquetas_ia or "").casefold()
            for case in authored_cases
        ):
            badges.append("Cazador de Phishing")
        if any(solution.es_verificada for solution in authored_solutions):
            badges.append("Auditor Certificado")
        return badges

    ranking = [
        {
            "usuario": usuario,
            "karma": puntos,
            "medallas": medallas(usuario, puntos),
            **progreso(puntos),
        }
        for usuario, puntos in karma.most_common(10)
    ]
    return {
        usuario: {"karma": puntos, "medallas": medallas(usuario, puntos), **progreso(puntos)}
        for usuario, puntos in karma.items()
    } | {"ranking": ranking}


@router.get("/", summary="Métricas y contraste con dataset")
def obtener_metricas(request: Request, db: Session = Depends(get_db)):
    metricas = construir_metricas(db)
    if wants_html(request):
        return templates.TemplateResponse(
            request=request, name="dashboard.html", context={"metricas": metricas}
        )
    return metricas
