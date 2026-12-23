# Demostración de LectorOMR con dos roles

El caso recorre un simulacro desde la configuración del área hasta la consulta y la exportación de una hoja aprobada. Utiliza la [ficha sintética](Ficha-demo.pdf) y cuentas de prueba. La ficha tiene 100 marcas A, 30 marcas B y 10 respuestas en blanco.

## Preparar el simulacro como administrador

1. Prepara [MySQL y las cuentas de acceso](../../database/README.md). Inicia la aplicación siguiendo el [README](../../README.md).
2. Trabaja en una base aislada. En **Docentes**, usa una cuenta activa de prueba. En **Estudiantes → Editar padrón**, incluye la fila `80000001;Uno;Agronomía`. Conserva los demás alumnos de prueba. Pulsa **Revisar cambios**, verifica las bajas y selecciona **Confirmar y guardar**. La primera carrera queda fija. Si el DNI ya figura con otra carrera, prepara otra base de práctica.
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
3. Abre **Ver original** y compara la imagen con la [lectura del visor](../capturas/revision.png). Busca el DNI 80000001 y selecciona **Uno** con clic o flecha abajo y Enter. Salir del campo con Tab no vincula al estudiante. Comprueba 100 aciertos, 30 errores y 10 blancos. La nota esperada es **99.70** con un descuento de 0.01 por error.
4. Pulsa **Aprobar hoja**. Comprueba que el lote indica **1/1 aprobadas** y que la hoja aparece con 99.70 en **Tabla de Resultados de Exámenes Aprobados**.
5. Pulsa **Exportar Respuestas Detalladas (Excel)** en la [tabla de aprobadas](../capturas/resultado.png). Compara la nota de **Resumen** (G2) y la matriz de respuestas con el visor. El libro también contiene **Detalle por Pregunta** e **Identificación**.

## Consultar el resultado como administrador

1. Regresa a **Evaluaciones**, selecciona **Demostración de cierre** y filtra por docente, T01 y estado **Aprobadas**.
2. Comprueba una hoja aprobada con nota **99.70**. En **Historial**, verifica el registro de la aprobación y la versión 1 de la clave.
3. Pulsa **Exportar aprobadas** en [Revisión y resultados](../capturas/consolidado.png). Coteja H2 con el Excel del docente. TI puede comprobar la misma hoja en la vista [ResultadoEvaluacion](../../database/README.md#consultas-en-workbench).

Para repetir la presentación, crea otra evaluación de prueba con su asignación y su clave publicada. Cada evaluación sólo admite una hoja aprobada por estudiante y tipo.

## Evidencia de la ejecución

Las capturas de la [prueba de navegador](../../tests/browser_roster.py) corresponden a una evaluación llamada «Simulacro de práctica». Los dos libros que siguen son ejemplos de la demostración anterior. Compare los totales y las notas. Los nombres e identificadores de cada ejecución pueden variar.

- [Resultado del docente](Resultado-docente.xlsx). La matriz registra 100 aciertos, 30 errores, 10 blancos y 99.70.
- [Consolidado de administración](Consolidado-admin.xlsx). La hoja aprobada registra T01, clave versión 1 y 99.70, la misma nota que se guardó en MySQL.
