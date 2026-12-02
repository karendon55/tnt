# Inversiones — brief de diseño

Estado: **bloqueado** · Fecha: 2026-09-09

## Qué es esta superficie

`/inversiones`. Un fondo cambia de valor sin que haya movimientos, así que su saldo
no sale de sumar aportaciones. Aquí se declara, una vez al mes con el informe de la
entidad, y se ve el hueco entre lo aportado y lo que vale. Salió de dentro de Cuentas
el 2026-09-08.

## Decisiones

| Fecha | Decisión | Motivo |
|---|---|---|
| 2026-09-09 | Cada fondo es una hoja, no una tarjeta dentro de otra | eran cajas anidadas con un `rgba` a mano de fondo |
| 2026-09-09 | Las tres cifras usan la banda de KPIs del panel | mismo patrón, filetes verticales, serif |
| 2026-09-09 | El formulario de valoración usa la fila de filtros de Movimientos | alcanzar el patrón antes que inventar otro |
| 2026-09-09 | **Guardar valoración** se queda en rojo aunque se repita por fondo | es la misma acción repetida, no dos compitiendo: la regla veta acciones rivales en rojo, no un listado |
| 2026-09-09 | La línea de valor pasa a tinta y pierde el relleno; el rojo marca solo el último punto | igual que la curva del panel |
| 2026-10-02 | El histórico de valoraciones va en `.table-scroll` | a 375px medía 425px dentro del desplegable, que lo cortaba en el borde: la nota se truncaba y el botón de borrar quedaba fuera, sin forma de llegar a él |
| 2026-11-03 | Las tres cifras del fondo llevan los céntimos en voladita (`eur_cifra`) | tercera referencia del sistema (Mercury), igual que en el panel |
| 2026-11-03 | Aquí no van las filas de dos líneas de esa referencia | hay un solo fondo: una lista de una fila no ordena nada; van en Cuentas |
| 2026-12-02 | Conmutador «Valor \| Frente al índice» sobre el gráfico, el mismo del panel (`tntConmutador`, en `tnt.js`) | el fondo y su índice se separan unas décimas: en euros, la línea del índice iría encima de la del valor |
| 2026-12-02 | En la vista del índice, el fondo en tinta con el punto rojo al final y el índice en plata discontinua | los mismos trazos que valor y aportado: lo tuyo en tinta, aquello con lo que se compara en plata |
| 2026-12-02 | Encima del gráfico, la etiqueta `.lbl` «Evolución» y no un titular | el titular de la hoja ya es el nombre del fondo; dos serif del mismo tamaño competían |
| 2026-12-02 | La cifra del índice y su mes, como dos campos más del formulario de valoración | sale del mismo informe y se teclea a la vez; el mes sigue a la fecha del informe hasta que lo tocas |
| 2026-12-02 | Histórico del índice en su propio desplegable, con borrar por fila | sus meses no son los de las valoraciones, y borrar una cosa no debe llevarse la otra |

## Qué NO hacer aquí

- Ni tarjetas anidadas: cada fondo es una hoja separada por filete.
- Ni relleno bajo las líneas: el hueco entre valor y aportado es la historia.
- Ni fondos de color escritos a mano.
- Ni el conmutador en rojo: marcar qué vista ves no es una acción.
- Ni un segundo color para el índice: la diferencia la hacen el trazo y el grosor.

## Validación de los céntimos en voladita (2026-11-03)

- [x] Captura con un fondo inventado: `explorations/inversiones-refs/demo-cifras-2026-11-03.jpg`
- [x] 1440 y 375 en navegador real, sin scroll horizontal
- [x] El texto que se lee no cambia («21.378,91 €»); sin valoración sigue la raya
- [x] 410 tests en verde

## Validación (2026-09-09)

- [x] 1440 y 375 en navegador real
- [x] Tema claro y tema oscuro, **incluido el cambio en caliente**: el gráfico se
      repinta al cambiar de tema, que era el fallo que introdujo la línea de tinta
- [x] Cero `style=` y cero emoji en `investments.html`
- [x] Borrar valoración con `aria-label` que nombra fecha y fondo

## Validación de «Frente al índice» (2026-12-02)

Con la base de demostración (un fondo inventado con trece valoraciones, dos aportaciones
y doce cifras del índice). Capturas y comparación en `explorations/inversiones-refs/NOTES.md`.

- [x] 1440 en oscuro, 1024 en claro, 768 y 375 en navegador real, sin desplazamiento
      lateral en ninguno
- [x] El conmutador cambia el gráfico y el pie, y el cambio de tema repinta la vista
      que estabas viendo
- [x] El tooltip de un mes sin índice enseña solo el fondo
- [x] Con movimiento reducido, sin animación (también en el panel y en la evolución por
      categoría, que no la respetaban)
- [x] El mes del índice sigue a la fecha del informe, también en enero y en bisiesto, y
      se queda donde lo dejes si lo tocas
- [x] El conmutador del panel sigue igual tras pasar a `tnt.js`
