"""Draw icon.png and logo.png of the app; needs Pillow."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

APP = Path(__file__).parent.parent / "nmea2000_simulator"
BLUE, WHITE = "#0077a8", "#ffffff"
SCALE = 4


def boat(size: int) -> Image.Image:
    """Return a sailing boat on a round blue background."""
    image = Image.new("RGBA", (size * SCALE, size * SCALE))
    draw = ImageDraw.Draw(image)
    unit = size * SCALE / 100
    draw.ellipse((0, 0, 100 * unit - 1, 100 * unit - 1), fill=BLUE)
    for points in (
        ((47, 18), (47, 60), (20, 60)),
        ((52, 26), (52, 60), (76, 60)),
        ((16, 66), (84, 66), (72, 82), (28, 82)),
    ):
        draw.polygon([(x * unit, y * unit) for x, y in points], fill=WHITE)
    return image.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    """Write both images."""
    boat(128).save(APP / "icon.png")
    logo = Image.new("RGBA", (250, 100))
    logo.paste(boat(92), (4, 4))
    draw = ImageDraw.Draw(logo)
    font = ImageFont.load_default(26)
    draw.text((106, 18), "NMEA 2000", fill=BLUE, font=font)
    draw.text((106, 50), "Simulator", fill=BLUE, font=font)
    logo.save(APP / "logo.png")


if __name__ == "__main__":
    main()
