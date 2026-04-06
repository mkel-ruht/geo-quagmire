"""The Hyperbolic Quagmire — A 2D survival arcade game.

The player (a 3D wireframe cube) must avoid floating enemy shapes.
The geometry of the universe cycles between Affine, Hyperbolic,
Projective, Spherical, and Discrete every 15 seconds via a "Quantum Shift."

Controls:
    WASD        — move the cube in normalized space (-1 to 1)
    5           — force Projective mode
    6           — force Spherical mode
    7           — force Discrete mode
    G           — toggle background grid
    ESC         — quit
    SPACE/ENTER — restart after game over
"""

import math
import random
import sys

import pygame
import geometry_engine as ge

# ── Constants ────────────────────────────────────────────────────────────────
WIDTH, HEIGHT = 900, 900
CENTER = (WIDTH // 2, HEIGHT // 2)
DISK_RADIUS = 380
EDGE_SUB = 16
GRID_SUB = 50
FPS = 60

DISPLAY = ge.DisplayConfig(center=CENTER, disk_radius=DISK_RADIUS)

PLAYER_SPEED = 1.8
PLAYER_CUBE_SIZE = 0.04
PLAYER_FRICTION = 0.8
PLAYER_MAX_VEL = 0.7
ENEMY_BASE_SPEED = 0.12
SPEED_INCREASE = 0.05
SPAWN_INTERVAL = 1.2
MIN_SPAWN_INTERVAL = 0.35
SHIFT_INTERVAL = 15.0
COLLISION_RADIUS = 0.045

# Black Hole constants
BH_SPAWN_MIN = 20.0
BH_SPAWN_MAX = 30.0
BH_LIFETIME = 10.0
BH_GRAVITY = 0.08
BH_INFALL_RADIUS = 0.18
BH_EVENT_HORIZON = 0.05
BH_SLINGSHOT_VEL = 0.25
BH_WARP_RADIUS = 0.5
BH_EVAP_DURATION = 0.6

# Colours
BG = (8, 8, 18)
DISK_BORDER = (60, 50, 100)
DISK_FILL = (12, 12, 28)
GRID_COLOR = (25, 25, 45)
GRID_AXIS = (40, 40, 65)
PLAYER_EDGE = (80, 220, 255)
PLAYER_VERT = (140, 240, 255)
ENEMY_COLORS = [
    (255, 80, 80), (255, 160, 50), (200, 60, 200),
    (60, 220, 160), (220, 220, 60),
]
HUD_COL = (190, 200, 220)
WARN_COL = (255, 220, 80)
SHIFT_FLASH = (255, 255, 255)
GAME_OVER_COL = (255, 70, 70)
BH_VOID_COLOR = (0, 0, 0)
BH_RING_COLOR = (180, 60, 220)
BH_RING_COLOR2 = (255, 120, 40)
BH_ACCRETION = (200, 100, 50)
PROJECTIVE_COL = (180, 120, 255)
SPHERICAL_COL = (120, 220, 180)
DISCRETE_COL = (220, 180, 100)
BH_HUD_COL = (200, 80, 220)

MODE_AFFINE = 1
MODE_HYPER = 2
MODE_PROJECTIVE = 5
MODE_SPHERICAL = 6
MODE_DISCRETE = 7
MODE_NAMES = {
    MODE_AFFINE: "AFFINE",
    MODE_HYPER: "HYPERBOLIC",
    MODE_PROJECTIVE: "PROJECTIVE",
    MODE_SPHERICAL: "SPHERICAL",
    MODE_DISCRETE: "DISCRETE (TAXICAB)",
}
SHIFT_CYCLE = [MODE_AFFINE, MODE_HYPER, MODE_PROJECTIVE, MODE_SPHERICAL, MODE_DISCRETE]

MODE_COLORS = {
    MODE_AFFINE: WARN_COL,
    MODE_HYPER: WARN_COL,
    MODE_PROJECTIVE: PROJECTIVE_COL,
    MODE_SPHERICAL: SPHERICAL_COL,
    MODE_DISCRETE: DISCRETE_COL,
}

# Map game mode ints to engine mode strings
ENGINE_MODE_MAP = {
    MODE_AFFINE: ge.MODE_AFFINE,
    MODE_HYPER: ge.MODE_HYPERBOLIC,
    MODE_PROJECTIVE: ge.MODE_PROJECTIVE,
    MODE_SPHERICAL: ge.MODE_SPHERICAL,
    MODE_DISCRETE: ge.MODE_DISCRETE,
}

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


# ── Enemy shapes ─────────────────────────────────────────────────────────────

class Enemy:
    __slots__ = ("pos", "vel", "kind", "verts", "color", "radius")

    def __init__(self, pos, vel, kind):
        self.pos = pos
        self.vel = vel
        self.kind = kind
        self.radius = random.uniform(0.02, 0.045)
        self.verts = ge.base_shape(kind, self.radius)
        self.color = random.choice(ENEMY_COLORS)

    def update(self, dt):
        self.pos += self.vel * dt

    def is_offscreen(self):
        return abs(self.pos) > 1.6

    def draw(self, surf, engine_mode, params):
        n = len(self.verts)
        all_pts = []
        for i in range(n):
            p1 = self.verts[i] + self.pos
            p2 = self.verts[(i + 1) % n] + self.pos
            edge = ge.transform_line_to_screen(
                p1, p2, EDGE_SUB, engine_mode, params, DISPLAY)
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
        if self.evaporating:
            return max(0, self.evap_timer / BH_EVAP_DURATION)
        return min(1.0, self.age / 2.0)

    def gravity_accel(self, p):
        diff = self.pos - p
        dist = abs(diff)
        if dist < 0.01:
            dist = 0.01
        return self.strength * BH_GRAVITY * diff / (dist * dist * dist)

    def draw(self, surf, engine_mode, params):
        scr = ge.transform_point_to_screen(self.pos, engine_mode, params, DISPLAY)
        s = self.strength

        ring_r = int(BH_INFALL_RADIUS * DISK_RADIUS * s)
        if ring_r > 2:
            for k in range(24):
                angle = self.age * 2.0 + k * math.pi / 12
                r_vary = ring_r * (0.7 + 0.3 * math.sin(angle * 3 + k))
                x1 = scr[0] + int(r_vary * math.cos(angle))
                y1 = scr[1] + int(r_vary * math.sin(angle))
                x2 = scr[0] + int(r_vary * 0.8 * math.cos(angle + 0.15))
                y2 = scr[1] + int(r_vary * 0.8 * math.sin(angle + 0.15))
                pygame.draw.line(surf, BH_ACCRETION, (x1, y1), (x2, y2), 1)

        outer_r = int(BH_EVENT_HORIZON * DISK_RADIUS * 2.5 * s)
        if outer_r > 1:
            pygame.draw.circle(surf, BH_RING_COLOR, scr, outer_r, 2)
            pygame.draw.circle(surf, BH_RING_COLOR2, scr, max(1, outer_r // 2), 1)

        void_r = max(2, int(BH_EVENT_HORIZON * DISK_RADIUS * s))
        pygame.draw.circle(surf, BH_VOID_COLOR, scr, void_r)

        if self.evaporating:
            pulse_r = int((1 - self.evap_timer / BH_EVAP_DURATION) * BH_WARP_RADIUS * DISK_RADIUS)
            pygame.draw.circle(surf, (255, 200, 255), scr, pulse_r, 2)


# ── Drawing helpers ──────────────────────────────────────────────────────────

def draw_grid(surf, engine_mode, params, pre_warp=None):
    segs = 50 if engine_mode == ge.MODE_SPHERICAL else GRID_SUB
    for i in range(21):
        v = -1.0 + i * 0.1
        col = GRID_AXIS if abs(v) < 0.001 else GRID_COLOR

        pts = ge.transform_line_to_screen(
            complex(v, -1), complex(v, 1), segs,
            engine_mode, params, DISPLAY, pre_warp)
        if len(pts) >= 2:
            pygame.draw.lines(surf, col, False, pts, 1)

        pts = ge.transform_line_to_screen(
            complex(-1, v), complex(1, v), segs,
            engine_mode, params, DISPLAY, pre_warp)
        if len(pts) >= 2:
            pygame.draw.lines(surf, col, False, pts, 1)


def draw_boundary(surf, game_mode):
    if game_mode in (MODE_HYPER, MODE_SPHERICAL):
        pygame.draw.circle(surf, DISK_FILL, CENTER, DISK_RADIUS)
        pygame.draw.circle(surf, DISK_BORDER, CENTER, DISK_RADIUS, 2)
    else:
        pygame.draw.circle(surf, (25, 25, 40), CENTER, DISK_RADIUS, 1)


def draw_cube(surf, player_pos, rot_ang, engine_mode, params,
              black_holes=()):
    vert_warp = None
    pre_warp = None
    if black_holes:
        bhs = black_holes
        vert_warp = lambda v: ge.spaghettify_3d_vert(v, player_pos, bhs, BH_INFALL_RADIUS)
        pre_warp = lambda z: ge.bh_warp_point(z, bhs, BH_WARP_RADIUS)

    edge_data, verts_3d, vert_screen = ge.get_projected_shape(
        CUBE_VERTS, CUBE_EDGES, rot_ang, engine_mode, params, DISPLAY,
        center_offset=player_pos, edge_subdivisions=EDGE_SUB,
        vert_warp=vert_warp, pre_warp=pre_warp,
    )

    for avg_z, pts in edge_data:
        depth = max(0.3, min(1.0, (avg_z + CS) / (2 * CS) * 0.7 + 0.3))
        col = tuple(int(c * depth) for c in PLAYER_EDGE)
        if len(pts) >= 2:
            pygame.draw.lines(surf, col, False, pts, 2)

    for spt in vert_screen:
        pygame.draw.circle(surf, PLAYER_VERT, spt, 3)


def draw_hud(surf, font, game_mode, elapsed, shift_timer, shift_count,
             speed_mult, player_pos, show_grid, enemy_count,
             params, black_holes=(), player_vel=complex(0, 0)):
    y = 10
    mode_col = MODE_COLORS.get(game_mode, WARN_COL)
    lines = [
        (f"MODE: {MODE_NAMES[game_mode]}", mode_col),
        (f"Time: {elapsed:.1f}s", HUD_COL),
        (f"Next Shift: {max(0, SHIFT_INTERVAL - shift_timer):.1f}s", HUD_COL),
        (f"Shifts: {shift_count}", HUD_COL),
        (f"Speed: x{speed_mult:.2f}", HUD_COL),
        (f"Enemies: {enemy_count}", HUD_COL),
        (f"Pos: ({player_pos.real:+.2f}, {player_pos.imag:+.2f})", HUD_COL),
        (f"Vel: {abs(player_vel):.3f}", HUD_COL),
        (f"Grid: {'ON' if show_grid else 'OFF'}  (G)", HUD_COL),
    ]
    affine_mat = params.get("affine_mat", (1, 0, 0, 1))
    hyper_b = params.get("hyper_b", 0)
    if game_mode == MODE_AFFINE:
        a, b_, c, d = affine_mat
        lines.append((f"Affine: [{a:.2f} {b_:.2f}] [{c:.2f} {d:.2f}]", HUD_COL))
    elif game_mode == MODE_HYPER:
        lines.append((f"|b|: {abs(hyper_b):.3f}", HUD_COL))
    elif game_mode == MODE_PROJECTIVE:
        lines.append((f"Shear: {params.get('shear', 0):.3f}", HUD_COL))
    elif game_mode == MODE_SPHERICAL:
        lines.append((f"Tilt: {math.degrees(params.get('tilt', 0)):.1f}°", HUD_COL))
    elif game_mode == MODE_DISCRETE:
        lines.append((f"Grid size: {params.get('grid_size', 0.1):.2f}", HUD_COL))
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
    remaining = SHIFT_INTERVAL - shift_timer
    if remaining <= 3.0:
        alpha = int(abs(math.sin(shift_timer * 5)) * 255)
        col = (255, 255, min(255, 80 + alpha))
        text = font.render(f"QUANTUM SHIFT IN {remaining:.1f}s", True, col)
        rect = text.get_rect(center=(WIDTH // 2, 60))
        surf.blit(text, rect)


def draw_shift_flash(surf, flash_timer):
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

    title = big.render("GAME OVER", True, GAME_OVER_COL)
    surf.blit(title, title.get_rect(center=(WIDTH // 2, HEIGHT // 2 - 80)))

    time_txt = mid.render(f"Time Survived: {elapsed:.1f}s", True, HUD_COL)
    surf.blit(time_txt, time_txt.get_rect(center=(WIDTH // 2, HEIGHT // 2)))

    shift_txt = mid.render(f"Quantum Shifts Survived: {shift_count}", True, HUD_COL)
    surf.blit(shift_txt, shift_txt.get_rect(center=(WIDTH // 2, HEIGHT // 2 + 45)))

    restart = font.render("Press SPACE or ENTER to restart", True, WARN_COL)
    surf.blit(restart, restart.get_rect(center=(WIDTH // 2, HEIGHT // 2 + 110)))


# ── Spawning ─────────────────────────────────────────────────────────────────

def spawn_enemy(speed_mult):
    angle = random.uniform(0, 2 * math.pi)
    pos = complex(1.15 * math.cos(angle), 1.15 * math.sin(angle))
    target = complex(random.uniform(-0.2, 0.2), random.uniform(-0.2, 0.2))
    direction = target - pos
    if abs(direction) > 0:
        direction /= abs(direction)
    speed = ENEMY_BASE_SPEED * speed_mult * random.uniform(0.7, 1.3)
    kind = random.choice(["tri", "hex"])
    return Enemy(pos, direction * speed, kind)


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
        dt = min(dt, 0.05)
        mouse_pos = pygame.mouse.get_pos()
        mouse_math = ge.screen_to_math(mouse_pos, DISPLAY)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key == pygame.K_5:
                    state["mode"] = MODE_PROJECTIVE
                    state["flash_timer"] = 0.15
                elif event.key == pygame.K_6:
                    state["mode"] = MODE_SPHERICAL
                    state["flash_timer"] = 0.15
                elif event.key == pygame.K_7:
                    state["mode"] = MODE_DISCRETE
                    state["flash_timer"] = 0.15
                elif event.key == pygame.K_g:
                    state["show_grid"] = not state["show_grid"]
                elif event.key in (pygame.K_SPACE, pygame.K_RETURN):
                    if not state["alive"]:
                        state = reset_game()

        if not state["alive"]:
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

        if dx or dy:
            thrust = complex(dx, dy)
            thrust = thrust / abs(thrust) * PLAYER_SPEED
            state["player_vel"] += thrust * dt

        for bh in state["black_holes"]:
            if not bh.dead:
                state["player_vel"] += bh.gravity_accel(state["player_pos"]) * dt

        vel = state["player_vel"]
        if abs(vel) > 0:
            drag = min(abs(vel), PLAYER_FRICTION * dt)
            vel -= vel / abs(vel) * drag
        if abs(vel) > PLAYER_MAX_VEL:
            vel = vel / abs(vel) * PLAYER_MAX_VEL
        state["player_vel"] = vel

        if state["mode"] == MODE_HYPER:
            move_b = ge.clamp_to_disk(state["player_vel"] * dt * 0.15, 0.3)
            new_pos = ge.mobius(state["player_pos"], move_b)
            state["player_pos"] = ge.clamp_to_disk(new_pos, 0.95)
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

        if state["speed_timer"] >= 10.0:
            state["speed_timer"] -= 10.0
            state["speed_mult"] += SPEED_INCREASE

        if state["shift_timer"] >= SHIFT_INTERVAL:
            state["shift_timer"] -= SHIFT_INTERVAL
            state["shift_count"] += 1
            cur_idx = SHIFT_CYCLE.index(state["mode"]) if state["mode"] in SHIFT_CYCLE else 0
            state["mode"] = SHIFT_CYCLE[(cur_idx + 1) % len(SHIFT_CYCLE)]
            state["flash_timer"] = 0.3

        spawn_cd = max(MIN_SPAWN_INTERVAL, SPAWN_INTERVAL / state["speed_mult"])
        if state["spawn_timer"] >= spawn_cd:
            state["spawn_timer"] -= spawn_cd
            state["enemies"].append(spawn_enemy(state["speed_mult"]))

        # ── Black hole spawning & update ────────────────────────────
        state["bh_spawn_timer"] -= dt
        if state["bh_spawn_timer"] <= 0:
            state["bh_spawn_timer"] = random.uniform(BH_SPAWN_MIN, BH_SPAWN_MAX)
            bh_pos = complex(random.uniform(-0.6, 0.6), random.uniform(-0.6, 0.6))
            if abs(bh_pos - state["player_pos"]) > 0.2:
                state["black_holes"].append(BlackHole(bh_pos))

        for bh in state["black_holes"]:
            bh.update(dt)
        state["black_holes"] = [bh for bh in state["black_holes"] if not bh.dead]

        # ── Update enemies (time dilation + gravity + tidal disruption) ──
        active_bhs = [bh for bh in state["black_holes"] if not bh.dead]
        survived = []
        for e in state["enemies"]:
            consumed = False
            for bh in active_bhs:
                if abs(e.pos - bh.pos) < BH_EVENT_HORIZON:
                    consumed = True
                    break
            if consumed:
                continue

            e_dt = dt
            for bh in active_bhs:
                dist = abs(e.pos - bh.pos)
                if dist < BH_WARP_RADIUS:
                    ratio = BH_EVENT_HORIZON / max(dist, BH_EVENT_HORIZON + 0.001)
                    dilation = math.sqrt(max(0.01, 1.0 - ratio)) * bh.strength
                    blend = 1.0 - (dist / BH_WARP_RADIUS)
                    e_dt *= 1.0 - blend * (1.0 - dilation)

            for bh in active_bhs:
                e.vel += bh.gravity_accel(e.pos) * e_dt
            e.update(e_dt)
            if not e.is_offscreen():
                survived.append(e)
        state["enemies"] = survived

        # ── Collision check ─────────────────────────────────────────
        for e in state["enemies"]:
            if abs(state["player_pos"] - e.pos) < COLLISION_RADIUS + e.radius:
                state["alive"] = False
                break

        if state["alive"]:
            for bh in state["black_holes"]:
                if bh.dead or bh.evaporating:
                    continue
                dist = abs(state["player_pos"] - bh.pos)
                if dist < BH_EVENT_HORIZON:
                    vel = state["player_vel"]
                    if abs(vel) >= BH_SLINGSHOT_VEL:
                        toward = (bh.pos - state["player_pos"])
                        if abs(toward) > 0:
                            toward /= abs(toward)
                        radial = vel.real * toward.real + vel.imag * toward.imag
                        tang = vel - toward * radial
                        state["player_vel"] = tang * 1.5 - toward * radial * 0.3
                        state["player_pos"] = bh.pos - toward * (BH_EVENT_HORIZON + 0.02)
                    else:
                        state["alive"] = False
                        break

        # ── Compute geometry params ─────────────────────────────────
        mx, my = mouse_math.real, mouse_math.imag
        affine_mat = (1.0 + my * 0.4, mx * 0.8, 0.0, 1.0 + my * 0.4)
        hyper_b = ge.clamp_to_disk(state["player_pos"] * 0.5, 0.95)
        shear_val = my * 1.5
        tilt_val = math.pi / 4 + my * math.pi / 4

        state["_engine_mode"] = ENGINE_MODE_MAP[state["mode"]]
        state["_params"] = {
            "affine_mat": affine_mat,
            "hyper_b": hyper_b,
            "offset": complex(0, 0),
            "shear": shear_val,
            "tilt": tilt_val,
            "grid_size": 0.1,
        }

        # ── Draw ────────────────────────────────────────────────────
        _draw_scene(screen, font, state, mouse_math)
        pygame.display.flip()
        clock.tick(FPS)

    pygame.quit()
    sys.exit()


def _draw_scene(screen, font, state, mouse_math):
    game_mode = state["mode"]
    engine_mode = state.get("_engine_mode", ge.MODE_AFFINE)
    params = state.get("_params", {"affine_mat": (1, 0, 0, 1), "hyper_b": 0j})
    black_holes = state.get("black_holes", [])

    bh_warp = None
    if black_holes:
        bh_warp = lambda z: ge.bh_warp_point(z, black_holes, BH_WARP_RADIUS)

    screen.fill(BG)
    draw_boundary(screen, game_mode)

    if state["show_grid"]:
        draw_grid(screen, engine_mode, params, bh_warp)

    for bh in black_holes:
        bh.draw(screen, engine_mode, params)

    for e in state["enemies"]:
        e.draw(screen, engine_mode, params)

    draw_cube(screen, state["player_pos"], state["rot"], engine_mode, params,
              black_holes)

    draw_shift_warning(screen, font, state["shift_timer"])
    draw_shift_flash(screen, state["flash_timer"])

    draw_hud(screen, font, game_mode, state["elapsed"], state["shift_timer"],
             state["shift_count"], state["speed_mult"], state["player_pos"],
             state["show_grid"], len(state["enemies"]), params,
             black_holes, state.get("player_vel", 0j))


if __name__ == "__main__":
    main()
