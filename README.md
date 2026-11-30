# Plataforma Web Interactiva de Ciberseguridad

Aplicación educativa para reportar incidentes, compartir mitigaciones, consultar una base de conocimiento y explorar indicadores agregados. La persistencia relacional usa SQLAlchemy; los navegadores reciben plantillas Jinja2 y los clientes API reciben JSON según `Accept`.

> El clasificador es determinista y orientativo, no un modelo de IA ni un servicio de respuesta a incidentes. Las cantidades iniciales del dataset son demostrativas (no estadísticas oficiales) y sus fuentes indican únicamente la taxonomía de referencia; para análisis operativo deben reemplazarse por datasets descargados y verificados.

## Arquitectura

- **Título**: CyberComunidad — plataforma web de ciberseguridad colaborativa.
- **Tema**: registro comunitario de incidentes y difusión de medidas preventivas.
- **Objetivo**: relacionar casos de ciberseguridad con soluciones propuestas por la comunidad y contextualizar los reportes con un dataset de amenazas.
- **Repositorio**: [Jose000-blip/ProjectWebCibersecurity](https://github.com/Jose000-blip/ProjectWebCibersecurity).
- **URL de despliegue prevista**: [plataforma-ciberseguridad.onrender.com](https://plataforma-ciberseguridad.onrender.com), derivada de `render.yaml`. En la última comprobación respondió `404` (`x-render-routing: no-server`); el despliegue público está pendiente de activar.
- **FastAPI**: API documentada en `/docs`, rutas web y negociación de representación HTML/JSON.
- **SQLAlchemy 2**: `CasoUsuario`, `Solucion`, `InfoItem` y `DatasetAmenaza`; SQLite local y PostgreSQL mediante `DATABASE_URL`.
- **Pydantic V2**: validación de entradas y serialización de respuestas.
- **Jinja2 / StaticFiles**: vistas accesibles y recursos bajo `/static`.
- **Reglas de negocio**: casos y soluciones se desactivan (soft delete); artículos informativos se eliminan físicamente. El histórico local queda consultable con `?historico=true`. Las mejoras de esquema agregan columnas de manera compatible y preservan los votos útiles existentes.
- **CRUD relacional**: casos y soluciones permiten crear, consultar, actualizar (API `PUT` y formulario HTML) y desactivar lógicamente; cada solución conserva su relación con el caso.
- **Contraste estadístico**: compara la proporción de reportes locales por vector con la participación del vector en el último registro disponible del dataset y estima impacto usando costos promedio. No representa pérdidas observadas.
- **Analizador y conocimiento incremental**: el analizador usa reglas transparentes de palabras clave, no un modelo que se entrene solo. Cada análisis consulta casos activos guardados con etiquetas coincidentes y muestra hasta tres casos y soluciones mejor valoradas; al guardar nuevos casos y recibir votos, ese contexto se actualiza sin reentrenar ni cambiar automáticamente el clasificador.
- **Participación comunitaria**: subcomunidades, flairs, orden Hot/Top/New/Sin resolver, votos positivos/negativos, hilos de respuestas, una respuesta verificada por caso y guardados en el navegador. El karma es la suma de votos netos del autor.
- **Interfaz**: Bootstrap 5 y estilos propios con una paleta cibersegura naranja/teal; feed comunitario responsivo inspirado en foros sociales, búsqueda, orden por actividad, publicaciones, respuestas y paneles laterales, sin replicar la marca ni los componentes de Reddit. Dashboard con gráficas.

## Ejecución local

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Sin `DATABASE_URL` se crea `sqlite:///./ciberseguridad.db`. `seed_database()` crea las tablas y solo inicializa categorías que estén vacías. Para PostgreSQL:

```powershell
$env:DATABASE_URL = "postgresql://usuario:clave@host:5432/ciberseguridad"
uvicorn app.main:app --reload
```

Ejecuta las pruebas con `python -m pytest`. Evidencias se guardan en `app/static/uploads/`; el almacenamiento local de archivos no es persistente en muchos planes de contenedores, por lo que un despliegue real debe usar almacenamiento de objetos durable.

## Endpoints

Las rutas de API aceptan `Accept: application/json` (JSON). Con `Accept: text/html`, las páginas renderizan Jinja y los formularios POST exitosos redirigen con HTTP 303.

| Método | Ruta | Uso |
|---|---|---|
| GET | `/` | Inicio HTML o estado JSON |
| GET | `/comunidad` | Vista de comunidad |
| GET, POST | `/comunidad/casos` | Listar/buscar y crear casos; admite evidencia en multipart |
| GET | `/comunidad/casos/{id}` | Detalle HTML o caso JSON |
| PUT | `/comunidad/casos/{id}` | Actualizar un caso activo; acepta JSON o multipart |
| POST | `/comunidad/casos/{id}/editar` | Editar publicación desde el formulario HTML |
| PATCH | `/comunidad/casos/{id}/votar` | Registrar voto con `{"direccion":"up"}` o `{"direccion":"down"}` |
| GET | `/comunidad/casos/similares?titulo=...` | Sugerir expedientes relacionados antes de publicar |
| GET | `/comunidad/perfil/{usuario}` | Resumen público de karma, medallas y soluciones verificadas |
| DELETE | `/comunidad/casos/{id}` | Desactivar caso |
| GET | `/comunidad/casos/{id}/soluciones` | Soluciones activas |
| POST | `/comunidad/soluciones` | Crear solución |
| PUT | `/comunidad/soluciones/{id}` | Actualizar una solución activa |
| POST | `/comunidad/soluciones/{id}/editar` | Editar respuesta desde el formulario HTML |
| PATCH | `/comunidad/soluciones/{id}/votar` | Registrar voto positivo/negativo |
| PATCH | `/comunidad/soluciones/{id}/verificar` | Marcar solución principal verificada |
| DELETE | `/comunidad/soluciones/{id}` | Desactivar solución |
| GET | `/comunidad/perfil/{usuario}` | Resumen público de karma, medallas y soluciones verificadas |
| GET, POST | `/informacion/` | Consultar base de conocimiento / crear artículo |
| GET | `/informacion/{ataques\|defensas\|herramientas}` | Filtrar por categoría |
| DELETE | `/informacion/{id}` | Eliminar artículo físicamente |
| GET, POST | `/auditorias/` | Consultar y registrar controles normativos |
| GET | `/ia` | Analizador HTML |
| POST | `/ia/analizar-incidente` | Clasificación y recomendaciones MITRE/NIST |
| GET | `/estadisticas/`, `/dashboard` | Métricas JSON o dashboard HTML con gráficas |
| GET | `/buscar?q=...` | Búsqueda facetada: `tipo`, `subcomunidad`, `estado`, `votos_min` y `usuario` |
| GET | `/docs` | Swagger UI / OpenAPI |

El listado de casos admite `palabra_clave`, `categoria`, `subcomunidad`, `orden` (`hot`, `top`, `new`, `sin_resolver`), `estado`, `historico`, `skip` y `limit`. Las cargas de imágenes admiten JPEG, PNG, GIF o WebP hasta 5 MiB; el servidor valida extensión, MIME, firma y tamaño. Las direcciones web e IP se neutralizan al guardar casos y respuestas para evitar clics accidentales. Checklists, historial de IA, preferencias de vista y reacciones técnicas se guardan localmente en el navegador; no se sincronizan entre usuarios. Los votos, verificación y acciones de moderación no están autenticados: son demostrativos y requieren autorización y controles anti-abuso antes de producción.

La comunidad enlaza playbooks de la base informativa y controles normativos relacionados con la subcomunidad activa. Los expedientes de autor son públicos y no representan identidades autenticadas. `/buscar` combina tipo de registro, subcomunidad, estado y umbral de votos. El analizador extrae indicadores neutralizados y presenta el origen de sus recomendaciones; la proporción de fuentes no representa la probabilidad o confianza del diagnóstico.

El feed incluye un reto educativo semanal y un termómetro SOC calculado con reportes activos de las últimas 24 horas. Los atajos `j`/`k`, flechas de voto, `/` y `?` ayudan a navegar; el modo proyector, reacciones, respuestas al reto y preferencias se almacenan localmente. Las publicaciones con tres o más votos negativos se colapsan con una advertencia, sin eliminar el contenido. Las sugerencias de duplicados y la matriz ATT&CK son heurísticas por coincidencia de texto, no atribución de campaña ni análisis forense confirmado.

## Despliegue

- **Render**: Blueprint `render.yaml` crea un servicio web y PostgreSQL; configura secretos adicionales desde el panel.
- **Railway / Koyeb**: instala `requirements.txt`, configura `DATABASE_URL` y usa `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
- **Docker**: `docker build -t cybercomunidad .` y ejecuta con `DATABASE_URL` y `PORT` configurados.
- Para producción, servir evidencias con almacenamiento duradero; HTTPS, autenticación/autorización, límites de tasa y revisión de contenido deben añadirse antes de exponer funciones de escritura públicamente.

## Diagramas

### 1. Clases
```mermaid
classDiagram
  class CasoUsuario {
    +int id
    +str usuario
    +str titulo
    +str experiencia
    +str etiquetas_ia
    +str severidad
    +str estado
    +datetime fecha_creacion
  }
  class Solucion {
    +int id
    +int id_caso
    +str usuario
    +str consejo_o_solucion
    +int votos_utiles
    +str estado
  }
  class InfoItem {
    +int id
    +str titulo
    +str descripcion
    +str categoria
  }
  class DatasetAmenaza {
    +int id
    +int anio
    +str tipo_amenaza
    +str sector_afectado
    +int incidentes_reportados
    +float costo_promedio_usd
  }
  CasoUsuario "1" --> "0..*" Solucion : propone
```

### 2. Entidad-relación
```mermaid
erDiagram
  CASOS ||--o{ SOLUCIONES : tiene
  CASOS {
    int id PK
    string usuario
    string titulo
    text experiencia
    string etiquetas_ia
    string severidad
    string imagen_evidencia
    string estado
    datetime fecha_creacion
  }
  SOLUCIONES {
    int id PK
    int id_caso FK
    string usuario
    text consejo_o_solucion
    int votos_utiles
    string estado
    datetime fecha_creacion
  }
  INFO_ITEMS {
    int id PK
    string titulo
    text descripcion
    string categoria
    string imagen_url
    string video_url
  }
  DATASET_AMENAZAS {
    int id PK
    int anio
    string tipo_amenaza
    string sector_afectado
    int incidentes_reportados
    float costo_promedio_usd
    string fuente
  }
```

### 3. Actividades: reporte, clasificación y baja lógica
```mermaid
flowchart TD
  A[Usuario reporta incidente] --> B{Validación Pydantic y archivo}
  B -- inválido --> C[Error 422]
  B -- válido --> D[Clasificador por patrones]
  D --> E[Guardar caso Activo en SQL]
  E --> F[Comparar categoría con dataset]
  F --> G[Publicar caso y mostrar métricas]
  G --> H{Solicitud de desactivación}
  H --> I[estado = Inactivo]
  I --> J[Conservar registro para auditoría]
```

### 4. Despliegue
```mermaid
flowchart LR
  U[Navegador / cliente API] -->|HTTPS| W[Render / contenedor FastAPI]
  W --> T[Jinja2 y recursos estáticos]
  W --> ORM[SQLAlchemy]
  ORM --> DB[(PostgreSQL administrado)]
  W --> FS[Uploads locales o almacenamiento de objetos]
  W -. fallback desarrollo .-> SQLITE[(SQLite local)]
```

### 5. Mapa de endpoints
```mermaid
flowchart TD
  Home["/"] --> Community["/comunidad"]
  Community --> Cases["/comunidad/casos"]
  Cases --> Detail["/comunidad/casos/{id}"]
  Detail --> Solutions["/comunidad/soluciones"]
  Home --> Knowledge["/informacion/"]
  Home --> IA["/ia/analizar-incidente"]
  Home --> Dashboard["/estadisticas/"]
  Home --> Search["/buscar?q=..."]
  Home --> Docs["/docs"]
```
