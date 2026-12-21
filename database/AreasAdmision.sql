-- Ejecutar una vez después de EsquemaLectorOMR.sql y FlujoOMR.sql.
USE LectorOMRDemo;
SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;

CREATE TABLE CarreraAdmision (
    Nombre VARCHAR(120) NOT NULL PRIMARY KEY,
    Facultad VARCHAR(120) NOT NULL,
    CodigoTipo CHAR(3) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    CONSTRAINT FkCarreraArea FOREIGN KEY (CodigoTipo) REFERENCES TipoExamen (CodigoTipo)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

ALTER TABLE Alumno ADD COLUMN Carrera VARCHAR(120) NULL,
    ADD CONSTRAINT FkAlumnoCarrera FOREIGN KEY (Carrera) REFERENCES CarreraAdmision (Nombre);

ALTER TABLE TipoExamen DROP CHECK CkTipoExamenClave,
    ADD CONSTRAINT CkTipoExamenClave CHECK (
        ClaveRespuestas IS NULL OR REGEXP_LIKE(ClaveRespuestas, '^([A-E-]{0,139}[A-E])?$', 'c')
    );

ALTER TABLE ClaveExamen DROP CHECK claveexamen_chk_1,
    MODIFY Respuestas VARCHAR(140) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    ADD CONSTRAINT CkClaveExamenRespuestas CHECK (
        VersionClave > 0 AND REGEXP_LIKE(Respuestas, '^[A-E-]{0,139}[A-E]$', 'c')
    );

SET @omr_safe_updates = @@SESSION.sql_safe_updates;
SET SESSION sql_safe_updates = 0;
START TRANSACTION;

INSERT INTO CarreraAdmision (Nombre, Facultad, CodigoTipo) VALUES
    ('Agronomía', 'Ciencias Agropecuarias', 'T01'),
    ('Ingeniería Agroindustrial', 'Ciencias Agropecuarias', 'T01'),
    ('Ingeniería Forestal', 'Ciencias Forestales y Ambientales', 'T01'),
    ('Ingeniería Ambiental', 'Ciencias Forestales y Ambientales', 'T01'),
    ('Enfermería', 'Ciencias de la Salud', 'T02'),
    ('Psicología', 'Ciencias de la Salud', 'T02'),
    ('Medicina Humana', 'Medicina Humana', 'T02'),
    ('Administración', 'Ciencias Económicas, Administrativas y Contables', 'T03'),
    ('Contabilidad', 'Ciencias Económicas, Administrativas y Contables', 'T03'),
    ('Economía y Negocios Internacionales', 'Ciencias Económicas, Administrativas y Contables', 'T03'),
    ('Ingeniería de Sistemas', 'Ingeniería de Sistemas e Ingeniería Civil', 'T04'),
    ('Ingeniería Civil', 'Ingeniería de Sistemas e Ingeniería Civil', 'T04'),
    ('Derecho', 'Derecho y Ciencias Políticas', 'T05'),
    ('Educación Inicial', 'Educación y Ciencias Sociales', 'T05'),
    ('Educación Primaria', 'Educación y Ciencias Sociales', 'T05'),
    ('Educación Secundaria – Idioma Inglés', 'Educación y Ciencias Sociales', 'T05'),
    ('Educación Secundaria – Lengua y Literatura', 'Educación y Ciencias Sociales', 'T05'),
    ('Educación Secundaria – Matemática, Física e Informática', 'Educación y Ciencias Sociales', 'T05'),
    ('Educación Secundaria – Ciencias Naturales y Medio Ambiente', 'Educación y Ciencias Sociales', 'T05'),
    ('Educación Secundaria – Ciencias Sociales y Educación Intercultural', 'Educación y Ciencias Sociales', 'T05'),
    ('Ciencias de la Comunicación', 'Educación y Ciencias Sociales', 'T05');

-- Recupera el DNI cuando sólo se había registrado como código y es inequívoco.
UPDATE Alumno a
LEFT JOIN Alumno titular ON titular.Dni=CONVERT(a.Codigo USING ascii)
SET a.Dni=a.Codigo
WHERE a.AlumnoId > 0 AND a.Dni IS NULL AND titular.AlumnoId IS NULL
  AND REGEXP_LIKE(a.Codigo, '^[0-9]{8}$', 'c');

UPDATE Alumno a
LEFT JOIN Alumno titular ON titular.Codigo=CONVERT(a.Dni USING utf8mb4)
SET a.Codigo=a.Dni
WHERE a.AlumnoId > 0 AND a.Dni IS NOT NULL AND (titular.AlumnoId IS NULL OR titular.AlumnoId=a.AlumnoId);

-- Recupera carreras de asignaciones previas cuando todas apuntan a la misma carrera del catálogo.
UPDATE Alumno a
JOIN (
    SELECT h.AlumnoId, MIN(c.Nombre) AS Carrera
    FROM AsignacionAlumno h LEFT JOIN CarreraAdmision c ON c.Nombre=h.Carrera
    GROUP BY h.AlumnoId
    HAVING COUNT(*)=COUNT(c.Nombre) AND COUNT(DISTINCT c.Nombre)=1
) conocida ON conocida.AlumnoId=a.AlumnoId
SET a.Carrera=conocida.Carrera
WHERE a.AlumnoId > 0 AND a.Carrera IS NULL;

-- Esta denominación histórica identifica la clave de Ingeniería.
SET @omr_ingenieria_t01 = EXISTS (
    SELECT 1 FROM TipoExamen WHERE CodigoTipo='T01' AND Nombre='Ing. Sistemas e Ing. Civil'
);

INSERT INTO BorradorClave (Origen, CodigoTipo, Respuestas)
WITH RECURSIVE preguntas AS (
    SELECT 1 AS n
    UNION ALL SELECT n+1 FROM preguntas WHERE n<140
)
SELECT 'Clave anterior de T04', 'T04', JSON_OBJECTAGG(p.n, SUBSTRING(t.ClaveRespuestas,p.n,1))
FROM TipoExamen t JOIN preguntas p ON p.n<=CHAR_LENGTH(t.ClaveRespuestas)
WHERE t.CodigoTipo='T04' AND @omr_ingenieria_t01
HAVING COUNT(*)>0;

UPDATE TipoExamen destino JOIN TipoExamen legado ON legado.CodigoTipo='T01'
SET destino.ClaveRespuestas=legado.ClaveRespuestas
WHERE destino.CodigoTipo='T04' AND @omr_ingenieria_t01;

UPDATE BorradorClave SET CodigoTipo='T04'
WHERE CodigoTipo='T01' AND @omr_ingenieria_t01;

-- Conserva la versión publicada y sólo cambia de área si el simulacro
-- aún no tiene asignaciones ni lotes de Ingeniería y T04 está disponible.
UPDATE ClaveExamen p
LEFT JOIN ClaveExamen ocupada ON ocupada.EvaluacionId=p.EvaluacionId AND ocupada.CodigoTipo='T04'
LEFT JOIN LoteExamen l ON l.EvaluacionId=p.EvaluacionId AND l.CodigoTipo IN ('T01','T04')
LEFT JOIN AsignacionAlumno a ON a.EvaluacionId=p.EvaluacionId AND a.CodigoTipo IN ('T01','T04')
SET p.CodigoTipo='T04'
WHERE p.CodigoTipo='T01' AND @omr_ingenieria_t01
  AND ocupada.EvaluacionId IS NULL AND l.LoteId IS NULL AND a.AlumnoId IS NULL;

UPDATE TipoExamen
SET Nombre=CASE CodigoTipo
    WHEN 'T01' THEN 'Área 1 · Ciencias Agrarias y del Ambiente'
    WHEN 'T02' THEN 'Área 2 · Ciencias de la Salud'
    WHEN 'T03' THEN 'Área 3 · Negocios'
    WHEN 'T04' THEN 'Área 4 · Ingeniería'
    WHEN 'T05' THEN 'Área 5 · Ciencias Sociales'
END,
ClaveRespuestas=CASE WHEN CodigoTipo='T01' AND @omr_ingenieria_t01 THEN NULL ELSE ClaveRespuestas END
WHERE CodigoTipo IN ('T01','T02','T03','T04','T05');

COMMIT;
SET SESSION sql_safe_updates = @omr_safe_updates;
