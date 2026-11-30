import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models.entities import AuditoriaDB, CasoUsuarioDB, DatasetAmenazaDB, InfoItemDB, SolucionDB

TEST_ENGINE = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestSession = sessionmaker(bind=TEST_ENGINE, autoflush=False, expire_on_commit=False)


def override_get_db():
    with TestSession() as session:
        yield session


app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)
HTML = {"Accept": "text/html"}
JSON = {"Accept": "application/json"}


@pytest.fixture(autouse=True)
def clean_database():
    Base.metadata.create_all(TEST_ENGINE)
    with TestSession() as db:
        for model in (SolucionDB, CasoUsuarioDB, InfoItemDB, DatasetAmenazaDB, AuditoriaDB):
            db.query(model).delete()
        db.commit()
    yield


def crear_caso(texto="Un correo con enlace sospechoso solicita credenciales.", **extra):
    return client.post(
        "/comunidad/casos",
        json={"usuario": "Analista", "titulo": "Reporte de prueba", "experiencia": texto, **extra},
    )


def test_root_html_y_json():
    response = client.get("/", headers=JSON)
    assert response.status_code == 200
    assert "SQLAlchemy" in response.json()["persistencia"]
    html = client.get("/", headers=HTML)
    assert html.status_code == 200
    assert "text/html" in html.headers["content-type"]
    assert "bootstrap@5.3.3" in html.text
    assert "<main" in html.text and "youtube-nocookie.com/embed/UuuAlP7ay6U" in html.text


def test_persistencia_relacional_y_relacion_uno_a_muchos():
    caso = crear_caso().json()
    solucion = client.post(
        "/comunidad/soluciones",
        json={"id_caso": caso["id"], "usuario": "SOC", "consejo_o_solucion": "Verificar el dominio oficial."},
    ).json()
    with TestSession() as db:
        saved = db.scalar(select(CasoUsuarioDB).where(CasoUsuarioDB.id == caso["id"]))
        assert saved.titulo == "Reporte de prueba"
        assert saved.soluciones[0].id == solucion["id"]


def test_clasificacion_y_validacion_de_incidente():
    cases = [
        ("El banco bloqueó una transferencia desde una tarjeta.", "Fraude Financiero"),
        ("El archivo adjunto instaló ransomware y cifró los datos.", "Malware / Ransomware"),
        ("Una llamada urgente pide mi clave.", "Ingeniería Social"),
        ("Mi equipo muestra una alerta desconocida.", "Amenaza Genérica"),
    ]
    for texto, expected in cases:
        result = crear_caso(texto).json()
        assert expected in result["etiquetas_ia"]
    analysis = client.post(
        "/ia/analizar-incidente",
        json={"experiencia_usuario": "Recibí correo con enlace extraño y adjunto con ransomware."},
    )
    assert analysis.status_code == 200
    assert {"Phishing", "Malware / Ransomware"} <= set(analysis.json()["etiquetas_detectadas"])
    assert "T1566" in " ".join(analysis.json()["tecnicas_mitre"])
    assert "NIST" in analysis.json()["marco_nist"]
    assert analysis.json()["severidad"] == "Alta"
    assert "NIST CSF 2.0" in analysis.json()["fuente_sugerida"]


def test_analizador_recupera_conocimiento_guardado_sin_reentrenar():
    case = crear_caso(
        "Un correo fraudulento envió un enlace de phishing para robar credenciales."
    ).json()
    solution = client.post(
        "/comunidad/soluciones",
        json={
            "id_caso": case["id"],
            "usuario": "Analista SOC",
            "consejo_o_solucion": "Bloquea el dominio y notifica el intento al equipo de seguridad.",
        },
    ).json()
    client.patch(f"/comunidad/soluciones/{solution['id']}/votar")
    client.patch(f"/comunidad/soluciones/{solution['id']}/votar")
    second_case = crear_caso(
        "Otro intento de phishing llegó mediante un correo con un enlace falso."
    ).json()
    popular_solution = client.post(
        "/comunidad/soluciones",
        json={
            "id_caso": second_case["id"],
            "usuario": "Comunidad",
            "consejo_o_solucion": "Reporta el remitente y bloquea el enlace desde el filtro corporativo.",
        },
    ).json()
    for _ in range(3):
        client.patch(f"/comunidad/soluciones/{popular_solution['id']}/votar")

    before = client.get("/comunidad/casos", headers=JSON).json()
    result = client.post(
        "/ia/analizar-incidente",
        json={"experiencia_usuario": "Un correo sospechoso contiene un enlace de phishing."},
    )

    assert result.status_code == 200
    knowledge = result.json()["conocimiento_comunidad"]
    assert knowledge["reportes_relacionados"] == 2
    assert {item["id"] for item in knowledge["casos"]} == {case["id"], second_case["id"]}
    assert knowledge["soluciones_utiles"][0]["id"] == popular_solution["id"]
    assert knowledge["soluciones_utiles"][0]["votos_utiles"] == 3
    assert "no reentrena" in knowledge["metodo"].lower() or "Consulta" in knowledge["metodo"]
    assert len(client.get("/comunidad/casos", headers=JSON).json()) == len(before)
    html_result = client.post(
        "/ia/analizar-incidente",
        data={"experiencia_usuario": "Un correo sospechoso contiene un enlace de phishing."},
        headers=HTML,
    )
    assert html_result.status_code == 200
    assert "Conocimiento acumulado de la comunidad" in html_result.text
    assert "Bloquea el dominio" in html_result.text or "Reporta el remitente" in html_result.text


def test_busqueda_paginacion_y_soft_delete_del_caso():
    ids = []
    for i in range(5):
        ids.append(crear_caso(f"Evento de seguridad número {i} con troyano.").json()["id"])
    page = client.get("/comunidad/casos?palabra_clave=troyano&skip=2&limit=2", headers=JSON)
    assert len(page.json()) == 2
    assert page.json()[0]["id"] == ids[2]
    target_id = ids[0]
    deleted = client.delete(f"/comunidad/casos/{target_id}")
    assert "desactivado" in deleted.json()["mensaje"]
    assert all(c["id"] != target_id for c in client.get("/comunidad/casos").json())
    history = client.get("/comunidad/casos?historico=true")
    assert len(history.json()) == 1
    assert history.json()[0]["estado"] == "Inactivo"
    history_html = client.get("/comunidad/casos?estado=Inactivo", headers=HTML)
    assert "CASE-" in history_html.text and "INACTIVO" in history_html.text
    with TestSession() as db:
        assert db.get(CasoUsuarioDB, target_id).estado == "Inactivo"


def test_actualizar_caso_api_y_formulario_html():
    case = crear_caso().json()
    updated = client.put(
        f"/comunidad/casos/{case['id']}",
        json={
            "usuario": "Analista actualizado",
            "titulo": "Reporte de ransomware actualizado",
            "experiencia": "El incidente cifró archivos y se aisló el equipo afectado.",
            "severidad": "Baja",
        },
        headers=JSON,
    )
    assert updated.status_code == 200
    assert updated.json()["usuario"] == "Analista actualizado"
    assert updated.json()["etiquetas_ia"] == "Malware / Ransomware"
    assert updated.json()["severidad"] == "Alta"

    html_form = client.post(
        f"/comunidad/casos/{case['id']}/editar",
        data={
            "usuario": "Analista final",
            "titulo": "Reporte actualizado final",
            "experiencia": "Un mensaje sospechoso permitió identificar el intento.",
            "severidad": "Media",
        },
        headers=HTML,
        follow_redirects=False,
    )
    assert html_form.status_code == 303
    assert html_form.headers["location"] == f"/comunidad/casos/{case['id']}"
    assert client.get(f"/comunidad/casos/{case['id']}").json()["titulo"] == "Reporte actualizado final"
    invalid = client.put(
        f"/comunidad/casos/{case['id']}",
        json={"usuario": "   ", "titulo": "   ", "experiencia": "          "},
        headers=JSON,
    )
    assert invalid.status_code == 422


def test_actualizar_solucion_api_y_formulario_html():
    case = crear_caso().json()
    solution = client.post(
        "/comunidad/soluciones",
        json={
            "id_caso": case["id"],
            "usuario": "Analista",
            "consejo_o_solucion": "Verifica el dominio antes de abrir enlaces.",
        },
    ).json()
    updated = client.put(
        f"/comunidad/soluciones/{solution['id']}",
        json={
            "usuario": "Analista SOC",
            "consejo_o_solucion": "Aísla el equipo y conserva las evidencias del incidente.",
        },
        headers=JSON,
    )
    assert updated.status_code == 200
    assert updated.json()["usuario"] == "Analista SOC"
    assert updated.json()["id_caso"] == case["id"]

    html_form = client.post(
        f"/comunidad/soluciones/{solution['id']}/editar",
        data={
            "usuario": "Especialista",
            "consejo_o_solucion": "Reporta el mensaje por un canal oficial.",
        },
        headers=HTML,
        follow_redirects=False,
    )
    assert html_form.status_code == 303
    assert html_form.headers["location"] == f"/comunidad/casos/{case['id']}"
    assert "Editar respuesta" in client.get(f"/comunidad/casos/{case['id']}", headers=HTML).text
    assert client.put(
        f"/comunidad/soluciones/{solution['id']}",
        json={"usuario": " ", "consejo_o_solucion": "   "},
        headers=JSON,
    ).status_code == 422


def test_feed_comunidad_busqueda_orden_y_detalle_con_edicion():
    case = crear_caso().json()
    page = client.get("/comunidad", headers=HTML)
    assert page.status_code == 200
    assert "reddit-feed" in page.text
    assert "r/Ciberseguridad" in page.text
    assert "Crear una publicación" in page.text
    assert "data-open-composer" in page.text
    assert "Reputación de la comunidad" in page.text
    assert "Señal destacada · 7 días" in page.text
    assert "CANAL EN VIVO" in page.text
    searched = client.get("/comunidad?q=phishing&sort=discussed", headers=HTML)
    assert "Reporte de prueba" in searched.text
    history = client.get("/comunidad?estado=Inactivo", headers=HTML)
    assert history.status_code == 200
    assert "HISTÓRICO" in history.text
    assert client.get("/comunidad?sort=unknown", headers=HTML).status_code == 422
    detail = client.get(f"/comunidad/casos/{case['id']}", headers=HTML)
    assert "Editar publicación" in detail.text
    assert "Respuestas de la comunidad" in detail.text


def test_publicar_desde_formulario_multipart_sin_adjuntar_imagen():
    response = client.post(
        "/comunidad/casos",
        data={
            "usuario": "Comunidad",
            "titulo": "Reporte de prueba desde el formulario",
            "experiencia": "Se recibió un correo sospechoso con un enlace de acceso.",
            "severidad": "Media",
            "subcomunidad": "",
        },
        files={"imagen_evidencia": ("", b"", "application/octet-stream")},
        headers=HTML,
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/comunidad"
    page = client.get("/comunidad", headers=HTML)
    assert "Reporte de prueba desde el formulario" in page.text


def test_subcomunidad_flair_voto_y_ordenamiento_del_feed():
    phishing = client.post(
        "/comunidad/casos",
        json={
            "usuario": "Analista",
            "titulo": "Reporte de phishing bancario",
            "experiencia": "Correo de phishing con enlace falso a un portal bancario.",
            "flair": "Urgente",
        },
    ).json()
    ransomware = client.post(
        "/comunidad/casos",
        json={
            "usuario": "Equipo SOC",
            "titulo": "Reporte de ransomware",
            "experiencia": "Un troyano ejecutó ransomware y cifró los archivos.",
            "subcomunidad": "r/Ransomware",
            "flair": "Caso Real",
        },
    ).json()
    assert phishing["subcomunidad"] == "r/Phishing"
    assert phishing["flair"] == "Urgente"
    assert ransomware["subcomunidad"] == "r/Ransomware"

    filtered = client.get("/comunidad/casos?subcomunidad=r%2FRansomware", headers=JSON)
    assert [item["id"] for item in filtered.json()] == [ransomware["id"]]
    assert client.get("/comunidad?subcomunidad=r%2FFraudeBancario", headers=HTML).status_code == 200
    assert client.get("/comunidad/casos?subcomunidad=r%2FUnknown", headers=JSON).status_code == 422

    for direction in ("up", "down", "up"):
        response = client.patch(
            f"/comunidad/casos/{phishing['id']}/votar",
            json={"direccion": direction},
            headers=JSON,
        )
        assert response.status_code == 200
    assert response.json()["votos_positivos"] == 2
    assert response.json()["votos_negativos"] == 1
    assert response.json()["puntaje"] == 1
    top = client.get("/comunidad/casos?orden=top", headers=JSON).json()
    assert top[0]["id"] == phishing["id"]
    new = client.get("/comunidad/casos?orden=new", headers=JSON).json()
    assert new[0]["id"] == ransomware["id"]
    assert client.get("/comunidad/casos?orden=hot", headers=JSON).status_code == 200
    unresolved = client.get("/comunidad/casos?orden=sin_resolver", headers=JSON).json()
    assert {item["id"] for item in unresolved} == {phishing["id"], ransomware["id"]}
    assert client.get("/comunidad/casos?orden=invalid", headers=JSON).status_code == 422


def test_votos_hilos_anidados_solucion_verificada_y_puntaje():
    case = crear_caso().json()
    root = client.post(
        "/comunidad/soluciones",
        json={
            "id_caso": case["id"],
            "usuario": "Analista",
            "consejo_o_solucion": "Bloquea el dominio reportado.",
        },
    ).json()
    another_root = client.post(
        "/comunidad/soluciones",
        json={
            "id_caso": case["id"],
            "usuario": "Especialista",
            "consejo_o_solucion": "Restablece credenciales desde el portal oficial.",
        },
    ).json()
    child = client.post(
        "/comunidad/soluciones",
        json={
            "id_caso": case["id"],
            "parent_id": root["id"],
            "usuario": "Colaboradora",
            "consejo_o_solucion": "Avisa también a soporte para revisar los registros.",
        },
        headers=JSON,
    )
    assert child.status_code == 200
    assert child.json()["parent_id"] == root["id"]
    html_reply = client.post(
        "/comunidad/soluciones",
        data={
            "id_caso": case["id"],
            "parent_id": str(root["id"]),
            "usuario": "Comunidad",
            "consejo_o_solucion": "Conserva las cabeceras originales del mensaje.",
        },
        headers=HTML,
        follow_redirects=False,
    )
    assert html_reply.status_code == 303
    invalid_parent = client.post(
        "/comunidad/soluciones",
        json={
            "id_caso": case["id"],
            "parent_id": root["id"] + 999,
            "usuario": "Colaboradora",
            "consejo_o_solucion": "Esta respuesta no debe guardarse.",
        },
    )
    assert invalid_parent.status_code == 422

    for direction in ("up", "down"):
        result = client.patch(
            f"/comunidad/soluciones/{root['id']}/votar",
            json={"direccion": direction},
        )
    assert result.json()["votos_positivos"] == 1
    assert result.json()["votos_negativos"] == 1
    assert result.json()["puntaje"] == 0
    verified = client.patch(f"/comunidad/soluciones/{root['id']}/verificar")
    assert verified.status_code == 200
    assert verified.json()["solucion"]["es_verificada"] is True
    assert client.patch(
        f"/comunidad/soluciones/{child.json()['id']}/verificar"
    ).status_code == 422

    detail = client.get(f"/comunidad/casos/{case['id']}", headers=JSON).json()
    assert len(detail["soluciones"]) == 2
    assert detail["soluciones"][0]["id"] == root["id"]
    assert detail["soluciones"][0]["es_verificada"] is True
    assert {reply["parent_id"] for reply in detail["soluciones"][0]["respuestas"]} == {root["id"]}
    assert detail["soluciones"][1]["id"] == another_root["id"]
    unresolved = client.get("/comunidad/casos?orden=sin_resolver", headers=JSON).json()
    assert all(item["id"] != case["id"] for item in unresolved)
    assert client.get(f"/comunidad/casos/{case['id']}", headers=HTML).status_code == 200
    assert "Solución verificada" in client.get(
        f"/comunidad/casos/{case['id']}", headers=HTML
    ).text


def test_defanging_de_urls_e_ips_en_casos_soluciones_y_analisis():
    case = client.post(
        "/comunidad/casos",
        json={
            "usuario": "Analista",
            "titulo": "Correo de phishing reportado",
            "experiencia": "El enlace https://dominio.com/login apunta a 192.168.1.25.",
        },
    ).json()
    assert "hxxps://dominio[.]com/login" in case["experiencia"]
    assert "192[.]168[.]1[.]25" in case["experiencia"]
    solution = client.post(
        "/comunidad/soluciones",
        json={
            "id_caso": case["id"],
            "usuario": "SOC",
            "consejo_o_solucion": "Bloquea http://malicioso.example/path y 10.0.0.1.",
        },
    ).json()
    assert "hxxp://malicioso[.]example/path" in solution["consejo_o_solucion"]
    assert "10[.]0[.]0[.]1" in solution["consejo_o_solucion"]
    analysis = client.post(
        "/ia/analizar-incidente",
        data={"experiencia_usuario": "Correo de phishing en https://malicioso.example/login."},
        headers=HTML,
    )
    assert analysis.status_code == 200
    assert "hxxps://malicioso[.]example/login" in analysis.text
    assert "href=\"https://malicioso.example/login\"" not in analysis.text


def test_karma_ranking_usa_puntajes_netos_de_casos_y_soluciones():
    case = client.post(
        "/comunidad/casos",
        json={
            "usuario": "Cazador",
            "titulo": "Hallazgo detallado de phishing",
            "experiencia": "Un correo de phishing intentó robar credenciales.",
        },
    ).json()
    solution = client.post(
        "/comunidad/soluciones",
        json={
            "id_caso": case["id"],
            "usuario": "Cazador",
            "consejo_o_solucion": "Bloquea el dominio y notifica a seguridad.",
        },
    ).json()
    for _ in range(5):
        client.patch(f"/comunidad/casos/{case['id']}/votar", json={"direccion": "up"})
    for _ in range(6):
        client.patch(f"/comunidad/soluciones/{solution['id']}/votar", json={"direccion": "up"})
    stats = client.get("/estadisticas/", headers=JSON).json()
    assert stats["ranking_colaboradores"][0]["usuario"] == "Cazador"
    assert stats["ranking_colaboradores"][0]["karma"] == 11
    assert stats["ranking_colaboradores"][0]["rango"] == "Cazador de Phishing"
    assert "Cazador de Phishing" in client.get("/dashboard", headers=HTML).text


def test_migracion_de_esquema_anterior_preserva_votos_utiles(monkeypatch):
    import app.database as database

    legacy_engine = create_engine("sqlite://")
    with legacy_engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE casos (id INTEGER PRIMARY KEY)")
        connection.exec_driver_sql(
            "CREATE TABLE soluciones (id INTEGER PRIMARY KEY, votos_utiles INTEGER NOT NULL DEFAULT 0)"
        )
        connection.exec_driver_sql("INSERT INTO soluciones (id, votos_utiles) VALUES (1, 7)")
    monkeypatch.setattr(database, "engine", legacy_engine)
    database._migrar_columnas_comunidad()
    with legacy_engine.connect() as connection:
        case_columns = {column["name"] for column in database.inspect(legacy_engine).get_columns("casos")}
        solution_columns = {
            column["name"] for column in database.inspect(legacy_engine).get_columns("soluciones")
        }
        votes = connection.exec_driver_sql(
            "SELECT votos_positivos, votos_negativos, parent_id, es_verificada FROM soluciones WHERE id = 1"
        ).one()
    assert {"subcomunidad", "flair", "votos_positivos", "votos_negativos"} <= case_columns
    assert {"votos_positivos", "votos_negativos", "parent_id", "es_verificada"} <= solution_columns
    assert tuple(votes) == (7, 0, None, 0)


def test_soluciones_voto_y_borrado_logico():
    case = crear_caso().json()
    response = client.post(
        "/comunidad/soluciones",
        json={"id_caso": case["id"], "usuario": "Experta", "consejo_o_solucion": "Bloquea al remitente."},
    )
    solution_id = response.json()["id"]
    assert response.json()["votos_utiles"] == 0
    assert client.patch(f"/comunidad/soluciones/{solution_id}/votar").json()["solucion"]["votos_utiles"] == 1
    assert "desactivada" in client.delete(f"/comunidad/soluciones/{solution_id}").json()["mensaje"]
    assert client.get(f"/comunidad/casos/{case['id']}/soluciones").json() == []
    with TestSession() as db:
        assert db.get(SolucionDB, solution_id).estado == "Inactivo"


def test_informacion_categoria_y_borrado_fisico():
    created = client.post(
        "/informacion/",
        json={"titulo": "Protección de MFA", "descripcion": "Usa autenticación resistente al phishing.", "categoria": "defensas"},
    ).json()
    assert client.get("/informacion/defensas").json()[0]["id"] == created["id"]
    assert client.delete(f"/informacion/{created['id']}").status_code == 200
    with TestSession() as db:
        assert db.get(InfoItemDB, created["id"]) is None
    assert client.get("/informacion/otra").status_code == 404


def test_negociacion_html_form_y_busqueda_global():
    created = client.post(
        "/comunidad/casos",
        data={"usuario": "Navegante", "titulo": "Intento de phishing", "experiencia": "Mensaje sospechoso de correo con enlace."},
        headers=HTML,
        follow_redirects=False,
    )
    assert created.status_code == 303
    assert created.headers["location"] == "/comunidad"
    page = client.get("/comunidad/casos?palabra_clave=phishing", headers=HTML)
    assert "text/html" in page.headers["content-type"]
    assert "Intento de phishing" in page.text
    search = client.get("/buscar?q=phishing", headers=HTML)
    assert "Intento de phishing" in search.text
    case = client.get("/comunidad/casos?palabra_clave=phishing").json()[0]
    client.post(
        "/comunidad/soluciones",
        json={"id_caso": case["id"], "usuario": "SOC", "consejo_o_solucion": "Verifica el dominio del remitente."},
    )
    json_results = client.get("/buscar?q=dominio", headers=JSON).json()
    assert json_results["soluciones"][0]["id_caso"] == case["id"]
    html_solutions = client.get("/buscar?q=dominio", headers=HTML)
    assert "Verifica el dominio del remitente." in html_solutions.text
    info = client.post(
        "/informacion/",
        data={"titulo": "Guía de defensa", "descripcion": "Aplicar MFA y filtrar correos maliciosos.", "categoria": "defensas"},
        headers=HTML,
        follow_redirects=False,
    )
    assert info.status_code == 303


def test_carga_de_imagen_valida_y_rechazo_de_tipo_y_tamano(tmp_path, monkeypatch):
    import app.routers.comunidad as comunidad_router

    monkeypatch.setattr(comunidad_router, "UPLOAD_DIR", tmp_path)
    png = b"\x89PNG\r\n\x1a\n" + b"contenido"
    response = client.post(
        "/comunidad/casos",
        data={"usuario": "Upload", "titulo": "Caso con imagen", "experiencia": "La evidencia es una imagen PNG."},
        files={"imagen_evidencia": ("evidencia.png", png, "image/png")},
        headers=JSON,
    )
    assert response.status_code == 200
    assert response.json()["imagen_evidencia"].startswith("/static/uploads/")
    wrong_extension = client.post(
        "/comunidad/casos",
        data={"usuario": "Upload", "titulo": "Extensión inválida", "experiencia": "La extensión no corresponde."},
        files={"imagen_evidencia": ("evidencia.txt", png, "image/png")},
        headers=JSON,
    )
    assert wrong_extension.status_code == 422
    invalid_type = client.post(
        "/comunidad/casos",
        data={"usuario": "Upload", "titulo": "Tipo inválido", "experiencia": "La carga no es imagen."},
        files={"imagen_evidencia": ("evidencia.txt", b"texto", "text/plain")},
        headers=JSON,
    )
    assert invalid_type.status_code == 422
    too_large = client.post(
        "/comunidad/casos",
        data={"usuario": "Upload", "titulo": "Archivo excesivo", "experiencia": "Esta imagen supera el tamaño máximo."},
        files={"imagen_evidencia": ("evidencia.png", b"\x89PNG\r\n\x1a\n" + b"x" * (5 * 1024 * 1024), "image/png")},
        headers=JSON,
    )
    assert too_large.status_code == 422


def test_dashboard_contraste_y_pagina_html():
    crear_caso().raise_for_status()
    with TestSession() as db:
        db.add(
            DatasetAmenazaDB(
                anio=2024, tipo_amenaza="Phishing", sector_afectado="Finanzas",
                incidentes_reportados=100, costo_promedio_usd=25000, fuente="Verizon DBIR",
            )
        )
        db.commit()
    stats = client.get("/estadisticas/", headers=JSON).json()
    assert stats["resumen_general"]["total_casos_reportados"] == 1
    assert stats["contraste_dataset"]["porcentaje_coincidencia"] == 100
    assert stats["contraste_dataset"]["impacto_estimado_usd"] == 25000
    vector = stats["contraste_dataset"]["comparativo_vectores"][0]
    assert vector["tipo_amenaza"] == "Phishing"
    assert vector["porcentaje_reportes_locales"] == 100
    assert vector["participacion_historica_pct"] == 100
    dashboard = client.get("/dashboard", headers=HTML)
    assert dashboard.status_code == 200
    assert "Chart" in dashboard.text and "datasetChart" in dashboard.text


def test_manejo_de_errores_html_json_y_validacion():
    assert client.delete("/comunidad/casos/999", headers=JSON).status_code == 404
    html_error = client.get("/informacion/inexistente", headers=HTML)
    assert html_error.status_code == 404
    assert "Error 404" in html_error.text
    invalid = client.post("/comunidad/casos", json={"usuario": "x", "titulo": "a", "experiencia": "c"})
    assert invalid.status_code == 422
    assert "detail" in invalid.json()
    invalid_severity = client.post(
        "/comunidad/casos",
        json={"usuario": "Analista", "titulo": "Reporte inválido", "experiencia": "Relato suficientemente extenso.", "severidad": "Crítica"},
    )
    assert invalid_severity.status_code == 422


def test_ia_terminal_html_y_static_resources():
    page = client.get("/ia", headers=HTML)
    assert page.status_code == 200
    assert "threat-analyzer.sh" in page.text
    css = client.get("/static/css/style.css")
    assert css.status_code == 200
    assert "#060913" in css.text
    poster = client.get("/static/media/video-poster.svg")
    assert poster.status_code == 200


def test_inicializacion_seed_database(monkeypatch):
    import app.database as database

    isolated_engine = create_engine("sqlite://", poolclass=StaticPool)
    isolated_sessions = sessionmaker(bind=isolated_engine, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr(database, "engine", isolated_engine)
    monkeypatch.setattr(database, "SessionLocal", isolated_sessions)
    database.seed_database()
    with isolated_sessions() as db:
        assert db.scalar(select(func.count()).select_from(CasoUsuarioDB)) > 0
        seeded_cases = db.scalars(select(CasoUsuarioDB)).all()
        assert {case.subcomunidad for case in seeded_cases} >= {
            "r/Phishing", "r/Ransomware", "r/IngenieriaSocial"
        }
        assert db.scalar(select(func.count()).select_from(SolucionDB)) > 0
        assert db.scalar(select(func.count()).select_from(InfoItemDB)) > 0
        assert db.scalar(select(func.count()).select_from(DatasetAmenazaDB)) > 0


def test_playbooks_auditorias_y_checklist_interactivo():
    created = client.post(
        "/informacion/",
        json={
            "titulo": "Guía de defensa contra phishing",
            "descripcion": "Verifica los enlaces, reporta el correo y activa MFA.",
            "categoria": "defensas",
        },
    )
    assert created.status_code == 200
    html = client.get("/informacion/?q=phishing", headers=HTML)
    assert html.status_code == 200
    assert "Checklist interactivo de respuesta" in html.text
    assert "data-checklist-progress" in html.text

    audit = client.post(
        "/auditorias/",
        json={
            "normativa": "NIST CSF 2.0 · Phishing",
            "descripcion": "Controles de suplantación para r/Phishing.",
            "pasos_clave": "Revocar sesiones; activar MFA; preservar el correo.",
        },
    )
    assert audit.status_code == 200
    assert client.get("/auditorias/").json()[0]["normativa"] == "NIST CSF 2.0 · Phishing"
    community = client.get("/comunidad?subcomunidad=r%2FPhishing", headers=HTML)
    assert community.status_code == 200
    assert "Playbooks" in community.text
    assert "NIST CSF 2.0 · Phishing" in community.text
    audit_search = client.get("/buscar?q=Phishing&tipo=auditorias", headers=HTML)
    assert audit_search.status_code == 200
    assert "Checklist de control y contención" in audit_search.text


def test_perfil_de_usuario_busqueda_facetada_y_portada_mando():
    case = client.post(
        "/comunidad/casos",
        json={
            "usuario": "AnalistaPerfil",
            "titulo": "Intento de phishing reportado",
            "experiencia": "Correo urgente con enlace de suplantación.",
            "subcomunidad": "r/Phishing",
        },
    ).json()
    solution = client.post(
        "/comunidad/soluciones",
        json={
            "id_caso": case["id"],
            "usuario": "AnalistaPerfil",
            "consejo_o_solucion": "Reporta el mensaje y revoca las sesiones expuestas.",
        },
    ).json()
    assert client.patch(f"/comunidad/soluciones/{solution['id']}/verificar").status_code == 200
    profile = client.get("/comunidad/perfil/AnalistaPerfil").json()
    assert profile["soluciones_verificadas"] == 1
    assert profile["medallas"]

    filtered = client.get(
        "/buscar?q=phishing&tipo=casos&subcomunidad=r%2FPhishing&votos_min=0",
        headers=HTML,
    )
    assert filtered.status_code == 200
    assert "AnalistaPerfil" in filtered.text
    assert "Subcomunidad" in filtered.text
    html = client.get("/", headers=HTML)
    assert html.status_code == 200
    assert "TRIAJE RÁPIDO" in html.text
    assert "Casos destacados de la semana" in html.text
    assert 'data-user-profile="AnalistaPerfil"' in filtered.text


def test_ia_indicadores_fuentes_y_escalar_a_comunidad():
    client.post(
        "/comunidad/casos",
        json={
            "usuario": "Analista",
            "titulo": "Phishing con dominio sospechoso",
            "experiencia": "Correo con enlace hxxps://portal[.]example[.]com que exige acción urgente.",
        },
    )
    result = client.post(
        "/ia/analizar-incidente",
        json={"experiencia_usuario": "Correo urgente: hxxps://portal[.]example[.]com solicita verificar cuenta."},
    ).json()
    assert result["indicadores_clave"][0]["valor"] == "hxxps://portal[.]example[.]com"
    assert result["aporte_estandares_pct"] + result["aporte_comunidad_pct"] == 100
    html = client.post(
        "/ia/analizar-incidente",
        data={"experiencia_usuario": "Correo urgente con enlace sospechoso, recibí una solicitud extraña."},
        headers=HTML,
    )
    assert html.status_code == 200
    assert "Escalar a la comunidad" in html.text
    assert "Historial local de consultas recientes" in html.text


def test_reto_semanal_busqueda_duplicados_y_alerta_global():
    first = crear_caso(
        "Un correo de phishing reporta una solicitud urgente de restablecimiento."
    ).json()
    similar = client.get(
        "/comunidad/casos/similares?titulo=correo%20phishing%20restablecimiento"
    )
    assert similar.status_code == 200
    assert first["id"] in {case["id"] for case in similar.json()}

    feed = client.get("/comunidad", headers=HTML)
    assert feed.status_code == 200
    assert "RETO SEMANAL" in feed.text
    assert "data-quiz-choice=\"phishing\"" in feed.text
    assert "data-density-toggle" in feed.text
    assert "Vista compacta" in feed.text
    assert "data-duplicate-suggestions" in feed.text
    assert "data-post-index" in feed.text
    assert "SOC " in feed.text
    assert "data-open-shortcuts" in feed.text
    assert "data-projector-toggle" in feed.text
    for _ in range(3):
        client.patch(
            f"/comunidad/casos/{first['id']}/votar",
            json={"direccion": "down"},
        )
    quarantined = client.get("/comunidad", headers=HTML)
    assert "Publicación colapsada por 3 votos negativos" in quarantined.text
    assert "post-quarantine" in quarantined.text


def test_progreso_rango_medallas_y_campanas_dashboard():
    first_case_id = None
    for user in ("Equipo", "Equipo"):
        caso = crear_caso(
            "Phishing con correo malicioso, suplantación y enlace desconocido."
        ).json()
        if first_case_id is None:
            first_case_id = caso["id"]
        solution = client.post(
            "/comunidad/soluciones",
            json={
                "id_caso": caso["id"],
                "usuario": user,
                "consejo_o_solucion": "Verifica el remitente y reporta el correo por canal oficial.",
            },
        ).json()
        client.patch(f"/comunidad/soluciones/{solution['id']}/verificar")
        for _ in range(6):
            client.patch(f"/comunidad/soluciones/{solution['id']}/votar")
    profile = client.get("/comunidad/perfil/Equipo").json()
    assert profile["rango"] == "Cazador de Phishing"
    assert profile["progreso_pct"] >= 0
    assert "Auditor Certificado" in profile["medallas"]
    detail = client.get(f"/comunidad/casos/{first_case_id}", headers=HTML)
    assert "data-case-bulletin" in detail.text
    assert "data-case-print" in detail.text

    dashboard = client.get("/dashboard", headers=HTML)
    assert dashboard.status_code == 200
    assert "Campañas y modalidades activas" in dashboard.text
    assert "Cazador de Phishing" in dashboard.text
    assert "Auditor Certificado" in dashboard.text


def test_atributos_de_navegacion_atajos_proyector_y_matriz_tactica():
    info = client.get("/informacion/", headers=HTML)
    assert info.status_code == 200
    assert "Matriz táctica de señales comunitarias" in info.text
    assert "video-poster.svg" in info.text
    assert "data-video-chapter" in info.text
    detail_case = crear_caso().json()
    detail = client.get(f"/comunidad/casos/{detail_case['id']}", headers=HTML)
    assert detail.status_code == 200
    assert "shortcuts-modal" in detail.text
    assert "evidence-modal" in detail.text
