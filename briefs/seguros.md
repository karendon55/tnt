# Seguros — brief de diseño

Estado: **bloqueado** · Fecha: 2026-12-03

## Qué es esta superficie

`/seguros`, en Configuración, junto a Renta: se mira en cada renovación, unas pocas
veces al año. Una fila por seguro y una columna por año, con la prima de la renovación
(la teclea el usuario con la carta, antes de pagarla), la subida frente al año anterior,
la aseguradora y lo pagado según los recibos de la categoría del seguro. Sirve para
decidir si cambiar de aseguradora. Decisiones de producto en `docs/QUESTIONS.md`
(`[seguros]`).

## Referencias

| Fuente | Dónde | Qué se roba |
|---|---|---|
| Mercury (referencia 3 del sistema) | `explorations/sistema-refs/` | la cifra con sus pares en pequeño debajo; importes a la derecha, tabulares |
| Renta | `/renta` | cabecera con la subnavegación de Configuración; tabla por años sin tarjetas |
| Inversiones | `explorations/inversiones-refs/` | formulario en la fila de filtros; lo guardado en un desplegable con borrar por fila |

Notas y comparación en `explorations/seguros-refs/NOTES.md`.

## Tokens y piezas

- Colores: `--danger` para una prima que sube y `--success` para una que baja (el color
  dice el efecto, no el signo: está en `design-system.md`); `.muted` para la aseguradora
  de siempre y lo pagado; tinta para una aseguradora nueva.
- Tabla: `.table` dentro de `.table-scroll`, con `.tabla-anios` (celdas arriba).
- Formularios: `.filterbar` con `.field`; el único botón rojo es «Guardar renovación».
- Desplegables: `details` con `.detail-toggle`, como en Inversiones.

## Qué NO hacer aquí

- Ni centrar las celdas en vertical: las primas de una fila dejan de estar a la misma
  altura, que es lo que se compara.
- Ni céntimos en voladita en la tabla: es una tabla y se compara.
- Ni repetir el nombre del seguro ni la prima en un `confirm()`: el nombre lo escribe el
  usuario y no puede acabar dentro de JavaScript. El aviso de borrar dice el año.
- Ni la prima en los avisos de la URL.

## Validación (2026-12-03)

- [x] 1440 en oscuro y 1024 en claro en navegador real; 375 sin desplazamiento lateral
      de la página (la tabla se desplaza en su caja)
- [x] Guardar una renovación de 2027: aviso sin la prima, columna nueva con su subida;
      una prima de cero: aviso de error y nada guardado; borrar: aviso y la columna se va
- [x] Las categorías que ya son de otro seguro salen desactivadas en el selector
- [x] Cero errores de consola; cero `style=`; cero emoji
- [x] Capturas en `explorations/seguros-refs/our-build-*-2026-12-03.jpg`

## Decisiones

| Fecha | Decisión | Motivo |
|---|---|---|
| 2026-12-03 | Celdas alineadas arriba (`.tabla-anios`) | centradas, una celda de dos líneas junto a otra de cuatro desalineaba las primas de la fila |
| 2026-12-03 | La aseguradora nueva, en tinta con «· nueva»; la de siempre, apagada | el cambio de aseguradora es lo que se busca al mirar la fila |
| 2026-12-03 | En el año en curso, «llevas» en lugar de «pagado» | el año no ha terminado y lo pagado aún no es todo |
| 2026-12-03 | Los seguros dados de baja siguen en la tabla, al final, con «· de baja» | su historia cuenta en los totales de los años en que existían |
