# Builds icons.css (and content-icons.css) from the Breeze icons listed in
# icons.json. The SVGs are inlined as CSS variables and recolored through
# context-fill / context-stroke:
#   --kde-icon-<name>      16px
#   --kde-icon-<name>-22   22px, for the names under "toolbar"
# Names under "content" also go into content-icons.css for about: pages.
#
# Uses /usr/share/icons/breeze, or clones breeze-icons if that's missing.
# Breeze icons are LGPL-3.0-or-later.

import json
import logging
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote

ABS_PATH = Path(__file__).resolve().parent
ICONS_FILE = ABS_PATH / "icons.json"
CSS_FILE = ABS_PATH / "icons.css"
CONTENT_CSS_FILE = ABS_PATH / "content-icons.css"
SYSTEM_BREEZE = Path("/usr/share/icons/breeze")
ICONS_REPO_URL = "https://invent.kde.org/frameworks/breeze-icons.git"
ICONS_REPO_PATH = ABS_PATH / "breeze-icons"
CONTEXTS = ["actions", "status", "places", "emblems", "apps", "categories", "devices", "mimetypes"]

SVG_NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG_NS)

# Fixed Breeze colors for the semantic classes (identical in light and dark)
FIXED_COLORS = {
    "ColorScheme-NegativeText": "#da4453",
    "ColorScheme-PositiveText": "#27ae60",
    "ColorScheme-NeutralText": "#f67400",
}


def icon_root() -> Path:
    if SYSTEM_BREEZE.exists():
        return SYSTEM_BREEZE
    if not ICONS_REPO_PATH.exists():
        subprocess.call(["git", "clone", "--depth", "1", ICONS_REPO_URL], cwd=ABS_PATH)
    return ICONS_REPO_PATH / "icons"


def find_icon(root: Path, name: str, size: int = 16) -> Path | None:
    for context in CONTEXTS:
        path = root / context / str(size) / f"{name}.svg"
        if path.exists():
            return path.resolve()
    return None


def process_svg(path: Path, size: int = 16) -> str:
    tree = ET.parse(path)
    svg = tree.getroot()

    # Drop the color scheme <style> block, colors are assigned below
    for parent in svg.iter():
        for child in list(parent):
            if child.tag == f"{{{SVG_NS}}}style":
                parent.remove(child)

    def class_color(el, inherited):
        classes = el.attrib.pop("class", "").split()
        if "ColorScheme-Text" in classes:
            return "context-fill"
        if "ColorScheme-Highlight" in classes:
            return "context-stroke"
        return next((FIXED_COLORS[c] for c in classes if c in FIXED_COLORS), inherited)

    # Colors are assigned by class, which may sit on an ancestor <g>
    def recolor(el, inherited=None):
        color = class_color(el, inherited)
        style = el.attrib.get("style", "")
        if color is not None:
            for attr in ("fill", "stroke"):
                if el.attrib.get(attr) == "currentColor":
                    el.set(attr, color)
                    if color == "context-fill":
                        el.set(f"{attr}-opacity", "context-fill-opacity")
            style = style.replace("currentColor", color)
        elif "currentColor" in style or "currentColor" in el.attrib.values():
            logging.warning(f"{path.name}: currentColor without known class")
        if style:
            el.set("style", style)
        for child in el:
            recolor(child, color)

    recolor(svg)

    # Paths without any fill are painted black by default
    svg.set("fill", "context-fill")
    svg.set("fill-opacity", "context-fill-opacity")
    svg.set("width", str(size))
    svg.set("height", str(size))

    minify(svg)

    data = ET.tostring(svg, encoding="unicode")
    data = re.sub(r">\s+<", "><", data).strip()
    return quote(data.replace('"', "'"), safe=" =:/;'-.,()")


def round_numbers(value: str) -> str:
    """Path data and transforms with at most 3 decimals."""
    def fmt(m):
        n = f"{float(m.group()):.3f}".rstrip("0").rstrip(".")
        return "0" if n in ("-0", "") else n
    return re.sub(r"-?\d*\.\d{4,}", fmt, value)


def minify(svg) -> None:
    """Drops what Firefox doesn't need: editor data, ids, empty defs and
    fill values the element inherits anyway."""
    for parent in list(svg.iter()):
        for child in list(parent):
            if not child.tag.startswith(f"{{{SVG_NS}}}") or child.tag == f"{{{SVG_NS}}}metadata":
                parent.remove(child)
            elif child.tag == f"{{{SVG_NS}}}defs" and len(child) == 0:
                parent.remove(child)

    def clean(el, fill):
        for attr in list(el.attrib):
            if attr.startswith("{") or attr in ("id", "version"):
                del el.attrib[attr]
        style = dict(
            part.split(":", 1) for part in el.attrib.pop("style", "").split(";") if ":" in part
        )
        style = {k.strip(): v.strip() for k, v in style.items()}
        own = style.get("fill", el.attrib.get("fill", fill))
        if own == fill:
            style.pop("fill", None)
            el.attrib.pop("fill", None)
        if own == "context-fill":
            # 1 would cover the context-fill-opacity of the root
            if style.get("fill-opacity") == "1":
                del style["fill-opacity"]
            if el.attrib.get("fill-opacity") == "context-fill-opacity" and el is not svg:
                del el.attrib["fill-opacity"]
        if style.get("stroke") == "none":
            del style["stroke"]
        if style:
            el.set("style", ";".join(f"{k}:{v}" for k, v in style.items()))
        for attr in ("d", "transform", "points"):
            if attr in el.attrib:
                el.set(attr, round_numbers(el.attrib[attr]))
        for child in el:
            clean(child, own)

    clean(svg, None)


def main():
    root = icon_root()
    with open(ICONS_FILE) as f:
        definition = json.load(f)
    icons: dict[str, str] = definition["icons"]
    toolbar: list[str] = definition.get("toolbar", [])

    content: list[str] = definition.get("content", [])

    lines = [
        "/* Generated by gen_icons_css.py from KDE Breeze icons (LGPL-3.0-or-later). */",
        ":root {",
    ]
    content_lines = [
        "/* Generated by gen_icons_css.py from KDE Breeze icons (LGPL-3.0-or-later). */",
        '@-moz-document url-prefix("about:") {',
        "\t:root {",
    ]
    missing = False
    for css_name, icon_name in icons.items():
        path = find_icon(root, icon_name)
        if path is None:
            logging.error(f"No icon file found for '{icon_name}'")
            missing = True
            continue
        line = f'--kde-icon-{css_name}: url("data:image/svg+xml,{process_svg(path)}");'
        lines.append("\t" + line)
        if css_name in content:
            content_lines.append("\t\t" + line)

    for css_name in toolbar:
        icon_name = icons[css_name]
        path = find_icon(root, icon_name, 22)
        if path is None:
            # Keep the 16px icon, centered in the 22px box
            logging.warning(f"No 22px icon for '{icon_name}', using the 16px one")
            path = find_icon(root, icon_name)
            if path is None:
                missing = True
                continue
            svg = process_svg(path, 16)
            svg = svg.replace("width='16' height='16'", "width='22' height='22'").replace("viewBox='0 0 16 16'", "viewBox='-3 -3 22 22'")
        else:
            svg = process_svg(path, 22)
        lines.append(f'\t--kde-icon-{css_name}-22: url("data:image/svg+xml,{svg}");')
    lines.append("}")

    content_lines += ["\t}", "}"]
    CSS_FILE.write_text("\n".join(lines) + "\n")
    CONTENT_CSS_FILE.write_text("\n".join(content_lines) + "\n")
    print(f"Wrote {len(lines) - 3} icons to {CSS_FILE}")
    sys.exit(1 if missing else 0)


if __name__ == "__main__":
    main()
