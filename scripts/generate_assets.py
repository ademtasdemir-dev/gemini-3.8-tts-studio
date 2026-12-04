"""Generate minimalist Dark Mode brand assets (logo.png + multi-size icon.ico)."""

from __future__ import annotations

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter


SIZE = 512
SCALE = 4
HI = SIZE * SCALE  # 2048x2048 supersampling for crisp edges


def _lerp_color(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def _create_vertical_gradient(
    width: int,
    height: int,
    top_rgb: tuple[int, int, int],
    bottom_rgb: tuple[int, int, int],
) -> Image.Image:
    grad = Image.new("RGBA", (width, height))
    px = grad.load()
    for y in range(height):
        t = y / max(1, height - 1)
        r, g, b = _lerp_color(top_rgb, bottom_rgb, t)
        for x in range(width):
            px[x, y] = (r, g, b, 255)
    return grad


def _create_diagonal_gradient(
    width: int,
    height: int,
    start_rgb: tuple[int, int, int],
    mid_rgb: tuple[int, int, int],
    end_rgb: tuple[int, int, int],
) -> Image.Image:
    grad = Image.new("RGBA", (width, height))
    px = grad.load()
    denom = max(1, width + height - 2)
    for y in range(height):
        for x in range(width):
            t = (x + y) / denom
            if t < 0.5:
                rgb = _lerp_color(start_rgb, mid_rgb, t * 2.0)
            else:
                rgb = _lerp_color(mid_rgb, end_rgb, (t - 0.5) * 2.0)
            px[x, y] = (*rgb, 255)
    return grad


def _draw_four_point_star(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    outer_r: float,
    inner_r: float,
    fill: tuple[int, int, int, int],
) -> None:
    # Smooth 4-point Gemini-inspired sparkle using intermediate curve control points
    pts: list[tuple[float, float]] = []
    steps = 16
    import math

    for q in range(4):
        base_angle = q * (math.pi / 2.0) - math.pi / 2.0
        next_angle = base_angle + math.pi / 2.0
        tip = (cx + outer_r * math.cos(base_angle), cy + outer_r * math.sin(base_angle))
        mid_angle = base_angle + math.pi / 4.0
        waist = (cx + inner_r * math.cos(mid_angle), cy + inner_r * math.sin(mid_angle))
        next_tip = (cx + outer_r * math.cos(next_angle), cy + outer_r * math.sin(next_angle))
        for i in range(steps):
            u = i / steps
            # Quadratic Bezier from tip -> waist -> next_tip
            x = (1 - u) ** 2 * tip[0] + 2 * (1 - u) * u * waist[0] + u**2 * next_tip[0]
            y = (1 - u) ** 2 * tip[1] + 2 * (1 - u) * u * waist[1] + u**2 * next_tip[1]
            pts.append((x, y))
    draw.polygon(pts, fill=fill)


def build_logo() -> Image.Image:
    # Base canvas (transparent outside rounded tile)
    canvas = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))

    # Rounded square mask with comfortable padding
    margin = int(HI * 0.05)
    radius = int(HI * 0.22)
    tile_mask = Image.new("L", (HI, HI), 0)
    mask_draw = ImageDraw.Draw(tile_mask)
    mask_draw.rounded_rectangle(
        [margin, margin, HI - margin, HI - margin],
        radius=radius,
        fill=255,
    )

    # Dark Mode gradient background (#0F1117 -> #192033)
    bg_grad = _create_vertical_gradient(HI, HI, (15, 17, 23), (25, 32, 51))
    canvas.paste(bg_grad, (0, 0), tile_mask)

    # Subtle ambient radial glow behind waveform bars
    glow = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow)
    cx, cy = HI // 2, int(HI * 0.52)
    glow_draw.ellipse(
        [cx - int(HI * 0.34), cy - int(HI * 0.28), cx + int(HI * 0.34), cy + int(HI * 0.28)],
        fill=(59, 130, 246, 70),
    )
    glow_draw.ellipse(
        [cx - int(HI * 0.18), cy - int(HI * 0.16), cx + int(HI * 0.22), cy + int(HI * 0.18)],
        fill=(56, 189, 248, 55),
    )
    glow = glow.filter(ImageFilter.GaussianBlur(radius=int(HI * 0.10)))
    canvas = Image.alpha_composite(canvas, Image.composite(glow, Image.new("RGBA", (HI, HI)), tile_mask))

    # Subtle inner border (#2E3A59)
    border_layer = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    border_draw = ImageDraw.Draw(border_layer)
    border_draw.rounded_rectangle(
        [margin + 4, margin + 4, HI - margin - 4, HI - margin - 4],
        radius=radius - 4,
        outline=(56, 72, 112, 180),
        width=int(HI * 0.008),
    )
    canvas = Image.alpha_composite(canvas, border_layer)

    # 5 centered waveform pill bars
    bar_mask = Image.new("L", (HI, HI), 0)
    bar_draw = ImageDraw.Draw(bar_mask)
    heights = [0.22, 0.40, 0.56, 0.36, 0.20]
    bar_width = int(HI * 0.072)
    gap = int(HI * 0.056)
    total_w = len(heights) * bar_width + (len(heights) - 1) * gap
    start_x = (HI - total_w) // 2
    center_y = int(HI * 0.53)

    for idx, h_ratio in enumerate(heights):
        bh = int(HI * h_ratio)
        x0 = start_x + idx * (bar_width + gap)
        y0 = center_y - bh // 2
        x1 = x0 + bar_width
        y1 = center_y + bh // 2
        bar_draw.rounded_rectangle([x0, y0, x1, y1], radius=bar_width // 2, fill=255)

    wave_grad = _create_diagonal_gradient(
        HI,
        HI,
        start_rgb=(56, 189, 248),   # Cyan #38BDF8
        mid_rgb=(59, 130, 246),     # Blue #3B82F6
        end_rgb=(129, 140, 248),    # Indigo #818CF8
    )

    # Soft shadow / halo under bars
    bar_shadow = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    bar_shadow.paste((59, 130, 246, 120), (0, 0), bar_mask)
    bar_shadow = bar_shadow.filter(ImageFilter.GaussianBlur(radius=int(HI * 0.025)))
    canvas = Image.alpha_composite(canvas, bar_shadow)

    # Crisp gradient waveform bars
    bars_colored = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    bars_colored.paste(wave_grad, (0, 0), bar_mask)
    canvas = Image.alpha_composite(canvas, bars_colored)

    # Minimalist 4-point Gemini sparkle in top-right area
    spark_layer = Image.new("RGBA", (HI, HI), (0, 0, 0, 0))
    spark_draw = ImageDraw.Draw(spark_layer)
    _draw_four_point_star(
        spark_draw,
        cx=HI * 0.77,
        cy=HI * 0.24,
        outer_r=HI * 0.075,
        inner_r=HI * 0.020,
        fill=(224, 242, 254, 245),  # #E0F2FE
    )
    _draw_four_point_star(
        spark_draw,
        cx=HI * 0.67,
        cy=HI * 0.19,
        outer_r=HI * 0.028,
        inner_r=HI * 0.008,
        fill=(147, 197, 253, 210),  # #93C5FD
    )
    canvas = Image.alpha_composite(canvas, spark_layer)

    # Downsample cleanly to 512x512
    return canvas.resize((SIZE, SIZE), Image.Resampling.LANCZOS)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate Gemini 3.8 TTS Studio icons.")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "assets",
        help="Target directory for logo.png and icon.ico",
    )
    args = parser.parse_args()
    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    logo = build_logo()
    logo_path = out_dir / "logo.png"
    ico_path = out_dir / "icon.ico"

    logo.save(logo_path, format="PNG")
    logo.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"Created {logo_path} ({logo_path.stat().st_size} bytes)")
    print(f"Created {ico_path} ({ico_path.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
