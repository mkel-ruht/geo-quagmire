"""Interactive Geometry Sandbox — Euclidean / Affine / Hyperbolic / Projective / Spherical / Discrete.

Controls:
    1-3, 5-7  — switch geometry mode
    C         — cycle shape (Triangle, Square/Cube, Hexagon, Circle, Star)
    G         — toggle coordinate grid (-1 to 1)
    Mouse drag — move the shape (LMB)
    R         — reset transformation to identity / origin

    The Square shape renders as a 3D wireframe Cube with perspective
    projection and time-based rotation.
"""

import math
import sys

import pygame
import geometry_engine as ge

# ── Constants ────────────────────────────────────────────────────────────────
WIDTH, HEIGHT = 900, 900
CENTER = (WIDTH // 2, HEIGHT // 2)
DISK_RADIUS = 350
EDGE_SUBDIVISIONS = 24
GRID_SUBDIVISIONS = 50
FPS = 60

DISPLAY = ge.DisplayConfig(center=CENTER, disk_radius=DISK_RADIUS)

# Colours
BG = (15, 15, 25)
DISK_BORDER = (80, 80, 120)
DISK_FILL = (20, 20, 40)
SHAPE_FILL = (60, 140, 220)
SHAPE_EDGE = (100, 200, 255)
CUBE_EDGE_COLOR = (100, 200, 255)
CUBE_VERT_COLOR = (160, 230, 255)
HUD_TEXT = (200, 210, 230)
MODE_HIGHLIGHT = (255, 220, 80)
GRID_COLOR = (35, 35, 55)
GRID_COLOR_BRIGHT = (50, 50, 75)

# ── 3D Cube definition ──────────────────────────────────────────────────────
S = 0.1
CUBE_VERTS_3D = [
    (-S, -S, -S), (+S, -S, -S), (+S, +S, -S), (-S, +S, -S),
    (-S, -S, +S), (+S, -S, +S), (+S, +S, +S), (-S, +S, +S),
]
CUBE_EDGES = [
    (0, 1), (1, 2), (2, 3), (3, 0),
    (4, 5), (5, 6), (6, 7), (7, 4),
    (0, 4), (1, 5), (2, 6), (3, 7),
]

# ── Mode mappings ────────────────────────────────────────────────────────────
MODE_MAP = {
    1: ge.MODE_EUCLIDEAN,
    2: ge.MODE_AFFINE,
    3: ge.MODE_HYPERBOLIC,
    5: ge.MODE_PROJECTIVE,
    6: ge.MODE_SPHERICAL,
    7: ge.MODE_DISCRETE,
}
MODE_KEYS = [1, 2, 3, 5, 6, 7]

MODE_NAMES = {
    1: "Euclidean",
    2: "Affine",
    3: "Hyperbolic",
    5: "Projective",
    6: "Spherical",
    7: "Discrete",
}
MODE_INVARIANTS = {
    1: "Distance",
    2: "Parallelism",
    3: "Cross-Ratio",
    5: "Cross-Ratio",
    6: "Angle",
    7: "Manhattan Distance",
}

# ── Shape definitions ────────────────────────────────────────────────────────
SHAPE_CYCLE = ["tri", "sq", "hex", "circle", "star"]
SHAPE_NAMES = {
    "tri": "Triangle",
    "sq": "Square / Cube",
    "hex": "Hexagon",
    "circle": "Circle (40-gon)",
    "star": "Star",
}


# ── Drawing ──────────────────────────────────────────────────────────────────

def draw_grid(surf, engine_mode, params):
    steps = 21
    segs = 50 if engine_mode == ge.MODE_SPHERICAL else GRID_SUBDIVISIONS
    for i in range(steps):
        v = -1.0 + i * 0.1
        color = GRID_COLOR_BRIGHT if abs(v) < 0.001 else GRID_COLOR

        pts = ge.transform_line_to_screen(
            complex(v, -1), complex(v, 1), segs, engine_mode, params, DISPLAY)
        if len(pts) >= 2:
            pygame.draw.lines(surf, color, False, pts, 1)

        pts = ge.transform_line_to_screen(
            complex(-1, v), complex(1, v), segs, engine_mode, params, DISPLAY)
        if len(pts) >= 2:
            pygame.draw.lines(surf, color, False, pts, 1)


def draw_boundary(surf, engine_mode):
    if engine_mode in (ge.MODE_HYPERBOLIC, ge.MODE_SPHERICAL):
        pygame.draw.circle(surf, DISK_FILL, CENTER, DISK_RADIUS)
        pygame.draw.circle(surf, DISK_BORDER, CENTER, DISK_RADIUS, 2)
    else:
        pygame.draw.circle(surf, (40, 40, 60), CENTER, DISK_RADIUS, 1)


def draw_shape(surf, verts, engine_mode, params):
    n = len(verts)
    segs = 32 if engine_mode == ge.MODE_SPHERICAL else EDGE_SUBDIVISIONS
    all_pts = []
    for i in range(n):
        edge_pts = ge.transform_line_to_screen(
            verts[i], verts[(i + 1) % n], segs, engine_mode, params, DISPLAY)
        all_pts.extend(edge_pts[:-1])

    if len(all_pts) >= 3:
        pygame.draw.polygon(surf, SHAPE_FILL, all_pts)
        pygame.draw.polygon(surf, SHAPE_EDGE, all_pts, 2)

    for i in range(n):
        vpt = ge.transform_point_to_screen(verts[i], engine_mode, params, DISPLAY)
        pygame.draw.circle(surf, SHAPE_EDGE, vpt, 4)


def draw_cube(surf, rot_angles, engine_mode, params):
    segs = 32 if engine_mode == ge.MODE_SPHERICAL else EDGE_SUBDIVISIONS
    edge_data, _, vert_screen = ge.get_projected_shape(
        CUBE_VERTS_3D, CUBE_EDGES, rot_angles, engine_mode, params, DISPLAY,
        edge_subdivisions=segs,
    )

    for avg_z, pts in edge_data:
        depth_factor = max(0.3, min(1.0, (avg_z + S) / (2 * S) * 0.7 + 0.3))
        color = tuple(int(c * depth_factor) for c in CUBE_EDGE_COLOR)
        if len(pts) >= 2:
            pygame.draw.lines(surf, color, False, pts, 2)

    for spt in vert_screen:
        pygame.draw.circle(surf, CUBE_VERT_COLOR, spt, 4)


def draw_hud(surf, font, mode, shape_kind, mouse_math, params,
             show_grid, rot_angles):
    y = 12
    lines = []

    for m in MODE_KEYS:
        colour = MODE_HIGHLIGHT if m == mode else HUD_TEXT
        lines.append((f"[{m}] {MODE_NAMES[m]}", colour))
    lines.append(("", HUD_TEXT))
    lines.append((f"Invariant: {MODE_INVARIANTS[mode]}", (180, 200, 255)))
    lines.append((f"Shape: {SHAPE_NAMES[shape_kind]}  (C to cycle)", HUD_TEXT))
    lines.append((f"Grid: {'ON' if show_grid else 'OFF'}  (G to toggle)", HUD_TEXT))
    lines.append((f"Mouse: ({mouse_math.real:+.3f}, {mouse_math.imag:+.3f})", HUD_TEXT))

    offset = params.get("offset", 0)
    if mode == 1:
        lines.append((f"Offset: ({offset.real:+.3f}, {offset.imag:+.3f})", HUD_TEXT))
    elif mode == 2:
        a, b_, c, d = params["affine_mat"]
        lines.append((f"Matrix: [{a:.2f} {b_:.2f}]", HUD_TEXT))
        lines.append((f"        [{c:.2f} {d:.2f}]", HUD_TEXT))
        lines.append((f"Offset: ({offset.real:+.3f}, {offset.imag:+.3f})", HUD_TEXT))
    elif mode == 3:
        bp = params.get("hyper_b", 0)
        lines.append((f"Mobius b: ({bp.real:+.4f}, {bp.imag:+.4f})", HUD_TEXT))
        lines.append((f"|b|: {abs(bp):.4f}  (< 1 required)", HUD_TEXT))
    elif mode == 5:
        lines.append((f"Shear: {params.get('shear', 0):.3f}", HUD_TEXT))
        lines.append((f"Offset: ({offset.real:+.3f}, {offset.imag:+.3f})", HUD_TEXT))
    elif mode == 6:
        lines.append((f"Tilt: {math.degrees(params.get('tilt', 0)):.1f} deg", HUD_TEXT))
        lines.append((f"Offset: ({offset.real:+.3f}, {offset.imag:+.3f})", HUD_TEXT))
    elif mode == 7:
        lines.append((f"Grid size: {params.get('grid_size', 0.1):.2f}", HUD_TEXT))
        lines.append((f"Offset: ({offset.real:+.3f}, {offset.imag:+.3f})", HUD_TEXT))

    if shape_kind == "sq":
        ax, ay, az = rot_angles
        lines.append((f"3D Rot: X={math.degrees(ax):.0f} Y={math.degrees(ay):.0f} "
                       f"Z={math.degrees(az):.0f}", HUD_TEXT))

    lines.append(("", HUD_TEXT))
    lines.append(("R - reset  |  Drag LMB - move shape", HUD_TEXT))

    for text, col in lines:
        if text:
            img = font.render(text, True, col)
            surf.blit(img, (14, y))
        y += 22


# ── Main loop ────────────────────────────────────────────────────────────────

def main():
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("Geometry Sandbox")
    clock = pygame.time.Clock()
    font = pygame.font.SysFont("monospace", 16, bold=True)

    mode = 1
    shape_idx = 0
    shape_kind = SHAPE_CYCLE[shape_idx]
    verts = ge.base_shape(shape_kind)
    show_grid = True

    offset = complex(0, 0)
    affine_matrix = (1.0, 0.0, 0.0, 1.0)
    hyper_b = complex(0, 0)
    shear_val = 0.0
    tilt_val = math.pi / 4

    rot_angles = [0.0, 0.0, 0.0]

    dragging = False
    drag_origin = complex(0, 0)
    offset_at_drag_start = complex(0, 0)

    running = True
    while running:
        dt = clock.get_time() / 1000.0
        mouse_pos = pygame.mouse.get_pos()
        mouse_math = ge.screen_to_math(mouse_pos, DISPLAY)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_1:
                    mode = 1
                elif event.key == pygame.K_2:
                    mode = 2
                elif event.key == pygame.K_3:
                    mode = 3
                elif event.key == pygame.K_5:
                    mode = 5
                elif event.key == pygame.K_6:
                    mode = 6
                elif event.key == pygame.K_7:
                    mode = 7
                elif event.key == pygame.K_c:
                    shape_idx = (shape_idx + 1) % len(SHAPE_CYCLE)
                    shape_kind = SHAPE_CYCLE[shape_idx]
                    verts = ge.base_shape(shape_kind)
                elif event.key == pygame.K_g:
                    show_grid = not show_grid
                elif event.key == pygame.K_r:
                    offset = complex(0, 0)
                    affine_matrix = (1.0, 0.0, 0.0, 1.0)
                    hyper_b = complex(0, 0)
                    shear_val = 0.0
                    tilt_val = math.pi / 4
                    rot_angles = [0.0, 0.0, 0.0]
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                dragging = True
                drag_origin = mouse_math
                offset_at_drag_start = offset
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                dragging = False

        # ── Time-based 3D rotation ──────────────────────────────────
        if shape_kind == "sq":
            rot_angles[0] += 0.4 * dt
            rot_angles[1] += 0.6 * dt
            rot_angles[2] += 0.25 * dt

        # ── Continuous interaction ───────────────────────────────────
        mx, my = mouse_math.real, mouse_math.imag

        if mode == 1:  # Euclidean
            if dragging:
                offset = offset_at_drag_start + (mouse_math - drag_origin)

        elif mode == 2:  # Affine
            if dragging:
                offset = offset_at_drag_start + (mouse_math - drag_origin)
            shear_a = mx * 1.5
            scale_a = 1.0 + my * 1.5
            affine_matrix = (scale_a, shear_a, 0.0, scale_a)

        elif mode == 3:  # Hyperbolic
            if dragging:
                hyper_b = ge.clamp_to_disk(mouse_math)

        elif mode == 5:  # Projective
            if dragging:
                offset = offset_at_drag_start + (mouse_math - drag_origin)
            shear_val = my * 2.0

        elif mode == 6:  # Spherical
            if dragging:
                offset = offset_at_drag_start + (mouse_math - drag_origin)
            tilt_val = my * math.pi / 2

        elif mode == 7:  # Discrete
            if dragging:
                offset = offset_at_drag_start + (mouse_math - drag_origin)

        # ── Build params dict ───────────────────────────────────────
        engine_mode = MODE_MAP[mode]
        params = {
            "offset": offset,
            "affine_mat": affine_matrix,
            "hyper_b": hyper_b,
            "shear": shear_val,
            "tilt": tilt_val,
            "grid_size": 0.1,
        }

        # ── Draw ────────────────────────────────────────────────────
        screen.fill(BG)
        draw_boundary(screen, engine_mode)

        if show_grid:
            draw_grid(screen, engine_mode, params)

        if shape_kind == "sq":
            draw_cube(screen, rot_angles, engine_mode, params)
        else:
            draw_shape(screen, verts, engine_mode, params)

        draw_hud(screen, font, mode, shape_kind, mouse_math, params,
                 show_grid, rot_angles)

        pygame.display.flip()
        clock.tick(FPS)

    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    main()
