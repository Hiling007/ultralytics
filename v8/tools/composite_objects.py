"""Place transparent PNG objects on backgrounds and remap their LabelMe annotations."""

from __future__ import annotations

import json
import math
import os
import random
import sys
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[2]
OBJECT_DIR = ROOT / "datasets/Game-Controller"
BACKGROUND_DIR = ROOT / "datasets/room"
IMAGE_OUTPUT_DIR = ROOT / "datasets/composite/images"
LABEL_OUTPUT_DIR = ROOT / "datasets/composite/labels"
MODE = 1
OBJECT_SCALE = 0.25
BACKGROUND_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}


def select_region(background: Image.Image, title: str) -> tuple[int, int, int, int] | None:
    """Return a drag rectangle in original background pixels, or None when the window is closed."""
    import tkinter as tk

    from PIL import ImageTk

    window = tk.Tk()
    window.title(title)
    window.resizable(False, False)
    preview = background.copy()
    preview.thumbnail((window.winfo_screenwidth() * 9 // 10, window.winfo_screenheight() * 8 // 10), Image.LANCZOS)
    photo = ImageTk.PhotoImage(preview)
    canvas = tk.Canvas(window, width=preview.width, height=preview.height, highlightthickness=0)
    canvas.pack()
    canvas.create_image(0, 0, anchor="nw", image=photo)
    rectangle = canvas.create_rectangle(0, 0, 0, 0, outline="yellow", width=2)
    start = (0, 0)
    region = None

    def start_drag(event: tk.Event) -> None:
        nonlocal start
        start = (event.x, event.y)
        canvas.coords(rectangle, *start, *start)

    def draw(event: tk.Event) -> None:
        canvas.coords(rectangle, *start, event.x, event.y)

    def finish_drag(event: tk.Event) -> None:
        nonlocal region
        end_x = min(max(event.x, 0), preview.width)
        end_y = min(max(event.y, 0), preview.height)
        left, right = sorted((start[0], end_x))
        top, bottom = sorted((start[1], end_y))
        if left < right and top < bottom:
            region = (
                math.floor(left * background.width / preview.width),
                math.floor(top * background.height / preview.height),
                math.ceil(right * background.width / preview.width),
                math.ceil(bottom * background.height / preview.height),
            )
            window.destroy()

    canvas.bind("<ButtonPress-1>", start_drag)
    canvas.bind("<B1-Motion>", draw)
    canvas.bind("<ButtonRelease-1>", finish_drag)
    window.bind("<Escape>", lambda event: window.destroy())
    window.mainloop()
    return region


def main() -> None:
    """Process PNGs in filename order and save one composite and LabelMe file per pair."""
    if MODE not in (1, 2):
        raise SystemExit("Set MODE to 1 (random placement) or 2 (drag a region).")
    if MODE == 1 and (not math.isfinite(OBJECT_SCALE) or OBJECT_SCALE <= 0):
        raise SystemExit("Set OBJECT_SCALE to a positive resize factor (for example, 0.25).")

    object_dir, background_dir = OBJECT_DIR.resolve(), BACKGROUND_DIR.resolve()
    image_output_dir, label_output_dir = IMAGE_OUTPUT_DIR.resolve(), LABEL_OUTPUT_DIR.resolve()
    for directory in (image_output_dir, label_output_dir):
        if any(source == directory or source in directory.parents for source in (object_dir, background_dir)):
            raise SystemExit(f"Choose an output directory outside the input directories: {directory}")

    objects = sorted(path for path in object_dir.rglob("*") if path.is_file() and path.suffix.lower() == ".png")
    backgrounds = sorted(
        path for path in background_dir.rglob("*") if path.is_file() and path.suffix.lower() in BACKGROUND_SUFFIXES
    )
    if not objects:
        raise SystemExit(f"No PNG objects found in {object_dir}")
    if not backgrounds:
        raise SystemExit(f"No background images found in {background_dir}")

    saved = 0
    for object_path in objects:
        annotation_path = object_path.with_suffix(".json")
        if not annotation_path.is_file():
            print(f"Skipping {object_path.name}: missing {annotation_path.name}", file=sys.stderr)
            continue

        annotation = json.loads(annotation_path.read_text(encoding="utf-8-sig"))
        with Image.open(object_path) as source:
            object_image = source.convert("RGBA")
        if object_image.size != (annotation["imageWidth"], annotation["imageHeight"]):
            raise SystemExit(f"Annotation dimensions do not match {object_path}")

        background_path = random.choice(backgrounds)
        with Image.open(background_path) as source:
            background = ImageOps.exif_transpose(source).convert("RGBA")

        if MODE == 2:
            title = f"{object_path.name} on {background_path.name} | Drag to place, Esc to stop"
            region = select_region(background, title)
            if region is None:
                break
            left, top, right, bottom = region
        else:
            left, top, right, bottom = 0, 0, background.width, background.height

        object_width, object_height = object_image.size
        scale = min(OBJECT_SCALE if MODE == 1 else 1, (right - left) / object_width, (bottom - top) / object_height)
        width, height = max(1, round(object_width * scale)), max(1, round(object_height * scale))
        if MODE == 1:
            offset_x, offset_y = random.randint(left, right - width), random.randint(top, bottom - height)
        else:
            offset_x, offset_y = (left + right - width) // 2, (top + bottom - height) // 2

        background.alpha_composite(object_image.resize((width, height), Image.LANCZOS), (offset_x, offset_y))
        scale_x, scale_y = width / object_width, height / object_height
        for shape in annotation["shapes"]:
            shape["points"] = [
                [
                    offset_x + min(max(object_x, 0), object_width) * scale_x,
                    offset_y + min(max(object_y, 0), object_height) * scale_y,
                ]
                for object_x, object_y in shape["points"]
            ]

        relative_path = object_path.relative_to(object_dir)
        image_path = (image_output_dir / relative_path).with_suffix(".png")
        label_path = (label_output_dir / relative_path).with_suffix(".json")
        image_reference = (
            os.path.relpath(image_path, label_path.parent)
            if image_path.anchor == label_path.anchor
            else str(image_path)
        )
        annotation.update(
            imagePath=image_reference,
            imageData=None,
            imageWidth=background.width,
            imageHeight=background.height,
        )
        image_path.parent.mkdir(parents=True, exist_ok=True)
        label_path.parent.mkdir(parents=True, exist_ok=True)
        label_text = json.dumps(annotation, ensure_ascii=False, indent=2, allow_nan=False)
        background.save(image_path)
        label_path.write_text(label_text + "\n", encoding="utf-8")
        saved += 1
        print(f"{saved}. {object_path.name} on {background_path.name}")

    print(f"Saved {saved}/{len(objects)} composites to {image_output_dir} and annotations to {label_output_dir}")


if __name__ == "__main__":
    main()
