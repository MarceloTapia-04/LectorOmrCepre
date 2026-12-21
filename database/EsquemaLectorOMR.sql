-- Esquema inicial. A continuación ejecutar FlujoOMR.sql en la misma base.
-- MySQL 8.0.16 o posterior. Ejecutar una sola vez en una base nueva.
SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;
SET SESSION time_zone = '+00:00';

CREATE DATABASE IF NOT EXISTS LectorOMRDemo
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_0900_ai_ci;
USE LectorOMRDemo;

CREATE TABLE Usuario (
    UsuarioId BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    Dni CHAR(8) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    NombreCompleto VARCHAR(160) NOT NULL,
    ContrasenaHash VARCHAR(255) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    Rol ENUM('Administrador', 'Docente') NOT NULL,
    Activo BOOLEAN NOT NULL DEFAULT TRUE,
    PRIMARY KEY (UsuarioId),
    UNIQUE KEY UqUsuarioDni (Dni),
    CONSTRAINT CkUsuarioDni CHECK (REGEXP_LIKE(Dni, '^[0-9]{8}$', 'c')),
    CONSTRAINT CkUsuarioNombre CHECK (CHAR_LENGTH(TRIM(NombreCompleto)) > 0),
    CONSTRAINT CkUsuarioHash CHECK (CHAR_LENGTH(TRIM(ContrasenaHash)) > 0),
    CONSTRAINT CkUsuarioActivo CHECK (Activo IN (0, 1))
) ENGINE = InnoDB;

CREATE VIEW CuentaDocente AS
SELECT UsuarioId, Dni, NombreCompleto, ContrasenaHash, Rol, Activo
FROM Usuario WHERE Rol='Docente' WITH CHECK OPTION;

CREATE TABLE TipoExamen (
    CodigoTipo CHAR(3) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    Nombre VARCHAR(120) NOT NULL,
    -- La posición de cada letra corresponde al número de pregunta.
    ClaveRespuestas VARCHAR(140) CHARACTER SET ascii COLLATE ascii_bin NULL,
    PRIMARY KEY (CodigoTipo),
    CONSTRAINT CkTipoExamenCodigo CHECK (CodigoTipo IN ('T01', 'T02', 'T03', 'T04', 'T05')),
    CONSTRAINT CkTipoExamenNombre CHECK (CHAR_LENGTH(TRIM(Nombre)) > 0),
    CONSTRAINT CkTipoExamenClave CHECK (
        ClaveRespuestas IS NULL OR REGEXP_LIKE(ClaveRespuestas, '^[A-E]{140}$', 'c')
    )
) ENGINE = InnoDB;

CREATE TABLE Alumno (
    AlumnoId BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    Activo BOOLEAN NOT NULL DEFAULT TRUE,
    Codigo VARCHAR(30) NULL,
    Dni CHAR(8) CHARACTER SET ascii COLLATE ascii_bin NULL,
    NombreCompleto VARCHAR(160) NOT NULL,
    PRIMARY KEY (AlumnoId),
    UNIQUE KEY UqAlumnoCodigo (Codigo),
    UNIQUE KEY UqAlumnoDni (Dni),
    CONSTRAINT CkAlumnoIdentificacion CHECK (
        (Codigo IS NOT NULL OR Dni IS NOT NULL)
        AND (Codigo IS NULL OR CHAR_LENGTH(TRIM(Codigo)) > 0)
        AND (Dni IS NULL OR REGEXP_LIKE(Dni, '^[0-9]{8}$', 'c'))
    ),
    CONSTRAINT CkAlumnoNombre CHECK (CHAR_LENGTH(TRIM(NombreCompleto)) > 0)
) ENGINE = InnoDB;

CREATE TABLE ExamenRevisado (
    -- Identificador que el lector asigna a cada hoja al cargarla.
    HojaId CHAR(32) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    AlumnoId BIGINT UNSIGNED NOT NULL,
    DocenteId BIGINT UNSIGNED NOT NULL,
    CodigoTipo CHAR(3) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    Nota DECIMAL(7,4) NOT NULL,
    RevisadoEn DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (HojaId),
    KEY IxExamenAlumnoFecha (AlumnoId, RevisadoEn),
    KEY IxExamenDocenteFecha (DocenteId, RevisadoEn),
    CONSTRAINT FkExamenAlumno FOREIGN KEY (AlumnoId) REFERENCES Alumno (AlumnoId),
    CONSTRAINT FkExamenDocente FOREIGN KEY (DocenteId) REFERENCES Usuario (UsuarioId),
    CONSTRAINT FkExamenTipo FOREIGN KEY (CodigoTipo) REFERENCES TipoExamen (CodigoTipo),
    CONSTRAINT CkExamenHojaId CHECK (REGEXP_LIKE(HojaId, '^[0-9a-f]{32}$', 'c'))
) ENGINE = InnoDB;

-- Nombres provisionales hasta confirmar cómo denomina CEPRE-UNU cada tipo.
INSERT INTO TipoExamen (CodigoTipo, Nombre) VALUES
    ('T01', 'Tipo 1'),
    ('T02', 'Tipo 2'),
    ('T03', 'Tipo 3'),
    ('T04', 'Tipo 4'),
    ('T05', 'Tipo 5');
