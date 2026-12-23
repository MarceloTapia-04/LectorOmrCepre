# Lector OMR CEPRE UNU

Aplicación web para revisar simulacros del CEPRE-UNU. La ficha contiene 140 preguntas con cinco alternativas. El límite configurado es de 2 000 hojas por lote.

La [carpeta de entrega](documentacion/Entrega.md) reúne manuales, pruebas, instalación, respaldo y formatos para el simulacro y la conformidad.

## Inicio

Prepara [MySQL 8 y la cuenta de servicio](database/README.md) antes de iniciar la aplicación.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

Abre `http://127.0.0.1:8000` en el navegador.

En Windows, ejecuta `build.bat` para generar `dist/LectorOMR.exe`. El ejecutable usa el mismo servidor MySQL.

Imprima `app/static/ficha-omr.pdf` en A4 horizontal. Al escanear la hoja completa, las 140 burbujas coinciden con la cuadricula del lector.

## Flujo de evaluación

El código y el ejecutable utilizan la misma base [LectorOMRDemo en MySQL 8](database/README.md). Los lotes, las imágenes y los resultados se recuperan del servidor. El procesamiento solo usa archivos temporales durante la carga.

1. En Administración, registra docentes y estudiantes. Importa el padrón como DNI, nombre y carrera. La carrera determina el área de examen. Pulsa **Revisar cambios** y comprueba las bajas antes de **Confirmar y guardar**. En Tipos de examen guarda las respuestas disponibles de cada área.
2. En Evaluaciones, crea un simulacro y publica la clave de cada tipo que usarás. La distribución por temas es opcional. Por ejemplo, Matemática:80; Letras:60. Una publicación nueva conserva las anteriores.
3. Selecciona el docente y los estudiantes con carrera registrada. El sistema asigna a cada estudiante el área correspondiente a su carrera. Cada estudiante tiene una asignación por simulacro.
4. Con la cuenta docente, selecciona el simulacro y carga PDF o imágenes JPG/PNG. Revisa las marcas, vincula al estudiante y aprueba la hoja. Antes de releer, confirma que se sustituirán las correcciones. El historial conserva los cambios.
5. En Mis lotes, abre una revisión previa para continuar o descargar los resultados aprobados. Cada lote conserva su clave, incluso al agregar hojas. Para usar una clave nueva, crea otro lote.
6. Desde Evaluaciones, filtra los resultados y descarga el consolidado. Para cambiar una aprobación, registra un motivo de reapertura. Si eliges una versión de clave más reciente, la hoja pasa a un lote separado y requiere nueva aprobación docente. Cerrar el simulacro impide cambios hasta reactivarlo.

La revisión aprobada confirma la validación docente. No determina la admisión del estudiante.

## Revisión del padrón y de las notas

La primera carrera guardada queda fija desde el padrón, incluso antes de asignar un simulacro. **Registrar carrera** solo aparece cuando falta ese dato. Se conserva al reactivar al estudiante. Verifique el padrón de origen antes de confirmar.

En **Estudiantes → Editar padrón** pega la lista completa desde Excel o separa las columnas con punto y coma. Conserva los ceros iniciales del DNI. Los estudiantes omitidos pasarán a inactivos. La vista previa los muestra primero y también identifica las altas, los cambios y las reactivaciones. Si una fila tiene errores, corrígela antes de confirmar. Si otra persona modifica el padrón, vuelve a abrir la lista actualizada.

Con clave publicada, una respuesta correcta suma 1 punto y una incorrecta, múltiple o incierta descuenta 0,01. Una respuesta en blanco vale 0. Las preguntas sin clave se excluyen del recuento y aparecen como `SIN_CLAVE` en el detalle de Excel. Si una marca tenue aparece en blanco, contrasta la imagen original y ajusta **Oscuridad mínima de marca** antes de volver a leer. Revisa los cambios antes de aprobar.

## Demostración de cierre

La [guía de demostración](documentacion/demostracion/Guia.md) incluye una ficha sintética y el recorrido para consultar y exportar la nota.

## Pruebas y verificación continua

El [informe de la fase 4.4](documentacion/Pruebas.md) incluye los escaneos de control, los tiempos por lote, las incidencias y las comprobaciones de recuperación.

Instala MySQL 8 con `mysqld`, `mysqldump` y `mysql`. Las pruebas usan un servidor temporal en un puerto independiente con cuentas de prueba y la ficha oficial. La restauración utiliza otra base temporal. Los datos de la instalación permanecen intactos.

```powershell
python -m pip install -r requirements-dev.txt
python -m playwright install chromium
python -m pytest tests -q
python -m pytest tests/browser_roster.py -q
```

[GitHub Actions](.github/workflows/pruebas.yml) comprueba JavaScript y ejecuta las pruebas de aplicación y navegador en cada envío y en las solicitudes de integración a `master`. El informe XML queda adjunto a la ejecución. En el equipo local, comprueba que no haya pruebas omitidas por falta de herramientas de MySQL.

Para medir por separado la lectura y la revisión automática de 100, 500 y 2 000 hojas, ejecuta `python -m pytest tests/benchmark_batches.py -q -s`. Reserva varios minutos y espacio para las imágenes. Esta medición se ejecuta por separado de las comprobaciones de cada envío.
