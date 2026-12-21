-- Permisos de ejecución para la cuenta local de la aplicación.
GRANT SELECT ON LectorOMRDemo.Usuario TO 'lectoromr_app'@'localhost';
GRANT SELECT, INSERT (Activo,Codigo,Dni,NombreCompleto,Carrera), UPDATE (Activo,Codigo,Dni,NombreCompleto,Carrera) ON LectorOMRDemo.Alumno TO 'lectoromr_app'@'localhost';
GRANT SELECT ON LectorOMRDemo.CarreraAdmision TO 'lectoromr_app'@'localhost';
GRANT SELECT, INSERT (Activo,ContrasenaHash,Dni,NombreCompleto,Rol), UPDATE (Activo,ContrasenaHash,Dni,NombreCompleto) ON LectorOMRDemo.CuentaDocente TO 'lectoromr_app'@'localhost';
GRANT SELECT, UPDATE (ClaveRespuestas,Nombre) ON LectorOMRDemo.TipoExamen TO 'lectoromr_app'@'localhost';
GRANT SELECT, INSERT, UPDATE (Activa) ON LectorOMRDemo.Evaluacion TO 'lectoromr_app'@'localhost';
GRANT SELECT, INSERT ON LectorOMRDemo.ClaveExamen TO 'lectoromr_app'@'localhost';
GRANT SELECT, INSERT, DELETE ON LectorOMRDemo.AsignacionAlumno TO 'lectoromr_app'@'localhost';
GRANT SELECT, INSERT ON LectorOMRDemo.LoteExamen TO 'lectoromr_app'@'localhost';
GRANT SELECT, INSERT, UPDATE (LoteId, Posicion, AlumnoId, Aprobada, Nota, NombreAlumno, DatosLectura, Revision) ON LectorOMRDemo.HojaRespuesta TO 'lectoromr_app'@'localhost';
GRANT SELECT, INSERT ON LectorOMRDemo.HistorialHoja TO 'lectoromr_app'@'localhost';
GRANT SELECT, INSERT ON LectorOMRDemo.ImagenHoja TO 'lectoromr_app'@'localhost';
GRANT SELECT ON LectorOMRDemo.BorradorClave TO 'lectoromr_app'@'localhost';
GRANT SELECT, INSERT, DELETE ON LectorOMRDemo.ExamenRevisado TO 'lectoromr_app'@'localhost';
GRANT SELECT ON LectorOMRDemo.RespuestaHoja TO 'lectoromr_app'@'localhost';
GRANT SELECT ON LectorOMRDemo.ResultadoEvaluacion TO 'lectoromr_app'@'localhost';
