"""Geometry Engine — Shared math transforms for the Geometry Sandbox suite.

Supports: Euclidean, Affine, Hyperbolic (Poincaré), Composite,
Projective (vanishing point), Spherical (stereographic), Discrete (taxicab).

No pygame dependency — pure math operating on complex numbers and 3-tuples.
"""

import cmath
import math

# ── Mode constants (strings, decoupled from app key bindings) ────────────────
MODE_EUCLIDEAN = "euclidean"
MODE_AFFINE = "affine"
MODE_HYPERBOLIC = "hyperbolic"
MODE_COMPOSITE = "composite"
MODE_PROJECTIVE = "projective"
MODE_SPHERICAL = "spherical"
MODE_DISCRETE = "discrete"


# ── Display configuration ────────────────────────────────────────────────────

class DisplayConfig:
    """Screen-space constants. Each consumer creates one at startup."""
    __slots__ = ("center", "disk_radius")

    def __init__(self, center, disk_radius):
        self.center = center
        self.disk_radius = disk_radius


# ── Coordinate conversion ────────────────────────────────────────────────────

def math_to_screen(z, cfg):
    return (int(cfg.center[0] + z.real * cfg.disk_radius),
            int(cfg.center[1] - z.imag * cfg.disk_radius))


def screen_to_math(pos, cfg):
    return complex((pos[0] - cfg.center[0]) / cfg.disk_radius,
                   -(pos[1] - cfg.center[1]) / cfg.disk_radius)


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


def perspective_project(p, d=2.0):
    x, y, z = p
    denom = z + d
    if abs(denom) < 1e-12:
        denom = 1e-12
    return complex(x / denom, y / denom)


# ── Geometry primitives ──────────────────────────────────────────────────────

def mobius(z, b, a=None):
    """Möbius transform: f(z) = (a*z + b) / (conj(b)*z + conj(a)).
    If a is None, uses a=1 (translation only)."""
    if a is None:
        a = complex(1, 0)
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
    return complex(a * z.real + b * z.imag, c * z.real + d * z.imag)


def subdivide_line(a, b, n):
    return [a + (b - a) * t / n for t in range(n + 1)]


def subdivide_3d(a, b, n):
    return [
        (a[0] + (b[0] - a[0]) * t / n,
         a[1] + (b[1] - a[1]) * t / n,
         a[2] + (b[2] - a[2]) * t / n)
        for t in range(n + 1)
    ]


# ── Shape generation ─────────────────────────────────────────────────────────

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


# ── Mode-specific transforms (internal) ─────────────────────────────────────

def _apply_projective(z, shear):
    x, y = z.real, z.imag
    denom = 1.0 + y * shear
    if abs(denom) < 0.01:
        # Near the vanishing-point singularity — clamp to avoid overflow
        denom = 0.01 if denom >= 0 else -0.01
    result = complex(x / denom, y / denom)
    # Clamp output to prevent pygame coordinate overflow
    rx = max(-10.0, min(10.0, result.real))
    ry = max(-10.0, min(10.0, result.imag))
    return complex(rx, ry)


def _apply_spherical(z, tilt):
    x, y = z.real, z.imag
    r2 = x * x + y * y
    denom = 1.0 + r2
    # Inverse stereographic: plane → unit sphere
    X = 2.0 * x / denom
    Y = 2.0 * y / denom
    Z = (r2 - 1.0) / denom
    # Rotate sphere around X-axis by tilt
    ct, st = math.cos(tilt), math.sin(tilt)
    Y2 = Y * ct - Z * st
    Z2 = Y * st + Z * ct
    # Stereographic re-projection from north pole
    if abs(1.0 - Z2) < 1e-12:
        return z
    return complex(X / (1.0 - Z2), Y2 / (1.0 - Z2))


def _apply_discrete(z, grid_size):
    if grid_size < 1e-12:
        return z
    return complex(round(z.real / grid_size) * grid_size,
                   round(z.imag / grid_size) * grid_size)


# ── Core transform pipeline ─────────────────────────────────────────────────

def transform_point(p, mode, params, pre_warp=None):
    """Apply geometry transform to a math-space point.

    Returns math-space complex (caller does math_to_screen).

    params keys by mode:
        euclidean:  offset
        affine:     affine_mat, offset (default 0)
        hyperbolic: hyper_b
        composite:  hyper_b, affine_mat
        projective: shear, offset (default 0)
        spherical:  tilt, offset (default 0)
        discrete:   grid_size (default 0.1), offset (default 0)
    """
    if pre_warp is not None:
        p = pre_warp(p)

    if mode == MODE_EUCLIDEAN:
        return p + params.get("offset", 0)

    elif mode == MODE_AFFINE:
        return apply_affine(p, params["affine_mat"]) + params.get("offset", 0)

    elif mode == MODE_HYPERBOLIC:
        return clamp_to_disk(mobius(p, params["hyper_b"]))

    elif mode == MODE_COMPOSITE:
        h = clamp_to_disk(mobius(p, params["hyper_b"]))
        return apply_affine(h, params["affine_mat"])

    elif mode == MODE_PROJECTIVE:
        return _apply_projective(p, params.get("shear", 0)) + params.get("offset", 0)

    elif mode == MODE_SPHERICAL:
        return _apply_spherical(p, params.get("tilt", math.pi / 4)) + params.get("offset", 0)

    elif mode == MODE_DISCRETE:
        return _apply_discrete(
            p + params.get("offset", 0),
            params.get("grid_size", 0.1),
        )

    return p


def transform_point_to_screen(p, mode, params, cfg, pre_warp=None):
    return math_to_screen(transform_point(p, mode, params, pre_warp), cfg)


def transform_line(p1, p2, segments, mode, params, pre_warp=None):
    pts = subdivide_line(p1, p2, segments)
    return [transform_point(p, mode, params, pre_warp) for p in pts]


def transform_line_to_screen(p1, p2, segments, mode, params, cfg, pre_warp=None):
    pts = subdivide_line(p1, p2, segments)
    return [math_to_screen(transform_point(p, mode, params, pre_warp), cfg) for p in pts]


# ── 3D shape pipeline ────────────────────────────────────────────────────────

def get_projected_shape(vertices_3d, edges, rot_angles, mode, params, cfg,
                        center_offset=0j, edge_subdivisions=16,
                        vert_warp=None, pre_warp=None, perspective_d=2.0):
    """Full 3D→screen pipeline.

    Returns list of (avg_z, screen_points) for each edge, sorted far-to-near.
    Also returns the rotated 3D verts and projected 2D verts as second and third
    return values for vertex dot drawing.
    """
    ax, ay, az = rot_angles
    verts_3d = [rotate_3d(v, ax, ay, az) for v in vertices_3d]

    if vert_warp is not None:
        verts_3d = [vert_warp(v) for v in verts_3d]

    # Build edge data sorted by depth
    edge_data = []
    for a_i, b_i in edges:
        avg_z = (verts_3d[a_i][2] + verts_3d[b_i][2]) / 2
        # Subdivide in 3D, project to 2D, offset, then full transform
        pts_3d = subdivide_3d(verts_3d[a_i], verts_3d[b_i], edge_subdivisions)
        pts_2d = [perspective_project(p, perspective_d) + center_offset for p in pts_3d]
        screen_pts = [math_to_screen(transform_point(p, mode, params, pre_warp), cfg)
                      for p in pts_2d]
        edge_data.append((avg_z, screen_pts))

    edge_data.sort(key=lambda x: x[0])

    # Projected 2D verts for vertex dot drawing
    verts_2d = [perspective_project(v, perspective_d) + center_offset for v in verts_3d]
    vert_screen = [math_to_screen(transform_point(v, mode, params, pre_warp), cfg)
                   for v in verts_2d]

    return edge_data, verts_3d, vert_screen


# ── Black hole helpers (pure math, duck-typed on BH objects) ─────────────────

def bh_warp_point(z, black_holes, warp_radius=0.5):
    """Displace a point toward nearby black holes for visual grid warping."""
    result = z
    for bh in black_holes:
        if bh.dead:
            continue
        diff = bh.pos - z
        dist = abs(diff)
        if dist < warp_radius and dist > 0.01:
            pull = bh.strength * 0.03 / (dist * dist)
            pull = min(pull, 0.15)
            result += diff / dist * pull
    return result


def spaghettify_3d_vert(vert, player_pos, black_holes, infall_radius=0.18):
    """Stretch a 3D cube vertex toward the nearest black hole when inside infall radius."""
    x, y, z = vert
    for bh in black_holes:
        if bh.dead:
            continue
        diff = bh.pos - player_pos
        dist = abs(diff)
        if dist < infall_radius and dist > 0.01:
            toward = diff / dist
            t = 1.0 - (dist / infall_radius)
            stretch = 1.0 + t * 3.0 * bh.strength
            squeeze = 1.0 / (1.0 + t * 1.5 * bh.strength)
            vx, vy = x, y
            along = vx * toward.real + vy * toward.imag
            perp = -vx * toward.imag + vy * toward.real
            along *= stretch
            perp *= squeeze
            x = along * toward.real - perp * toward.imag
            y = along * toward.imag + perp * toward.real
    return (x, y, z)
