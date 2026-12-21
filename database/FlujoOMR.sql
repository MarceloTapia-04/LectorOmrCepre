-- Ejecutar una vez dentro de LectorOMRDemo después del esquema inicial.
-- Todas las fechas y horas de auditoría se registran en UTC.
SET NAMES utf8mb4;
CREATE TABLE Evaluacion (
 EvaluacionId CHAR(32) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
 Nombre VARCHAR(120) NOT NULL,
 FechaEvaluacion DATE NOT NULL,
 Activa BOOLEAN NOT NULL DEFAULT TRUE,
 UNIQUE(Nombre,FechaEvaluacion),
 CHECK (Activa IN (0,1) AND CHAR_LENGTH(TRIM(Nombre)) > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE ClaveExamen (
 EvaluacionId CHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 CodigoTipo CHAR(3) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 VersionClave INT UNSIGNED NOT NULL,
 Respuestas CHAR(140) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 AutorId BIGINT UNSIGNED NOT NULL,
 PublicadaEn DATETIME(6) NOT NULL,
 Temas JSON NOT NULL,
 PRIMARY KEY(EvaluacionId,CodigoTipo,VersionClave),
 FOREIGN KEY(EvaluacionId) REFERENCES Evaluacion(EvaluacionId),
 FOREIGN KEY(CodigoTipo) REFERENCES TipoExamen(CodigoTipo),
 FOREIGN KEY(AutorId) REFERENCES Usuario(UsuarioId),
 CHECK (VersionClave > 0 AND REGEXP_LIKE(Respuestas,'^[A-E]{140}$')),
 CHECK (JSON_TYPE(Temas)='OBJECT')
) ENGINE=InnoDB;

CREATE TABLE AsignacionAlumno (
 EvaluacionId CHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 AlumnoId BIGINT UNSIGNED NOT NULL,
 DocenteId BIGINT UNSIGNED NOT NULL,
 Carrera VARCHAR(120) NOT NULL,
 CodigoTipo CHAR(3) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 PRIMARY KEY(EvaluacionId,AlumnoId),
 UNIQUE(EvaluacionId,AlumnoId,CodigoTipo,DocenteId),
 KEY IxAsignacionDocente(DocenteId,EvaluacionId,CodigoTipo),
 FOREIGN KEY(EvaluacionId) REFERENCES Evaluacion(EvaluacionId),
 FOREIGN KEY(AlumnoId) REFERENCES Alumno(AlumnoId),
 FOREIGN KEY(DocenteId) REFERENCES Usuario(UsuarioId),
 FOREIGN KEY(CodigoTipo) REFERENCES TipoExamen(CodigoTipo),
 CHECK (CHAR_LENGTH(TRIM(Carrera))>0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE LoteExamen (
 LoteId CHAR(32) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
 EvaluacionId CHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 DocenteId BIGINT UNSIGNED NOT NULL,
 CodigoTipo CHAR(3) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 VersionClave INT UNSIGNED NOT NULL,
 CreadoEn DATETIME(6) NOT NULL,
 UNIQUE(LoteId,EvaluacionId,CodigoTipo,DocenteId),
 KEY IxLoteDocente(DocenteId,CreadoEn),
 FOREIGN KEY(DocenteId) REFERENCES Usuario(UsuarioId),
 FOREIGN KEY(EvaluacionId,CodigoTipo,VersionClave) REFERENCES ClaveExamen(EvaluacionId,CodigoTipo,VersionClave)
) ENGINE=InnoDB;

CREATE TABLE HojaRespuesta (
 HojaId CHAR(32) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
 LoteId CHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 Posicion INT UNSIGNED NOT NULL,
 EvaluacionId CHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 CodigoTipo CHAR(3) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 DocenteId BIGINT UNSIGNED NOT NULL,
 AlumnoId BIGINT UNSIGNED,
 Revision INT UNSIGNED NOT NULL,
 Aprobada BOOLEAN NOT NULL,
 Nota DECIMAL(7,4) NOT NULL,
 NombreAlumno VARCHAR(160) NOT NULL,
 DatosLectura JSON NOT NULL,
 UNIQUE(LoteId,Posicion),
 UNIQUE(EvaluacionId,CodigoTipo,AlumnoId),
 UNIQUE(HojaId,AlumnoId,DocenteId,CodigoTipo,Nota),
 FOREIGN KEY(LoteId,EvaluacionId,CodigoTipo,DocenteId) REFERENCES LoteExamen(LoteId,EvaluacionId,CodigoTipo,DocenteId),
 FOREIGN KEY(EvaluacionId,AlumnoId,CodigoTipo,DocenteId) REFERENCES AsignacionAlumno(EvaluacionId,AlumnoId,CodigoTipo,DocenteId),
 CHECK (Aprobada IN (0,1) AND (Aprobada=0 OR AlumnoId IS NOT NULL)),
 CHECK (Posicion>0 AND Revision>0),
 CHECK (JSON_LENGTH(DatosLectura,'$.answers')=140)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE ImagenHoja (
 HojaId CHAR(32) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
 ImagenOriginal LONGBLOB NOT NULL,
 ImagenCorregida LONGBLOB NOT NULL,
 FOREIGN KEY(HojaId) REFERENCES HojaRespuesta(HojaId),
 CHECK (OCTET_LENGTH(ImagenOriginal)>0 AND OCTET_LENGTH(ImagenCorregida)>0)
) ENGINE=InnoDB;

CREATE TABLE HistorialHoja (
 HistorialId CHAR(32) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
 HojaId CHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 Revision INT UNSIGNED NOT NULL,
 UsuarioId BIGINT UNSIGNED NOT NULL,
 NombreUsuario VARCHAR(160) NOT NULL,
 RegistradoEn DATETIME(6) NOT NULL,
 Accion VARCHAR(40) NOT NULL,
 Motivo VARCHAR(300) NOT NULL,
 DatosRevision JSON NOT NULL,
 UNIQUE(HojaId,Revision),
 FOREIGN KEY(HojaId) REFERENCES HojaRespuesta(HojaId),
 FOREIGN KEY(UsuarioId) REFERENCES Usuario(UsuarioId)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE BorradorClave (
 Origen VARCHAR(80) PRIMARY KEY,
 CodigoTipo CHAR(3) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 Respuestas JSON NOT NULL,
 FOREIGN KEY(CodigoTipo) REFERENCES TipoExamen(CodigoTipo)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Vincula la nota vigente al alumno, al docente y a la hoja que la originaron.
ALTER TABLE ExamenRevisado ADD CONSTRAINT fk_omr_result
 FOREIGN KEY (HojaId,AlumnoId,DocenteId,CodigoTipo,Nota)
 REFERENCES HojaRespuesta(HojaId,AlumnoId,DocenteId,CodigoTipo,Nota);

CREATE SQL SECURITY INVOKER VIEW RespuestaHoja AS
 SELECT s.HojaId AS HojaId, a.Pregunta, a.Respuesta, a.Estado, a.Confianza
 FROM HojaRespuesta s JOIN JSON_TABLE(s.DatosLectura,'$.answers[*]' COLUMNS(
 Pregunta INT PATH '$.question', Respuesta VARCHAR(10) PATH '$.answer',
 Estado VARCHAR(16) PATH '$.state', Confianza DECIMAL(5,4) PATH '$.confidence'
 )) AS a ON TRUE;

CREATE SQL SECURITY INVOKER VIEW ResultadoEvaluacion AS
 SELECT e.EvaluacionId AS EvaluacionId,e.Nombre AS Evaluacion,e.FechaEvaluacion AS Fecha,
 b.LoteId AS LoteId,b.VersionClave AS VersionClave,r.HojaId,r.AlumnoId,s.NombreAlumno AS Alumno,
 r.DocenteId,r.CodigoTipo,r.Nota,r.RevisadoEn
 FROM ExamenRevisado r JOIN HojaRespuesta s ON s.HojaId=r.HojaId
 JOIN LoteExamen b ON b.LoteId=s.LoteId JOIN Evaluacion e ON e.EvaluacionId=b.EvaluacionId
 WHERE s.Aprobada=1;
