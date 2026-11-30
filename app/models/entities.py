from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class CasoUsuarioDB(Base):
    __tablename__ = "casos"
    __table_args__ = (
        CheckConstraint("severidad IN ('Alta', 'Media', 'Baja')", name="ck_casos_severidad"),
        CheckConstraint("estado IN ('Activo', 'Inactivo')", name="ck_casos_estado"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario: Mapped[str] = mapped_column(String(80), nullable=False)
    titulo: Mapped[str] = mapped_column(String(160), nullable=False)
    experiencia: Mapped[str] = mapped_column(Text, nullable=False)
    subcomunidad: Mapped[str] = mapped_column(String(40), default="r/General", nullable=False)
    flair: Mapped[str] = mapped_column(String(30), default="Caso Real", nullable=False)
    etiquetas_ia: Mapped[str] = mapped_column(String(200), default="Amenaza Genérica")
    severidad: Mapped[str] = mapped_column(String(20), default="Media")
    votos_positivos: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    votos_negativos: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    imagen_evidencia: Mapped[str | None] = mapped_column(String(500), nullable=True)
    estado: Mapped[str] = mapped_column(String(12), default="Activo", nullable=False)
    fecha_creacion: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    soluciones: Mapped[list["SolucionDB"]] = relationship(
        back_populates="caso", cascade="all, delete-orphan"
    )


class SolucionDB(Base):
    __tablename__ = "soluciones"
    __table_args__ = (CheckConstraint("estado IN ('Activo', 'Inactivo')", name="ck_soluciones_estado"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    id_caso: Mapped[int] = mapped_column(ForeignKey("casos.id"), nullable=False)
    usuario: Mapped[str] = mapped_column(String(80), nullable=False)
    consejo_o_solucion: Mapped[str] = mapped_column(Text, nullable=False)
    votos_utiles: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    votos_positivos: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    votos_negativos: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("soluciones.id"), nullable=True)
    es_verificada: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    estado: Mapped[str] = mapped_column(String(12), default="Activo", nullable=False)
    fecha_creacion: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    caso: Mapped[CasoUsuarioDB] = relationship(back_populates="soluciones")
    parent: Mapped["SolucionDB | None"] = relationship(
        back_populates="respuestas", remote_side="SolucionDB.id"
    )
    respuestas: Mapped[list["SolucionDB"]] = relationship(
        back_populates="parent", cascade="all, delete-orphan"
    )


class InfoItemDB(Base):
    __tablename__ = "info_items"
    __table_args__ = (
        CheckConstraint("categoria IN ('ataques', 'defensas', 'herramientas')", name="ck_info_categoria"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    titulo: Mapped[str] = mapped_column(String(160), nullable=False)
    descripcion: Mapped[str] = mapped_column(Text, nullable=False)
    categoria: Mapped[str] = mapped_column(String(20), nullable=False)
    imagen_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    video_url: Mapped[str | None] = mapped_column(String(500), nullable=True)


class DatasetAmenazaDB(Base):
    __tablename__ = "dataset_amenazas"

    id: Mapped[int] = mapped_column(primary_key=True)
    anio: Mapped[int] = mapped_column(Integer, nullable=False)
    tipo_amenaza: Mapped[str] = mapped_column(String(80), nullable=False)
    sector_afectado: Mapped[str] = mapped_column(String(100), nullable=False)
    incidentes_reportados: Mapped[int] = mapped_column(Integer, nullable=False)
    costo_promedio_usd: Mapped[float] = mapped_column(Float, nullable=False)
    fuente: Mapped[str] = mapped_column(String(100), nullable=False)


class AuditoriaDB(Base):
    __tablename__ = "auditorias"

    id: Mapped[int] = mapped_column(primary_key=True)
    normativa: Mapped[str] = mapped_column(String(160), nullable=False)
    descripcion: Mapped[str] = mapped_column(Text, nullable=False)
    pasos_clave: Mapped[str] = mapped_column(Text, nullable=False)
