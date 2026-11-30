import os
from collections.abc import Generator
from typing import Any

from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool


DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./ciberseguridad.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

engine_options: dict[str, Any] = {"pool_pre_ping": True}
if DATABASE_URL.startswith("sqlite"):
    engine_options["connect_args"] = {"check_same_thread": False}
    if DATABASE_URL.endswith(":memory:"):
        engine_options["poolclass"] = StaticPool

engine = create_engine(DATABASE_URL, **engine_options)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    with SessionLocal() as session:
        yield session


def seed_database() -> None:
    from app.models.entities import AuditoriaDB, CasoUsuarioDB, DatasetAmenazaDB, InfoItemDB, SolucionDB

    Base.metadata.create_all(bind=engine)
    _migrar_columnas_comunidad()
    with SessionLocal() as session:
        if session.scalar(select(func.count()).select_from(CasoUsuarioDB)) == 0:
            session.add_all(
                [
                    CasoUsuarioDB(
                        usuario="Equipo de respuesta",
                        titulo="Correo de suplantación con enlace a portal bancario",
                        experiencia=(
                            "Un mensaje inesperado solicitaba validar la cuenta mediante un enlace "
                            "con dominio distinto al oficial."
                        ),
                        etiquetas_ia="Phishing, Ingeniería Social",
                        subcomunidad="r/Phishing",
                        flair="Caso Real",
                        severidad="Alta",
                    ),
                    CasoUsuarioDB(
                        usuario="Comunidad",
                        titulo="Adjunto comprimido detectado por el antivirus",
                        experiencia=(
                            "Un adjunto recibido por correo intentó ejecutar un troyano; el endpoint "
                            "protegió el archivo antes de que se estableciera persistencia."
                        ),
                        etiquetas_ia="Phishing, Malware / Ransomware",
                        subcomunidad="r/Ransomware",
                        flair="Urgente",
                        severidad="Alta",
                    ),
                    CasoUsuarioDB(
                        usuario="Comunidad",
                        titulo="Llamada de soporte técnico no solicitada",
                        experiencia=(
                            "Una llamada urgente pidió instalar una herramienta de acceso remoto y "
                            "compartir códigos de autenticación."
                        ),
                        etiquetas_ia="Ingeniería Social",
                        subcomunidad="r/IngenieriaSocial",
                        flair="Caso Real",
                        severidad="Media",
                    ),
                ]
            )
            session.flush()
        if session.scalar(select(func.count()).select_from(SolucionDB)) == 0:
            caso = session.scalar(select(CasoUsuarioDB).where(CasoUsuarioDB.estado == "Activo"))
            if caso is not None:
                session.add(
                    SolucionDB(
                        id_caso=caso.id,
                        usuario="Analista SOC",
                        consejo_o_solucion=(
                            "No abrir el enlace; reportar el mensaje al banco, bloquear al remitente "
                            "y revisar actividad reciente desde el sitio oficial."
                        ),
                        votos_utiles=8,
                        votos_positivos=8,
                    )
                )
        if session.scalar(select(func.count()).select_from(InfoItemDB)) == 0:
            session.add_all(
                [
                    InfoItemDB(
                        titulo="Identificación de phishing",
                        descripcion=(
                            "Verifica el dominio del remitente, el destino real de los enlaces "
                            "y las solicitudes urgentes de credenciales. Reporta el mensaje por "
                            "un canal conocido y habilita MFA resistente al phishing."
                        ),
                        categoria="ataques",
                    ),
                    InfoItemDB(
                        titulo="Respuesta inicial ante ransomware",
                        descripcion=(
                            "Aísla los equipos afectados de la red, conserva evidencias, "
                            "activa el plan de respuesta y restaura desde copias desconectadas "
                            "verificadas. Sigue NIST SP 800-61."
                        ),
                        categoria="defensas",
                    ),
                    InfoItemDB(
                        titulo="Análisis de indicadores con YARA",
                        descripcion=(
                            "YARA permite describir patrones de archivos para apoyar el triage "
                            "de malware. Ejecuta reglas en muestras aisladas y valida falsos positivos."
                        ),
                        categoria="herramientas",
                    ),
                ]
            )
        if session.scalar(select(func.count()).select_from(DatasetAmenazaDB)) == 0:
            session.add_all(
                [
                    DatasetAmenazaDB(
                        anio=2023,
                        tipo_amenaza="Phishing",
                        sector_afectado="Servicios financieros",
                        incidentes_reportados=2400,
                        costo_promedio_usd=48000,
                        fuente="Datos demostrativos (categoría Verizon DBIR)",
                    ),
                    DatasetAmenazaDB(
                        anio=2023,
                        tipo_amenaza="Ransomware",
                        sector_afectado="Salud",
                        incidentes_reportados=1250,
                        costo_promedio_usd=190000,
                        fuente="Datos demostrativos (categoría ENISA)",
                    ),
                    DatasetAmenazaDB(
                        anio=2024,
                        tipo_amenaza="Ingeniería Social",
                        sector_afectado="Administración pública",
                        incidentes_reportados=980,
                        costo_promedio_usd=62000,
                        fuente="Datos demostrativos (categoría CISA)",
                    ),
                    DatasetAmenazaDB(
                        anio=2024,
                        tipo_amenaza="Malware",
                        sector_afectado="Manufactura",
                        incidentes_reportados=1120,
                        costo_promedio_usd=87000,
                        fuente="Datos demostrativos (categoría ENISA)",
                    ),
                    DatasetAmenazaDB(
                        anio=2024,
                        tipo_amenaza="Fraude Financiero",
                        sector_afectado="Servicios financieros",
                        incidentes_reportados=1760,
                        costo_promedio_usd=54000,
                        fuente="Datos demostrativos (categoría Verizon DBIR)",
                    ),
                ]
            )
        if session.scalar(select(func.count()).select_from(AuditoriaDB)) == 0:
            session.add_all(
                [
                    AuditoriaDB(
                        normativa="NIST CSF 2.0 · Phishing",
                        descripcion="Verifica controles de identidad, correo y respuesta a suplantación.",
                        pasos_clave="Revisar SPF/DKIM/DMARC; revocar sesiones expuestas; activar MFA; preservar el correo original.",
                    ),
                    AuditoriaDB(
                        normativa="NIST SP 800-61 · Ransomware",
                        descripcion="Lista de contención y recuperación de incidentes de malware.",
                        pasos_clave="Aislar equipos; preservar evidencias; validar respaldos; documentar erradicación y recuperación.",
                    ),
                    AuditoriaDB(
                        normativa="NIST CSF 2.0 · Fraude financiero",
                        descripcion="Controles para reducir el impacto de fraude y compromiso de cuentas.",
                        pasos_clave="Contactar al banco por canal oficial; bloquear medios de pago; revocar sesiones; conservar comprobantes.",
                    ),
                ]
            )
        session.commit()


def _migrar_columnas_comunidad() -> None:
    columns = {
        table: {column["name"] for column in inspect(engine).get_columns(table)}
        for table in ("casos", "soluciones")
    }
    legacy_solution_votes = "votos_positivos" not in columns["soluciones"]
    additions = {
        "casos": {
            "subcomunidad": "VARCHAR(40) NOT NULL DEFAULT 'r/General'",
            "flair": "VARCHAR(30) NOT NULL DEFAULT 'Caso Real'",
            "votos_positivos": "INTEGER NOT NULL DEFAULT 0",
            "votos_negativos": "INTEGER NOT NULL DEFAULT 0",
        },
        "soluciones": {
            "votos_positivos": "INTEGER NOT NULL DEFAULT 0",
            "votos_negativos": "INTEGER NOT NULL DEFAULT 0",
            "parent_id": "INTEGER REFERENCES soluciones(id)",
            "es_verificada": "BOOLEAN NOT NULL DEFAULT FALSE",
        },
    }
    with engine.begin() as connection:
        for table, table_additions in additions.items():
            for column, definition in table_additions.items():
                if column not in columns[table]:
                    connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {definition}"))
        if legacy_solution_votes and "votos_utiles" in columns["soluciones"]:
            connection.execute(
                text("UPDATE soluciones SET votos_positivos = votos_utiles WHERE votos_positivos = 0")
            )
