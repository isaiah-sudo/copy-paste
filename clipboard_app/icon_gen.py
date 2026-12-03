"""Generate a clean multi-resolution clipboard + image badge icon."""

from pathlib import Path
from PIL import Image, ImageDraw


def generate_icon(output_path: Path) -> Path:
    """Create a 256x256 vector-style icon and save as multi-resolution .ico."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Clipboard body (rounded rectangle)
    draw.rounded_rectangle(
        [36, 36, 204, 232],
        radius=24,
        fill=(37, 99, 235, 255),  # #2563EB
        outline=(29, 78, 216, 255),
        width=6,
    )

    # Inner paper sheet
    draw.rounded_rectangle(
        [54, 62, 186, 212],
        radius=12,
        fill=(255, 255, 255, 255),
    )

    # Clipboard top clip
    draw.rounded_rectangle(
        [82, 18, 158, 56],
        radius=12,
        fill=(30, 41, 59, 255),
        outline=(15, 23, 42, 255),
        width=4,
    )
    draw.ellipse([112, 26, 128, 42], fill=(248, 250, 252, 255))

    # Text lines on paper
    for y, x_end in [(86, 166), (110, 154), (134, 140)]:
        draw.rounded_rectangle(
            [70, y, x_end, y + 12],
            radius=6,
            fill=(148, 163, 184, 255),
        )

    # Image badge overlay (bottom-right)
    draw.rounded_rectangle(
        [130, 134, 234, 232],
        radius=18,
        fill=(16, 185, 129, 255),  # #10B981
        outline=(255, 255, 255, 255),
        width=8,
    )
    # Mountain + sun inside image badge
    draw.polygon(
        [(144, 214), (168, 178), (188, 200), (204, 184), (220, 214)],
        fill=(255, 255, 255, 255),
    )
    draw.ellipse([194, 152, 212, 170], fill=(254, 240, 138, 255))

    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    img.save(output_path, format="ICO", sizes=sizes)
    return output_path


if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "resources" / "clipboard.ico"
    generate_icon(out)
    print(f"Generated {out}")
