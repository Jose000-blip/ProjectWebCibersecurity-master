from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CasoUsuario(BaseModel):
    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True)

    id: int | None = None
    usuario: str = Field(min_length=2, max_length=80)
    titulo: str = Field(min_length=4, max_length=160)
    experiencia: str = Field(min_length=10, max_length=5000)
    subcomunidad: Literal[
        "r/Phishing", "r/Ransomware", "r/FraudeBancario", "r/IngenieriaSocial", "r/General"
    ] = "r/General"
    flair: Literal["Urgente", "Resuelto", "Caso Real", "Guía"] = "Caso Real"
    etiquetas_ia: str = "Amenaza Genérica"
    severidad: Literal["Alta", "Media", "Baja"] = "Media"
    votos_positivos: int = Field(default=0, ge=0)
    votos_negativos: int = Field(default=0, ge=0)
    imagen_evidencia: str | None = None
    estado: Literal["Activo", "Inactivo"] = "Activo"
    fecha_creacion: datetime | None = None
    karma: int = 0
    rango: str = "Novato"
    soluciones: list["Solucion"] = Field(default_factory=list)


class CasoCrear(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    usuario: str = Field(min_length=2, max_length=80)
    titulo: str = Field(min_length=4, max_length=160)
    experiencia: str = Field(min_length=10, max_length=5000)
    subcomunidad: Literal[
        "r/Phishing", "r/Ransomware", "r/FraudeBancario", "r/IngenieriaSocial", "r/General"
    ] | None = None
    flair: Literal["Urgente", "Resuelto", "Caso Real", "Guía"] = "Caso Real"
    severidad: Literal["Alta", "Media", "Baja"] = "Media"


class Voto(BaseModel):
    direccion: Literal["up", "down"] = "up"


class Solucion(BaseModel):
    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True)

    id: int | None = None
    id_caso: int
    parent_id: int | None = None
    usuario: str = Field(min_length=2, max_length=80)
    consejo_o_solucion: str = Field(min_length=5, max_length=3000)
    votos_utiles: int = Field(default=0, ge=0)
    votos_positivos: int = Field(default=0, ge=0)
    votos_negativos: int = Field(default=0, ge=0)
    es_verificada: bool = False
    estado: Literal["Activo", "Inactivo"] = "Activo"
    fecha_creacion: datetime | None = None
    respuestas: list["Solucion"] = Field(default_factory=list)
    karma: int = 0
    rango: str = "Novato"


class SolucionCrear(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    id_caso: int = Field(gt=0)
    parent_id: int | None = Field(default=None, gt=0)
    usuario: str = Field(min_length=2, max_length=80)
    consejo_o_solucion: str = Field(min_length=5, max_length=3000)


class SolucionActualizar(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    usuario: str = Field(min_length=2, max_length=80)
    consejo_o_solucion: str = Field(min_length=5, max_length=3000)
