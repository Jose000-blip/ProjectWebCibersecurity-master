from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import AuditoriaDB
from app.models.auditoria import Auditoria

router = APIRouter(prefix="/auditorias", tags=["Auditorías y Cumplimiento"])


@router.post("/", response_model=Auditoria)
def crear_auditoria(auditoria: Auditoria, db: Session = Depends(get_db)):
    registro = AuditoriaDB(**auditoria.model_dump(exclude={"id"}))
    db.add(registro)
    db.commit()
    db.refresh(registro)
    return Auditoria.model_validate(registro, from_attributes=True)


@router.get("/", response_model=list[Auditoria])
def listar_auditorias(db: Session = Depends(get_db)):
    registros = db.scalars(select(AuditoriaDB).order_by(AuditoriaDB.id)).all()
    return [Auditoria.model_validate(registro, from_attributes=True) for registro in registros]
