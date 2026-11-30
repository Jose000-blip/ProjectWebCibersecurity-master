from pydantic import BaseModel, ConfigDict, Field


class DatasetAmenaza(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int | None = None
    anio: int = Field(ge=2000, le=2100)
    tipo_amenaza: str = Field(min_length=2, max_length=80)
    sector_afectado: str = Field(min_length=2, max_length=100)
    incidentes_reportados: int = Field(ge=0)
    costo_promedio_usd: float = Field(ge=0)
    fuente: str = Field(min_length=2, max_length=100)
