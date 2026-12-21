# Lector OMR CEPRE UNU

Aplicación web para revisar simulacros del CEPRE-UNU. La ficha contiene 140 preguntas con cinco alternativas. El límite configurado es de 2 000 hojas por lote.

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

1. En Administración, registra docentes y estudiantes. Importa el padrón como DNI, nombre y carrera. La carrera determina el área de examen. En Tipos de examen guarda las respuestas disponibles de cada área.
2. En Evaluaciones, crea un simulacro y publica la clave de cada tipo que usarás. La distribución por temas es opcional. Por ejemplo, Matemática:80; Letras:60. Una publicación nueva conserva las anteriores.
3. Selecciona el docente y los estudiantes con carrera registrada. El sistema asigna a cada estudiante el área correspondiente a su carrera. Cada estudiante tiene una asignación por simulacro.
4. Con la cuenta docente, selecciona el simulacro y carga PDF o imágenes JPG/PNG. Revisa las marcas, vincula al estudiante y aprueba la hoja. Antes de releer, confirma que se sustituirán las correcciones. El historial conserva los cambios.
5. En Mis lotes, abre una revisión previa para continuar o descargar los resultados aprobados. Cada lote conserva su clave, incluso al agregar hojas. Para usar una clave nueva, crea otro lote.
6. Desde Evaluaciones, filtra los resultados y descarga el consolidado. Para cambiar una aprobación, registra un motivo de reapertura. Si eliges una versión de clave más reciente, la hoja pasa a un lote separado y requiere nueva aprobación docente. Cerrar el simulacro impide cambios hasta reactivarlo.

La revisión aprobada confirma la validación docente. No determina la admisión del estudiante.

## Demostración de cierre

La [guía de demostración](documentacion/demostracion/Guia.md) incluye una ficha sintética y el recorrido para consultar y exportar la nota.

## Pruebas locales

Instala pytest y httpx en el entorno de desarrollo y ejecuta `python -m pytest tests -q`. Las pruebas inician un servidor MySQL 8 temporal en un puerto independiente, con cuentas de prueba y la ficha oficial. Requieren mysqld instalado. No modifican el padrón ni los datos de la instalación.
