# LectorOMRDemo en MySQL 8

Las versiones de escritorio y de código usan el mismo servidor MySQL local en el puerto 3306. Los datos de negocio y las imágenes de las fichas se guardan en InnoDB. Las sesiones expiran a las ocho horas y se invalidan al reiniciar el servidor.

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

Con una cuenta de respaldo autorizada, guardar el esquema completo, incluidas imágenes y vistas. Proteger el archivo porque contiene información personal y hashes de credenciales.

```powershell
mysqldump -u root -p --single-transaction --hex-blob --no-tablespaces --set-gtid-purged=OFF --result-file=RespaldoOMR.sql LectorOMRDemo
```

Restaurar primero en un servidor aislado. Recrear la cuenta de servicio y verificar sus permisos. Comprobar los totales, una imagen original y otra corregida, las 140 respuestas, la versión de clave y la nota del Excel. El volcado del esquema no incluye las cuentas de acceso de MySQL.
