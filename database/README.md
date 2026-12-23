# LectorOMRDemo en MySQL 8

Las versiones de escritorio y de código usan el mismo servidor MySQL local. El puerto predeterminado es 3306. Consulte la [configuración y el alta del primer administrador](../documentacion/Instalacion.md). Los datos de negocio y las imágenes de las fichas se guardan en InnoDB. Las sesiones expiran a las ocho horas y se invalidan al reiniciar el servidor.

## Instalación nueva

1. Ejecutar [EsquemaLectorOMR.sql](EsquemaLectorOMR.sql) una sola vez para crear la base inicial y los cinco tipos.
2. Seleccionar LectorOMRDemo en Workbench. Ejecutar [FlujoOMR.sql](FlujoOMR.sql) una sola vez. En una instalación que ya contiene las tablas nuevas, omitir los dos pasos.
3. Ejecutar [AreasAdmision.sql](AreasAdmision.sql) una sola vez para cargar el catálogo de carreras, recuperar los DNI registrados como código y habilitar las claves parciales. En una instalación existente con el esquema en español, iniciar por este paso.
4. Para una instalación nueva, crear la cuenta de servicio local lectoromr_app. Aplicar [PermisosFlujoOMR.sql](PermisosFlujoOMR.sql) después de incorporar las áreas. Configurar la contraseña mediante OMR_DB_PASSWORD o el archivo mysql.password de la carpeta LectorOMR en LOCALAPPDATA. La aplicación no utiliza la cuenta root.
5. La cuenta de servicio es distinta de las cuentas del sistema. Las credenciales de los usuarios se validan contra Usuario. Una instalación desde cero necesita una cuenta de administrador con la contraseña procesada por app.auth.password_hash. No guardar contraseñas en el repositorio.

## Esquema en español

En MySQL para Windows, Workbench puede mostrar las tablas en minúsculas. Los nombres de columna siguen el estilo de AlumnoId y NombreCompleto. Las consultas de FastAPI utilizan alias para conservar el formato de las respuestas de la API.

La instalación local ya se actualizó. El archivo [MigracionEspanol.sql](MigracionEspanol.sql) corresponde exclusivamente al esquema anterior de ocho tablas con prefijo omr_ y permisos locales. No se ejecuta en instalaciones nuevas ni en bases que ya tienen los nombres en español.

## Tablas

| Tabla | Finalidad | Columnas |
| --- | --- | --- |
| Usuario | Cuentas, roles, contraseñas protegidas y estado. | UsuarioId, Dni, NombreCompleto, ContrasenaHash, Rol, Activo |
| Alumno | Padrón con DNI como código, carrera y estado. | AlumnoId, Codigo, Dni, NombreCompleto, Carrera, Activo |
| CarreraAdmision | Catálogo de carreras UNU y su área de admisión. | Nombre, Facultad, CodigoTipo |
| TipoExamen | Catálogo T01 a T05 y claves de trabajo. | CodigoTipo, Nombre, ClaveRespuestas |
| ExamenRevisado | Nota vigente de cada hoja aprobada y responsable. | HojaId, AlumnoId, DocenteId, CodigoTipo, Nota, RevisadoEn |
| BorradorClave | Borradores importados, sin publicación automática. | Origen, CodigoTipo, Respuestas |
| Evaluacion | Nombre, fecha y estado de cada simulacro. | EvaluacionId, Nombre, FechaEvaluacion, Activa |
| AsignacionAlumno | Alumno, docente, carrera y tipo del simulacro. | EvaluacionId, AlumnoId, DocenteId, Carrera, CodigoTipo |
| ClaveExamen | Versión, respuestas, distribución temática, usuario y fecha de publicación. | EvaluacionId, CodigoTipo, VersionClave, Respuestas, AutorId, PublicadaEn, Temas |
| LoteExamen | Lote, docente y versión exacta utilizada. | LoteId, EvaluacionId, DocenteId, CodigoTipo, VersionClave, CreadoEn |
| HojaRespuesta | Hoja, respuestas, conteos, nota, estado y revisión. | HojaId, LoteId, Posicion, EvaluacionId, CodigoTipo, DocenteId, AlumnoId, Revision, Aprobada, Nota, NombreAlumno, DatosLectura |
| ImagenHoja | Página original digitalizada y versión corregida, en JPEG. Se guarda una página por ficha, no el contenedor PDF. | HojaId, ImagenOriginal, ImagenCorregida |
| HistorialHoja | Historial de lectura, vinculación, corrección, aprobación y reapertura. | HistorialId, HojaId, Revision, UsuarioId, NombreUsuario, RegistradoEn, Accion, Motivo, DatosRevision |

Una aprobación guarda en la misma transacción la hoja, la nota vigente y el evento. La reapertura retira la nota vigente y conserva la revisión anterior en el historial. Las fechas de los eventos están en UTC.

## Consultas en Workbench

Seleccionar el esquema y actualizar el panel Schemas. Las vistas son CuentaDocente, RespuestaHoja y ResultadoEvaluacion. Esta última contiene solo aprobaciones vigentes. La primera consulta permite comprobar los resultados sin abrir los datos binarios.

```sql
USE LectorOMRDemo;
SELECT * FROM ResultadoEvaluacion ORDER BY RevisadoEn DESC LIMIT 50;
SELECT HojaId, COUNT(*) AS preguntas FROM RespuestaHoja GROUP BY HojaId LIMIT 50;
SELECT Accion, COUNT(*) AS eventos FROM HistorialHoja GROUP BY Accion;
```

## Copia y restauración

**Propuesta pendiente de aprobación de CEPRE.** TI designaría un responsable de copias y un suplente. Hacer una copia diaria al cierre, otra antes de cada actualización y una después de cerrar cada simulacro. Guardar 30 copias diarias y 12 mensuales en almacenamiento cifrado con acceso restringido, con una segunda copia independiente fuera del servidor. Acordar con CEPRE el plazo de conservación y la pérdida máxima tolerable antes de activar la rotación. Ensayar la restauración cada mes y antes de actualizar.

### Crear y comprobar la copia

1. Confirmar servidor, puerto, nombre y espacio disponible. Registrar fecha, versión y conteos. Coordinar una pausa para cotejar el mismo estado antes y después. Evitar cambios de estructura durante el volcado.
2. Desde una carpeta protegida fuera del repositorio, usar una cuenta autorizada para leer todas las tablas y vistas. El ejemplo supone una cuenta llamada `respaldo`. El archivo incluye imágenes, datos personales y contraseñas procesadas. No enviarlo por correo ni subirlo a GitHub.

```powershell
$archivo = "OMR-$(Get-Date -Format yyyyMMdd-HHmmss).sql"
mysqldump -h 127.0.0.1 -P 3306 -u respaldo -p --single-transaction --hex-blob --no-tablespaces --set-gtid-purged=OFF --result-file=$archivo LectorOMRDemo
if ($LASTEXITCODE -ne 0 -or (Get-Item $archivo).Length -eq 0) { throw "Volcado fallido" }
Get-FileHash -Algorithm SHA256 -LiteralPath $archivo
```

3. Anotar la huella SHA-256, tamaño, hora y responsable en el registro protegido. Cotejar la huella al copiar y al restaurar. Si falla, conservar el último respaldo verificado y avisar a TI.

### Recuperar sin tocar la instalación activa

1. Preparar **otra instancia aislada** de MySQL 8 con un esquema vacío llamado igual que el original. Algunas vistas incluyen el nombre del esquema. El volcado no incluye usuarios ni permisos del servidor. Revisar las cuentas que figuran como definidoras de vistas y aprovisionarlas con TI.
2. Conectar Workbench solo a la instancia de ensayo. Comprobar el destino con `SELECT @@hostname, @@port, @@server_uuid;` y contrastarlo con el inventario. Crear allí la base con `CREATE DATABASE LectorOMRDemo CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;`. En **Data Import → Import from Self-Contained File**, seleccionar el archivo y la base vacía, importar estructura y datos y comprobar que el registro termina sin errores. Omitir los scripts iniciales.
3. Recrear la cuenta local de servicio y aplicar [sus permisos](PermisosFlujoOMR.sql). Comparar en origen y copia los conteos y la misma muestra de hojas. Sustituir el valor de prueba por un identificador existente en la base que se valida. Conservar las salidas en un lugar restringido.

```sql
USE LectorOMRDemo;
SHOW FULL TABLES WHERE Table_type = 'VIEW';
SELECT (SELECT COUNT(*) FROM LoteExamen) AS lotes,
       (SELECT COUNT(*) FROM HojaRespuesta) AS hojas,
       (SELECT COUNT(*) FROM ImagenHoja) AS imagenes,
       (SELECT COUNT(*) FROM ResultadoEvaluacion) AS aprobadas,
       (SELECT COUNT(*) FROM CuentaDocente) AS docentes;
SET @hoja = 'identificador-de-prueba';
SELECT SHA2(ImagenOriginal,256), SHA2(ImagenCorregida,256) FROM ImagenHoja WHERE HojaId=@hoja;
SELECT * FROM RespuestaHoja WHERE HojaId=@hoja;
SELECT Revision, Accion, Motivo, DatosRevision FROM HistorialHoja WHERE HojaId=@hoja ORDER BY Revision;
SELECT VersionClave, Nota FROM ResultadoEvaluacion WHERE HojaId=@hoja;
```

4. Iniciar una instancia de la aplicación de práctica contra esa copia. Entrar de nuevo, abrir el lote, comparar las dos imágenes, las 140 respuestas por número, los eventos y la clave de la versión usada. Comparar el resultado aprobado con ambos Excel. Las vistas esperadas son CuentaDocente, RespuestaHoja y ResultadoEvaluacion.
5. Registrar duración, diferencias, responsable y decisión. Si falla un cotejo, detener la recuperación y repetir con una copia válida. Para volver al servicio seguir el [procedimiento de actualización y retorno](../documentacion/Instalacion.md#actualizar-y-volver-atrás). Retirar las copias temporales de acuerdo con la política aprobada.
