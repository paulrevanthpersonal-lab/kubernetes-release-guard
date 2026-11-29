"""Build the README animation with Pillow. Run from any directory."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SIZE = (920, 520)
SURFACE = "#181b2a"
PAGE = "#10121b"
BORDER = "#393d59"
INK = "#f3f2fd"
MUTED = "#b2b4cb"
BLUE = "#b0b0ff"
GREEN = "#76dec5"
RED = "#ff9bad"
FONTS = {
    "regular": ("Arial.ttf", "DejaVuSans.ttf"),
    "bold": ("Arial Bold.ttf", "DejaVuSans-Bold.ttf"),
    "mono": ("Courier New Bold.ttf", "DejaVuSansMono-Bold.ttf"),
}


def typeface(style, points):
    mac, linux = FONTS[style]
    for name in ("/System/Library/Fonts/Supplemental/" + mac, linux):
        try:
            return ImageFont.truetype(name, points)
        except OSError:
            continue
    return ImageFont.load_default(size=points)


def label(draw, xy, value, points=18, color=INK, style="regular"):
    draw.text(xy, value, fill=color, font=typeface(style, points))


def box(draw, xy, fill=SURFACE, border=BORDER):
    draw.rounded_rectangle(xy, 12, fill=fill, outline=border, width=2)


def render(state, progress):
    canvas = Image.new("RGB", SIZE, PAGE)
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((25, 25, 895, 495), 20, fill="#141725", outline=BORDER, width=2)
    draw.ellipse((54, 55, 67, 68), fill=BLUE)
    label(draw, (79, 49), "RELEASE GUARD  /  KUBERNETES WORKFLOW", 18, BLUE, "mono")
    label(draw, (718, 50), "ILLUSTRATED REPLAY", 14, MUTED, "mono")
    label(draw, (55, 91), "Test the workflow before it ships.", 40, INK, "bold")

    left = (55, 164, 340, 355)
    right = (568, 164, 862, 355)
    for coordinates in (left, right):
        box(draw, coordinates)
    label(draw, (76, 186), "ACTIVE SERVICE", 16, MUTED, "mono")
    label(draw, (590, 186), "PREVIEW SERVICE", 16, MUTED, "mono")
    label(draw, (76, 218), "Stable v1" if state < 3 else "Active v3", 32, INK, "bold")
    label(draw, (590, 218), "Candidate v2" if state < 2 else "Fixed candidate v3", 27, INK, "bold")
    for x, y in [(77, 284), (591, 284)] + ([(591, 317)] if state == 3 else []):
        draw.line((x, y, x + 4, y + 5, x + 13, y - 5), fill=GREEN, width=3, joint="curve")
    label(draw, (100, 276), "Ticket creation passed", 19, GREEN, "bold")
    label(draw, (615, 276), "Health check passed", 19, GREEN, "bold")

    right_status = ["…  Running ticket check", "×  Ticket creation failed", "…  Running ticket check", "Ticket readback passed"]
    label(draw, (615 if state == 3 else 590, 309), right_status[state], 19, [MUTED, RED, MUTED, GREEN][state], "bold")
    tone = [BLUE, RED, BLUE, GREEN][state]
    draw.line((340, 258, 568, 258), fill=BORDER, width=3)
    draw.line((548, 251, 560, 258, 548, 265), fill=tone, width=3, joint="curve")
    dot = 346 + int(progress * 195)
    draw.ellipse((dot - 4, 254, dot + 4, 262), fill=tone)
    box(draw, (386, 206, 523, 242), "#242742", "#515785")
    label(draw, (398, 214), "WORKFLOW GATE", 13, BLUE, "mono")

    box(draw, (55, 379, 862, 462), ["#24223c", "#2d202f", "#24223c", "#1c3031"][state], tone)
    label(draw, (73, 390), ["CHECKING RELEASE", "PROMOTION BLOCKED", "CHECKING FIX", "CANDIDATE PROMOTED"][state], 22, tone, "bold")
    messages = [
        "The preview build is healthy. The release still needs a workflow result.",
        "The release did not go live. Stable v1 continues to serve tickets.",
        "The corrected preview build must pass the same create-and-read check.",
        "The corrected build created and read back a ticket. Active service now uses v3.",
    ]
    label(draw, (74, 426), messages[state], 17, INK)
    return canvas


def main():
    frames = []
    durations = []
    for state in range(4):
        stage = [render(state, phase / 7) for phase in range(8)]
        frames.extend(stage)
        durations.extend([84] * 7 + [1550 if state in (1, 3) else 830])
    directory = Path(__file__).resolve().parent
    base = frames[0]
    base.save(directory / "release-replay.gif", save_all=True, append_images=frames[1:],
              duration=durations, loop=0, optimize=True)
    render(1, 1).save(directory / "release-decision.png", optimize=True)


if __name__ == "__main__":
    main()
