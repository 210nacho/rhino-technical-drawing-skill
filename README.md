# rhino-technical-drawing

**A Claude skill that turns 3D models in Rhino into clean technical drawings: isometric and orthographic views, a thick outer outline, three-tone fills and dimensions, ready to export.**

![Adirondack chair: isometric, front, right and top views drawn by the skill](images/hero.png)

You ask Claude for drawings of a model open in Rhino ("isometric, front, top and side of this chair, with dimensions"). The skill runs Make2D and then adds everything a presentation board needs:

- **Line weights:** a thick outer outline, including the edges of openings you can see through (a window frame, the gaps between slats), and thin inner lines.
- **Fills in three tones, decided once per 3D face:** top faces light, front faces medium, sides dark. The same face keeps the same tone in every view, so the whole set reads as one drawing.
- **Gradients on curved faces** that turn from one orientation into another (cylinders, fillets, hole walls). A gently curved face that stays inside one orientation keeps a single tone.
- **Dimensions:** overall width and height on orthographic views, thin and gray, with short bars at the ends.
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

Claude asks three quick questions (which views, with or without fills, with or without dimensions), skipping what you already said, and then draws. Other examples:

> "Front and top views, lines only."
> "Isometric of the selected parts with fills in blue."
> "Redo the fills of the top view, this face should be front."

Drawings are placed below the model, on their own layers under one parent layer (`Technical Drawing`), so they never mix with your layers or land on top of other geometry. Everything the skill creates is tagged, so it can be cleaned up without touching your work.

## Make it yours

All the look lives in one `STYLE` block at the top of `scripts/technical_drawing.py`: layer names and colors, line weights, fill color and lightness, dimension style (bars, dots or classic arrows), text size, decimal separator and frame margins. Edit it once and every drawing follows. For one-off changes, just ask Claude.

## Limitations

- **Hidden internal parts:** in assemblies with parts hidden inside a housing (a motor, screws, gears), the fill of a hidden part can occasionally show on top. Hide internal parts before drawing; only what you see from outside matters on a presentation board. The skill warns you when it detects the problem.
- **Speed:** a chair with about 40 parts takes about a minute for four views; a detailed product with thousands of faces can take several minutes, most of it Rhino's own Make2D.
- **Rotated blocks:** tones follow each block's own axes. If you rotate a block whose "front" doesn't match how the object should read, explode it (or fix it inside the block) first.
- **Meshes** are drawn as lines but get no fills.
- **Dimensions** are overall sizes (plus optional chained partials). Detailed fabrication dimensioning is left to you, or to a specific request to Claude.

## Files

| Path | What it is |
|---|---|
| `SKILL.md` | Instructions Claude follows |
| `scripts/technical_drawing.py` | The module that runs inside Rhino (layers, Make2D, outline, fills, dimensions, frames) |
| `references/style.md` | The visual rules in detail (tones, gradients, dimensions, layout) |
| `references/rhino-environment.md` | Rhino scripting notes and pitfalls, read only when something fails |

## Credits

Example models from the [FreeCAD Parts Library](https://github.com/FreeCAD/FreeCAD-library), licensed [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/):

- *Adirondack Chair* by mhtondin
- *Wooden folding chair* by mhtondin

Only the rendered images are included; the models are not redistributed.

## License

MIT. See [LICENSE](LICENSE).

---

## En español

**Una skill para Claude que convierte modelos 3D de Rhino en dibujos técnicos limpios: vistas isométricas y ortogonales, contorno exterior grueso, rellenos en tres tonos y cotas, listos para exportar.**

Le pides a Claude los dibujos de un modelo abierto en Rhino. La skill hace el Make2D y agrega:

- **Grosores de línea:** contorno exterior grueso (incluidos los vanos por los que se ve a través) y líneas interiores finas.
- **Rellenos en tres tonos, fijos por cara 3D:** arriba claro, frente medio, costados oscuro. La misma cara tiene el mismo tono en todas las vistas.
- **Gradientes** en las caras curvas que pasan de una orientación a otra.
- **Cotas generales** de ancho y alto en las vistas ortogonales, finas, grises y con rayas cortas en los extremos.
- **Recuadros de impresión** iguales para exportar todas las vistas a la misma escala.

**Requisitos:** Rhino 8 y un servidor MCP de Rhino que pueda ejecutar Python. No hay que instalar paquetes de Python.

**Instalación:** copia la carpeta en `~/.claude/skills/`.

**Uso:** abre el modelo y pide, por ejemplo, *"hazme los dibujos técnicos de esta silla"*. Claude te pregunta qué vistas quieres, si van con hatches y si van con cotas generales, y luego dibuja. El estilo completo (colores, grosores, cotas) se cambia en el bloque `STYLE` de `scripts/technical_drawing.py`.

**Si el modelo tiene piezas internas** (un motor dentro de una carcasa, tornillos), ocúltalas antes de dibujar: en una lámina solo importa lo que se ve desde fuera.
