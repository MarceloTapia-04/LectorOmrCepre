# Informe de pruebas de LectorOMR

**Fase 4.4 del plan de trabajo · 22 de diciembre de 2026**

Se evaluó la [versión b5843d2](https://github.com/MarceloTapia-04/LectorOmrCepre/commit/b5843d21a1cee8a441c00c774a7a43778b698e72) con Windows 11, Python 3.12.10, OpenCV 4.13, PyMuPDF 1.28.2 y MySQL 8.0.46. Las pruebas utilizaron bases temporales. La instalación de uso diario quedó fuera de la prueba.

## Resultados funcionales

Pasaron las 17 pruebas locales de aplicación y navegador, sin omisiones. La [ejecución de GitHub Actions](https://github.com/MarceloTapia-04/LectorOmrCepre/actions/runs/51106864341) también aprobó las 17 pruebas en Linux con Chromium en 19,60 s y guardó el informe XML. Starlette emitió un aviso de compatibilidad futura sobre HTTPX en el cliente de pruebas.

| Caso | Resultado esperado | Evidencia observada |
| --- | --- | --- |
| [Nota de referencia](../tests/test_reading.py) | 100 aciertos, 30 errores y 10 blancos | 99,70 al leer la [ficha de demostración](demostracion/Ficha-demo.pdf). Coincidieron matriz, resumen y suma del detalle de Excel. |
| [Marca incierta igual a la clave](../tests/test_grading.py) | Descontar 0,01 y excluirla de los aciertos | Se corrigió el falso acierto de la matriz. El caso mixto registró 2 aciertos, 3 errores y 1 blanco, con nota 1,97. Las dos preguntas sin clave quedaron fuera del recuento. |
| [Permisos](../tests/test_reading.py) y [doble aprobación](../tests/test_workflow.py) | Impedir modificaciones ajenas y mantener una aprobación vigente | La vinculación y aprobación de otro docente devolvieron 404. De dos aprobaciones simultáneas, una tuvo éxito y la otra devolvió 409. |
| [Reinicio y restauración](../tests/test_recovery.py) | Recuperar lote, historial, nota e imágenes | Se iniciaron tres procesos sucesivos de Uvicorn. Tras un reinicio y después de restaurar con MySQL en una base nueva, coincidieron la aprobación, la nota 99,70, las tres revisiones y las sumas SHA-256 de las dos imágenes con los registros originales. |
| [Padrón](../tests/test_roster.py) | Previsualizar sin escribir y rechazar datos inválidos o desactualizados | Se verificaron alta, modificación, baja y reactivación. Los errores de DNI, nombre y carrera conservaron el padrón original. Una versión desactualizada devolvió 409. |
| [Interfaz de administración](../tests/browser_roster.py) | Corregir, volver a editar y confirmar | En Edge se revisaron filas con errores, se volvió al texto sin perderlo y se confirmó con ancho de 390 píxeles. Los cambios persistieron al recargar. |
| [Conexiones de MySQL](../tests/test_connections.py) | Aislar las operaciones y descartar conexiones cerradas | Una escritura sin confirmar no pasó a la siguiente consulta. Las operaciones simultáneas usaron conexiones distintas. Una conexión cerrada fue sustituida y una escritura fallida se descartó. |

## Lectura de fichas

**Muestra escaneada.** Se revisaron visualmente cinco fichas locales de prueba. Cada PDF se comparó con versiones JPG y PNG rasterizadas a doble escala. Se cotejaron las 140 posiciones de cada archivo con la referencia visual. Coincidieron las 2 100 posiciones de las 15 lecturas. Los tres formatos de cada fila proceden del mismo escaneo. Las áreas y claves uniformes son controles de prueba. Las imágenes privadas y sus identificadores se excluyeron del repositorio.

| Área de prueba | Clave de control | Simples | Múltiples | Blancos | Nota esperada y obtenida en los tres formatos |
| --- | --- | ---: | ---: | ---: | ---: |
| T01 | A | 99 | 0 | 41 | 25,27 |
| T02 | B | 100 | 0 | 40 | 25,26 |
| T03 | C | 99 | 1 | 40 | 23,24 |
| T04 | D | 100 | 0 | 40 | 14,15 |
| T05 | E | 99 | 0 | 41 | 9,11 |

La pregunta 26 de la tercera ficha mostró tinta en C y D. Se trató como múltiple y requiere cotejo docente. Esta muestra pequeña permite comprobar la consistencia entre formatos. Para estimar la precisión de uso habitual se necesitan más fichas independientes y una referencia validada por docentes.

**Marcas controladas.** En las cinco áreas se procesó una ficha sintética en PDF, JPG y PNG con dos respuestas claras, una tenue, una doble y 136 blancos. La marca tenue quedó en blanco con el umbral 180 y la nota fue 1,99. Al releer con 120 se recuperó la B, se conservaron los 136 blancos y la nota fue 2,99 en los 15 casos. La doble marca exigió confirmación antes de aprobar. El umbral 120 corresponde a este ejemplo. Reducirlo en otras hojas puede hacer que se detecte tinta del formulario. Conviene comparar con la imagen original antes de aprobar.

## Carga y revisión

La [prueba de carga](../tests/benchmark_batches.py) usa un PDF por tamaño, compuesto por repeticiones de la ficha de demostración a 1 280 × 920 píxeles. Cada hoja se vincula a un estudiante sintético distinto. La lectura incluye recibir el PDF en la aplicación, procesarlo, guardar imágenes y registros y devolver el lote. La revisión automática consulta, vincula y aprueba cada hoja mediante la API. Al final se consulta el lote y se verifica cada nota.

| Hojas | Lectura | Revisión automática | Notas iguales a 99,70 |
| ---: | ---: | ---: | ---: |
| 100 | 23,95 s | 7,43 s | 100 |
| 500 | 144,07 s | 34,06 s | 500 |
| 2 000 | 408,56 s | 106,17 s | 2 000 |

Se verificaron las 2 600 notas de los tres lotes. La tabla recoge una ejecución por tamaño de la versión corregida en un equipo con ocho procesadores lógicos y otras tareas en ejecución. Los tiempos excluyen la revisión humana, la transferencia por red y la exportación masiva a Excel. Los resultados pueden variar con la resolución y el equipo.

### Incidencia de conexión en el lote grande

En la [primera versión](https://github.com/MarceloTapia-04/LectorOmrCepre/commit/58c36013042f4326f676d292128a000a75fa143b), la lectura de las 2 000 hojas finalizó en 479,90 s. La API devolvió 503 al vincular la tercera. Al repetir la revisión sobre una copia temporal, Windows informó del error 10055 al abrir otra conexión a MySQL después de 1 104 aprobaciones.

La corrección reutiliza hasta ocho conexiones inactivas. Verifica su disponibilidad antes de usarlas y cierra las transacciones pendientes antes de devolverlas. La comprobación de permisos del docente se detiene al encontrar la primera asignación válida. Se repitió la revisión completa sobre la copia restaurada en 170,37 s y se verificaron las 2 000 notas. La tabla recoge la prueba independiente desde la carga del PDF.

## Reproducción y alcance

Sigue las [instrucciones de pruebas](../README.md#pruebas-y-verificación-continua) desde la raíz del proyecto. Las fichas sintéticas se generan con el formulario oficial. Para repetir la comparación visual se necesitan los cinco originales locales.

La revisión técnica documenta los casos anteriores. Quedan para la conformidad institucional el cotejo por el responsable de pruebas y la medición de los tiempos de revisión humana con docentes.
