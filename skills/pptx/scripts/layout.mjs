// Flexbox for selected, fixed-size PowerPoint objects. Public dimensions are inches.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

// draw.py supplies an explicit build directory. Imports from a new deck use its own modules.
const main = process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href;
const deps = createRequire(main ? resolve("package.json") : import.meta.url);
const { default: flex } = await import(pathToFileURL(deps.resolve("yoga-layout")));
const EMU = 914400;
const alignments = { start: flex.ALIGN_FLEX_START, center: flex.ALIGN_CENTER, end: flex.ALIGN_FLEX_END };
const justifications = { start: flex.JUSTIFY_FLEX_START, center: flex.JUSTIFY_CENTER,
  end: flex.JUSTIFY_FLEX_END, between: flex.JUSTIFY_SPACE_BETWEEN };

function units(n, positive = false) {
  if (!Number.isFinite(n) || n < 0 || n > 56 || (positive && Math.round(n * EMU) === 0))
    throw Error("expected dimensions in inches, with positive width and height");
  return Math.round(n * EMU);
}

function place(root, config, group, boxes, canvas) {
  const { frame, items, direction = "row", justify = "between", align = "center",
    gap = 0, padding = 0, wrap = false, centerOn, ...extra } = group;
  if (Object.keys(extra).length || !["row", "column"].includes(direction) ||
      !Object.keys(alignments).includes(align) || !Object.keys(justifications).includes(justify) ||
      typeof wrap !== "boolean") throw Error("unknown layout option");
  if (!Array.isArray(items) || !items.length || !Array.isArray(frame) || frame.length !== 4)
    throw Error("expected items and frame [x, y, width, height]");
  const width = units(frame[2], true), height = units(frame[3], true), inset = units(padding);
  const origin = frame.slice(0, 2).map(n => centerOn !== undefined && n === null ? null : units(n));
  if (centerOn !== undefined) {
    const anchor = boxes.get(centerOn);
    if (!anchor || origin.filter(v => v === null).length !== 1)
      throw Error("centerOn needs an earlier item and one null frame coordinate");
    // Subtract in slide units so an exactly flush branch cannot become slightly negative.
    if (origin[0] === null) origin[0] = units(anchor.x) + Math.round((units(anchor.w) - width) / 2);
    else origin[1] = units(anchor.y) + Math.round((units(anchor.h) - height) / 2);
  }
  const [x, y] = origin;
  if (x < 0 || y < 0 || x + width > canvas[0] + 1 || y + height > canvas[1] + 1)
    throw Error("layout frame outside slide");
  root.setWidth(width);
  root.setHeight(height);
  root.setFlexDirection(direction === "row" ? flex.FLEX_DIRECTION_ROW : flex.FLEX_DIRECTION_COLUMN);
  root.setJustifyContent(justifications[items.length === 1 && justify === "between" ? "center" : justify]);
  root.setAlignItems(alignments[align]);
  root.setAlignContent(alignments[align]);
  root.setFlexWrap(wrap ? flex.WRAP_WRAP : flex.WRAP_NO_WRAP);
  root.setPadding(flex.EDGE_ALL, inset);
  root.setGap(flex.GUTTER_ALL, units(gap));
  const children = items.map((item, i) => {
    if (!Array.isArray(item) || item.length !== 3) throw Error("expected [ID, width, height]");
    const [id, w, h] = item;
    if (!(typeof id === "string" && id.trim()) && !Number.isSafeInteger(id)) throw Error("invalid item ID");
    const child = flex.Node.create(config);
    root.insertChild(child, i);
    child.setWidth(units(w, true));
    child.setHeight(units(h, true));
    child.setFlexShrink(0);
    return child;
  });
  root.calculateLayout(width, height, flex.DIRECTION_LTR);
  let left = inset, top = inset, right = width - inset, bottom = height - inset;
  children.forEach((child, i) => {
    const [id, w, h] = items[i];
    if (boxes.has(id)) throw Error("duplicate layout item " + id);
    const rect = child.getComputedLayout();
    const dx = Math.round(rect.left), dy = Math.round(rect.top);
    left = Math.min(left, dx);
    top = Math.min(top, dy);
    right = Math.max(right, dx + units(w));
    bottom = Math.max(bottom, dy + units(h));
    boxes.set(id, { id, x: (x + dx) / EMU, y: (y + dy) / EMU, w, h });
  });
  // Fixed-size children can overflow even when the engine successfully returns a layout.
  const dw = right - left + 2 * inset - width, dh = bottom - top + 2 * inset - height;
  if (dw > 1 || dh > 1)
    throw Error(`insufficient space: short by ${(dw / EMU).toFixed(6)} in width, ${(dh / EMU).toFixed(6)} in height`);
}

export function layout(groups, canvas) {
  if (!Array.isArray(groups) || !groups.length || !Array.isArray(canvas) || canvas.length !== 2)
    throw Error("expected layout groups and slide [width, height]");
  const size = canvas.map(n => units(n, true)), boxes = new Map();
  const config = flex.Config.create();
  config.setPointScaleFactor(0); // No pixel snapping on an editable slide.
  try {
    groups.forEach((group, i) => {
      const root = flex.Node.create(config);
      try { place(root, config, group, boxes, size); }
      catch (error) { throw Error(`layouts row ${i + 1}: ${error.message}`); }
      finally { root.freeRecursive(); }
    });
    return [...boxes.values()];
  } finally { config.free(); }
}

if (main) {
  try {
    const { groups, canvas } = JSON.parse(readFileSync(0, "utf8"));
    console.log(JSON.stringify(layout(groups, canvas)));
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
}
