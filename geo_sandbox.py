"""Interactive Geometry Sandbox — Euclidean / Affine / Hyperbolic (Poincaré Disk).

Controls:
    1 / 2 / 3  — switch geometry mode (Euclidean, Affine, Hyperbolic)
    C           — cycle shape (Triangle, Square/Cube, Hexagon, Circle, Star)
    G           — toggle coordinate grid (-1 to 1, warped in Hyperbolic)
    Mouse drag  — move the shape (LMB)
    Mouse move  — in Affine mode, X=Shear Y=Scale
                  in Hyperbolic mode, defines the Möbius 'b' parameter
    R           — reset transformation to identity / origin

    The Square shape renders as a 3D wireframe Cube with perspective
    projection and time-based rotation. Affine/Hyperbolic transforms
    are applied after the 3D→2D projection.
"""

import cmath
import math
import sys

import pygame

# ── Constants ────────────────────────────────────────────────────────────────
WIDTH, HEIGHT = 900, 900
CENTER = (WIDTH // 2, HEIGHT // 2)
DISK_RADIUS = 350  # pixels — maps to R=1 in math coords
EDGE_SUBDIVISIONS = 24
GRID_SUBDIVISIONS = 50
FPS = 60
PERSPECTIVE_D = 2.0  # distance offset for perspective divide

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
S = 0.1  # half-size
CUBE_VERTS_3D = [
    (-S, -S, -S), (+S, -S, -S), (+S, +S, -S), (-S, +S, -S),  # back face
    (-S, -S, +S), (+S, -S, +S), (+S, +S, +S), (-S, +S, +S),  # front face
]
CUBE_EDGES = [
    (0, 1), (1, 2), (2, 3), (3, 0),  # back
    (4, 5), (5, 6), (6, 7), (7, 4),  # front
    (0, 4), (1, 5), (2, 6), (3, 7),  # connecting
]

# ── Shape definitions ────────────────────────────────────────────────────────

MODE_NAMES = {1: "Euclidean", 2: "Affine", 3: "Hyperbolic"}

SHAPE_CYCLE = ["tri", "sq", "hex", "circle", "star"]
SHAPE_NAMES = {
    "tri": "Triangle",
    "sq": "Square / Cube",
    "hex": "Hexagon",
    "circle": "Circle (40-gon)",
    "star": "Star",
}


def base_shape(kind, radius=0.1):
    if kind == "tri":
        n = 3
    elif kind == "sq":
        n = 4
    elif kind == "hex":
        n = 6
    elif kind == "circle":
        n = 40
    elif kind == "star":
        pts = []
        for k in range(10):
            angle = math.pi / 2 + 2 * math.pi * k / 10
            r = radius if k % 2 == 0 else radius * 0.4
            pts.append(r * cmath.exp(1j * angle))
        return pts
    else:
        n = 3

    offset_angle = math.pi / 2 if n != 4 else math.pi / 4
    return [radius * cmath.exp(1j * (offset_angle + 2 * math.pi * k / n)) for k in range(n)]


# ── 3D rotation & projection ────────────────────────────────────────────────

def rot_x(p, a):
    x, y, z = p
    c, s = math.cos(a), math.sin(a)
    return (x, y * c - z * s, y * s + z * c)


def rot_y(p, a):
    x, y, z = p
    c, s = math.cos(a), math.sin(a)
    return (x * c + z * s, y, -x * s + z * c)


def rot_z(p, a):
    x, y, z = p
    c, s = math.cos(a), math.sin(a)
    return (x * c - y * s, x * s + y * c, z)


def rotate_3d(p, ax, ay, az):
    return rot_z(rot_y(rot_x(p, ax), ay), az)


def perspective_project(p):
    """Project 3D (x,y,z) to 2D complex via perspective divide: x'=x/(z+D)."""
    x, y, z = p
    denom = z + PERSPECTIVE_D
    if abs(denom) < 1e-12:
        denom = 1e-12
    return complex(x / denom, y / denom)


def get_rotated_cube(ax, ay, az):
    """Return cube vertices rotated and projected to 2D complex numbers."""
    return [perspective_project(rotate_3d(v, ax, ay, az)) for v in CUBE_VERTS_3D]


def get_rotated_cube_3d(ax, ay, az):
    """Return cube vertices after 3D rotation (before projection)."""
    return [rotate_3d(v, ax, ay, az) for v in CUBE_VERTS_3D]


# ── Geometry helpers ─────────────────────────────────────────────────────────

def subdivide_edge(a, b, n):
    return [a + (b - a) * t / n for t in range(n + 1)]


def subdivide_3d(a, b, n):
    """Linearly interpolate between two 3D points."""
    return [
        (a[0] + (b[0] - a[0]) * t / n,
         a[1] + (b[1] - a[1]) * t / n,
         a[2] + (b[2] - a[2]) * t / n)
        for t in range(n + 1)
    ]


def mobius(z, a, b):
    """f(z) = (a*z + b) / (conj(b)*z + conj(a))"""
    denom = b.conjugate() * z + a.conjugate()
    if abs(denom) < 1e-12:
        return z
    return (a * z + b) / denom


def clamp_to_disk(z, max_r=0.999):
    if abs(z) >= max_r:
        return z / abs(z) * max_r
    return z


def apply_affine(z, matrix):
    a, b, c, d = matrix
    x, y = z.real, z.imag
    return complex(a * x + b * y, c * x + d * y)


def transform_point_2d(p, mode, offset, matrix, hyper_b):
    """Apply the active 2D transform to a single complex point, return screen coords."""
    if mode == 1:
        return math_to_screen(p + offset)
    elif mode == 2:
        return math_to_screen(apply_affine(p, matrix) + offset)
    else:
        a = complex(1, 0)
        return math_to_screen(clamp_to_disk(mobius(p, a, hyper_b)))


def transform_line(p1, p2, segments, mode, offset, matrix, hyper_b):
    """Interpolate between p1 and p2, apply the active transform, return screen points."""
    pts = subdivide_edge(p1, p2, segments)
    if mode == 1:
        return [math_to_screen(p + offset) for p in pts]
    elif mode == 2:
        return [math_to_screen(apply_affine(p, matrix) + offset) for p in pts]
    else:
        a = complex(1, 0)
        return [math_to_screen(clamp_to_disk(mobius(p, a, hyper_b))) for p in pts]


def transform_3d_edge(v3a, v3b, segments, mode, offset, matrix, hyper_b):
    """Subdivide a 3D edge, project each point, then apply the active 2D transform."""
    pts_3d = subdivide_3d(v3a, v3b, segments)
    pts_2d = [perspective_project(p) for p in pts_3d]
    return [transform_point_2d(p, mode, offset, matrix, hyper_b) for p in pts_2d]


# ── Coordinate conversions ───────────────────────────────────────────────────

def math_to_screen(z):
    return (int(CENTER[0] + z.real * DISK_RADIUS),
            int(CENTER[1] - z.imag * DISK_RADIUS))


def screen_to_math(pos):
    return complex((pos[0] - CENTER[0]) / DISK_RADIUS,
                   -(pos[1] - CENTER[1]) / DISK_RADIUS)


# ── Drawing ──────────────────────────────────────────────────────────────────

def draw_grid(surf, mode, offset, matrix, hyper_b):
    steps = 21
    for i in range(steps):
        v = -1.0 + i * 0.1
        color = GRID_COLOR_BRIGHT if abs(v) < 0.001 else GRID_COLOR

        p1 = complex(v, -1.0)
        p2 = complex(v, 1.0)
        pts = transform_line(p1, p2, GRID_SUBDIVISIONS, mode, offset, matrix, hyper_b)
        if len(pts) >= 2:
            pygame.draw.lines(surf, color, False, pts, 1)

        p1 = complex(-1.0, v)
        p2 = complex(1.0, v)
        pts = transform_line(p1, p2, GRID_SUBDIVISIONS, mode, offset, matrix, hyper_b)
        if len(pts) >= 2:
            pygame.draw.lines(surf, color, False, pts, 1)


def draw_poincare_boundary(surf):
    pygame.draw.circle(surf, DISK_FILL, CENTER, DISK_RADIUS)
    pygame.draw.circle(surf, DISK_BORDER, CENTER, DISK_RADIUS, 2)


def draw_shape(surf, verts, mode, offset, matrix, hyper_b):
    """Draw a 2D shape with subdivided edges through the active transform."""
    n = len(verts)
    all_pts = []
    for i in range(n):
        edge_pts = transform_line(
            verts[i], verts[(i + 1) % n], EDGE_SUBDIVISIONS,
            mode, offset, matrix, hyper_b
        )
        all_pts.extend(edge_pts[:-1])

    if len(all_pts) >= 3:
        pygame.draw.polygon(surf, SHAPE_FILL, all_pts)
        pygame.draw.polygon(surf, SHAPE_EDGE, all_pts, 2)

    for i in range(n):
        vpt = transform_point_2d(verts[i], mode, offset, matrix, hyper_b)
        pygame.draw.circle(surf, SHAPE_EDGE, vpt, 4)


def draw_cube(surf, rot_angles, mode, offset, matrix, hyper_b):
    """Draw the 3D cube as a wireframe. Each edge is subdivided, projected, then
    put through the active 2D transform (Affine/Hyperbolic)."""
    ax, ay, az = rot_angles
    verts_3d = [rotate_3d(v, ax, ay, az) for v in CUBE_VERTS_3D]
    verts_2d = [perspective_project(v) for v in verts_3d]

    # Depth-sort edges by average z for painter's algorithm on edges
    edge_depths = []
    for i, (a, b) in enumerate(CUBE_EDGES):
        avg_z = (verts_3d[a][2] + verts_3d[b][2]) / 2
        edge_depths.append((avg_z, i))
    edge_depths.sort(key=lambda x: x[0])  # far edges first

    for avg_z, ei in edge_depths:
        a, b = CUBE_EDGES[ei]
        # Subdivide in 3D, project, then apply 2D transform
        pts = transform_3d_edge(
            verts_3d[a], verts_3d[b], EDGE_SUBDIVISIONS,
            mode, offset, matrix, hyper_b
        )
        # Fade edges that are further back
        depth_factor = max(0.3, min(1.0, (avg_z + S) / (2 * S) * 0.7 + 0.3))
        color = tuple(int(c * depth_factor) for c in CUBE_EDGE_COLOR)
        if len(pts) >= 2:
            pygame.draw.lines(surf, color, False, pts, 2)

    # Draw vertices
    for v2 in verts_2d:
        spt = transform_point_2d(v2, mode, offset, matrix, hyper_b)
        pygame.draw.circle(surf, CUBE_VERT_COLOR, spt, 4)


def draw_hud(surf, font, mode, shape_kind, mouse_math, offset, matrix,
             b_param, show_grid, rot_angles):
    y = 12
    lines = []

    for m in (1, 2, 3):
        colour = MODE_HIGHLIGHT if m == mode else HUD_TEXT
        lines.append((f"[{m}] {MODE_NAMES[m]}", colour))
    lines.append(("", HUD_TEXT))
    lines.append((f"Shape: {SHAPE_NAMES[shape_kind]}  (C to cycle)", HUD_TEXT))
    lines.append((f"Grid: {'ON' if show_grid else 'OFF'}  (G to toggle)", HUD_TEXT))
    lines.append((f"Mouse: ({mouse_math.real:+.3f}, {mouse_math.imag:+.3f})", HUD_TEXT))

    if mode == 1:
        lines.append((f"Offset: ({offset.real:+.3f}, {offset.imag:+.3f})", HUD_TEXT))
    elif mode == 2:
        a, b_, c, d = matrix
        lines.append((f"Matrix: [{a:.2f} {b_:.2f}]", HUD_TEXT))
        lines.append((f"        [{c:.2f} {d:.2f}]", HUD_TEXT))
        lines.append((f"Offset: ({offset.real:+.3f}, {offset.imag:+.3f})", HUD_TEXT))
    else:
        lines.append((f"Mobius b: ({b_param.real:+.4f}, {b_param.imag:+.4f})", HUD_TEXT))
        lines.append((f"|b|: {abs(b_param):.4f}  (< 1 required)", HUD_TEXT))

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
    verts = base_shape(shape_kind)
    show_grid = True

    offset = complex(0, 0)
    affine_matrix = (1.0, 0.0, 0.0, 1.0)
    hyper_b = complex(0, 0)

    # 3D rotation angles (radians) — continuously updated by time
    rot_angles = [0.0, 0.0, 0.0]

    dragging = False
    drag_origin = complex(0, 0)
    offset_at_drag_start = complex(0, 0)

    running = True
    while running:
        dt = clock.get_time() / 1000.0  # seconds since last frame
        mouse_pos = pygame.mouse.get_pos()
        mouse_math = screen_to_math(mouse_pos)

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
                elif event.key == pygame.K_c:
                    shape_idx = (shape_idx + 1) % len(SHAPE_CYCLE)
                    shape_kind = SHAPE_CYCLE[shape_idx]
                    verts = base_shape(shape_kind)
                elif event.key == pygame.K_g:
                    show_grid = not show_grid
                elif event.key == pygame.K_r:
                    offset = complex(0, 0)
                    affine_matrix = (1.0, 0.0, 0.0, 1.0)
                    hyper_b = complex(0, 0)
                    rot_angles = [0.0, 0.0, 0.0]
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                dragging = True
                drag_origin = mouse_math
                offset_at_drag_start = offset
            elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                dragging = False

        # ── Time-based 3D rotation ──────────────────────────────────
        if shape_kind == "sq":
            rot_angles[0] += 0.4 * dt  # X rotation
            rot_angles[1] += 0.6 * dt  # Y rotation
            rot_angles[2] += 0.25 * dt  # Z rotation

        # ── Continuous interaction ───────────────────────────────────
        if mode == 1:
            if dragging:
                offset = offset_at_drag_start + (mouse_math - drag_origin)

        elif mode == 2:
            if dragging:
                offset = offset_at_drag_start + (mouse_math - drag_origin)
            mx, my = mouse_math.real, mouse_math.imag
            shear = mx * 1.5
            scale = 1.0 + my * 1.5
            affine_matrix = (scale, shear, 0.0, scale)

        elif mode == 3:
            if dragging:
                hyper_b = clamp_to_disk(mouse_math)

        # ── Draw ────────────────────────────────────────────────────
        screen.fill(BG)

        if mode == 3:
            draw_poincare_boundary(screen)

        if show_grid:
            draw_grid(screen, mode, offset, affine_matrix, hyper_b)

        if shape_kind == "sq":
            draw_cube(screen, rot_angles, mode, offset, affine_matrix, hyper_b)
        else:
            draw_shape(screen, verts, mode, offset, affine_matrix, hyper_b)

        if mode != 3:
            pygame.draw.circle(screen, (40, 40, 60), CENTER, DISK_RADIUS, 1)

        draw_hud(screen, font, mode, shape_kind, mouse_math, offset,
                 affine_matrix, hyper_b, show_grid, rot_angles)

        pygame.display.flip()
        clock.tick(FPS)

    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    main()
