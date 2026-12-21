# Demostración de cierre de la fase de codificación

El caso recorre un simulacro desde la configuración del área hasta la consulta y la exportación de una hoja aprobada. Utiliza la [ficha sintética](Ficha-demo.pdf) y cuentas de prueba. La ficha tiene 100 marcas A, 30 marcas B y 10 respuestas en blanco.

## Preparar el simulacro como administrador

1. Prepara [MySQL y las cuentas de acceso](../../database/README.md). Inicia la aplicación siguiendo el [README](../../README.md).
2. En **Docentes**, usa una cuenta activa de prueba. En **Estudiantes → Editar padrón**, registra en un padrón de prueba una fila como `80000001;Estudiante Demo;Agronomía`. Si ya tienes un padrón en uso, conserva sus filas al añadir la del estudiante de prueba.
3. En **Tipos de examen**, elige **T01 · Área 1 · Ciencias Agrarias y del Ambiente** y guarda la alternativa A en las 140 preguntas. En **Pegar texto**, puedes copiar estas cuatro líneas completas.

   ```text
   AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
   AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
   AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
   AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
   ```

4. En **Evaluaciones → Nueva evaluación**, crea **Demostración de cierre** con la fecha del día. En **Asignar estudiantes a un docente**, filtra por Área 1, selecciona al estudiante de prueba y asígnalo al docente. En **Claves del simulacro**, publica la clave de T01. La primera publicación queda como versión 1.

## Procesar la ficha como docente

1. Inicia sesión con la cuenta docente. Elige **Demostración de cierre** y selecciona el tipo **T01**.
2. En **Elegir archivos**, abre [Ficha-demo.pdf](Ficha-demo.pdf) y pulsa **Procesar lote**.
3. En el visor, revisa las marcas y vincula **Estudiante Demo** desde el selector de estudiantes. Comprueba 100 aciertos, 30 errores y 10 blancos. La nota esperada es **99.70** con un descuento de 0.01 por error.
4. Pulsa **Aprobar hoja**. Comprueba que el lote indica **1/1 aprobadas** y que la hoja aparece con 99.70 en **Tabla de Resultados de Exámenes Aprobados**.
5. En la barra del lote, descarga el Excel de respuestas. Compara la nota en **Respuestas Marcadas (P1-P140)** con la que muestra el visor. El libro también contiene **Resumen**, **Detalle por Pregunta** e **Identificación**.

## Consultar el resultado como administrador

1. Regresa a **Evaluaciones**, selecciona **Demostración de cierre** y filtra por docente, T01 y estado **Aprobadas**.
2. Comprueba una hoja aprobada con nota **99.70**. En **Historial**, verifica el registro de la aprobación y la versión 1 de la clave.
3. Pulsa **Exportar aprobadas**. Coteja la nota en el consolidado con la que figura en el Excel del docente.

Para repetir la presentación, crea otra evaluación de prueba con su asignación y su clave publicada. Cada evaluación sólo admite una hoja aprobada por estudiante y tipo.

## Evidencia de la ejecución

El recorrido se ejecutó con ambos roles en el navegador y una instancia temporal de MySQL. Los archivos se descargaron desde la aplicación durante la prueba.

- [Resultado del docente](Resultado-docente.xlsx). La matriz registra 100 aciertos, 30 errores, 10 blancos y 99.70.
- [Consolidado de administración](Consolidado-admin.xlsx). La hoja aprobada registra T01, clave versión 1 y 99.70, la misma nota que se guardó en MySQL.
