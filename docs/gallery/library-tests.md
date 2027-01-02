# The library's own test pictures

Previous: [Letters, colors and lines](design.md) · [All subjects](../gallery.md)

These pictures weren't made by ChatGPT. They come from small test cases in the library's [conformance suite](../../cases/README.md), and most of them check one thing only. The large pictures open full size when you click them, with links to their code below. The small ones at the end open their SVG.

The pictures are easiest to see with GitHub's light theme, because many of them have dark lines and no background of their own.

## Contents

- [Common kinds of drawing](#common-kinds-of-drawing)
- [Drawings that try to do harm](#drawings-that-try-to-do-harm)
- [One feature of SVG at a time](#one-feature-of-svg-at-a-time)
    - [Filters](#filters)
    - [Clips and masks](#clips-and-masks)
    - [Gradients and patterns](#gradients-and-patterns)
    - [Lines and markers](#lines-and-markers)
    - [Shapes](#shapes)
    - [Structure](#structure)
    - [Text](#text)

## Common kinds of drawing

These 12 were written for this library. Each one is small and tests one habit of ChatGPT's, so when it fails, it's easy to see why.

<table>
<tr>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/cases/drawings/typical-chessboard.svg"><img src="../../cases/drawings/typical-chessboard.svg" alt="Chessboard" width="400"></a><br><b>Chessboard</b><br>Two loops, one inside the other<br><a href="../../cases/drawings/typical-chessboard.genui">the template</a> · <a href="https://github.com/JJoeFowler/genui-svg-render/blame/main/cases/drawings/typical-chessboard.svg">the finished SVG</a></td>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/cases/drawings/typical-flow-chart.svg"><img src="../../cases/drawings/typical-flow-chart.svg" alt="Flow chart" width="400"></a><br><b>Flow chart</b><br>Shapes, lines and labels<br><a href="../../cases/drawings/typical-flow-chart.genui">the template</a> · <a href="https://github.com/JJoeFowler/genui-svg-render/blame/main/cases/drawings/typical-flow-chart.svg">the finished SVG</a></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/cases/drawings/typical-function-plot.svg"><img src="../../cases/drawings/typical-function-plot.svg" alt="Two functions" width="400"></a><br><b>Two functions</b><br>Functions kept in a list<br><a href="../../cases/drawings/typical-function-plot.genui">the template</a> · <a href="https://github.com/JJoeFowler/genui-svg-render/blame/main/cases/drawings/typical-function-plot.svg">the finished SVG</a></td>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/cases/drawings/typical-gradient-gauge.svg"><img src="../../cases/drawings/typical-gradient-gauge.svg" alt="Speed gauge" width="400"></a><br><b>Speed gauge</b><br>A color gradient along an arc<br><a href="../../cases/drawings/typical-gradient-gauge.genui">the template</a> · <a href="https://github.com/JJoeFowler/genui-svg-render/blame/main/cases/drawings/typical-gradient-gauge.svg">the finished SVG</a></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/cases/drawings/typical-grouped-bars.svg"><img src="../../cases/drawings/typical-grouped-bars.svg" alt="Grouped bars" width="400"></a><br><b>Grouped bars</b><br>A bar for every value in every group<br><a href="../../cases/drawings/typical-grouped-bars.genui">the template</a> · <a href="https://github.com/JJoeFowler/genui-svg-render/blame/main/cases/drawings/typical-grouped-bars.svg">the finished SVG</a></td>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/cases/drawings/typical-heat-map.svg"><img src="../../cases/drawings/typical-heat-map.svg" alt="Week heat map" width="400"></a><br><b>Week heat map</b><br>A condition for each color<br><a href="../../cases/drawings/typical-heat-map.genui">the template</a> · <a href="https://github.com/JJoeFowler/genui-svg-render/blame/main/cases/drawings/typical-heat-map.svg">the finished SVG</a></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/cases/drawings/typical-line-chart.svg"><img src="../../cases/drawings/typical-line-chart.svg" alt="Line chart" width="400"></a><br><b>Line chart</b><br>A mean worked out from the data<br><a href="../../cases/drawings/typical-line-chart.genui">the template</a> · <a href="https://github.com/JJoeFowler/genui-svg-render/blame/main/cases/drawings/typical-line-chart.svg">the finished SVG</a></td>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/cases/drawings/typical-network.svg"><img src="../../cases/drawings/typical-network.svg" alt="Network" width="400"></a><br><b>Network</b><br>Lines between named points<br><a href="../../cases/drawings/typical-network.genui">the template</a> · <a href="https://github.com/JJoeFowler/genui-svg-render/blame/main/cases/drawings/typical-network.svg">the finished SVG</a></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/cases/drawings/typical-pie-chart.svg"><img src="../../cases/drawings/typical-pie-chart.svg" alt="Pie chart" width="400"></a><br><b>Pie chart</b><br>Angles added up slice by slice<br><a href="../../cases/drawings/typical-pie-chart.genui">the template</a> · <a href="https://github.com/JJoeFowler/genui-svg-render/blame/main/cases/drawings/typical-pie-chart.svg">the finished SVG</a></td>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/cases/drawings/typical-table.svg"><img src="../../cases/drawings/typical-table.svg" alt="Table" width="400"></a><br><b>Table</b><br>Missing values and an accented letter<br><a href="../../cases/drawings/typical-table.genui">the template</a> · <a href="https://github.com/JJoeFowler/genui-svg-render/blame/main/cases/drawings/typical-table.svg">the finished SVG</a></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/cases/drawings/typical-timeline.svg"><img src="../../cases/drawings/typical-timeline.svg" alt="Timeline" width="400"></a><br><b>Timeline</b><br>Labels above and below in turn<br><a href="../../cases/drawings/typical-timeline.genui">the template</a> · <a href="https://github.com/JJoeFowler/genui-svg-render/blame/main/cases/drawings/typical-timeline.svg">the finished SVG</a></td>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/cases/drawings/typical-wrapped-labels.svg"><img src="../../cases/drawings/typical-wrapped-labels.svg" alt="Wrapped labels" width="400"></a><br><b>Wrapped labels</b><br>Words in lines, with signs like &lt; and &amp;<br><a href="../../cases/drawings/typical-wrapped-labels.genui">the template</a> · <a href="https://github.com/JJoeFowler/genui-svg-render/blame/main/cases/drawings/typical-wrapped-labels.svg">the finished SVG</a></td>
</tr>
</table>

## Drawings that try to do harm

A drawing is code from somewhere else, so some cases are attacks or accidents. Most of them must be refused, and then there is no picture to show:

| Drawing | What it tries | What happens |
| --- | --- | --- |
| [Huge list](../../cases/drawings/hostile-huge-array.genui) | Draw a billion circles | Refused: too much work |
| [Loops in loops](../../cases/drawings/hostile-nested-loops.genui) | Draw 64 million rectangles | Refused: too large |
| [Doubling text](../../cases/drawings/hostile-string-doubling.genui) | Double a text 40 times, until the memory is full | Refused: too much work |
| [Endless call](../../cases/drawings/hostile-recursion.genui) | Call a function that calls itself forever | Refused: nested too deeply |
| [Escape](../../cases/drawings/hostile-function-constructor.genui) | Reach the page around it and read its cookies | Refused: blocked |
| [Borrowed method](../../cases/drawings/hostile-mutate-math.genui) | Change JavaScript's own `Math` | Refused: not on the list of what's allowed |
| [Failing method](../../cases/drawings/hostile-native-errors.genui) | Make a built-in method fail | Refused, with the library's own error |
| [Cut off](../../cases/drawings/hostile-unclosed-each.genui) | Nothing; the reply just stopped in the middle of a loop | Refused: broken template |

Three are converted:

| Drawing | What's special | What comes out |
| --- | --- | --- |
| [Scripts and links](../../cases/drawings/hostile-active-content.genui) | It holds a script and a link that runs code | [The same script and link](https://github.com/JJoeFowler/genui-svg-render/blame/main/cases/drawings/hostile-active-content.svg). The library hands on what a drawing holds, as [Is it safe?](../../README.md#additional-questions-and-answers) explains. Don't open this one by itself in a browser |
| [Extreme size](../../cases/drawings/hostile-giant-viewbox.genui) | It is a hundred million wide and one high | [A normal SVG](https://github.com/JJoeFowler/genui-svg-render/blame/main/cases/drawings/hostile-giant-viewbox.svg) |
| [Odd text](../../cases/drawings/hostile-odd-text.genui) | Signs such as `&` and `>` in awkward places | [The text, written correctly](https://github.com/JJoeFowler/genui-svg-render/blame/main/cases/drawings/hostile-odd-text.svg) |

## One feature of SVG at a time

These 115 pictures come from the tests of [resvg](https://github.com/linebender/resvg), an SVG renderer. Each shows a single feature. The library must bring them through without changing what they mean, first as they are and then rewritten as a template.

Several look the same, such as the many green squares, because the picture isn't the point: each is written in another way that must give that square. A few are empty or red on purpose. They hold something that isn't drawn, or that needs a file from outside. Four more files of the set aren't here, because they have CSS rules in braces, which a template can't have, and must be refused.

### Filters

8 pictures: blur, noise and other effects.

<table>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/filters/feColorMatrix/type=matrix.svg"><img src="../../cases/suites/resvg-expected/filters/feColorMatrix/type=matrix.svg" alt="feColorMatrix: type=matrix" width="96"></a><br><sub>feColorMatrix: type=matrix</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/filters/feConvolveMatrix/preserveAlpha=true.svg"><img src="../../cases/suites/resvg-expected/filters/feConvolveMatrix/preserveAlpha=true.svg" alt="feConvolveMatrix: preserveAlpha=true" width="96"></a><br><sub>feConvolveMatrix: preserveAlpha=true</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/filters/feDisplacementMap/simple-case.svg"><img src="../../cases/suites/resvg-expected/filters/feDisplacementMap/simple-case.svg" alt="feDisplacementMap: simple-case" width="96"></a><br><sub>feDisplacementMap: simple-case</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/filters/feGaussianBlur/simple-case.svg"><img src="../../cases/suites/resvg-expected/filters/feGaussianBlur/simple-case.svg" alt="feGaussianBlur: simple-case" width="96"></a><br><sub>feGaussianBlur: simple-case</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/filters/feTurbulence/baseFrequency=0.05-0.05.svg"><img src="../../cases/suites/resvg-expected/filters/feTurbulence/baseFrequency=0.05-0.05.svg" alt="feTurbulence: baseFrequency=0.05-0.05" width="96"></a><br><sub>feTurbulence: baseFrequency=0.05-0.05</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/filters/filter-functions/blur-function.svg"><img src="../../cases/suites/resvg-expected/filters/filter-functions/blur-function.svg" alt="filter-functions: blur-function" width="96"></a><br><sub>filter-functions: blur-function</sub></td>
</tr>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/filters/filter/content-outside-the-canvas.svg"><img src="../../cases/suites/resvg-expected/filters/filter/content-outside-the-canvas.svg" alt="filter: content-outside-the-canvas" width="96"></a><br><sub>filter: content-outside-the-canvas</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/filters/filter/simple-case.svg"><img src="../../cases/suites/resvg-expected/filters/filter/simple-case.svg" alt="filter: simple-case" width="96"></a><br><sub>filter: simple-case</sub></td>
</tr>
</table>

### Clips and masks

9 pictures: shapes that hide a part of others.

<table>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/masking/clipPath/clip-rule=evenodd.svg"><img src="../../cases/suites/resvg-expected/masking/clipPath/clip-rule=evenodd.svg" alt="clipPath: clip-rule=evenodd" width="96"></a><br><sub>clipPath: clip-rule=evenodd</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/masking/clipPath/clipPathUnits=objectBoundingBox.svg"><img src="../../cases/suites/resvg-expected/masking/clipPath/clipPathUnits=objectBoundingBox.svg" alt="clipPath: clipPathUnits=objectBoundingBox" width="96"></a><br><sub>clipPath: clipPathUnits=objectBoundingBox</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/masking/clipPath/clipping-with-text.svg"><img src="../../cases/suites/resvg-expected/masking/clipPath/clipping-with-text.svg" alt="clipPath: clipping-with-text" width="96"></a><br><sub>clipPath: clipping-with-text</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/masking/clipPath/nested-clip-path.svg"><img src="../../cases/suites/resvg-expected/masking/clipPath/nested-clip-path.svg" alt="clipPath: nested-clip-path" width="96"></a><br><sub>clipPath: nested-clip-path</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/masking/clipPath/simple-case.svg"><img src="../../cases/suites/resvg-expected/masking/clipPath/simple-case.svg" alt="clipPath: simple-case" width="96"></a><br><sub>clipPath: simple-case</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/masking/mask/mask-type=alpha.svg"><img src="../../cases/suites/resvg-expected/masking/mask/mask-type=alpha.svg" alt="mask: mask-type=alpha" width="96"></a><br><sub>mask: mask-type=alpha</sub></td>
</tr>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/masking/mask/maskContentUnits=objectBoundingBox.svg"><img src="../../cases/suites/resvg-expected/masking/mask/maskContentUnits=objectBoundingBox.svg" alt="mask: maskContentUnits=objectBoundingBox" width="96"></a><br><sub>mask: maskContentUnits=objectBoundingBox</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/masking/mask/recursive-on-self.svg"><img src="../../cases/suites/resvg-expected/masking/mask/recursive-on-self.svg" alt="mask: recursive-on-self" width="96"></a><br><sub>mask: recursive-on-self</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/masking/mask/simple-case.svg"><img src="../../cases/suites/resvg-expected/masking/mask/simple-case.svg" alt="mask: simple-case" width="96"></a><br><sub>mask: simple-case</sub></td>
</tr>
</table>

### Gradients and patterns

14 pictures: colors that change, and tiles.

<table>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/paint-servers/linearGradient/attributes-via-xlink-href.svg"><img src="../../cases/suites/resvg-expected/paint-servers/linearGradient/attributes-via-xlink-href.svg" alt="linearGradient: attributes-via-xlink-href" width="96"></a><br><sub>linearGradient: attributes-via-xlink-href</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/paint-servers/linearGradient/default-attributes.svg"><img src="../../cases/suites/resvg-expected/paint-servers/linearGradient/default-attributes.svg" alt="linearGradient: default-attributes" width="96"></a><br><sub>linearGradient: default-attributes</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/paint-servers/linearGradient/gradientTransform.svg"><img src="../../cases/suites/resvg-expected/paint-servers/linearGradient/gradientTransform.svg" alt="linearGradient: gradientTransform" width="96"></a><br><sub>linearGradient: gradientTransform</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/paint-servers/linearGradient/self-recursive-xlink-href.svg"><img src="../../cases/suites/resvg-expected/paint-servers/linearGradient/self-recursive-xlink-href.svg" alt="linearGradient: self-recursive-xlink-href" width="96"></a><br><sub>linearGradient: self-recursive-xlink-href</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/paint-servers/linearGradient/spreadMethod=reflect.svg"><img src="../../cases/suites/resvg-expected/paint-servers/linearGradient/spreadMethod=reflect.svg" alt="linearGradient: spreadMethod=reflect" width="96"></a><br><sub>linearGradient: spreadMethod=reflect</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/paint-servers/pattern/patternContentUnits=objectBoundingBox.svg"><img src="../../cases/suites/resvg-expected/paint-servers/pattern/patternContentUnits=objectBoundingBox.svg" alt="pattern: patternContentUnits=objectBoundingBox" width="96"></a><br><sub>pattern: patternContentUnits=objectBoundingBox</sub></td>
</tr>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/paint-servers/pattern/simple-case.svg"><img src="../../cases/suites/resvg-expected/paint-servers/pattern/simple-case.svg" alt="pattern: simple-case" width="96"></a><br><sub>pattern: simple-case</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/paint-servers/pattern/with-patternTransform.svg"><img src="../../cases/suites/resvg-expected/paint-servers/pattern/with-patternTransform.svg" alt="pattern: with-patternTransform" width="96"></a><br><sub>pattern: with-patternTransform</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/paint-servers/pattern/with-viewBox.svg"><img src="../../cases/suites/resvg-expected/paint-servers/pattern/with-viewBox.svg" alt="pattern: with-viewBox" width="96"></a><br><sub>pattern: with-viewBox</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/paint-servers/radialGradient/default-attributes.svg"><img src="../../cases/suites/resvg-expected/paint-servers/radialGradient/default-attributes.svg" alt="radialGradient: default-attributes" width="96"></a><br><sub>radialGradient: default-attributes</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/paint-servers/radialGradient/focal-point-correction.svg"><img src="../../cases/suites/resvg-expected/paint-servers/radialGradient/focal-point-correction.svg" alt="radialGradient: focal-point-correction" width="96"></a><br><sub>radialGradient: focal-point-correction</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/paint-servers/radialGradient/stops-via-xlink-href.svg"><img src="../../cases/suites/resvg-expected/paint-servers/radialGradient/stops-via-xlink-href.svg" alt="radialGradient: stops-via-xlink-href" width="96"></a><br><sub>radialGradient: stops-via-xlink-href</sub></td>
</tr>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/paint-servers/stop/offset-clamping.svg"><img src="../../cases/suites/resvg-expected/paint-servers/stop/offset-clamping.svg" alt="stop: offset-clamping" width="96"></a><br><sub>stop: offset-clamping</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/paint-servers/stop/stop-color-with-currentColor-1.svg"><img src="../../cases/suites/resvg-expected/paint-servers/stop/stop-color-with-currentColor-1.svg" alt="stop: stop-color-with-currentColor-1" width="96"></a><br><sub>stop: stop-color-with-currentColor-1</sub></td>
</tr>
</table>

### Lines and markers

6 pictures: dashes, and arrowheads on a path.

<table>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/painting/color/inherit.svg"><img src="../../cases/suites/resvg-expected/painting/color/inherit.svg" alt="color: inherit" width="96"></a><br><sub>color: inherit</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/painting/context/in-marker.svg"><img src="../../cases/suites/resvg-expected/painting/context/in-marker.svg" alt="context: in-marker" width="96"></a><br><sub>context: in-marker</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/painting/marker/only-marker-mid.svg"><img src="../../cases/suites/resvg-expected/painting/marker/only-marker-mid.svg" alt="marker: only-marker-mid" width="96"></a><br><sub>marker: only-marker-mid</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/painting/marker/orient=auto-on-M-L.svg"><img src="../../cases/suites/resvg-expected/painting/marker/orient=auto-on-M-L.svg" alt="marker: orient=auto-on-M-L" width="96"></a><br><sub>marker: orient=auto-on-M-L</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/painting/marker/with-viewBox-1.svg"><img src="../../cases/suites/resvg-expected/painting/marker/with-viewBox-1.svg" alt="marker: with-viewBox-1" width="96"></a><br><sub>marker: with-viewBox-1</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/painting/stroke-dasharray/comma-ws-separator.svg"><img src="../../cases/suites/resvg-expected/painting/stroke-dasharray/comma-ws-separator.svg" alt="stroke-dasharray: comma-ws-separator" width="96"></a><br><sub>stroke-dasharray: comma-ws-separator</sub></td>
</tr>
</table>

### Shapes

22 pictures: circles, rectangles, lines and curves.

<table>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/circle/negative-r-attribute.svg"><img src="../../cases/suites/resvg-expected/shapes/circle/negative-r-attribute.svg" alt="circle: negative-r-attribute" width="96"></a><br><sub>circle: negative-r-attribute</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/circle/simple-case.svg"><img src="../../cases/suites/resvg-expected/shapes/circle/simple-case.svg" alt="circle: simple-case" width="96"></a><br><sub>circle: simple-case</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/ellipse/percent-values.svg"><img src="../../cases/suites/resvg-expected/shapes/ellipse/percent-values.svg" alt="ellipse: percent-values" width="96"></a><br><sub>ellipse: percent-values</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/ellipse/simple-case.svg"><img src="../../cases/suites/resvg-expected/shapes/ellipse/simple-case.svg" alt="ellipse: simple-case" width="96"></a><br><sub>ellipse: simple-case</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/line/simple-case.svg"><img src="../../cases/suites/resvg-expected/shapes/line/simple-case.svg" alt="line: simple-case" width="96"></a><br><sub>line: simple-case</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/line/with-transform.svg"><img src="../../cases/suites/resvg-expected/shapes/line/with-transform.svg" alt="line: with-transform" width="96"></a><br><sub>line: with-transform</sub></td>
</tr>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/path/M-C-S.svg"><img src="../../cases/suites/resvg-expected/shapes/path/M-C-S.svg" alt="path: M-C-S" width="96"></a><br><sub>path: M-C-S</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/path/M-L-Z-A.svg"><img src="../../cases/suites/resvg-expected/shapes/path/M-L-Z-A.svg" alt="path: M-L-Z-A" width="96"></a><br><sub>path: M-L-Z-A</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/path/M-Q-T.svg"><img src="../../cases/suites/resvg-expected/shapes/path/M-Q-T.svg" alt="path: M-Q-T" width="96"></a><br><sub>path: M-Q-T</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/path/invalid-data-in-L.svg"><img src="../../cases/suites/resvg-expected/shapes/path/invalid-data-in-L.svg" alt="path: invalid-data-in-L" width="96"></a><br><sub>path: invalid-data-in-L</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/path/multi-line-data.svg"><img src="../../cases/suites/resvg-expected/shapes/path/multi-line-data.svg" alt="path: multi-line-data" width="96"></a><br><sub>path: multi-line-data</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/path/no-commawsp-between-arc-flags.svg"><img src="../../cases/suites/resvg-expected/shapes/path/no-commawsp-between-arc-flags.svg" alt="path: no-commawsp-between-arc-flags" width="96"></a><br><sub>path: no-commawsp-between-arc-flags</sub></td>
</tr>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/path/numeric-character-references.svg"><img src="../../cases/suites/resvg-expected/shapes/path/numeric-character-references.svg" alt="path: numeric-character-references" width="96"></a><br><sub>path: numeric-character-references</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/polygon/ignore-odd-points.svg"><img src="../../cases/suites/resvg-expected/shapes/polygon/ignore-odd-points.svg" alt="polygon: ignore-odd-points" width="96"></a><br><sub>polygon: ignore-odd-points</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/polygon/simple-case.svg"><img src="../../cases/suites/resvg-expected/shapes/polygon/simple-case.svg" alt="polygon: simple-case" width="96"></a><br><sub>polygon: simple-case</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/polyline/simple-case.svg"><img src="../../cases/suites/resvg-expected/shapes/polyline/simple-case.svg" alt="polyline: simple-case" width="96"></a><br><sub>polyline: simple-case</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/polyline/stop-processing-on-invalid-data.svg"><img src="../../cases/suites/resvg-expected/shapes/polyline/stop-processing-on-invalid-data.svg" alt="polyline: stop-processing-on-invalid-data" width="96"></a><br><sub>polyline: stop-processing-on-invalid-data</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/rect/negative-width-attribute-processing.svg"><img src="../../cases/suites/resvg-expected/shapes/rect/negative-width-attribute-processing.svg" alt="rect: negative-width-attribute-processing" width="96"></a><br><sub>rect: negative-width-attribute-processing</sub></td>
</tr>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/rect/percentage-values-1.svg"><img src="../../cases/suites/resvg-expected/shapes/rect/percentage-values-1.svg" alt="rect: percentage-values-1" width="96"></a><br><sub>rect: percentage-values-1</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/rect/rounded-rect.svg"><img src="../../cases/suites/resvg-expected/shapes/rect/rounded-rect.svg" alt="rect: rounded-rect" width="96"></a><br><sub>rect: rounded-rect</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/rect/rx-attribute-clamping.svg"><img src="../../cases/suites/resvg-expected/shapes/rect/rx-attribute-clamping.svg" alt="rect: rx-attribute-clamping" width="96"></a><br><sub>rect: rx-attribute-clamping</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/shapes/rect/simple-case.svg"><img src="../../cases/suites/resvg-expected/shapes/rect/simple-case.svg" alt="rect: simple-case" width="96"></a><br><sub>rect: simple-case</sub></td>
</tr>
</table>

### Structure

38 pictures: groups, copies, styles and nested drawings.

<table>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/a/inside-text.svg"><img src="../../cases/suites/resvg-expected/structure/a/inside-text.svg" alt="a: inside-text" width="96"></a><br><sub>a: inside-text</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/a/on-shape.svg"><img src="../../cases/suites/resvg-expected/structure/a/on-shape.svg" alt="a: on-shape" width="96"></a><br><sub>a: on-shape</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/defs/out-of-order.svg"><img src="../../cases/suites/resvg-expected/structure/defs/out-of-order.svg" alt="defs: out-of-order" width="96"></a><br><sub>defs: out-of-order</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/defs/simple-case.svg"><img src="../../cases/suites/resvg-expected/structure/defs/simple-case.svg" alt="defs: simple-case" width="96"></a><br><sub>defs: simple-case</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/image/external-png.svg"><img src="../../cases/suites/resvg-expected/structure/image/external-png.svg" alt="image: external-png" width="96"></a><br><sub>image: external-png</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/image/url-to-png.svg"><img src="../../cases/suites/resvg-expected/structure/image/url-to-png.svg" alt="image: url-to-png" width="96"></a><br><sub>image: url-to-png</sub></td>
</tr>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/style-attribute/comments.svg"><img src="../../cases/suites/resvg-expected/structure/style-attribute/comments.svg" alt="style-attribute: comments" width="96"></a><br><sub>style-attribute: comments</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/style-attribute/simple-case.svg"><img src="../../cases/suites/resvg-expected/structure/style-attribute/simple-case.svg" alt="style-attribute: simple-case" width="96"></a><br><sub>style-attribute: simple-case</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/style/external-CSS.svg"><img src="../../cases/suites/resvg-expected/structure/style/external-CSS.svg" alt="style: external-CSS" width="96"></a><br><sub>style: external-CSS</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/style/style-inside-CDATA.svg"><img src="../../cases/suites/resvg-expected/structure/style/style-inside-CDATA.svg" alt="style: style-inside-CDATA" width="96"></a><br><sub>style: style-inside-CDATA</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/svg/attribute-value-via-ENTITY-reference.svg"><img src="../../cases/suites/resvg-expected/structure/svg/attribute-value-via-ENTITY-reference.svg" alt="svg: attribute-value-via-ENTITY-reference" width="96"></a><br><sub>svg: attribute-value-via-ENTITY-reference</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/svg/elements-via-ENTITY-reference-1.svg"><img src="../../cases/suites/resvg-expected/structure/svg/elements-via-ENTITY-reference-1.svg" alt="svg: elements-via-ENTITY-reference-1" width="96"></a><br><sub>svg: elements-via-ENTITY-reference-1</sub></td>
</tr>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/svg/explicit-svg-namespace.svg"><img src="../../cases/suites/resvg-expected/structure/svg/explicit-svg-namespace.svg" alt="svg: explicit-svg-namespace" width="96"></a><br><sub>svg: explicit-svg-namespace</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/svg/funcIRI-with-quotes.svg"><img src="../../cases/suites/resvg-expected/structure/svg/funcIRI-with-quotes.svg" alt="svg: funcIRI-with-quotes" width="96"></a><br><sub>svg: funcIRI-with-quotes</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/svg/mixed-namespaces.svg"><img src="../../cases/suites/resvg-expected/structure/svg/mixed-namespaces.svg" alt="svg: mixed-namespaces" width="96"></a><br><sub>svg: mixed-namespaces</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/svg/nested-svg-with-rect-and-percent-values.svg"><img src="../../cases/suites/resvg-expected/structure/svg/nested-svg-with-rect-and-percent-values.svg" alt="svg: nested-svg-with-rect-and-percent-values" width="96"></a><br><sub>svg: nested-svg-with-rect-and-percent-values</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/svg/nested-svg-with-viewBox.svg"><img src="../../cases/suites/resvg-expected/structure/svg/nested-svg-with-viewBox.svg" alt="svg: nested-svg-with-viewBox" width="96"></a><br><sub>svg: nested-svg-with-viewBox</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/svg/nested-svg.svg"><img src="../../cases/suites/resvg-expected/structure/svg/nested-svg.svg" alt="svg: nested-svg" width="96"></a><br><sub>svg: nested-svg</sub></td>
</tr>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/svg/no-size.svg"><img src="../../cases/suites/resvg-expected/structure/svg/no-size.svg" alt="svg: no-size" width="96"></a><br><sub>svg: no-size</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/svg/preserveAspectRatio=xMidYMid-slice.svg"><img src="../../cases/suites/resvg-expected/structure/svg/preserveAspectRatio=xMidYMid-slice.svg" alt="svg: preserveAspectRatio=xMidYMid-slice" width="96"></a><br><sub>svg: preserveAspectRatio=xMidYMid-slice</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/svg/viewBox-not-at-zero-pos.svg"><img src="../../cases/suites/resvg-expected/structure/svg/viewBox-not-at-zero-pos.svg" alt="svg: viewBox-not-at-zero-pos" width="96"></a><br><sub>svg: viewBox-not-at-zero-pos</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/switch/requiredFeatures.svg"><img src="../../cases/suites/resvg-expected/structure/switch/requiredFeatures.svg" alt="switch: requiredFeatures" width="96"></a><br><sub>switch: requiredFeatures</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/switch/systemLanguage.svg"><img src="../../cases/suites/resvg-expected/structure/switch/systemLanguage.svg" alt="switch: systemLanguage" width="96"></a><br><sub>switch: systemLanguage</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/symbol/simple-case.svg"><img src="../../cases/suites/resvg-expected/structure/symbol/simple-case.svg" alt="symbol: simple-case" width="96"></a><br><sub>symbol: simple-case</sub></td>
</tr>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/symbol/with-viewBox.svg"><img src="../../cases/suites/resvg-expected/structure/symbol/with-viewBox.svg" alt="symbol: with-viewBox" width="96"></a><br><sub>symbol: with-viewBox</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/transform-origin/center.svg"><img src="../../cases/suites/resvg-expected/structure/transform-origin/center.svg" alt="transform-origin: center" width="96"></a><br><sub>transform-origin: center</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/transform-origin/on-text.svg"><img src="../../cases/suites/resvg-expected/structure/transform-origin/on-text.svg" alt="transform-origin: on-text" width="96"></a><br><sub>transform-origin: on-text</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/transform/matrix.svg"><img src="../../cases/suites/resvg-expected/structure/transform/matrix.svg" alt="transform: matrix" width="96"></a><br><sub>transform: matrix</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/transform/rotate-at-position.svg"><img src="../../cases/suites/resvg-expected/structure/transform/rotate-at-position.svg" alt="transform: rotate-at-position" width="96"></a><br><sub>transform: rotate-at-position</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/transform/transform-list.svg"><img src="../../cases/suites/resvg-expected/structure/transform/transform-list.svg" alt="transform: transform-list" width="96"></a><br><sub>transform: transform-list</sub></td>
</tr>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/use/href-without-the-xlink-namespace.svg"><img src="../../cases/suites/resvg-expected/structure/use/href-without-the-xlink-namespace.svg" alt="use: href-without-the-xlink-namespace" width="96"></a><br><sub>use: href-without-the-xlink-namespace</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/use/indirect.svg"><img src="../../cases/suites/resvg-expected/structure/use/indirect.svg" alt="use: indirect" width="96"></a><br><sub>use: indirect</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/use/recursive.svg"><img src="../../cases/suites/resvg-expected/structure/use/recursive.svg" alt="use: recursive" width="96"></a><br><sub>use: recursive</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/use/self-recursive.svg"><img src="../../cases/suites/resvg-expected/structure/use/self-recursive.svg" alt="use: self-recursive" width="96"></a><br><sub>use: self-recursive</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/use/simple-case.svg"><img src="../../cases/suites/resvg-expected/structure/use/simple-case.svg" alt="use: simple-case" width="96"></a><br><sub>use: simple-case</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/use/with-currentColor.svg"><img src="../../cases/suites/resvg-expected/structure/use/with-currentColor.svg" alt="use: with-currentColor" width="96"></a><br><sub>use: with-currentColor</sub></td>
</tr>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/use/xlink-to-an-external-file.svg"><img src="../../cases/suites/resvg-expected/structure/use/xlink-to-an-external-file.svg" alt="use: xlink-to-an-external-file" width="96"></a><br><sub>use: xlink-to-an-external-file</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/structure/use/xlink-to-svg-element-with-viewBox.svg"><img src="../../cases/suites/resvg-expected/structure/use/xlink-to-svg-element-with-viewBox.svg" alt="use: xlink-to-svg-element-with-viewBox" width="96"></a><br><sub>use: xlink-to-svg-element-with-viewBox</sub></td>
</tr>
</table>

### Text

18 pictures: on a line, along a curve, and turned.

<table>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/text/dominant-baseline/central.svg"><img src="../../cases/suites/resvg-expected/text/dominant-baseline/central.svg" alt="dominant-baseline: central" width="96"></a><br><sub>dominant-baseline: central</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/text/dominant-baseline/middle.svg"><img src="../../cases/suites/resvg-expected/text/dominant-baseline/middle.svg" alt="dominant-baseline: middle" width="96"></a><br><sub>dominant-baseline: middle</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/text/text-anchor/middle-on-text.svg"><img src="../../cases/suites/resvg-expected/text/text-anchor/middle-on-text.svg" alt="text-anchor: middle-on-text" width="96"></a><br><sub>text-anchor: middle-on-text</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/text/text/escaped-text-1.svg"><img src="../../cases/suites/resvg-expected/text/text/escaped-text-1.svg" alt="text: escaped-text-1" width="96"></a><br><sub>text: escaped-text-1</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/text/text/escaped-text-2.svg"><img src="../../cases/suites/resvg-expected/text/text/escaped-text-2.svg" alt="text: escaped-text-2" width="96"></a><br><sub>text: escaped-text-2</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/text/text/escaped-text-3.svg"><img src="../../cases/suites/resvg-expected/text/text/escaped-text-3.svg" alt="text: escaped-text-3" width="96"></a><br><sub>text: escaped-text-3</sub></td>
</tr>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/text/text/escaped-text-4.svg"><img src="../../cases/suites/resvg-expected/text/text/escaped-text-4.svg" alt="text: escaped-text-4" width="96"></a><br><sub>text: escaped-text-4</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/text/text/rotate.svg"><img src="../../cases/suites/resvg-expected/text/text/rotate.svg" alt="text: rotate" width="96"></a><br><sub>text: rotate</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/text/text/simple-case.svg"><img src="../../cases/suites/resvg-expected/text/text/simple-case.svg" alt="text: simple-case" width="96"></a><br><sub>text: simple-case</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/text/text/x-and-y-with-multiple-values.svg"><img src="../../cases/suites/resvg-expected/text/text/x-and-y-with-multiple-values.svg" alt="text: x-and-y-with-multiple-values" width="96"></a><br><sub>text: x-and-y-with-multiple-values</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/text/text/xml-lang=ja.svg"><img src="../../cases/suites/resvg-expected/text/text/xml-lang=ja.svg" alt="text: xml-lang=ja" width="96"></a><br><sub>text: xml-lang=ja</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/text/text/xml-space.svg"><img src="../../cases/suites/resvg-expected/text/text/xml-space.svg" alt="text: xml-space" width="96"></a><br><sub>text: xml-space</sub></td>
</tr>
<tr>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/text/textPath/simple-case.svg"><img src="../../cases/suites/resvg-expected/text/textPath/simple-case.svg" alt="textPath: simple-case" width="96"></a><br><sub>textPath: simple-case</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/text/textPath/startOffset=30.svg"><img src="../../cases/suites/resvg-expected/text/textPath/startOffset=30.svg" alt="textPath: startOffset=30" width="96"></a><br><sub>textPath: startOffset=30</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/text/textPath/with-path.svg"><img src="../../cases/suites/resvg-expected/text/textPath/with-path.svg" alt="textPath: with-path" width="96"></a><br><sub>textPath: with-path</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/text/tspan/mixed-xml-space-1.svg"><img src="../../cases/suites/resvg-expected/text/tspan/mixed-xml-space-1.svg" alt="tspan: mixed-xml-space-1" width="96"></a><br><sub>tspan: mixed-xml-space-1</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/text/tspan/nested.svg"><img src="../../cases/suites/resvg-expected/text/tspan/nested.svg" alt="tspan: nested" width="96"></a><br><sub>tspan: nested</sub></td>
<td width="16%" align="center" valign="top"><a href="../../cases/suites/resvg-expected/text/tspan/with-dy.svg"><img src="../../cases/suites/resvg-expected/text/tspan/with-dy.svg" alt="tspan: with-dy" width="96"></a><br><sub>tspan: with-dy</sub></td>
</tr>
</table>

---

Previous: [Letters, colors and lines](design.md) · [All subjects](../gallery.md)
