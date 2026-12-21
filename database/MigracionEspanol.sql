-- Solo para el esquema anterior con ocho tablas omr_. Ejecutar una vez con el servidor de la aplicación detenido.
USE LectorOMRDemo;
ALTER TABLE omr_evaluation DROP CHECK omr_evaluation_chk_1;
ALTER TABLE omr_evaluation
  RENAME COLUMN id TO EvaluacionId,
  RENAME COLUMN title TO Nombre,
  RENAME COLUMN exam_date TO FechaEvaluacion,
  RENAME COLUMN active TO Activa,
  RENAME INDEX title TO Nombre;
ALTER TABLE omr_key DROP CHECK omr_key_chk_1, DROP CHECK omr_key_chk_2;
ALTER TABLE omr_key
  RENAME COLUMN evaluation TO EvaluacionId,
  RENAME COLUMN kind TO CodigoTipo,
  RENAME COLUMN version TO VersionClave,
  RENAME COLUMN answers TO Respuestas,
  RENAME COLUMN author TO AutorId,
  RENAME COLUMN published TO PublicadaEn,
  RENAME COLUMN topics TO Temas,
  RENAME INDEX author TO AutorId,
  RENAME INDEX kind TO CodigoTipo;
ALTER TABLE omr_assignment DROP CHECK omr_assignment_chk_1;
ALTER TABLE omr_assignment
  RENAME COLUMN evaluation TO EvaluacionId,
  RENAME COLUMN student TO AlumnoId,
  RENAME COLUMN teacher TO DocenteId,
  RENAME COLUMN career TO Carrera,
  RENAME COLUMN kind TO CodigoTipo,
  RENAME INDEX evaluation TO EvaluacionId,
  RENAME INDEX ix_teacher_scope TO IxAsignacionDocente,
  RENAME INDEX kind TO CodigoTipo,
  RENAME INDEX student TO AlumnoId;
ALTER TABLE omr_batch
  RENAME COLUMN id TO LoteId,
  RENAME COLUMN evaluation TO EvaluacionId,
  RENAME COLUMN teacher TO DocenteId,
  RENAME COLUMN kind TO CodigoTipo,
  RENAME COLUMN version TO VersionClave,
  RENAME COLUMN created TO CreadoEn,
  RENAME INDEX evaluation TO EvaluacionId,
  RENAME INDEX id TO LoteId,
  RENAME INDEX ix_batches TO IxLoteDocente;
ALTER TABLE omr_sheet DROP CHECK omr_sheet_chk_1, DROP CHECK omr_sheet_chk_2, DROP CHECK omr_sheet_chk_3;
ALTER TABLE omr_sheet
  RENAME COLUMN id TO HojaId,
  RENAME COLUMN batch TO LoteId,
  RENAME COLUMN position_no TO Posicion,
  RENAME COLUMN evaluation TO EvaluacionId,
  RENAME COLUMN kind TO CodigoTipo,
  RENAME COLUMN teacher TO DocenteId,
  RENAME COLUMN student TO AlumnoId,
  RENAME COLUMN revision TO Revision,
  RENAME COLUMN approved TO Aprobada,
  RENAME COLUMN score TO Nota,
  RENAME COLUMN student_name TO NombreAlumno,
  RENAME COLUMN payload TO DatosLectura,
  RENAME INDEX batch TO LoteId,
  RENAME INDEX batch_2 TO IxHojaLoteDocente,
  RENAME INDEX evaluation TO EvaluacionId,
  RENAME INDEX evaluation_2 TO IxHojaAsignacion,
  RENAME INDEX id TO HojaId;
ALTER TABLE omr_image DROP CHECK omr_image_chk_1;
ALTER TABLE omr_image
  RENAME COLUMN sheet TO HojaId,
  RENAME COLUMN original_jpeg TO ImagenOriginal,
  RENAME COLUMN corrected_jpeg TO ImagenCorregida;
ALTER TABLE omr_event
  RENAME COLUMN id TO HistorialId,
  RENAME COLUMN sheet TO HojaId,
  RENAME COLUMN revision TO Revision,
  RENAME COLUMN actor TO UsuarioId,
  RENAME COLUMN actor_name TO NombreUsuario,
  RENAME COLUMN logged TO RegistradoEn,
  RENAME COLUMN operation TO Accion,
  RENAME COLUMN reason TO Motivo,
  RENAME COLUMN snapshot TO DatosRevision,
  RENAME INDEX actor TO UsuarioId,
  RENAME INDEX sheet TO HojaId;
ALTER TABLE omr_draft
  RENAME COLUMN origin TO Origen,
  RENAME COLUMN kind TO CodigoTipo,
  RENAME COLUMN answers TO Respuestas,
  RENAME INDEX kind TO CodigoTipo;
RENAME TABLE omr_evaluation TO Evaluacion,
  omr_key TO ClaveExamen,
  omr_assignment TO AsignacionAlumno,
  omr_batch TO LoteExamen,
  omr_sheet TO HojaRespuesta,
  omr_image TO ImagenHoja,
  omr_event TO HistorialHoja,
  omr_draft TO BorradorClave;
ALTER TABLE Evaluacion ADD CHECK (Activa IN (0,1) AND CHAR_LENGTH(TRIM(Nombre)) > 0);
ALTER TABLE ClaveExamen ADD CHECK (VersionClave > 0 AND REGEXP_LIKE(Respuestas,'^[A-E]{140}$')), ADD CHECK (JSON_TYPE(Temas)='OBJECT');
ALTER TABLE AsignacionAlumno ADD CHECK (CHAR_LENGTH(TRIM(Carrera))>0);
ALTER TABLE HojaRespuesta ADD CHECK (Aprobada IN (0,1) AND (Aprobada=0 OR AlumnoId IS NOT NULL)), ADD CHECK (Posicion>0 AND Revision>0), ADD CHECK (JSON_LENGTH(DatosLectura,'$.answers')=140);
ALTER TABLE ImagenHoja ADD CHECK (OCTET_LENGTH(ImagenOriginal)>0 AND OCTET_LENGTH(ImagenCorregida)>0);
CREATE OR REPLACE SQL SECURITY INVOKER VIEW RespuestaHoja AS
 SELECT s.HojaId AS HojaId, a.Pregunta, a.Respuesta, a.Estado, a.Confianza
 FROM HojaRespuesta s JOIN JSON_TABLE(s.DatosLectura,'$.answers[*]' COLUMNS(
 Pregunta INT PATH '$.question', Respuesta VARCHAR(10) PATH '$.answer',
 Estado VARCHAR(16) PATH '$.state', Confianza DECIMAL(5,4) PATH '$.confidence'
 )) AS a ON TRUE;

CREATE OR REPLACE SQL SECURITY INVOKER VIEW ResultadoEvaluacion AS
 SELECT e.EvaluacionId AS EvaluacionId,e.Nombre AS Evaluacion,e.FechaEvaluacion AS Fecha,
 b.LoteId AS LoteId,b.VersionClave AS VersionClave,r.HojaId,r.AlumnoId,s.NombreAlumno AS Alumno,
 r.DocenteId,r.CodigoTipo,r.Nota,r.RevisadoEn
 FROM ExamenRevisado r JOIN HojaRespuesta s ON s.HojaId=r.HojaId
 JOIN LoteExamen b ON b.LoteId=s.LoteId JOIN Evaluacion e ON e.EvaluacionId=b.EvaluacionId
 WHERE s.Aprobada=1;

REVOKE SELECT, INSERT, UPDATE (active) ON LectorOMRDemo.omr_evaluation FROM 'lectoromr_app'@'localhost';
REVOKE SELECT, INSERT ON LectorOMRDemo.omr_key FROM 'lectoromr_app'@'localhost';
REVOKE SELECT, INSERT, DELETE ON LectorOMRDemo.omr_assignment FROM 'lectoromr_app'@'localhost';
REVOKE SELECT, INSERT ON LectorOMRDemo.omr_batch FROM 'lectoromr_app'@'localhost';
REVOKE SELECT, INSERT, UPDATE (batch, position_no, student, approved, score, student_name, payload, revision) ON LectorOMRDemo.omr_sheet FROM 'lectoromr_app'@'localhost';
REVOKE SELECT, INSERT ON LectorOMRDemo.omr_event FROM 'lectoromr_app'@'localhost';
REVOKE SELECT, INSERT ON LectorOMRDemo.omr_image FROM 'lectoromr_app'@'localhost';
REVOKE SELECT ON LectorOMRDemo.omr_draft FROM 'lectoromr_app'@'localhost';
-- Permisos de ejecución para la cuenta local de la aplicación.
GRANT SELECT ON LectorOMRDemo.Usuario TO 'lectoromr_app'@'localhost';
GRANT SELECT, INSERT (Activo,Codigo,Dni,NombreCompleto), UPDATE (Activo,Codigo,Dni,NombreCompleto) ON LectorOMRDemo.Alumno TO 'lectoromr_app'@'localhost';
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
