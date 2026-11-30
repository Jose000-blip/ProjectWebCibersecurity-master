# Informe técnico — Plataforma Web Interactiva de Ciberseguridad

## 1. Planteamiento del problema

Las personas y organizaciones reciben incidentes digitales y necesitan una manera accesible de describirlos, consultar prácticas de mitigación y compartir conocimiento sin perder trazabilidad. Una persistencia basada en archivos CSV dificulta relaciones entre reportes y soluciones, concurrencia, integridad referencial y consulta histórica.

## 2. Objetivos

### Objetivo general

Construir una plataforma web educativa que centralice reportes comunitarios, soluciones, artículos de ciberseguridad y referencias históricas, con una API JSON y una interfaz HTML accesible.

### Objetivos específicos

- Persistir entidades con SQLAlchemy y permitir PostgreSQL o SQLite local.
- Clasificar incidentes por reglas explicables, estimar severidad y sugerir medidas preventivas con referencias a MITRE ATT&CK y NIST CSF 2.0.
- Consultar casos y soluciones almacenados de categorías coincidentes para enriquecer cada análisis sin enviar el relato a un servicio externo.
- Mantener trazabilidad de reportes y respuestas mediante borrado lógico.
- Contrastar las categorías locales con registros de amenazas para ofrecer contexto estadístico.
- Validar entradas y archivos tanto en navegador como en servidor.

## 3. Arquitectura y tecnologías

FastAPI expone rutas JSON y HTML; Jinja2 genera páginas semánticas y `StaticFiles` sirve CSS, JavaScript y uploads. Pydantic V2 valida contratos de entrada. SQLAlchemy modela `CasoUsuario` y `Solucion` en relación uno-a-muchos, además de `InfoItem` y `DatasetAmenaza`. `DATABASE_URL` configura el motor; en desarrollo se usa SQLite. La inicialización crea tablas y añade semillas solo a tablas vacías.

La sección de comunidad presenta un feed responsivo inspirado en foros sociales, con búsqueda, subcomunidades, flairs, orden Hot/Top/New/Sin resolver, votos, guardados locales y respuestas anidadas. Los casos y soluciones admiten edición por API `PUT` y formulario HTML; una solución conserva su relación con el caso. Las migraciones aditivas conservan los votos útiles previos y añaden los campos requeridos al iniciar.

## 4. Reglas de negocio

1. Los casos y soluciones tienen estado `Activo` o `Inactivo`; DELETE cambia el estado sin eliminar filas.
2. Los listados normales presentan casos activos; el parámetro histórico permite consultar inactivos.
3. Los artículos informativos se eliminan físicamente.
4. Una solución solo puede asociarse a un caso activo.
5. Se limita la evidencia a imágenes JPEG, PNG, GIF y WebP de hasta 5 MiB, verificando extensión, tipo MIME y firma del contenido.
6. El clasificador de patrones cubre phishing, fraude financiero, malware/ransomware, ingeniería social y amenaza genérica. Produce severidad y recomendaciones iniciales mapeadas a MITRE ATT&CK y NIST CSF 2.0, no una conclusión forense.
7. El analizador no es un modelo de aprendizaje automático y no reentrena sus reglas con los nuevos registros. Su conocimiento crece por recuperación: cada análisis consulta los casos activos con etiquetas coincidentes y prioriza sus soluciones por votos útiles. El texto enviado al analizador no se persiste; solo los casos publicados alimentan esta consulta. Los votos actuales no tienen autenticación ni controles contra manipulación, por lo que son una señal demostrativa, no una evaluación experta.
8. El dashboard compara por vector la proporción de casos locales con la participación de los registros de referencia y estima impacto usando el costo promedio más reciente disponible. El costo calculado no es daño real ni atribución causal.
9. Los votos son anónimos y acumulativos; el karma es un indicador ilustrativo, no una reputación autenticada. Una respuesta principal puede ser marcada como verificada; los hilos limitan la profundidad al crear respuestas.
10. URLs e IPv4 se neutralizan en descripciones y consejos antes de persistirlos. El analizador también neutraliza el texto presentado al usuario.
11. La comunidad enlaza cada canal con playbooks y registros NIST de auditoría. Los checklists, historial local del analizador y reacciones técnicas usan almacenamiento local del navegador; no son evidencia de cumplimiento ni votos compartidos.
12. La búsqueda permite filtrar tipo, subcomunidad, estado y puntaje mínimo; el panel deslizable de autor agrega karma, insignias por especialidad y soluciones verificadas a partir de datos públicos.
13. El triaje de portada y los indicadores de IA ofrecen orientación heurística. La barra de fuentes refleja si existen respuestas verificadas coincidentes, no probabilidad de acierto.
14. El termómetro SOC cuenta reportes activos de las últimas 24 horas y marca como urgentes severidad Alta, flair Urgente o etiquetas ransomware. Los umbrales visuales son una demostración, no un sistema de alerta de producción.
15. La matriz MITRE, la detección de duplicados y la línea de tiempo agrupan texto/etiquetas y fechas; las coincidencias temporales no prueban una campaña común. La ficha copiable conserva las URLs neutralizadas y es generada solo bajo solicitud.
16. El umbral demostrativo de cuarentena es tres votos negativos; no es moderación confiable debido a la ausencia de autenticación y prevención de votos repetidos.

## 5. Dataset histórico y limitaciones

El esquema registra año, categoría de amenaza, sector, incidentes, costo promedio y fuente. Las filas iniciales permiten demostrar filtros y agregaciones. Son datos sintéticos ilustrativos y no estadísticas oficiales verificadas de ENISA, Verizon DBIR o CISA; no deben emplearse para decisiones ni publicarse como datos atribuidos. La implementación final debe cargar observaciones verificables, conservar URL, edición, licencia y fecha de extracción, y documentar unidades y metodología. El porcentaje de coincidencia mide categorías reconocidas entre los reportes almacenados y no equivalencia de tasas poblacionales.

## 6. Pruebas y validación

`tests/test_main.py` usa una base SQLite aislada para verificar creación y consulta relacional, negociación HTML/JSON, formularios, carga y validación de imágenes, borrado lógico y físico, búsqueda, dashboard, clasificación y manejo de errores. Ejecución:

```shell
python -m pytest
```

Las pruebas también verifican que, al agregar más reportes y votos útiles, el analizador recupere un contexto comunitario actualizado sin escribir el análisis como caso. El servicio configurado en Render (`https://plataforma-ciberseguridad.onrender.com`) respondió `404` con `x-render-routing: no-server`; por lo tanto, el despliegue público aún debe activarse y probarse desde el servicio del proyecto.

También se debe iniciar el servidor con `uvicorn app.main:app --reload` y verificar `/`, `/docs`, `/comunidad`, `/informacion/` y `/dashboard`.

## 7. Seguridad, operación y trabajo futuro

El contenido del usuario y las evidencias requieren moderación, controles de autorización, CSRF para sesiones autenticadas y una política de retención. En despliegue, las cargas deben migrarse a almacenamiento de objetos; además, configurar HTTPS, copias de seguridad, límites de tasa, logging sin datos sensibles y gestión segura de secretos. El análisis actual es heurístico y requiere evaluación con datos etiquetados antes de presentarse como IA predictiva.

## 8. Conclusiones

La migración relacional habilita integridad referencial y consulta consistente, mientras las vistas HTML y API JSON comparten servicios y reglas de negocio. La clasificación explicable y el dashboard ofrecen una base académica demostrable. La validez del contraste externo depende de sustituir las semillas ilustrativas por dataset documentado y verificable.
