from pathlib import Path

from fastapi import Request
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.database import get_db
from app.models.entities import CasoUsuarioDB


ROOT_DIR = Path(__file__).resolve().parent


def _soc_telemetry(request: Request) -> dict:
    from datetime import datetime, timedelta

    app_ref = getattr(request, "app", None)
    db_provider = app_ref.dependency_overrides.get(get_db, get_db) if app_ref else get_db
    db_gen = db_provider()
    try:
        db = next(db_gen)
        recent = db.scalars(
            select(CasoUsuarioDB).where(
                CasoUsuarioDB.estado == "Activo",
                CasoUsuarioDB.fecha_creacion >= datetime.now() - timedelta(hours=24),
            )
        ).all()
    except SQLAlchemyError:
        recent = []
    finally:
        db_gen.close()
    urgent = sum(
        caso.severidad == "Alta"
        or caso.flair == "Urgente"
        or "ransomware" in (caso.etiquetas_ia or "").casefold()
        for caso in recent
    )
    ratio = urgent / len(recent) if recent else 0
    status = "CRÍTICO" if urgent >= 3 or ratio >= .6 else "ELEVADO" if urgent or ratio >= .25 else "NORMAL"
    status_class = {"CRÍTICO": "critical", "ELEVADO": "elevated", "NORMAL": "normal"}[status]
    return {"soc_alert_status": status, "soc_alert_class": status_class, "soc_recent_count": len(recent)}


templates = Jinja2Templates(
    directory=str(ROOT_DIR / "templates"),
    context_processors=[_soc_telemetry],
)


def wants_html(request) -> bool:
    accept = request.headers.get("accept", "")
    return "text/html" in accept and "application/json" not in accept
