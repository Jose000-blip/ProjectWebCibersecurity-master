from pydantic import BaseModel, ConfigDict, Field


class Auditoria(BaseModel):
    model_config = ConfigDict(from_attributes=True, str_strip_whitespace=True)

    id: int | None = None
    normativa: str = Field(min_length=3, max_length=160)
    descripcion: str = Field(min_length=5, max_length=5000)
    pasos_clave: str = Field(min_length=3, max_length=5000)
