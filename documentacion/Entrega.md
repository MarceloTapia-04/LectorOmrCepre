# LectorOMR CEPRE UNU · Preparación de la entrega

**Corte técnico del 23 de diciembre de 2026.** El plan de trabajo corregido programa las pruebas del 4 al 15 de enero de 2027 y el despliegue del 18 al 22 de enero de 2027. Ambas fases siguen abiertas. Las verificaciones anticipadas en un entorno de práctica permiten preparar las sesiones con CEPRE.

## Documentos para cada responsable

| Responsable | Material de trabajo |
| --- | --- |
| Responsable de pruebas | [Informe y evidencias de la fase 4](Pruebas.md) y [protocolo de simulacro y medición humana](Simulacro-y-acta.docx) en la primera página. |
| Administrador y docente | [Manuales ilustrados](../Manual%20de%20Usuario%20-%20Lector%20OMR%20CEPRE%20UNU.docx). Administración ocupa las páginas 1 a 3 y el recorrido docente empieza en la página 4. |
| Facilitador | [Demostración de inicio a fin](demostracion/Guia.md), [ficha de práctica](demostracion/Ficha-demo.pdf) y ejemplos de Excel. |
| TI | [Instalación, configuración, actualización y retorno](Instalacion.md) y [respaldo y restauración](../database/README.md#copia-y-restauración). |
| Área usuaria | Lista y matriz de esta página. La segunda página del [formato editable](Simulacro-y-acta.docx) contiene el acta, las observaciones, los compromisos y las firmas. |

## Matriz de trazabilidad

Cada fila relaciona el apartado del plan con la actividad, su comprobación y el estado al corte. Las evidencias de prueba son sintéticas. Los registros institucionales se conservan fuera del repositorio.

| Plan y actividad | Implementación y comprobación | Evidencia o documento que se debe completar | Estado |
| --- | --- | --- | --- |
| 4.4 · Lectura y tipos | Procesar PDF, JPG y PNG para T01 a T05. Cotejar marcas, blancos, dobles y relectura de tenues. | [15 lecturas controladas](Pruebas.md#lectura-de-fichas) y [prueba](../tests/test_reading.py). | Completada con evidencia |
| 4.4 · Calificación | Claves parciales, marcas inciertas y 99,70 en interfaz, base y dos exportaciones. | [Verificación actual](Pruebas.md#verificación-actual) y [resultado](capturas/resultado.png). | Completada con evidencia |
| 4.4 · Padrón y asignaciones | Probar registro definitivo, baja, reactivación, envío rechazado sin cambios parciales y filtros. | [Padrón](../tests/test_roster.py) y [asignación](capturas/asignacion.png). | Completada con evidencia |
| 4.4 · Permisos e integridad | Acceso por docente, aprobación simultánea, revisiones y clave histórica. | [Flujo de revisión](../tests/test_workflow.py). | Completada con evidencia |
| 4.4 · Continuidad | Interrumpir conexiones, reiniciar el servicio y restaurar en otra base. Cotejar imágenes, eventos, respuestas y notas. | [Conexiones](../tests/test_connections.py) y [restauración](../tests/test_recovery.py). | Completada con evidencia |
| 4.4 · Capacidad | Medir 100, 500 y 2 000 hojas y comprobar las 2 600 notas. | [Medición anterior por lote](Pruebas.md#carga-y-revisión), con revisión automática. | Completada con evidencia |
| 4.4 · Correcciones y repetición | Repetir casos afectados en escritorio, a 390 px y en Windows con ejecutable. | [Pruebas de navegador](../tests/browser_roster.py) e [incidencias](Pruebas.md#incidencias-corregidas-y-límites). | Completada con evidencia |
| 4.4 · Tiempo humano | Cronometrar el trabajo de docentes por lote, anotando pausas y diferencias. | [Protocolo, página 1](Simulacro-y-acta.docx). | Pendiente de ejecución |
| 4.4 · Aceptación de pruebas | Cotejar originales y claves independientes, revisar diferencias y confirmar que no persisten defectos críticos. | Informe revisado por el responsable de pruebas y registro de observaciones. | Pendiente de validación del usuario responsable |
| 4.5 · Paquete local | Probar el inicio, MySQL aislado y las descargas con el ejecutable. Revisar manuales y guías. | [Huella y alcance](Pruebas.md#verificación-actual), manuales y [demostración](demostracion/Guia.md). | Completada con evidencia |
| 4.5 · Instalación definitiva | Instalar la versión acordada, conectar MySQL y probar los puestos autorizados. | [Guía de instalación](Instalacion.md) y registro por estación. | Pendiente de ejecución |
| 4.5 · Datos de operación | Recibir y cotejar el padrón completo, docentes, carreras, áreas, asignaciones y claves de CEPRE. | Relación validada por CEPRE, sin publicar DNI. | Pendiente de validación del usuario responsable |
| 4.5 · Carga inicial | Importar el padrón autorizado y comprobar totales por área frente al origen. | Resumen de altas, bajas, pendientes y asignaciones por docente. | Pendiente de ejecución |
| 4.5 · Política de copias | Acordar frecuencia, ubicación, conservación y responsables. | [Propuesta de TI](../database/README.md#copia-y-restauración). | Pendiente de validación del usuario responsable |
| 4.5 · Recuperación operativa | Programar las copias y ensayar la restauración y el retorno en la infraestructura de destino. | Registro de fechas, huellas, tiempos y cotejos. | Pendiente de ejecución |
| 4.5 · Capacitación y simulacro | Realizar las tareas por rol con acompañamiento y repetirlas de forma autónoma. | Registro de asistencia, tiempos y observaciones. | Pendiente de ejecución |
| 4.5 · Recepción | Revisar compromisos y registrar la decisión del área usuaria. | [Acta, página 2](Simulacro-y-acta.docx). | Pendiente de validación del usuario responsable |

## Lista de verificación para el despliegue y la entrega

Complete una copia interna con fecha, versión, responsable y referencia de evidencia por punto. Marque solo lo observado en el entorno definitivo.

- [ ] **TI** registra la revisión de [master](https://github.com/MarceloTapia-04/LectorOmrCepre), el [resultado de GitHub Actions](https://github.com/MarceloTapia-04/LectorOmrCepre/actions), la huella del binario, el espacio disponible y la versión anterior recuperable.
- [ ] **TI** comprueba arranque, usuarios, permisos, tres vistas, persistencia de los JPEG en MySQL, cierre de sesión y recuperación tras reiniciar.
- [ ] **TI** comprueba cada estación. Registra equipo, navegador, rol, fecha, acceso, carga, consulta, descarga e incidente. Repite los fallos después de corregirlos.
- [ ] **CEPRE** valida previamente los ocho dígitos de cada DNI, nombres y carrera elegida. Verifica el catálogo de 21 opciones distribuidas en 4, 3, 3, 2 y 9 carreras para T01 a T05. Esas cantidades corresponden al catálogo, no a los estudiantes.
- [ ] **Administrador** revisa el padrón completo antes de confirmar. Detiene el proceso si aparecen bajas inesperadas o carreras distintas. Tras guardar coteja totales por área, pendientes, asignaciones por docente y versiones publicadas.
- [ ] **TI** registra la aprobación de la política de copias, la primera copia, la restauración comprobada y el responsable de incidencias.
- [ ] **Facilitador** presenta la demostración con datos ficticios en una base separada. El administrador repite la importación, asignación, publicación y consolidado. El docente repite la carga, revisión de una marca dudosa, vinculación, aprobación, recuperación y exportación.
- [ ] **Observador** mide por separado carga y revisión humana para cada tamaño de lote. Anota hojas revisadas y pendientes, resultado esperado, diferencia, impacto, responsable y fecha de la nueva prueba.
- [ ] **Área usuaria** recibe versión, manuales, procedimiento de respaldo y canal de soporte. Revisa las incidencias y registra su decisión en el acta. Archiva las evidencias identificables en la ubicación interna autorizada.

**Cierre de 4.4.** Requiere el cotejo de referencia por el responsable, la medición humana y la resolución y nueva prueba de incidencias críticas. **Cierre de 4.5.** Requiere la instalación comprobada, los datos validados, la capacitación, el simulacro, la recuperación operativa y la decisión documentada de CEPRE. Una prueba automática aprobada no acredita conformidad institucional.
