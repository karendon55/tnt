# Inversiones — referencias

Todas las capturas son de la base de demostración (datos inventados).

## Para la vista «Frente al índice» (2026-12-02)

No hay componente nuevo: es el mismo gráfico de línea con otra serie, el conmutador
del panel y los patrones que ya tiene la pantalla. Las referencias son las que fijan
esas piezas.

1. **`demo-cifras-2026-11-03.jpg`** (esta misma pantalla, antes del cambio) — qué se
   conserva:
   - la banda de tres KPI y la fila de filtros como formulario, con el único rojo en
     «Guardar valoración»;
   - el gráfico: línea de tinta a 1,6px sin relleno, rojo solo en el último punto,
     lo de referencia en plata discontinua, leyenda pequeña arriba y pie debajo;
   - el histórico plegado, en `.table-scroll`.
2. **`../panel-refs/demo-cifras-2026-11-03.jpg`** (el panel) — qué se roba:
   - el conmutador «Saldo | Neto mensual»: dos `.btn-sm` a la derecha del título del
     bloque, el pulsado en gris y no en rojo (marcar lo que ves no es una acción).
3. **shadcn charts + Tremor** (referencia 1 del sistema, sus reglas están en
   `design-system.md`) — qué se roba:
   - una sola serie acentuada: el fondo; el índice es la referencia y va apagado;
   - ejes tenues y el eje en %, sin decimales de más;
   - el tooltip lista solo lo que hay ese mes: un mes sin índice no enseña una fila vacía.

## Comparación con las referencias

- `our-build-indice-2026-12-02.jpg` frente a la 1: misma estructura. Diferencias, todas
  buscadas: dos campos más en el formulario, la fila «Evolución» con el conmutador encima
  del gráfico y un segundo desplegable. El gráfico en % usa los mismos trazos: el fondo
  en tinta con el punto rojo al final, el índice en plata discontinua, que acaba un mes
  antes.
- Frente a la 2: el conmutador es el mismo (mismas clases, el mismo código de `tnt.js`);
  a la derecha, pero de una etiqueta `.lbl` («Evolución») en vez de un titular: el
  titular de la hoja ya es el nombre del fondo.
- `our-build-indice-movil-2026-12-02.jpg` (375px): los campos en columna, el conmutador
  cabe en una línea con su etiqueta, sin desplazamiento lateral.
- `our-build-indice-claro-2026-12-02.jpg` (1024px, tema claro): la tinta pasa a negro y
  el pulsado a gris claro; el botón rojo baja a su propia fila.
- `our-build-historico-indice-2026-12-02.jpg`: el histórico del índice, como el de las
  valoraciones: mes, cifra a la derecha en cifras tabulares y borrar por fila.
