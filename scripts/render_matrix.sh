#!/usr/bin/env bash
set -eu

exec node - "$0" "$@" <<'JS'
const { mkdir, stat } = require('node:fs/promises');
const { createRequire } = require('node:module');
const { basename, dirname, extname, resolve } = require('node:path');
const { pathToFileURL } = require('node:url');

const widths = [320, 375, 390, 414, 768, 1024, 1280, 1440];
const themes = ['light', 'dark'];
const sampleLimit = 5;
const usage = 'Usage: scripts/render_matrix.sh <page.html>... [--out-dir <directory>]';

function measurePage(sampleLimit) {
  const root = document.documentElement;
  const pageWidth = window.innerWidth;
  const documentWidth = root.scrollWidth;
  const pageHeight = Math.max(root.scrollHeight, window.innerHeight);
  const styles = new Map();
  function style(element) {
    if (!styles.has(element)) styles.set(element, getComputedStyle(element));
    return styles.get(element);
  }

  function isVisible(element) {
    if (style(element).visibility !== 'visible') return false;
    for (let parent = element; parent; parent = parent.parentElement) {
      const css = style(parent);
      if (css.display === 'none' || Number(css.opacity) === 0) return false;
    }
    return true;
  }

  function textSize(element, css) {
    let size = parseFloat(css.fontSize);
    if (element instanceof SVGTextContentElement) {
      const matrix = element.getScreenCTM();
      return matrix ? size * Math.hypot(matrix.c, matrix.d) : size;
    }
    // HTML font-size is computed before CSS zoom and transforms.
    for (let parent = element; parent; parent = parent.parentElement) {
      const current = style(parent);
      const zoom = parseFloat(current.zoom);
      if (Number.isFinite(zoom)) size *= zoom;
      if (current.transform !== 'none') {
        const matrix = new DOMMatrixReadOnly(current.transform);
        size *= Math.hypot(matrix.m21, matrix.m22, matrix.m23);
      }
    }
    return size;
  }

  const runs = [];
  const samples = { smallText: [], oversizedSvgText: [], clippedFigures: [] };
  let oversizedSvgText = 0;
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  const nonPaintingSvg = 'defs, symbol, clipPath, mask, marker, pattern';

  function excerpt(text) {
    return Array.from(text.trim().replace(/\s+/g, ' ')).slice(0, 40).join('');
  }

  function addSample(check, text, measurement) {
    if (samples[check].length < sampleLimit) {
      samples[check].push({ check, text, ...measurement });
    }
  }

  function addRun(size, boxes, element, text, pseudo) {
    let opacity = pseudo ? Number(pseudo.opacity) : 1;
    for (let parent = element; parent; parent = parent.parentElement) {
      opacity *= Number(style(parent).opacity);
    }
    if (element instanceof SVGTextContentElement) opacity *= Number(style(element).fillOpacity);
    runs.push({
      size,
      text: excerpt(text),
      opacity,
      rects: boxes.map(box => ({
        left: box.left + window.scrollX,
        top: box.top + window.scrollY,
        right: box.right + window.scrollX,
        bottom: box.bottom + window.scrollY,
      })),
    });
  }

  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const element = node.parentElement;
    if (!node.textContent.trim() || !isVisible(element)) continue;

    if (element instanceof SVGTextContentElement) {
      if (element.closest(nonPaintingSvg)) continue;
      const box = element.getBoundingClientRect();
      if (!box.width || !box.height) continue;
      const size = textSize(element, style(element));
      addRun(size, [box], element, node.textContent);

      const step = element.closest('.lesson-steps > li, ol.steps > li');
      const heading = step?.querySelector('h3, .body > b');
      if (heading && isVisible(heading)) {
        const headingPx = textSize(heading, style(heading));
        if (size > headingPx) {
          oversizedSvgText++;
          addSample('oversizedSvgText', excerpt(node.textContent), { sizePx: size, headingPx });
        }
      }
      continue;
    }
    if (element instanceof SVGElement) continue;

    range.selectNodeContents(node);
    const boxes = Array.from(range.getClientRects()).filter(box => box.width && box.height);
    if (boxes.length) addRun(textSize(element, style(element)), boxes, element, node.textContent);
  }

  for (const element of document.body.querySelectorAll('*')) {
    if (element instanceof SVGElement || !isVisible(element)) continue;
    for (const pseudo of ['::before', '::after', '::marker']) {
      const css = getComputedStyle(element, pseudo);
      const listMarker = pseudo === '::marker' && css.content === 'normal'
        && style(element).display === 'list-item' && style(element).listStyleType !== 'none';
      const hasText = /^["']/.test(css.content) && !/^["']\s*["']$/.test(css.content);
      const hasCounter = /^counters?\(/.test(css.content);
      if (!(listMarker || hasText || hasCounter) || css.display === 'none'
        || css.visibility !== 'visible' || Number(css.opacity) === 0) continue;

      const size = textSize(element, css);
      const bounds = element.getBoundingClientRect();
      const height = parseFloat(css.height) || parseFloat(style(element).lineHeight) || size * 1.5;
      const width = parseFloat(css.width) || size * 1.5;
      let left = bounds.left + (parseFloat(css.marginLeft) || 0);
      let top = bounds.top + (parseFloat(css.marginTop) || 0);
      if (pseudo === '::marker' && style(element).listStylePosition === 'outside') left -= width;
      if (pseudo === '::after') {
        left = bounds.right - width;
        top = bounds.bottom - height;
      }
      const text = hasText ? css.content.slice(1, -1) : (element.textContent.trim() || css.content);
      addRun(size, [{ left, top, right: left + width, bottom: top + height }], element, text, css);
    }
  }

  const sizes = runs.map(run => run.size);
  const smallRuns = runs.filter(run => run.size < 13);
  for (const { size, text } of smallRuns.slice(0, sampleLimit)) {
    addSample('smallText', text, { sizePx: size });
  }

  function isClipped(box, firstParent) {
    if (box.left < 0 || box.right > pageWidth || box.top < 0 || box.bottom > pageHeight) {
      return true;
    }

    // Ancestor client dimensions are rounded to whole pixels.
    const tolerance = 0.5;

    for (let parent = firstParent; parent && parent !== root; parent = parent.parentElement) {
      const css = style(parent);
      const clipsX = css.overflowX !== 'visible';
      const clipsY = css.overflowY !== 'visible';
      if (!clipsX && !clipsY) continue;

      const bounds = parent.getBoundingClientRect();
      const isSvg = parent instanceof SVGElement;
      const left = isSvg ? bounds.left : bounds.left + parent.clientLeft;
      const top = isSvg ? bounds.top : bounds.top + parent.clientTop;
      const right = isSvg ? bounds.right : left + parent.clientWidth;
      const bottom = isSvg ? bounds.bottom : top + parent.clientHeight;
      if (clipsX && (box.left < left - tolerance || box.right > right + tolerance)) return true;
      if (clipsY && (box.top < top - tolerance || box.bottom > bottom + tolerance)) return true;
    }
    return false;
  }

  const figures = document.querySelectorAll('img, svg:not(svg svg)');
  const svgParts = 'text, path, circle, ellipse, rect, line, polygon, polyline, image, use, foreignObject';
  let clippedFigures = 0;
  for (const figure of figures) {
    const bounds = figure.getBoundingClientRect();
    if (!isVisible(figure) || !bounds.width || !bounds.height) continue;
    const clipped = isClipped(bounds, figure.parentElement)
      ? figure
      : Array.from(figure.querySelectorAll(svgParts)).find(part => {
        if (part.closest(nonPaintingSvg) || !isVisible(part)) return false;
        const box = part.getBoundingClientRect();
        return (box.width || box.height) && isClipped(box, part.parentElement);
      });
    if (!clipped) continue;
    clippedFigures++;
    if (samples.clippedFigures.length < sampleLimit) {
      const box = clipped === figure ? bounds : clipped.getBoundingClientRect();
      const label = clipped.textContent.trim()
        || figure.getAttribute('aria-label')?.trim() || figure.getAttribute('alt')?.trim()
        || figure.closest('figure')?.querySelector('figcaption')?.textContent.trim() || figure.localName;
      addSample('clippedFigures', excerpt(label), { widthPx: box.width, heightPx: box.height });
    }
  }

  const metrics = {
    documentWidth,
    viewportWidth: pageWidth,
    overflowPx: Math.max(0, documentWidth - pageWidth),
    smallText: smallRuns.length,
    minTextPx: sizes.length ? Math.min(...sizes) : null,
    oversizedSvgText,
    clippedFigures,
    emptyBlocks: Array.from(document.querySelectorAll('header, section')).filter(
      element => !isVisible(element) || !element.innerText.trim()
    ).length,
  };
  return { metrics, runs, samples };
}

function inkStyle(htmlColor, svgColor) {
  return `
    *, *::before, *::after {
      -webkit-text-fill-color: ${htmlColor} !important;
      -webkit-text-stroke-color: transparent !important;
      text-shadow: none !important;
      text-decoration-color: transparent !important;
    }
    *::marker { color: ${htmlColor} !important; }
    svg :is(text, tspan, textPath) {
      fill: ${svgColor} !important;
      stroke: none !important;
    }
  `;
}

const hideInk = inkStyle('transparent', 'transparent');
// Keep text layout and clipping while removing paint other than the glyphs.
const glyphMask = inkStyle('black', 'black') + `
  *, *::before, *::after {
    background: none !important;
    border-color: transparent !important;
    box-shadow: none !important;
    outline-color: transparent !important;
  }
  html { background-color: white !important; }
  :is(img, canvas, video, iframe), svg :is(path, circle, ellipse, rect, line, polygon, polyline, image, use) {
    visibility: hidden !important;
  }
`;

async function countLowContrast({ runs, original, background, mask, sampleLimit }) {
  async function pixels(base64) {
    const bytes = Uint8Array.from(atob(base64), character => character.charCodeAt(0));
    const bitmap = await createImageBitmap(new Blob([bytes], { type: 'image/png' }));
    const canvas = document.createElement('canvas');
    canvas.width = bitmap.width;
    canvas.height = bitmap.height;
    const context = canvas.getContext('2d');
    context.drawImage(bitmap, 0, 0);
    bitmap.close();
    return context.getImageData(0, 0, canvas.width, canvas.height);
  }

  const [paint, backdrop, glyphs] = await Promise.all([original, background, mask].map(pixels));
  if ([paint, glyphs].some(image => image.width !== backdrop.width || image.height !== backdrop.height)) {
    throw new Error('Contrast captures have different dimensions.');
  }

  const linear = Array.from({ length: 256 }, (_, byte) => {
    const value = byte / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  function luminance(red, green, blue) {
    return 0.2126 * linear[red] + 0.7152 * linear[green] + 0.0722 * linear[blue];
  }

  function foreground(channel, coverage) {
    const base = backdrop.data[channel];
    return Math.max(0, Math.min(255, Math.round(base + (paint.data[channel] - base) / coverage)));
  }

  let lowContrast = 0;
  const samples = [];
  for (const { rects, opacity, text } of runs) {
    if (opacity === 0) continue;
    let strongest = 0;
    let contrastAtStrongest = Infinity;
    let minStrongContrast = Infinity;
    for (const box of rects) {
      for (let y = Math.max(0, Math.floor(box.top)); y < Math.min(backdrop.height, Math.ceil(box.bottom)); y++) {
        for (let x = Math.max(0, Math.floor(box.left)); x < Math.min(backdrop.width, Math.ceil(box.right)); x++) {
          const offset = (y * backdrop.width + x) * 4;
          // Ignore antialiased edges and recover the fully covered foreground from the glyph mask.
          const coverage = Math.min(1, (255 - glyphs.data[offset]) / (255 * opacity));
          if (coverage < 0.1 || (coverage < 0.8 && coverage < strongest)) continue;
          const bg = luminance(backdrop.data[offset], backdrop.data[offset + 1], backdrop.data[offset + 2]);
          const fg = luminance(foreground(offset, coverage), foreground(offset + 1, coverage), foreground(offset + 2, coverage));
          const ratio = (Math.max(fg, bg) + 0.05) / (Math.min(fg, bg) + 0.05);
          if (coverage >= 0.8) minStrongContrast = Math.min(minStrongContrast, ratio);
          if (coverage > strongest || (coverage === strongest && ratio < contrastAtStrongest)) {
            strongest = coverage;
            contrastAtStrongest = ratio;
          }
        }
      }
    }
    const contrastRatio = strongest >= 0.8 ? minStrongContrast : contrastAtStrongest;
    if (contrastRatio < 4.5) {
      lowContrast++;
      if (samples.length < sampleLimit) samples.push({ check: 'lowContrast', text, contrastRatio });
    }
  }
  return { lowContrast, samples };
}

async function main() {
  const [runner, ...args] = process.argv.slice(2);
  if (args.includes('--help') || args.includes('-h')) {
    console.log(usage);
    return 0;
  }

  const inputs = [];
  let outDir = 'render-matrix';
  for (let index = 0; index < args.length; index++) {
    const arg = args[index];
    if (arg === '--out-dir' && args[index + 1] && !args[index + 1].startsWith('-')) {
      outDir = args[++index];
    } else if (!arg.startsWith('-')) {
      inputs.push(resolve(arg));
    } else {
      throw new Error(usage);
    }
  }
  if (!inputs.length) throw new Error(usage);

  const names = new Set();
  for (const path of inputs) {
    const extension = extname(path);
    if (!/^\.html?$/i.test(extension) || !(await stat(path)).isFile()) {
      throw new Error(`Expected a local HTML file: ${path}`);
    }
    const name = basename(path, extension);
    if (names.has(name)) throw new Error(`Duplicate capture name: ${name}`);
    names.add(name);
  }

  const requireFromSkill = createRequire(resolve(dirname(runner), '..', 'SKILL.md'));
  let chromium;
  try {
    ({ chromium } = requireFromSkill('playwright'));
  } catch (error) {
    if (error.code !== 'MODULE_NOT_FOUND') throw error;
    throw new Error('Install Playwright and Chromium using the README commands.');
  }

  await mkdir(outDir, { recursive: true });
  const browser = await chromium.launch({ args: ['--mute-audio'] });
  let failures = 0;
  try {
    for (const path of inputs) {
      const name = basename(path, extname(path));
      for (const theme of themes) {
        for (const width of widths) {
          const page = await browser.newPage({
            viewport: { width, height: 900 },
            colorScheme: theme,
            reducedMotion: 'reduce',
          });
          try {
            await page.route(/^https?:\/\//i, route => route.abort());
            await page.goto(pathToFileURL(path).href, { waitUntil: 'load' });
            await page.evaluate(() => document.fonts.ready.then(() => undefined));
            const { metrics, runs, samples } = await page.evaluate(measurePage, sampleLimit);
            const capture = `${outDir}/${name}-${theme}-${width}.png`;
            const options = { fullPage: true, animations: 'disabled', scale: 'css' };
            const original = await page.screenshot({ ...options, path: capture });
            const background = await page.screenshot({ ...options, style: hideInk });
            const mask = await page.screenshot({ ...options, style: glyphMask });
            const contrast = await page.evaluate(countLowContrast, {
              runs,
              original: original.toString('base64'),
              background: background.toString('base64'),
              mask: mask.toString('base64'),
              sampleLimit,
            });
            metrics.lowContrast = contrast.lowContrast;
            const groups = [contrast.samples, samples.oversizedSvgText, samples.smallText, samples.clippedFigures];
            const firstSamples = groups.flatMap(group => group.slice(0, 1));
            const extraSamples = groups.flatMap(group => group.slice(1));
            const result = { page: basename(path), theme, width, ...metrics, capture,
              samples: [...firstSamples, ...extraSamples].slice(0, sampleLimit) };
            console.log(JSON.stringify(result));
            if (metrics.overflowPx || metrics.smallText || metrics.clippedFigures
              || metrics.emptyBlocks || metrics.lowContrast || metrics.oversizedSvgText
              || metrics.minTextPx === null) failures++;
          } finally {
            await page.close();
          }
        }
      }
    }
  } finally {
    await browser.close();
  }
  console.log(`captures=${inputs.length * themes.length * widths.length} failedCombinations=${failures}`);
  return failures ? 1 : 0;
}

main().then(code => { process.exitCode = code; }).catch(error => {
  console.error(error.message);
  process.exitCode = 2;
});
JS
