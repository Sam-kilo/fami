"""Generate the multi-size Windows application icon from the bunny artwork."""

from pathlib import Path

from PIL import Image

SOURCE = Path(__file__).parent / "assets" / "front_idle_01.png"
DESTINATION = Path(__file__).parent / "assets" / "bunnypet.ico"
ICON_SIZES = [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def main() -> None:
    if not SOURCE.is_file():
        raise FileNotFoundError(f"Icon source image was not found: {SOURCE}")

    with Image.open(SOURCE) as image:
        image.convert("RGBA").save(DESTINATION, format="ICO", sizes=ICON_SIZES)

    print(f"Created {DESTINATION} with sizes: {', '.join(str(size) for size in ICON_SIZES)}")


if __name__ == "__main__":
    main()
