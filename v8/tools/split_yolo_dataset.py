"""Split a flat YOLO dataset in filename order. Relative paths are resolved from the working directory."""

import json
import math
import shutil
from itertools import accumulate
from pathlib import Path
from tempfile import TemporaryDirectory

SOURCE_DIR = Path("datasets/game_controller_composite")
OUTPUT_DIR = Path("datasets/game_controller_composite_split")
SPLIT_RATIOS = {"train": 0.8, "val": 0.1, "test": 0.1}
CLASS_NAMES = ["xbox"]

IMAGE_SUFFIXES = {"avif", "bmp", "dng", "heic", "heif", "jp2", "jpeg", "jpg", "mpo", "png", "tif", "tiff", "webp"}


def main() -> None:
    """Copy each split and write a dataset YAML to a new output directory."""
    ratios = SPLIT_RATIOS.values()
    if any(ratio < 0 for ratio in ratios) or not math.isclose(sum(ratios), 1.0):
        raise SystemExit("Split ratios must be nonnegative and sum to 1.")

    images_dir, labels_dir = SOURCE_DIR / "images", SOURCE_DIR / "labels"
    if not images_dir.is_dir() or not labels_dir.is_dir():
        raise SystemExit(f"Expected images/ and labels/ in {SOURCE_DIR.resolve()}")
    images = sorted(
        (path for path in images_dir.iterdir() if path.is_file() and path.suffix[1:].lower() in IMAGE_SUFFIXES),
        key=lambda path: path.name,
    )
    if not images:
        raise SystemExit(f"No supported images in {images_dir.resolve()}")

    output_dir = OUTPUT_DIR.resolve()
    if output_dir.exists():
        raise SystemExit(f"Output directory already exists: {output_dir}")
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    config = {"path": output_dir.as_posix()}
    counts = {}
    missing_labels = 0
    with TemporaryDirectory(dir=output_dir.parent) as temp_dir:
        staged_dir = Path(temp_dir) / output_dir.name
        start = 0
        for split, cumulative_ratio in zip(SPLIT_RATIOS, accumulate(ratios)):
            end = round(len(images) * cumulative_ratio)
            image_target = staged_dir / "images" / split
            label_target = staged_dir / "labels" / split
            image_target.mkdir(parents=True)
            label_target.mkdir(parents=True)
            for image in images[start:end]:
                shutil.copy2(image, image_target)
                label = labels_dir / image.with_suffix(".txt").name
                if label.is_file():
                    shutil.copy2(label, label_target)
                else:
                    missing_labels += 1
            counts[split] = end - start
            if split != "test" or counts[split]:
                config[split] = f"images/{split}"
            start = end
        config["names"] = CLASS_NAMES
        yaml_lines = [f"{key}: {json.dumps(value, ensure_ascii=False)}\n" for key, value in config.items()]
        (staged_dir / "data.yaml").write_text("".join(yaml_lines), encoding="utf-8")
        staged_dir.rename(output_dir)

    print(f"{output_dir} ({', '.join(f'{split}: {count}' for split, count in counts.items())})")
    if missing_labels:
        print(f"Images without a matching label (background): {missing_labels}")


if __name__ == "__main__":
    main()
