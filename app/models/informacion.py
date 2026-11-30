from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class InfoItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int | None = None
    titulo: str = Field(min_length=3, max_length=160)
    descripcion: str = Field(min_length=10, max_length=5000)
    categoria: Literal["ataques", "defensas", "herramientas"]
    imagen_url: str | None = None
    video_url: str | None = None
