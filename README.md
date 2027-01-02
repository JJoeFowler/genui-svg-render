# genui-svg-render

**Turns the drawings ChatGPT makes in its answers into ordinary SVG pictures.** It's a library for people who write programs that save, export or show ChatGPT chats. There is one package for TypeScript and JavaScript and one for Python, and both are built to give the same picture for the same drawing. **Not published yet:** no version is on npm or PyPI.

Ask ChatGPT for a diagram, a chart or a clock face, and it can draw one right in its answer. What it writes looks a lot like SVG, the usual format for drawings on the web, but it's a small program that browsers and image viewers can't read. Take the answer out of ChatGPT, and you have a block of code instead of a picture. This library safely works out what the program draws, and gives you the picture.

**Below are eleven drawings that ChatGPT made and this library turned into SVG pictures.** We picked them because they show movement well. They aren't meant as the best ones: many of the still drawings are just as good, and which you like most is a matter of taste. The solar system moves as ChatGPT wrote it. The other ten were still pictures, and we added the movement to show what an SVG can do. In the comic, we also changed some of the words, so that the story makes more sense. Click a drawing to see it full size.

**[See the gallery: all 165 drawings, sorted by subject](docs/gallery.md)**

<!-- The pictures are written by tools/gallery/make_gallery.py. -->

<table>
<tr>
<td colspan="2" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/docs/images/gallery-changed/pomeranian-engineering.svg"><img src="docs/images/gallery-changed/pomeranian-engineering.svg" alt="A comic in four panels: a small dog in glasses shows off a treat dispenser, and a second dog tests it more than planned." width="800"></a><br><b>Pomeranian engineering</b></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/cases/gallery/moving-solar-system.svg"><img src="cases/gallery/moving-solar-system.svg" alt="The eight planets circle the sun, and a small moon circles the Earth. Sizes and distances aren&#x27;t to scale." width="390"></a><br><b>The solar system, moving</b></td>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/docs/images/gallery-changed/dragon-curve.svg"><img src="docs/images/gallery-changed/dragon-curve.svg" alt="One long line, bent by the same simple rule over and over, makes the shape of a dragon." width="390"></a><br><b>Dragon curve</b></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/docs/images/gallery-changed/lorenz-butterfly.svg"><img src="docs/images/gallery-changed/lorenz-butterfly.svg" alt="The path of a chaotic system. It never settles, and it looks like the wings of a butterfly." width="390"></a><br><b>The Lorenz butterfly</b></td>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/docs/images/gallery-changed/spirograph.svg"><img src="docs/images/gallery-changed/spirograph.svg" alt="A curve drawn by wheels that roll on each other, with the small machine in the corner." width="390"></a><br><b>Spirograph</b></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/docs/images/gallery-changed/planetary-gears.svg"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/gallery-dark/changed/planetary-gears.svg"><img src="docs/images/gallery-changed/planetary-gears.svg" alt="A gear in the middle, three around it and a ring outside, with the number of teeth of each." width="390"></picture></a><br><b>Planetary gears</b></td>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/docs/images/gallery-changed/pocket-watch-mechanism.svg"><img src="docs/images/gallery-changed/pocket-watch-mechanism.svg" alt="An open pocket watch with its wheels, screws and plates, and labels for the main parts." width="390"></a><br><b>Inside a pocket watch</b></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/docs/images/gallery-changed/inside-a-honeycomb.svg"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/gallery-dark/changed/inside-a-honeycomb.svg"><img src="docs/images/gallery-changed/inside-a-honeycomb.svg" alt="A piece of honeycomb with three bees. Labels point to the honey, the pollen and the cells with young bees." width="390"></picture></a><br><b>Inside a honeycomb</b></td>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/docs/images/gallery-changed/folding-a-paper-crane.svg"><img src="docs/images/gallery-changed/folding-a-paper-crane.svg" alt="Ten steps from a square of paper to a crane." width="390"></a><br><b>Folding a paper crane</b></td>
</tr>
<tr>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/docs/images/gallery-changed/peacock-window.svg"><img src="docs/images/gallery-changed/peacock-window.svg" alt="A peacock with its tail spread, in an arched window of colored glass." width="390"></a><br><b>Peacock in stained glass</b></td>
<td width="50%" align="center" valign="top"><a href="https://raw.githubusercontent.com/JJoeFowler/genui-svg-render/main/docs/images/gallery-changed/celestial-engine.svg"><img src="docs/images/gallery-changed/celestial-engine.svg" alt="A star clock with gears, feathers and an island in the middle. Below it are four small pictures: a maze, a tree, a dragon curve and a chaotic orbit." width="390"></a><br><b>The celestial engine</b></td>
</tr>
</table>

<!-- The end of the pictures. -->

## Why you'd want this library

**A ChatGPT drawing only works inside ChatGPT.** Save the chat, export it, or copy the answer into your notes, and where the diagram was, you find a block of code. This library gives you back the picture you saw:

- **Your saved chats keep their pictures,** even if the chat is deleted.
- **You get a real picture file.** It opens in any browser, can go into a web page or a document, and stays sharp at any size.
- **No browser is needed.** The library works the drawing out by itself, and never hands its code to JavaScript or Python to run.
- **You're told when a calculation or a loop can't be worked out,** and your program can keep the code instead.

### Who it's for

People who write programs that save, export, search or show ChatGPT chats, in TypeScript, JavaScript or Python. If you only want to save your own chats, you need a program that uses this library, not the library itself.

## An example, before and after

**Before.** This is a drawing the way ChatGPT writes one. The `{#each}` loop makes twelve petals from a single line, and each petal works out its own color and angle:

```text
<svg viewBox="0 0 200 200" width="200" height="200">
  {#each [0, 30, 60, 90, 120, 150, 180, 210, 240, 270, 300, 330] as angle}
    <ellipse cx="100" cy="52" rx="16" ry="40" fill={`hsl(${angle} 85% 62%)`}
      opacity="0.75" transform={`rotate(${angle} 100 100)`} />
  {/each}
  <circle cx="100" cy="100" r="20" fill="#fde68a" />
</svg>
```

**After.** This is what the library gives back, with nine of the twelve petals left out here to save space:

```xml
<svg viewBox="0 0 200 200" width="200" height="200" xmlns="http://www.w3.org/2000/svg"
     color="#1f2937" font-family="system-ui, …">
    <ellipse cx="100" cy="52" rx="16" ry="40" fill="hsl(0 85% 62%)"
      opacity="0.75" transform="rotate(0 100 100)" />
    <ellipse cx="100" cy="52" rx="16" ry="40" fill="hsl(30 85% 62%)"
      opacity="0.75" transform="rotate(30 100 100)" />
    <!-- … nine more petals … -->
    <ellipse cx="100" cy="52" rx="16" ry="40" fill="hsl(330 85% 62%)"
      opacity="0.75" transform="rotate(330 100 100)" />
  <circle cx="100" cy="100" r="20" fill="#fde68a" />
</svg>
```

The loop and the calculations are gone. In their place are twelve ordinary ellipses, each with its own color and angle worked out. The first line also gained what a separate SVG file needs: `xmlns`, which says that this is SVG, and a color and a font for anything that doesn't set its own.

**The picture.** Any browser can now draw it, and so can any image viewer that opens SVG:

<p align="center"><img src="docs/images/flower.svg" alt="A flower with twelve overlapping petals in the colors of the rainbow, around a pale yellow center" width="400"></p>

## How ChatGPT's drawings differ from SVG

SVG describes a finished picture: every circle, line and word is written out. ChatGPT writes instructions for making the picture, with loops, conditions and calculations. For example:

<table>
<tr><th width="36%">ChatGPT writes</th><th width="36%">The same in SVG</th><th width="28%">What happens</th></tr>
<tr>
<td valign="top">

```text
{#each [10, 30, 50] as x}
  <circle cx={x} cy="20" r="6" />
{/each}
```

</td>
<td valign="top">

```xml
<circle cx="10" cy="20" r="6" />
<circle cx="30" cy="20" r="6" />
<circle cx="50" cy="20" r="6" />
```

</td>
<td valign="top">

The list has three numbers, so the circle is drawn three times. Each time, `x` is the next number.

</td>
</tr>
</table>

**Most likely it does this to save tokens,** the pieces of text that a language model writes one by one. OpenAI gives that as a reason for the format of these answers as a whole. And it saves a lot. These are three drawings from our gallery, counted in characters:

| Drawing | ChatGPT wrote | Finished SVG | Times longer |
| --- | ---: | ---: | ---: |
| [Pomeranian engineering](docs/gallery/art.md#pomeranian-engineering), the comic above | 6,795 | 55,751 | 8 |
| [The Mandelbrot set](docs/gallery/mathematics.md#the-mandelbrot-set) | 3,142 | 836,973 | 266 |
| [Carpet and snowflake](docs/gallery/mathematics.md#carpet-and-snowflake) | 1,808 | 587,606 | 325 |

[How much longer the finished SVGs are](docs/how-much-longer.md) shows the 20 that grow the most, and the numbers for all 165.

[How ChatGPT's drawings differ from SVG](docs/how-the-drawings-differ.md) has more examples, and OpenAI's own reasons.

## How do we know the rules of ChatGPT's drawing language?

**We don't have the official rules. This library is reverse engineered.** ChatGPT writes its drawings in a language of its own, and we haven't found a page from OpenAI that explains it. So we worked the rules out from real drawings:

- **The code is in the chat.** A chat's own data holds each drawing just as ChatGPT wrote it.
- **Most of it comes from languages that are documented.** The calculations are JavaScript, and the loops and conditions look like those of Svelte, a tool for making web pages. So we can look up what each part should do, and we check the calculations against real JavaScript.
- **We don't guess the rest.** When a calculation or a loop holds something we haven't seen, the library refuses the drawing, instead of giving you a picture that may be wrong.

**What gives us confidence is testing, and a lot of it.** More than 4,000 tests check the library, with 165 real drawings by ChatGPT and the 302 pictures in them. [How it's tested](docs/how-its-tested.md) lists everything.

**So we expect it to handle most drawings, but maybe not all.** There can be rare cases that we don't know about or haven't tested, and OpenAI can change the language without telling anyone. If a drawing is refused or comes out wrong, [please report it](SUPPORT.md), so that we can fix it and add it to the tests. [How we know the format](docs/how-the-drawings-differ.md#how-we-know-the-format) has the details.

## How to use it

Give it the whole text of an answer, and you get back every drawing in it. In the examples, `answer` is that text as ChatGPT wrote it, with the code of the drawings still in it. The file you get from ChatGPT's data export holds it in this form.

In TypeScript or JavaScript ([full guide](typescript/)):

```ts
import { drawingsInAnswer } from "genui-svg-render";

for (const { svg, error } of drawingsInAnswer(answer)) {
    console.log(error ? `Refused: ${error.code}` : svg);
}
```

In Python ([full guide](python/)):

```python
from genui_svg_render import drawings_in_answer

for drawing in drawings_in_answer(answer):
    print(f"Refused: {drawing.error.code}" if drawing.error else drawing.svg)
```

Each drawing comes with its SVG as text, or with an `ExprError` that says why it couldn't be worked out. The whole answer matters, because ChatGPT often works out its numbers before the drawing begins. If you have just the drawing, from `<svg` to `</svg>`, `genuiSvgToSvg(drawing)` and `genui_svg_to_svg(drawing)` convert that alone.

[What a drawing may hold](docs/drawings.md) lists what works and what doesn't.

## How it works

<p align="center"><img src="docs/images/how-it-works.svg" alt="A flow chart. ChatGPT's drawing is taken apart. If the library doesn't know every part of its loops and formulas, the drawing is refused. Otherwise every value is worked out. If that fails or takes too much work, the drawing is refused as well. Otherwise it is tidied up into your picture." width="516"></p>

If you give it a whole answer, the library first finds every drawing in it, together with the values and loops that ChatGPT wrote around it. Each drawing then goes through these steps.

In the flower above, step 1 finds the loop and the two formulas in it. Step 2 goes round the loop twelve times and works out a color and an angle each time. Step 3 adds what a separate SVG file needs, such as the line that says it is SVG.

## Do TypeScript and Python give different results?

**No. The same drawing gives the same SVG in both,** character by character, apart from [a few rare exceptions](docs/how-its-tested.md#where-the-two-can-differ). For example, a letter can be so new that only one of the two languages knows its capital form.

That takes some care, because they are two separate programs, and neither calls the other. What keeps them the same is how we test them. Both must pass one shared set of tests, the **conformance suite.** It's plain data, not written in any programming language: more than 1,400 test cases, each with something to convert and the exact result it must give. This one, shortened a little, says that the answer must be 18 and 6:

```json
{"name": "groups-powers-before-products", "expr": "[2 * 3 ** 2, 7 % 4 * 2]", "value": [18, 6]}
```

**These tests are also our specification and our requirements, all in one.** They say exactly what the library must do, and check that it does. When a behavior is added or changed, its test case is too, and then both languages have to follow it. The suite includes every ChatGPT drawing in the gallery, harmful ones, and SVG files from another project. [How it's tested](docs/how-its-tested.md) explains it, and everything else that is checked.

**Do you need another language?** [Ask for it in a feature request](https://github.com/JJoeFowler/genui-svg-render/issues/new?template=feature-request.yml). A version in Go or Rust, for example, would have its specification and its tests from the first day, and would count as finished when it passes them all.

## Additional questions and answers

Click a question to see its answer.

<details>
<summary><b>Is it safe?</b></summary>

**Yes, for what it's made for: the drawings that ChatGPT makes for you.** ChatGPT draws to explain something, such as a chart or a machine, and you've already seen the drawing in your chat. The library turns that same drawing into a picture file. None of the 302 pictures in our [gallery](docs/gallery.md) that come from ChatGPT holds a script or loads anything from the internet. A language model writes the drawings, so we can't promise that it never happens.

**A drawing is as trustworthy as the source it comes from.** The library adds nothing of its own to it, and hands on what the drawing holds. So what matters is who wrote it:

| The drawing comes from | What that means |
| --- | --- |
| ChatGPT, in your own chat | This is what the library is for. Go ahead. |
| Somebody else, who writes in the same format | It's at your own risk, as with any file from a person you don't know. An SVG can hold a script or a link, and the library doesn't take them out. A script can run when the SVG is opened by itself in a browser or pasted into a web page. |

Converting a drawing is careful work in both cases. The library never hands the drawing to JavaScript or Python to run. It reads each expression itself, knows only a fixed list of harmless operations, and stops when a drawing asks for too much work. It has no dependencies, reads no files, and makes no network calls.

If you write a program that shows drawings from people you don't know, put the picture in an `<img>` element, where scripts never run. That's a good habit for any SVG. Also [set a lower limit](docs/drawings/how-long.md) on the work a drawing may ask for. [Drawings from other sources](docs/drawings/from-other-sources.md) says more.

</details>

<details>
<summary><b>Can I save my own chats with it?</b></summary>

Not directly. This is a library, a part that other programs are built with. You need a program that saves chats and uses it.

If you write such a program, [How to use it](#how-to-use-it) shows the few lines it takes. The library itself began inside one, [ai-chat-exporter](#where-it-comes-from).

</details>

<details>
<summary><b>Why can't I just save the code as an SVG file?</b></summary>

Because it isn't SVG yet. SVG has no loops or formulas, so a browser shows an error, a broken picture, or nothing at all. [How ChatGPT's drawings differ from SVG](docs/how-the-drawings-differ.md) shows what is different.

</details>

<details>
<summary><b>Does the picture look the same as in ChatGPT?</b></summary>

It's built from the same shapes, colors and numbers, so it should look like the one you saw. The letters can look a little different, because an SVG file doesn't bring its fonts with it. Your computer uses the ones it has.

ChatGPT's page also sets a color and a font for everything that doesn't choose its own. The library puts a dark gray and a plain font in their place, made for a white page.

If a picture comes out wrong, [please report it](SUPPORT.md).

</details>

<details>
<summary><b>What about buttons and sliders?</b></summary>

The library converts drawings only, which is everything inside `<svg>`. Buttons, sliders and the other parts of an answer are left to your program.

Some drawings change when you move a slider on ChatGPT's page. The library draws them the way the page first shows them. For that it needs the whole answer, because the slider's first value is written outside the drawing.

</details>

<details>
<summary><b>My drawing was refused. What now?</b></summary>

The `ExprError` you get has a code that says why. [The list of codes](docs/drawings/error-codes.md) explains each one.

**If the code is `unknown-name`,** the drawing uses a name that is defined elsewhere in ChatGPT's answer. Convert the whole answer instead of the drawing alone: [Names from outside the drawing](docs/drawings/names-from-outside.md) shows how. Most of ChatGPT's drawings need this. If you already do, the name may stand for something that only ChatGPT's page has.

**If the code is `too-much-work`,** see the next question.

**Otherwise** the drawing most likely uses something the library doesn't know yet.

Your program can show ChatGPT's code in place of the picture. And [please report the drawing](SUPPORT.md): it can become the next test case.

</details>

<details>
<summary><b>A drawing takes long, or is refused as too much work. What can I do?</b></summary>

We do our best to reproduce what ChatGPT showed. Its drawings can be wonderfully elaborate, so the limit on their work is high on purpose. An export can take a moment longer, and you get the picture you saw.

The library counts the work of a drawing in steps, and allows 85,000,000. That's five times what the heaviest real drawing we know needs. Your program can change the number, with `maxSteps` in TypeScript and `max_steps` in Python:

```text
genuiSvgToSvg(drawing, { maxSteps: 200_000_000 })
genui_svg_to_svg(drawing, max_steps=200_000_000)
```

- **Raise it,** for example to 200,000,000, when a drawing you want to see is refused with the code `too-much-work` and the message names this setting.
- **Lower it,** for example to 8,000,000, on a server, or when drawings come from people you don't know. A drawing that asks for too much is then refused sooner.

[How long a drawing may take](docs/drawings/how-long.md) has the times we measured.

</details>

<details>
<summary><b>What if ChatGPT changes how it draws?</b></summary>

Then some new drawings may be refused until the library learns about the change. OpenAI hasn't promised to keep the format as it is, and wouldn't have to tell anyone. Drawings you've already converted aren't affected, because they're ordinary SVG files.

</details>

<details>
<summary><b>Does it work with other chat programs?</b></summary>

It's made for ChatGPT. We know of no other chat program that writes its drawings this way.

</details>

<details>
<summary><b>What does the name mean?</b></summary>

*GenUI* is short for *generative UI*: text, charts and controls that a language model puts together for you as part of its answer. OpenAI calls its own version Intelligent UI. *SVG* is the format of the pictures, and to *render* is to make a picture out of a description.

</details>

## Find your way around

| If you want to | Go to |
| --- | --- |
| Use the library in TypeScript or JavaScript | [typescript/](typescript/) |
| Use it in Python | [python/](python/) |
| See what the drawings look like | [Picture gallery](docs/gallery.md) |
| Understand ChatGPT's way of drawing | [How ChatGPT's drawings differ from SVG](docs/how-the-drawings-differ.md) |
| See how much shorter ChatGPT's way of drawing is | [How much longer the finished SVGs are](docs/how-much-longer.md) |
| Know what a drawing may contain | [What a drawing may hold](docs/drawings.md) |
| Know how the library is checked | [How it's tested](docs/how-its-tested.md) |
| See or add the examples both packages must pass | [cases/](cases/) |
| Change something | [CONTRIBUTING.md](CONTRIBUTING.md), and the style guides in [docs/style/](docs/style/) |

## Where it comes from

The TypeScript evaluator and renderer began as work contributed to [ai-chat-exporter](https://github.com/nikolaylosev/ai-chat-exporter), under the MIT License. Thanks to Nikolay Losev for that project and for improving the evaluator in [ai-chat-exporter#86](https://github.com/nikolaylosev/ai-chat-exporter/pull/86).

## Contributing

Bug reports, questions, ideas, and pull requests are welcome; [CONTRIBUTING.md](CONTRIBUTING.md) explains how. Please report security problems privately, as [SECURITY.md](SECURITY.md) describes.

## License

[MIT](LICENSE). Copyright (c) 2027 Joe Fowler. Material from other sources keeps its own terms, stated with it: the [Code of Conduct](CODE_OF_CONDUCT.md) is adapted from the Contributor Covenant, under its Creative Commons license, and [THIRD_PARTY_NOTICES](THIRD_PARTY_NOTICES) holds the notices of the code the packages build on. The SVG files under `cases/suites/` come from resvg, under the license beside them.
