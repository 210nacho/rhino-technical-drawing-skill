# rhino-technical-drawing

**A Claude skill that turns 3D models in Rhino into clean drawings: isometric and orthographic views, a thick outer outline, three-tone fills and real dimensions read from the 3D model, ready to export.**

![Adirondack chair: isometric, front, right and top views drawn by the skill](images/hero.png)

## New in v2: real dimensions

v1 only gave the overall width and height. v2 reads the 3D model and dimensions what a maker needs:

![v2 dimensions: bracket (front and top), turned shaft and shelf unit](images/dimensions-v2.png)

- **Holes and diameters:** `4× Ø8`, `Ø30`, one per size. Shafts and pins get their diameter along the part, like a turned-part drawing.
- **Radii:** fillets, rounded ends and slot ends (`4× R10`, `R50`).
- **Hole positions** from one reference edge; with many holes on one axis, **ordinate dimensions** (a `0` and one value per hole, in a single row).
- **Steps and thicknesses:** a chain between the faces where the part changes (base thickness, panel thicknesses, shelf spacing, leg positions). The segment that follows from the overall size is shown as auxiliary `(...)`.
- **Every value once** across the views, as ISO 129-1 asks, and the overall size of each direction next to its chain.
- **No overlapping texts:** short segments get dots and their text outside; texts crossed by a line slide along their dimension; leaders try several directions.
- **Two looks:** `presentation` (thin gray, short bars, for boards) or `technical` (black, arrows, decimal comma, for shop drawings). Technical drawings also follow ISO 128 line weights: every visible edge thick, tangent edges of fillets thin.
- **Dimensions on request:** *"dimension the gap between Leg 1 and Leg 2"*, *"centre to centre of the side panels"*. They are kept and placed again when the automatic ones are rebuilt.
![A drawing sheet: first-angle views, title block, 1:2 on A3](images/sheet-v2.png)

- **Drawing sheets:** ISO paper (A4 to A0) at a standard scale chosen to fit, views in **first-angle projection** (top view under the front, side view beside it), an **ISO 7200 title block** with the projection symbol, and a name and scale under every view. Dimension text is resized to 3.5 mm on paper. Print it at the scale it shows.
- **Centre and hidden lines:** technical drawings get a long-dash-dot cross on every hole and an axis along shafts and pins. Hidden edges come as dashed lines on request, view by view (*"show the hidden lines in the front view"*). Dashes keep their paper length at the sheet's scale.

**What it still isn't:** the views keep their presentation tones and there are no sections yet, so hidden depths (a counterbore, a recessed plinth) are shown with hidden lines but not dimensioned. Tolerances, threads and sections are up to you.

You ask Claude for drawings of a model open in Rhino ("isometric, front, top and side of this chair, with dimensions"). The skill runs Make2D and then adds everything a presentation board needs:

- **Line weights:** a thick outer outline, including the edges of openings you can see through (a window frame, the gaps between slats), and thin inner lines.
- **Fills in three tones, decided once per 3D face:** top faces light, front faces medium, sides dark. The same face keeps the same tone in every view, so the whole set reads as one drawing.
- **Gradients on curved faces** that turn from one orientation into another (cylinders, fillets, hole walls). A gently curved face that stays inside one orientation keeps a single tone.
- **Dimensions** read from the 3D model on orthographic views (see above), never on the isometric.
- **Print frames:** one identical white frame per drawing, so every view exports at the same scale.

![The same face has the same tone in every view](images/same-face-same-tone.png)

## How the tones work

Before drawing, `analyze()` classifies every face of the model by the direction it faces and shows a color map in Rhino so you can check it. A face that reads better with another tone can be fixed by selecting it in the map. Then every view uses those tones.

![analyze() map and the resulting isometric](images/analysis-map.png)

The tones are grays by default (with even perceptual steps), but any base color works: blue, red or your brand color. The skill keeps the hue and changes only the lightness.

## Requirements

- **Rhino 8** (Windows or Mac).
- **An MCP server for Rhino that can run Python scripts** inside Rhino and read object user text. Any Rhino MCP server with a "run Python" tool works; script execution must be enabled in it.
- **Claude** with MCP support (Claude Code or Claude Desktop).

No Python packages to install: the module runs inside Rhino's own Python.

## Install

**Claude Code:** copy the folder to your skills directory:

```bash
git clone <this repo> ~/.claude/skills/rhino-technical-drawing
```

**Claude Desktop / Claude.ai:** zip the folder and upload it under *Settings → Capabilities → Skills*.

## Use

Open your model in Rhino and ask, for example:

> "Make the technical drawings of this chair."

Claude asks three quick questions (which views, with or without fills, and dimensions: none, presentation or technical), skipping what you already said, and then draws. Other examples:

> "Front and top views, lines only."
> "Isometric of the selected parts with fills in blue."
> "Redo the fills of the top view, this face should be front."
> "Technical dimensions, black with arrows."
> "Add the clear gap between the two legs."

Drawings are placed below the model, on their own layers under one parent layer (`Technical Drawing`), so they never mix with your layers or land on top of other geometry. Everything the skill creates is tagged, so it can be cleaned up without touching your work.

## Make it yours

All the look lives in one `STYLE` block at the top of `scripts/technical_drawing.py`: layer names and colors, line weights, fill color and lightness, dimension style (bars, dots or classic arrows), text size, decimal separator and frame margins. Edit it once and every drawing follows. For one-off changes, just ask Claude.

## Limitations

- **Hidden internal parts:** in assemblies with parts hidden inside a housing (a motor, screws, gears), the fill of a hidden part can occasionally show on top. Hide internal parts before drawing; only what you see from outside matters on a presentation board. The skill warns you when it detects the problem.
- **Speed:** a chair with about 40 parts takes about a minute for four views; a detailed product with thousands of faces can take several minutes, most of it Rhino's own Make2D.
- **Rotated blocks:** tones follow each block's own axes. If you rotate a block whose "front" doesn't match how the object should read, explode it (or fix it inside the block) first.
- **Meshes** are drawn as lines but get no fills.
- **Dimensions** come from what each view shows: features hidden in every view (the depth of a counterbore, a recessed plinth) need a section, which the skill doesn't draw. Parts rotated in plan (not square to the views) only get diameters, radii and overall sizes. Very dense views can leave a few crowded texts; the log lists them.

## Files

| Path | What it is |
|---|---|
| `SKILL.md` | Instructions Claude follows |
| `scripts/technical_drawing.py` | The module that runs inside Rhino (layers, Make2D, outline, fills, dimensions, frames) |
| `references/style.md` | The visual rules in detail (tones, gradients, dimensions, layout) |
| `references/rhino-environment.md` | Rhino scripting notes and pitfalls, read only when something fails |
| `CHANGELOG.md` | What changed between versions |

## Credits

Example models from the [FreeCAD Parts Library](https://github.com/FreeCAD/FreeCAD-library), licensed [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/):

- *Adirondack Chair* by mhtondin
- *Wooden folding chair* by mhtondin

Only the rendered images are included; the models are not redistributed. The parts in `dimensions-v2.png` (bracket, shaft, shelf unit) were modeled for the tests.

## License

MIT. See [LICENSE](LICENSE).

---

## En español

**Una skill para Claude que convierte modelos 3D de Rhino en dibujos limpios: vistas isométricas y ortogonales, contorno exterior grueso, rellenos en tres tonos y cotas reales leídas del modelo 3D, listos para exportar.**

### Novedades de la v2: cotas de verdad

La v1 solo ponía el ancho y el alto totales. La v2 lee el modelo 3D y acota:

- **Agujeros y diámetros** (`4× Ø8`, `Ø30`), una vez por tamaño; ejes y pasadores con su Ø a lo largo, como un plano de tornería.
- **Radios** de redondeos, remates y ranuras (`4× R10`, `R50`).
- **Posiciones de agujeros** desde un borde de referencia; con muchos agujeros, **cotas por coordenadas** (un `0` y un valor por agujero en una sola fila).
- **Escalones y espesores** en cadena (espesor de la base, tableros, separación de repisas, patas); el tramo que se deduce del total va entre paréntesis.
- **Cada medida una sola vez** entre las vistas (ISO 129-1).
- **Sin textos montados:** tramos cortos con puntos y texto afuera, textos que se deslizan si una línea los cruza.
- **Dos estilos:** `presentation` (gris fino, para láminas) o `technical` (negro, flechas, coma decimal, para planos de taller). En técnico, además, los grosores siguen ISO 128: toda arista visible gruesa y las tangentes de los redondeos finas.
- **Cotas a pedido:** *"acota la luz entre la pata 1 y la pata 2"*. Se conservan al rehacer las automáticas.
- **Láminas:** papel ISO (A4 a A0) a una escala normalizada que se elige sola, vistas en **primer diedro** (superior bajo la frontal, lateral al lado), **rótulo ISO 7200** con el símbolo de proyección y nombre y escala bajo cada vista. El texto de las cotas queda en 3,5 mm sobre el papel.
- **Ejes y líneas ocultas:** los planos técnicos llevan una cruz de trazo y punto en cada agujero y un eje a lo largo de ejes y pasadores. Las aristas ocultas salen en línea de trazos a pedido, vista por vista (*"muestra las ocultas en la vista frontal"*). Los trazos mantienen su largo en papel a la escala de la lámina.

**Lo que todavía no es:** las vistas conservan los tonos de presentación y todavía no hay cortes, así que las profundidades escondidas (un avellanado, un zócalo retranqueado) se ven con líneas ocultas pero no se acotan. Tolerancias, roscas y cortes los agregas tú.

### Resumen

- **Grosores de línea:** contorno exterior grueso (incluidos los vanos por los que se ve a través) y líneas interiores finas.
- **Rellenos en tres tonos, fijos por cara 3D:** arriba claro, frente medio, costados oscuro. La misma cara tiene el mismo tono en todas las vistas.
- **Gradientes** en las caras curvas que pasan de una orientación a otra.
- **Cotas** leídas del modelo 3D en las vistas ortogonales.
- **Recuadros de impresión** iguales para exportar todas las vistas a la misma escala.

**Requisitos:** Rhino 8 y un servidor MCP de Rhino que pueda ejecutar Python. No hay que instalar paquetes de Python.

**Instalación:** copia la carpeta en `~/.claude/skills/`.

**Uso:** abre el modelo y pide, por ejemplo, *"hazme los dibujos de esta silla con cotas técnicas"*. Claude te pregunta qué vistas quieres, si van con hatches y qué cotas (ninguna, de presentación o técnicas), y luego dibuja. El estilo completo (colores, grosores, cotas) se cambia en el bloque `STYLE` de `scripts/technical_drawing.py`.

**Si el modelo tiene piezas internas** (un motor dentro de una carcasa, tornillos), ocúltalas antes de dibujar: en una lámina solo importa lo que se ve desde fuera.
