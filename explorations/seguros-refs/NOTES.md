# Seguros — referencias

Todas las capturas son de la base de demostración (aseguradoras y primas inventadas).

## Qué se roba de cada una

1. **Mercury** (referencia 3 del sistema, `../sistema-refs/mercury-*.jpg`):
   - la cifra con sus pares en pequeño debajo: aquí, la prima a tamaño de tabla y, bajo
     ella, la subida, la aseguradora y lo pagado;
   - el importe alineado a la derecha y en cifras tabulares, con los céntimos a tamaño
     completo porque se compara.
2. **La Renta** (`/renta`, la sección de Configuración más parecida):
   - la cabecera de página con la subnavegación de Configuración encima;
   - una tabla por años en `.table-scroll`, sin tarjetas: la estructura la hacen los
     filetes.
3. **Inversiones** (`../inversiones-refs/`):
   - el formulario en la fila de filtros, con la acción de la pantalla en rojo y la
     fecha propuesta;
   - lo guardado en un desplegable con su botón de borrar por fila, con un `aria-label`
     que dice qué borra.

## Comparación

- `our-build-seguros-2026-12-03.jpg` (1440, oscuro): la tabla con las celdas arriba,
  para que las primas de una fila queden a la misma altura (al principio iban centradas
  y una celda de dos líneas junto a otra de cuatro las desalineaba; se arregló con
  `.tabla-anios`). La subida que sube, en rojo; la que baja, en verde; una aseguradora
  nueva, en tinta con «· nueva».
- `our-build-seguros-claro-2026-12-03.jpg` (1024, claro): los mismos colores en el tema
  claro; la fila del total, con su fondo.
- `our-build-seguros-movil-2026-12-03.jpg` y `…-movil-formulario-…` (375): la página no
  se desplaza de lado; la tabla sí, dentro de su caja. El formulario, en columna.
