"""The Hyperbolic Quagmire — A 2D survival arcade game.

The player (a 3D wireframe cube) must avoid floating enemy shapes.
The geometry of the universe oscillates between Affine and Hyperbolic
every 15 seconds via a "Quantum Shift."

Controls:
    WASD        — move the cube in normalized space (-1 to 1)
    4           — force Composite mode (Mobius + Affine)
    G           — toggle background grid
    ESC         — quit
    SPACE/ENTER — restart after game over
"""

import cmath
import math
import random
import sys

import pygame

# ── Constants ────────────────────────────────────────────────────────────────
WIDTH, HEIGHT = 900, 900
CENTER = (WIDTH // 2, HEIGHT // 2)
DISK_RADIUS = 380
EDGE_SUB = 16  # edge subdivisions for shape curvature
GRID_SUB = 50
FPS = 60
PERSPECTIVE_D = 2.0

PLAYER_SPEED = 1.8         # thrust acceleration (units/sec^2)
PLAYER_CUBE_SIZE = 0.04    # half-extent of cube
PLAYER_FRICTION = 0.8      # velocity decay per second (gentle drag)
PLAYER_MAX_VEL = 0.7       # max speed
ENEMY_BASE_SPEED = 0.12    # units/sec
SPEED_INCREASE = 0.05      # +5 % per 10 s
SPAWN_INTERVAL = 1.2       # seconds between spawns (initial)
MIN_SPAWN_INTERVAL = 0.35
SHIFT_INTERVAL = 15.0      # seconds between Quantum Shifts
COLLISION_RADIUS = 0.045   # distance check in normalized coords

# Black Hole constants
BH_SPAWN_MIN = 20.0        # seconds between black hole spawns
BH_SPAWN_MAX = 30.0
BH_LIFETIME = 10.0         # seconds before evaporation
BH_GRAVITY = 0.08          # gravitational strength G
BH_INFALL_RADIUS = 0.18    # spaghettification begins
BH_EVENT_HORIZON = 0.05    # death radius (if not slingshotting)
BH_SLINGSHOT_VEL = 0.25    # min |vel| to orbit instead of die
BH_WARP_RADIUS = 0.5       # visual grid warp range
BH_EVAP_DURATION = 0.6     # evaporation pulse length

# Colours
BG = (8, 8, 18)
DISK_BORDER = (60, 50, 100)
DISK_FILL = (12, 12, 28)
GRID_COLOR = (25, 25, 45)
GRID_AXIS = (40, 40, 65)
PLAYER_EDGE = (80, 220, 255)
PLAYER_VERT = (140, 240, 255)
ENEMY_COLORS = [
    (255, 80, 80),
    (255, 160, 50),
    (200, 60, 200),
    (60, 220, 160),
    (220, 220, 60),
]
HUD_COL = (190, 200, 220)
WARN_COL = (255, 220, 80)
SHIFT_FLASH = (255, 255, 255)
GAME_OVER_COL = (255, 70, 70)
BH_VOID_COLOR = (0, 0, 0)
BH_RING_COLOR = (180, 60, 220)
BH_RING_COLOR2 = (255, 120, 40)
BH_ACCRETION = (200, 100, 50)

MODE_AFFINE = 1
MODE_HYPER = 2
MODE_COMPOSITE = 3
MODE_NAMES = {
    MODE_AFFINE: "AFFINE",
    MODE_HYPER: "HYPERBOLIC",
    MODE_COMPOSITE: "COMPOSITE (PROJECTIVE HYPERBOLIC)",
}
# Modes the Quantum Shift cycles through
SHIFT_CYCLE = [MODE_AFFINE, MODE_HYPER, MODE_COMPOSITE]

# ── 3D Cube ──────────────────────────────────────────────────────────────────
CS = PLAYER_CUBE_SIZE
CUBE_VERTS = [
    (-CS, -CS, -CS), (+CS, -CS, -CS), (+CS, +CS, -CS), (-CS, +CS, -CS),
    (-CS, -CS, +CS), (+CS, -CS, +CS), (+CS, +CS, +CS), (-CS, +CS, +CS),
]
CUBE_EDGES = [
    (0, 1), (1, 2), (2, 3), (3, 0),
    (4, 5), (5, 6), (6, 7), (7, 4),
    (0, 4), (1, 5), (2, 6), (3, 7),
]


# ── Math helpers ─────────────────────────────────────────────────────────────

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


def perspective(p):
    x, y, z = p
    d = z + PERSPECTIVE_D
    if abs(d) < 1e-12:
        d = 1e-12
    return complex(x / d, y / d)


def subdivide(a, b, n):
    return [a + (b - a) * t / n for t in range(n + 1)]


def subdivide_3d(a, b, n):
    return [
        (a[0] + (b[0] - a[0]) * t / n,
         a[1] + (b[1] - a[1]) * t / n,
         a[2] + (b[2] - a[2]) * t / n)
        for t in range(n + 1)
    ]


def mobius(z, b):
    """Mobius with a=1: f(z) = (z + b) / (conj(b)*z + 1)"""
    denom = b.conjugate() * z + 1.0
    if abs(denom) < 1e-12:
        return z
    return (z + b) / denom


def clamp_disk(z, r=0.98):
    if abs(z) >= r:
        return z / abs(z) * r
    return z


def apply_affine(z, matrix):
    a, b, c, d = matrix
    return complex(a * z.real + b * z.imag, c * z.real + d * z.imag)


def math_to_screen(z):
    return (int(CENTER[0] + z.real * DISK_RADIUS),
            int(CENTER[1] - z.imag * DISK_RADIUS))


def screen_to_math(pos):
    return complex((pos[0] - CENTER[0]) / DISK_RADIUS,
                   -(pos[1] - CENTER[1]) / DISK_RADIUS)


# ── Transform pipeline ──────────────────────────────────────────────────────

def xform_point(z, mode, affine_mat, hyper_b):
    """Transform a normalized point to screen coords under the active geometry."""
    if mode == MODE_AFFINE:
        return math_to_screen(apply_affine(z, affine_mat))
    elif mode == MODE_HYPER:
        return math_to_screen(clamp_disk(mobius(z, hyper_b)))
    else:  # COMPOSITE: Mobius first, then Affine
        h = clamp_disk(mobius(z, hyper_b))
        return math_to_screen(apply_affine(h, affine_mat))


def xform_line(p1, p2, segs, mode, affine_mat, hyper_b):
    """Subdivide a 2D edge then transform each point."""
    pts = subdivide(p1, p2, segs)
    return [xform_point(p, mode, affine_mat, hyper_b) for p in pts]


def xform_3d_edge(v3a, v3b, segs, mode, affine_mat, hyper_b, center_offset):
    """Subdivide a 3D edge, project to 2D, offset, then apply geometry transform."""
    pts_3d = subdivide_3d(v3a, v3b, segs)
    pts_2d = [perspective(p) + center_offset for p in pts_3d]
    return [xform_point(p, mode, affine_mat, hyper_b) for p in pts_2d]


# ── Enemy shapes ─────────────────────────────────────────────────────────────

def make_polygon(kind, radius=0.03):
    if kind == "tri":
        n = 3
    elif kind == "hex":
        n = 6
    else:
        n = 3
    return [radius * cmath.exp(1j * (math.pi / 2 + 2 * math.pi * k / n)) for k in range(n)]


class Enemy:
    __slots__ = ("pos", "vel", "kind", "verts", "color", "radius")

    def __init__(self, pos, vel, kind):
        self.pos = pos          # complex, normalized coords
        self.vel = vel          # complex, units/sec
        self.kind = kind
        self.radius = random.uniform(0.02, 0.045)
        self.verts = make_polygon(kind, self.radius)
        self.color = random.choice(ENEMY_COLORS)

    def update(self, dt):
        self.pos += self.vel * dt

    def is_offscreen(self):
        return abs(self.pos) > 1.6

    def draw(self, surf, mode, affine_mat, hyper_b):
        n = len(self.verts)
        all_pts = []
        for i in range(n):
            p1 = self.verts[i] + self.pos
            p2 = self.verts[(i + 1) % n] + self.pos
            edge = xform_line(p1, p2, EDGE_SUB, mode, affine_mat, hyper_b)
            all_pts.extend(edge[:-1])
        if len(all_pts) >= 3:
            pygame.draw.polygon(surf, (*self.color, 80), all_pts)
            pygame.draw.polygon(surf, self.color, all_pts, 2)


# ── Black Hole entity ────────────────────────────────────────────────────────

class BlackHole:
    __slots__ = ("pos", "age", "evaporating", "evap_timer")

    def __init__(self, pos):
        self.pos = pos
        self.age = 0.0
        self.evaporating = False
        self.evap_timer = 0.0

    def update(self, dt):
        self.age += dt
        if self.age >= BH_LIFETIME and not self.evaporating:
            self.evaporating = True
            self.evap_timer = BH_EVAP_DURATION
        if self.evaporating:
            self.evap_timer -= dt

    @property
    def dead(self):
        return self.evaporating and self.evap_timer <= 0

    @property
    def strength(self):
        """Gravity multiplier — ramps up then fades during evaporation."""
        if self.evaporating:
            return max(0, self.evap_timer / BH_EVAP_DURATION)
        # Ramp up over first 2 seconds
        return min(1.0, self.age / 2.0)

    def gravity_accel(self, p):
        """Return gravitational acceleration vector at point p (complex)."""
        diff = self.pos - p
        dist = abs(diff)
        if dist < 0.01:
            dist = 0.01
        return self.strength * BH_GRAVITY * diff / (dist * dist * dist)

    def draw(self, surf, mode, affine_mat, hyper_b):
        scr = xform_point(self.pos, mode, affine_mat, hyper_b)
        s = self.strength

        # Accretion disk — rotating ring segments
        ring_r = int(BH_INFALL_RADIUS * DISK_RADIUS * s)
        if ring_r > 2:
            for k in range(24):
                angle = self.age * 2.0 + k * math.pi / 12
                r_vary = ring_r * (0.7 + 0.3 * math.sin(angle * 3 + k))
                x1 = scr[0] + int(r_vary * math.cos(angle))
                y1 = scr[1] + int(r_vary * math.sin(angle))
                x2 = scr[0] + int(r_vary * 0.8 * math.cos(angle + 0.15))
                y2 = scr[1] + int(r_vary * 0.8 * math.sin(angle + 0.15))
                alpha = max(0, min(255, int(120 * s)))
                col = (BH_ACCRETION[0], BH_ACCRETION[1], BH_ACCRETION[2], alpha)
                pygame.draw.line(surf, col[:3], (x1, y1), (x2, y2), 1)

        # Outer ring glow
        outer_r = int(BH_EVENT_HORIZON * DISK_RADIUS * 2.5 * s)
        if outer_r > 1:
            pygame.draw.circle(surf, BH_RING_COLOR, scr, outer_r, 2)
            pygame.draw.circle(surf, BH_RING_COLOR2, scr, max(1, outer_r // 2), 1)

        # Void center
        void_r = max(2, int(BH_EVENT_HORIZON * DISK_RADIUS * s))
        pygame.draw.circle(surf, BH_VOID_COLOR, scr, void_r)

        # Evaporation pulse
        if self.evaporating:
            pulse_r = int((1 - self.evap_timer / BH_EVAP_DURATION) * BH_WARP_RADIUS * DISK_RADIUS)
            alpha = max(0, int(self.evap_timer / BH_EVAP_DURATION * 200))
            pygame.draw.circle(surf, (255, 200, 255), scr, pulse_r, 2)


def bh_warp_point(z, black_holes):
    """Displace a point toward nearby black holes (for grid/visual warping)."""
    result = z
    for bh in black_holes:
        if bh.dead:
            continue
        diff = bh.pos - z
        dist = abs(diff)
        if dist < BH_WARP_RADIUS and dist > 0.01:
            # Pull strength falls off with distance, scaled by BH strength
            pull = bh.strength * 0.03 / (dist * dist)
            pull = min(pull, 0.15)  # cap to prevent runaway
            result += diff / dist * pull
    return result


def spaghettify_3d_vert(vert, player_pos, black_holes):
    """Stretch a 3D cube vertex toward the nearest black hole when inside infall radius."""
    x, y, z = vert
    for bh in black_holes:
        if bh.dead:
            continue
        diff = bh.pos - player_pos
        dist = abs(diff)
        if dist < BH_INFALL_RADIUS and dist > 0.01:
            # Direction toward BH in 2D
            toward = diff / dist
            # Stretch factor: stronger as player approaches event horizon
            t = 1.0 - (dist / BH_INFALL_RADIUS)
            stretch = 1.0 + t * 3.0 * bh.strength
            squeeze = 1.0 / (1.0 + t * 1.5 * bh.strength)
            # Project 3D vert onto toward-axis (in x,y plane) and perpendicular
            vx, vy = x, y
            along = vx * toward.real + vy * toward.imag
            perp = -vx * toward.imag + vy * toward.real
            along *= stretch
            perp *= squeeze
            x = along * toward.real - perp * toward.imag
            y = along * toward.imag + perp * toward.real
    return (x, y, z)


# ── Drawing helpers ──────────────────────────────────────────────────────────

def draw_grid(surf, mode, affine_mat, hyper_b, black_holes=()):
    for i in range(21):
        v = -1.0 + i * 0.1
        col = GRID_AXIS if abs(v) < 0.001 else GRID_COLOR

        # Vertical line
        raw = subdivide(complex(v, -1), complex(v, 1), GRID_SUB)
        if black_holes:
            raw = [bh_warp_point(p, black_holes) for p in raw]
        pts = [xform_point(p, mode, affine_mat, hyper_b) for p in raw]
        if len(pts) >= 2:
            pygame.draw.lines(surf, col, False, pts, 1)

        # Horizontal line
        raw = subdivide(complex(-1, v), complex(1, v), GRID_SUB)
        if black_holes:
            raw = [bh_warp_point(p, black_holes) for p in raw]
        pts = [xform_point(p, mode, affine_mat, hyper_b) for p in raw]
        if len(pts) >= 2:
            pygame.draw.lines(surf, col, False, pts, 1)


def draw_boundary(surf, mode):
    if mode in (MODE_HYPER, MODE_COMPOSITE):
        pygame.draw.circle(surf, DISK_FILL, CENTER, DISK_RADIUS)
        pygame.draw.circle(surf, DISK_BORDER, CENTER, DISK_RADIUS, 2)
    else:
        pygame.draw.circle(surf, (25, 25, 40), CENTER, DISK_RADIUS, 1)


def draw_cube(surf, player_pos, rot_ang, mode, affine_mat, hyper_b, black_holes=()):
    ax, ay, az = rot_ang
    verts_3d = [rotate_3d(v, ax, ay, az) for v in CUBE_VERTS]

    # Spaghettification: stretch verts toward nearby black holes
    if black_holes:
        verts_3d = [spaghettify_3d_vert(v, player_pos, black_holes) for v in verts_3d]

    edge_data = []
    for a_i, b_i in CUBE_EDGES:
        avg_z = (verts_3d[a_i][2] + verts_3d[b_i][2]) / 2
        edge_data.append((avg_z, a_i, b_i))
    edge_data.sort(key=lambda x: x[0])

    for avg_z, a_i, b_i in edge_data:
        pts = xform_3d_edge(
            verts_3d[a_i], verts_3d[b_i], EDGE_SUB,
            mode, affine_mat, hyper_b, player_pos
        )
        depth = max(0.3, min(1.0, (avg_z + CS) / (2 * CS) * 0.7 + 0.3))
        col = tuple(int(c * depth) for c in PLAYER_EDGE)
        if len(pts) >= 2:
            pygame.draw.lines(surf, col, False, pts, 2)

    verts_2d = [perspective(v) + player_pos for v in verts_3d]
    for v in verts_2d:
        pygame.draw.circle(surf, PLAYER_VERT, xform_point(v, mode, affine_mat, hyper_b), 3)


COMPOSITE_COL = (180, 120, 255)


BH_HUD_COL = (200, 80, 220)


def draw_hud(surf, font, mode, elapsed, shift_timer, shift_count, speed_mult,
             player_pos, show_grid, enemy_count, affine_mat, hyper_b,
             black_holes=(), player_vel=complex(0, 0)):
    y = 10
    mode_col = COMPOSITE_COL if mode == MODE_COMPOSITE else WARN_COL
    lines = [
        (f"MODE: {MODE_NAMES[mode]}", mode_col),
        (f"Time: {elapsed:.1f}s", HUD_COL),
        (f"Next Shift: {max(0, SHIFT_INTERVAL - shift_timer):.1f}s", HUD_COL),
        (f"Shifts: {shift_count}", HUD_COL),
        (f"Speed: x{speed_mult:.2f}", HUD_COL),
        (f"Enemies: {enemy_count}", HUD_COL),
        (f"Pos: ({player_pos.real:+.2f}, {player_pos.imag:+.2f})", HUD_COL),
        (f"Vel: {abs(player_vel):.3f}", HUD_COL),
        (f"Grid: {'ON' if show_grid else 'OFF'}  (G)", HUD_COL),
    ]
    if mode in (MODE_AFFINE, MODE_COMPOSITE):
        a, b_, c, d = affine_mat
        lines.append((f"Affine: [{a:.2f} {b_:.2f}] [{c:.2f} {d:.2f}]", HUD_COL))
    if mode in (MODE_HYPER, MODE_COMPOSITE):
        lines.append((f"|b|: {abs(hyper_b):.3f}", HUD_COL))
    # Black hole status
    active_bh = [bh for bh in black_holes if not bh.dead]
    if active_bh:
        for i, bh in enumerate(active_bh):
            remaining = max(0, BH_LIFETIME - bh.age) if not bh.evaporating else 0
            dist = abs(bh.pos - player_pos)
            status = "EVAPORATING" if bh.evaporating else f"{remaining:.1f}s"
            lines.append((f"BH{i}: d={dist:.2f} [{status}]", BH_HUD_COL))
    for text, col in lines:
        img = font.render(text, True, col)
        surf.blit(img, (12, y))
        y += 22


def draw_shift_warning(surf, font, shift_timer):
    """Flash a warning when a Quantum Shift is imminent."""
    remaining = SHIFT_INTERVAL - shift_timer
    if remaining <= 3.0:
        alpha = int(abs(math.sin(shift_timer * 5)) * 255)
        col = (255, 255, min(255, 80 + alpha), min(255, alpha))
        text = font.render(f"QUANTUM SHIFT IN {remaining:.1f}s", True, col[:3])
        rect = text.get_rect(center=(WIDTH // 2, 60))
        surf.blit(text, rect)


def draw_shift_flash(surf, flash_timer):
    """Brief white flash on geometry switch."""
    if flash_timer > 0:
        alpha = min(255, int(flash_timer * 600))
        overlay = pygame.Surface((WIDTH, HEIGHT))
        overlay.fill(SHIFT_FLASH)
        overlay.set_alpha(alpha)
        surf.blit(overlay, (0, 0))


def draw_game_over(surf, font, elapsed, shift_count):
    overlay = pygame.Surface((WIDTH, HEIGHT))
    overlay.fill((0, 0, 0))
    overlay.set_alpha(180)
    surf.blit(overlay, (0, 0))

    big = pygame.font.SysFont("monospace", 48, bold=True)
    mid = pygame.font.SysFont("monospace", 28, bold=True)
    small = font

    title = big.render("GAME OVER", True, GAME_OVER_COL)
    surf.blit(title, title.get_rect(center=(WIDTH // 2, HEIGHT // 2 - 80)))

    time_txt = mid.render(f"Time Survived: {elapsed:.1f}s", True, HUD_COL)
    surf.blit(time_txt, time_txt.get_rect(center=(WIDTH // 2, HEIGHT // 2)))

    shift_txt = mid.render(f"Quantum Shifts Survived: {shift_count}", True, HUD_COL)
    surf.blit(shift_txt, shift_txt.get_rect(center=(WIDTH // 2, HEIGHT // 2 + 45)))

    restart = small.render("Press SPACE or ENTER to restart", True, WARN_COL)
    surf.blit(restart, restart.get_rect(center=(WIDTH // 2, HEIGHT // 2 + 110)))


# ── Spawning ─────────────────────────────────────────────────────────────────

def spawn_enemy(speed_mult):
    """Spawn an enemy at a random edge position, heading roughly toward centre."""
    angle = random.uniform(0, 2 * math.pi)
    spawn_r = 1.15
    pos = complex(spawn_r * math.cos(angle), spawn_r * math.sin(angle))
    # Aim toward a random point near the centre
    target = complex(random.uniform(-0.2, 0.2), random.uniform(-0.2, 0.2))
    direction = target - pos
    if abs(direction) > 0:
        direction /= abs(direction)
    speed = ENEMY_BASE_SPEED * speed_mult * random.uniform(0.7, 1.3)
    vel = direction * speed
    kind = random.choice(["tri", "hex"])
    return Enemy(pos, vel, kind)


# ── Main loop ────────────────────────────────────────────────────────────────

def main():
    pygame.init()
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("The Hyperbolic Quagmire")
    clock = pygame.time.Clock()
    font = pygame.font.SysFont("monospace", 16, bold=True)

    def reset_game():
        return {
            "mode": MODE_AFFINE,
            "player_pos": complex(0, 0),
            "player_vel": complex(0, 0),
            "rot": [0.0, 0.0, 0.0],
            "enemies": [],
            "black_holes": [],
            "bh_spawn_timer": random.uniform(BH_SPAWN_MIN, BH_SPAWN_MAX),
            "elapsed": 0.0,
            "shift_timer": 0.0,
            "shift_count": 0,
            "spawn_timer": 0.0,
            "speed_mult": 1.0,
            "speed_timer": 0.0,
            "flash_timer": 0.0,
            "show_grid": True,
            "alive": True,
        }

    state = reset_game()

    running = True
    while running:
        dt = clock.get_time() / 1000.0
        dt = min(dt, 0.05)  # cap delta to avoid spiral of death
        mouse_pos = pygame.mouse.get_pos()
        mouse_math = screen_to_math(mouse_pos)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_4:
                    state["mode"] = MODE_COMPOSITE
                    state["flash_timer"] = 0.15
                elif event.key == pygame.K_g:
                    state["show_grid"] = not state["show_grid"]
                elif event.key in (pygame.K_SPACE, pygame.K_RETURN):
                    if not state["alive"]:
                        state = reset_game()

        if not state["alive"]:
            # Still draw the frozen scene + game over overlay
            _draw_scene(screen, font, state, mouse_math)
            draw_game_over(screen, font, state["elapsed"], state["shift_count"])
            pygame.display.flip()
            clock.tick(FPS)
            continue

        # ── Player movement (WASD) with momentum ─────────────────────
        keys = pygame.key.get_pressed()
        dx, dy = 0.0, 0.0
        if keys[pygame.K_w] or keys[pygame.K_UP]:
            dy += 1
        if keys[pygame.K_s] or keys[pygame.K_DOWN]:
            dy -= 1
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:
            dx -= 1
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]:
            dx += 1

        # Apply WASD thrust to velocity
        if dx or dy:
            thrust = complex(dx, dy)
            thrust = thrust / abs(thrust) * PLAYER_SPEED
            state["player_vel"] += thrust * dt

        # Apply black hole gravity to velocity
        for bh in state["black_holes"]:
            if bh.dead:
                continue
            grav = bh.gravity_accel(state["player_pos"])
            state["player_vel"] += grav * dt

        # Friction / drag
        vel = state["player_vel"]
        if abs(vel) > 0:
            drag = min(abs(vel), PLAYER_FRICTION * dt)
            vel -= vel / abs(vel) * drag
        # Clamp max velocity
        if abs(vel) > PLAYER_MAX_VEL:
            vel = vel / abs(vel) * PLAYER_MAX_VEL
        state["player_vel"] = vel

        # Integrate position
        if state["mode"] in (MODE_HYPER, MODE_COMPOSITE):
            move_b = clamp_disk(state["player_vel"] * dt * 0.15, 0.3)
            new_pos = mobius(state["player_pos"], move_b)
            state["player_pos"] = clamp_disk(new_pos, 0.95)
        else:
            state["player_pos"] += state["player_vel"] * dt
            if abs(state["player_pos"]) > 0.95:
                state["player_pos"] = state["player_pos"] / abs(state["player_pos"]) * 0.95

        # ── Cube rotation ───────────────────────────────────────────
        state["rot"][0] += 0.8 * dt
        state["rot"][1] += 1.1 * dt
        state["rot"][2] += 0.5 * dt

        # ── Timers ──────────────────────────────────────────────────
        state["elapsed"] += dt
        state["shift_timer"] += dt
        state["spawn_timer"] += dt
        state["speed_timer"] += dt
        if state["flash_timer"] > 0:
            state["flash_timer"] -= dt

        # Speed increase every 10 s
        if state["speed_timer"] >= 10.0:
            state["speed_timer"] -= 10.0
            state["speed_mult"] += SPEED_INCREASE

        # Quantum Shift every 15 s — cycles Affine → Hyperbolic → Composite
        if state["shift_timer"] >= SHIFT_INTERVAL:
            state["shift_timer"] -= SHIFT_INTERVAL
            state["shift_count"] += 1
            cur_idx = SHIFT_CYCLE.index(state["mode"]) if state["mode"] in SHIFT_CYCLE else 0
            state["mode"] = SHIFT_CYCLE[(cur_idx + 1) % len(SHIFT_CYCLE)]
            state["flash_timer"] = 0.3

        # Spawn enemies
        spawn_cd = max(MIN_SPAWN_INTERVAL, SPAWN_INTERVAL / state["speed_mult"])
        if state["spawn_timer"] >= spawn_cd:
            state["spawn_timer"] -= spawn_cd
            state["enemies"].append(spawn_enemy(state["speed_mult"]))

        # ── Update enemies ──────────────────────────────────────────
        for e in state["enemies"]:
            e.update(dt)

        # Remove off-screen enemies
        state["enemies"] = [e for e in state["enemies"] if not e.is_offscreen()]

        # ── Black hole spawning & update ────────────────────────────
        state["bh_spawn_timer"] -= dt
        if state["bh_spawn_timer"] <= 0:
            state["bh_spawn_timer"] = random.uniform(BH_SPAWN_MIN, BH_SPAWN_MAX)
            bh_pos = complex(
                random.uniform(-0.6, 0.6),
                random.uniform(-0.6, 0.6),
            )
            # Don't spawn on top of the player
            if abs(bh_pos - state["player_pos"]) > 0.2:
                state["black_holes"].append(BlackHole(bh_pos))

        for bh in state["black_holes"]:
            bh.update(dt)
        state["black_holes"] = [bh for bh in state["black_holes"] if not bh.dead]

        # Black holes also pull enemies
        for e in state["enemies"]:
            for bh in state["black_holes"]:
                if bh.dead:
                    continue
                grav = bh.gravity_accel(e.pos)
                e.vel += grav * dt

        # ── Collision check (normalized space, before projection) ──
        for e in state["enemies"]:
            dist = abs(state["player_pos"] - e.pos)
            if dist < COLLISION_RADIUS + e.radius:
                state["alive"] = False
                break

        # ── Black hole collision / slingshot ─────────────────────────
        if state["alive"]:
            for bh in state["black_holes"]:
                if bh.dead or bh.evaporating:
                    continue
                dist = abs(state["player_pos"] - bh.pos)
                if dist < BH_EVENT_HORIZON:
                    # Slingshot check: high tangential velocity = orbit
                    vel = state["player_vel"]
                    if abs(vel) >= BH_SLINGSHOT_VEL:
                        # Deflect velocity perpendicular (slingshot)
                        toward = (bh.pos - state["player_pos"])
                        if abs(toward) > 0:
                            toward /= abs(toward)
                        # Reflect: remove radial component, boost tangential
                        radial = (vel.real * toward.real + vel.imag * toward.imag)
                        tang = vel - toward * radial
                        state["player_vel"] = tang * 1.5 - toward * radial * 0.3
                        # Push player out of event horizon
                        state["player_pos"] = bh.pos - toward * (BH_EVENT_HORIZON + 0.02)
                    else:
                        state["alive"] = False
                        break

        # ── Compute geometry params ─────────────────────────────────
        # Affine matrix: mouse controls shear/scale (used in Affine & Composite)
        mx, my = mouse_math.real, mouse_math.imag
        shear = mx * 0.8
        scale = 1.0 + my * 0.4
        affine_mat = (scale, shear, 0.0, scale)

        # Hyperbolic b: player position drives Mobius (used in Hyper & Composite)
        hyper_b = clamp_disk(state["player_pos"] * 0.5, 0.95)

        state["_affine_mat"] = affine_mat
        state["_hyper_b"] = hyper_b

        # ── Draw ────────────────────────────────────────────────────
        _draw_scene(screen, font, state, mouse_math)
        pygame.display.flip()
        clock.tick(FPS)

    pygame.quit()
    sys.exit()


def _draw_scene(screen, font, state, mouse_math):
    mode = state["mode"]
    affine_mat = state.get("_affine_mat", (1, 0, 0, 1))
    hyper_b = state.get("_hyper_b", complex(0, 0))
    black_holes = state.get("black_holes", [])

    screen.fill(BG)
    draw_boundary(screen, mode)

    if state["show_grid"]:
        draw_grid(screen, mode, affine_mat, hyper_b, black_holes)

    # Black holes (behind enemies/player)
    for bh in black_holes:
        bh.draw(screen, mode, affine_mat, hyper_b)

    # Enemies
    for e in state["enemies"]:
        e.draw(screen, mode, affine_mat, hyper_b)

    # Player cube (with spaghettification)
    draw_cube(screen, state["player_pos"], state["rot"], mode, affine_mat, hyper_b,
              black_holes)

    # Shift warning / flash
    draw_shift_warning(screen, font, state["shift_timer"])
    draw_shift_flash(screen, state["flash_timer"])

    # HUD
    draw_hud(screen, font, mode, state["elapsed"], state["shift_timer"],
             state["shift_count"], state["speed_mult"], state["player_pos"],
             state["show_grid"], len(state["enemies"]), affine_mat, hyper_b,
             black_holes, state.get("player_vel", complex(0, 0)))


if __name__ == "__main__":
    main()
