"""Shape-agnostic procedural 3D surface & cellular lattice modifier (Voronoi, Gyroid, Schwarz-P, Diamond).

Operates on ANY watertight or Compound STL mesh using:
1. Winding-number Z-column voxelization (automatically fuses overlapping Compound solids cleanly)
2. Exact Euclidean Signed Distance Field (scipy.ndimage.distance_transform_edt)
3. General morphological thin-feature preservation (keeps delicate regions solid automatically)
4. True 3D blue-noise Voronoi (cKDTree F2-F1) or TPMS implicit lattice evaluation
5. Connected-component filtering (guarantees zero floating islands)
6. Marching Cubes extraction (guarantees 100% closed watertight manifold STL)
"""

import math
import struct
from pathlib import Path
from typing import Dict, Any, Tuple

import numpy as np
from scipy.ndimage import distance_transform_edt, gaussian_filter, label
from scipy.spatial import cKDTree
from skimage import measure


def _read_binary_stl(stl_path: Path) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Reads binary STL into (v1, v2, v3) float32 arrays of shape (N, 3)."""
    with open(stl_path, "rb") as f:
        header = f.read(80)
        count_bytes = f.read(4)
        if len(count_bytes) < 4:
            raise ValueError(f"Invalid STL file: {stl_path}")
        count = struct.unpack("<I", count_bytes)[0]
        dtype = np.dtype([
            ("normal", ("<f4", 3)),
            ("v1", ("<f4", 3)),
            ("v2", ("<f4", 3)),
            ("v3", ("<f4", 3)),
            ("attr", "<u2"),
        ])
        raw = np.frombuffer(f.read(count * 50), dtype=dtype, count=count)
    return raw["v1"].copy(), raw["v2"].copy(), raw["v3"].copy()


def _write_binary_stl(stl_path: Path, verts: np.ndarray, faces: np.ndarray) -> None:
    """Writes indexed triangle mesh (verts, faces) to a standard binary STL with outward unit normals."""
    tris = verts[faces].astype(np.float32)
    e1 = tris[:, 1] - tris[:, 0]
    e2 = tris[:, 2] - tris[:, 0]
    normals = np.cross(e1, e2)
    lengths = np.linalg.norm(normals, axis=1, keepdims=True)
    normals = np.divide(normals, np.maximum(lengths, 1e-12)).astype(np.float32)

    count = len(faces)
    dtype = np.dtype([
        ("normal", ("<f4", 3)),
        ("v1", ("<f4", 3)),
        ("v2", ("<f4", 3)),
        ("v3", ("<f4", 3)),
        ("attr", "<u2"),
    ])
    buf = np.zeros(count, dtype=dtype)
    buf["normal"] = normals
    buf["v1"] = tris[:, 0]
    buf["v2"] = tris[:, 1]
    buf["v3"] = tris[:, 2]
    buf["attr"] = 0

    header = b"Bambu VLM Studio Procedural Surface Lattice STL".ljust(80, b"\x00")[:80]
    with open(stl_path, "wb") as f:
        f.write(header)
        f.write(struct.pack("<I", count))
        f.write(buf.tobytes())


def _voxelize_mesh(
    v1: np.ndarray,
    v2: np.ndarray,
    v3: np.ndarray,
    resolution: int,
) -> Tuple[np.ndarray, np.ndarray, float, np.ndarray, np.ndarray]:
    """Voxelizes any solid or Compound triangle mesh via Z-ray winding depth."""
    all_v = np.concatenate([v1, v2, v3], axis=0)
    bmin = all_v.min(axis=0).astype(np.float64)
    bmax = all_v.max(axis=0).astype(np.float64)
    ext = np.maximum(bmax - bmin, 1e-3)

    pitch = float(ext.max() / max(60, min(resolution, 240)))
    pad = 3.0 * pitch
    gmin = bmin - pad
    gmax = bmax + pad
    shape = np.ceil((gmax - gmin) / pitch).astype(int) + 1
    nx, ny, nz = int(shape[0]), int(shape[1]), int(shape[2])

    xs = gmin[0] + np.arange(nx) * pitch
    ys = gmin[1] + np.arange(ny) * pitch

    tx_min = np.maximum(0, np.ceil((np.minimum(np.minimum(v1[:, 0], v2[:, 0]), v3[:, 0]) - gmin[0]) / pitch).astype(int))
    tx_max = np.minimum(nx - 1, np.floor((np.maximum(np.maximum(v1[:, 0], v2[:, 0]), v3[:, 0]) - gmin[0]) / pitch).astype(int))
    ty_min = np.maximum(0, np.ceil((np.minimum(np.minimum(v1[:, 1], v2[:, 1]), v3[:, 1]) - gmin[1]) / pitch).astype(int))
    ty_max = np.minimum(ny - 1, np.floor((np.maximum(np.maximum(v1[:, 1], v2[:, 1]), v3[:, 1]) - gmin[1]) / pitch).astype(int))

    tri_n = np.cross(v2 - v1, v3 - v1)
    nz_n = tri_n[:, 2]
    idxs = np.nonzero((tx_max >= tx_min) & (ty_max >= ty_min) & (np.abs(nz_n) > 1e-8))[0]

    diff = np.zeros((nx, ny, nz + 1), dtype=np.int16)
    for idx in idxs:
        a, b, c = v1[idx], v2[idx], v3[idx]
        ix0, ix1, iy0, iy1 = tx_min[idx], tx_max[idx], ty_min[idx], ty_max[idx]
        v0x, v0y = b[0] - a[0], b[1] - a[1]
        v1x, v1y = c[0] - a[0], c[1] - a[1]
        denom = v0x * v1y - v1x * v0y
        if abs(denom) < 1e-10:
            continue
        px = xs[ix0:ix1 + 1][:, None] - a[0]
        py = ys[iy0:iy1 + 1][None, :] - a[1]
        inv_d = 1.0 / denom
        u = (px * v1y - v1x * py) * inv_d
        v = (v0x * py - px * v0y) * inv_d
        hit = (u >= -1e-6) & (v >= -1e-6) & (u + v <= 1.0 + 1e-6)
        if not np.any(hit):
            continue
        hi, hj = np.nonzero(hit)
        z_hit = a[2] + u[hi, hj] * (b[2] - a[2]) + v[hi, hj] * (c[2] - a[2])
        iz = np.clip(np.ceil((z_hit - gmin[2]) / pitch).astype(int), 0, nz)
        np.add.at(diff, (ix0 + hi, iy0 + hj, iz), 1 if nz_n[idx] < 0 else -1)

    inside = np.cumsum(diff[:, :, :nz], axis=2) > 0
    return inside, gmin, pitch, bmin, bmax


def _sample_blue_noise_sites(
    surface_pts: np.ndarray,
    cell_size_mm: float,
    seed: int = 42,
) -> np.ndarray:
    """Greedy blue-noise Poisson-disk downsampling on any 3D surface for even Voronoi cell spacing."""
    if len(surface_pts) == 0:
        return np.zeros((0, 3), dtype=np.float32)

    rng = np.random.default_rng(seed)
    pts = surface_pts[rng.permutation(len(surface_pts))]
    min_d2 = (cell_size_mm * 0.85) ** 2

    seeds = [pts[0]]
    for pt in pts[1:]:
        arr = np.asarray(seeds)
        if float(np.min(np.sum((arr - pt) ** 2, axis=1))) >= min_d2:
            seeds.append(pt)
    return np.asarray(seeds, dtype=np.float32)


def _evaluate_pattern_sdf(
    pattern: str,
    band_pts: np.ndarray,
    surface_pts: np.ndarray,
    cell_size_mm: float,
    strut_thickness_mm: float,
    seed: int,
) -> Tuple[np.ndarray, int]:
    """Evaluates the negative-inside strut SDF on the shell band points for any pattern."""
    if pattern == "voronoi":
        seeds = _sample_blue_noise_sites(surface_pts, cell_size_mm=cell_size_mm, seed=seed)
        if len(seeds) < 2:
            return np.full(len(band_pts), -strut_thickness_mm, dtype=np.float32), len(seeds)
        dists, _ = cKDTree(seeds).query(band_pts, k=2, workers=-1)
        d_wall = (dists[:, 1] - dists[:, 0]) * 0.5
        return (d_wall - (strut_thickness_mm * 0.5)).astype(np.float32), len(seeds)

    k = (2.0 * math.pi) / max(cell_size_mm, 2.0)
    x = band_pts[:, 0] * k
    y = band_pts[:, 1] * k
    z = band_pts[:, 2] * k

    if pattern == "gyroid":
        val = np.sin(x) * np.cos(y) + np.sin(y) * np.cos(z) + np.sin(z) * np.cos(x)
        # Approximate Euclidean distance: |val| / k
        d_wall = np.abs(val) / k
        return (d_wall - (strut_thickness_mm * 0.5)).astype(np.float32), 0

    if pattern == "schwarz_p":
        val = np.cos(x) + np.cos(y) + np.cos(z)
        d_wall = np.abs(val) / k
        return (d_wall - (strut_thickness_mm * 0.5)).astype(np.float32), 0

    if pattern == "diamond":
        val = (
            np.sin(x) * np.sin(y) * np.sin(z)
            + np.sin(x) * np.cos(y) * np.cos(z)
            + np.cos(x) * np.sin(y) * np.cos(z)
            + np.cos(x) * np.cos(y) * np.sin(z)
        )
        d_wall = np.abs(val) / k
        return (d_wall - (strut_thickness_mm * 0.5)).astype(np.float32), 0

    return np.full(len(band_pts), -strut_thickness_mm, dtype=np.float32), 0


def apply_surface_modifier(stl_path: Path, modifier: Any) -> Dict[str, Any]:
    """Applies a procedural surface modifier (Voronoi / Gyroid / Schwarz-P / Diamond) in-place to any STL."""
    pattern = getattr(modifier, "pattern", "none")
    if not pattern or pattern == "none":
        return {"applied": False, "pattern": "none"}

    cell_size = float(getattr(modifier, "cell_size_mm", 9.0))
    strut_width = float(getattr(modifier, "strut_thickness_mm", 2.5))
    shell_thick = float(getattr(modifier, "shell_thickness_mm", 3.0))
    solid_core = bool(getattr(modifier, "solid_core", False))
    preserve_base = float(getattr(modifier, "preserve_base_mm", 4.5))
    preserve_thin = float(getattr(modifier, "preserve_thin_mm", 3.2))
    resolution = int(getattr(modifier, "resolution", 175))
    seed = int(getattr(modifier, "seed", 42))

    v1, v2, v3 = _read_binary_stl(stl_path)
    inside, gmin, pitch, bmin, bmax = _voxelize_mesh(v1, v2, v3, resolution=resolution)
    if not np.any(inside):
        return {"applied": False, "pattern": pattern, "error": "Empty voxelization"}

    d_in = distance_transform_edt(inside) * pitch
    d_out = distance_transform_edt(~inside) * pitch
    sdf = (d_out - d_in).astype(np.float32)

    nx, ny, nz = inside.shape
    zs = gmin[2] + np.arange(nz) * pitch

    # Pure organic SDF smooth-blend mode: rounds sharp 90-deg boolean creases while preserving flat Z=0 base
    if pattern == "smooth":
        blend_radius = float(getattr(modifier, "blend_radius_mm", 2.0))
        sigma_vox = max(0.6, min(blend_radius / max(pitch, 0.1), 2.5))
        smoothed = gaussian_filter(sdf, sigma=sigma_vox)
        # Keep the bottom contact plane flat at Z = bmin[2] while smoothing the crease cleanly
        z_floor = (bmin[2] + 0.17 * pitch - zs[None, None, :]).astype(np.float32)
        final_sdf = gaussian_filter(np.maximum(smoothed, z_floor), sigma=0.45)
        # Prevent micro-sliver triangles (<1e-3 * pitch) near exact-zero grid nodes
        eps = float(max(pitch * 1e-2, 1e-3))
        final_sdf = np.where(np.abs(final_sdf) < eps, np.where(final_sdf >= 0.0, eps, -eps), final_sdf)

        final_sdf[0, :, :] = 5.0
        final_sdf[-1, :, :] = 5.0
        final_sdf[:, 0, :] = 5.0
        final_sdf[:, -1, :] = 5.0
        final_sdf[:, :, 0] = 5.0
        final_sdf[:, :, -1] = 5.0

        labeled, n_comp = label(final_sdf <= 0.0)
        removed_islands = 0
        if n_comp > 1:
            counts = np.bincount(labeled.ravel())
            counts[0] = 0
            main_lbl = int(np.argmax(counts))
            drop_mask = (labeled > 0) & (labeled != main_lbl)
            final_sdf[drop_mask] = np.abs(final_sdf[drop_mask]) + pitch
            removed_islands = n_comp - 1

        verts, faces, _, _ = measure.marching_cubes(final_sdf, level=0.0, spacing=(pitch, pitch, pitch))
        verts = verts + gmin
        verts[:, 2] -= float(verts[:, 2].min()) - float(bmin[2])
        _write_binary_stl(stl_path, verts, faces)
        return {
            "applied": True,
            "pattern": "smooth",
            "blend_radius_mm": blend_radius,
            "vertices": len(verts),
            "triangles": len(faces),
            "removed_islands": removed_islands,
        }

    # General morphological thin-feature preservation (keeps thin regions solid on ANY shape)
    if preserve_thin > 0.0:
        thick_core = d_in >= preserve_thin
        if np.any(thick_core):
            d_to_thick = distance_transform_edt(~thick_core) * pitch
            is_thin = inside & (d_to_thick > (preserve_thin + pitch * 1.2))
        else:
            is_thin = np.zeros_like(inside)
    else:
        is_thin = np.zeros_like(inside)

    if np.any(is_thin):
        d_thin = ((distance_transform_edt(~is_thin) - distance_transform_edt(is_thin)) * pitch).astype(np.float32)
    else:
        d_thin = np.full_like(sdf, 100.0)

    # Surface points for blue-noise Voronoi site seeding
    surf_mask = (np.abs(sdf) <= pitch * 1.2) & (~is_thin)
    if not np.any(surf_mask):
        surf_mask = np.abs(sdf) <= pitch * 1.5
    surf_idx = np.argwhere(surf_mask)
    surface_pts = gmin + surf_idx * pitch

    # Shell SDF (hollow perforated cage vs embossed relief over solid core)
    shell_sdf = np.maximum(sdf, -sdf - shell_thick)
    band_mask = shell_sdf <= (pitch * 3.0)
    band_coords = np.argwhere(band_mask)
    band_pts = gmin + band_coords * pitch

    d_strut, site_count = _evaluate_pattern_sdf(
        pattern=pattern,
        band_pts=band_pts,
        surface_pts=surface_pts,
        cell_size_mm=cell_size,
        strut_thickness_mm=strut_width,
        seed=seed,
    )

    pattern_sdf = np.full_like(sdf, 10.0)
    bi, bj, bk = band_coords[:, 0], band_coords[:, 1], band_coords[:, 2]
    pattern_sdf[bi, bj, bk] = np.maximum(shell_sdf[bi, bj, bk], d_strut)

    if solid_core:
        # Solid inner core recessed by shell_thick * 0.65 with raised Voronoi/lattice ribs on surface
        recess = min(shell_thick * 0.65, 2.2)
        core_sdf = sdf + recess
        combined = np.minimum(pattern_sdf, core_sdf)
    else:
        combined = np.minimum(pattern_sdf, d_thin)

    # Preserve solid base contact layer for reliable 3D printing bed adhesion
    if preserve_base > 0.0:
        base_sdf = np.maximum(sdf, zs[None, None, :] - (bmin[2] + preserve_base))
        final_sdf = np.minimum(combined, base_sdf)
    else:
        final_sdf = combined

    # Gentle organic smoothing for rounded printable struts
    final_sdf = gaussian_filter(final_sdf, sigma=0.55)

    # Pad volume borders strictly positive so marching cubes is guaranteed 100% closed watertight
    final_sdf[0, :, :] = 5.0
    final_sdf[-1, :, :] = 5.0
    final_sdf[:, 0, :] = 5.0
    final_sdf[:, -1, :] = 5.0
    final_sdf[:, :, 0] = 5.0
    final_sdf[:, :, -1] = 5.0

    # Connected-component filter: drop any detached floating islands
    labeled, n_comp = label(final_sdf <= 0.0)
    removed_islands = 0
    if n_comp > 1:
        counts = np.bincount(labeled.ravel())
        counts[0] = 0
        main_lbl = int(np.argmax(counts))
        drop_mask = (labeled > 0) & (labeled != main_lbl)
        final_sdf[drop_mask] = np.abs(final_sdf[drop_mask]) + pitch
        removed_islands = n_comp - 1

    verts, faces, _, _ = measure.marching_cubes(final_sdf, level=0.0, spacing=(pitch, pitch, pitch))
    verts = verts + gmin
    _write_binary_stl(stl_path, verts, faces)

    return {
        "applied": True,
        "pattern": pattern,
        "cell_size_mm": cell_size,
        "strut_thickness_mm": strut_width,
        "shell_thickness_mm": shell_thick,
        "solid_core": solid_core,
        "sites": site_count,
        "vertices": len(verts),
        "triangles": len(faces),
        "removed_islands": removed_islands,
    }
