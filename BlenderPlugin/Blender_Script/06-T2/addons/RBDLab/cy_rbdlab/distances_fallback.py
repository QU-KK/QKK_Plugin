"""Pure-Python fallback for the optional Cython distance accelerator.

The bundled ``distances_win.pyd`` was built for CPython 3.11. Blender 5.2
ships CPython 3.13, so importing that binary fails before the add-on can be
enabled. This module keeps the same two functions used by ``cy_detect.py``.
It is slower than the compiled accelerator, but it is dependency-free and
preserves the RBDLab functionality on unsupported Python versions.
"""

from __future__ import annotations

from ctypes import POINTER, Structure, c_float, c_int
from math import sqrt

import numpy as np


class _Cell(Structure):
    _fields_ = [
        ("index", c_int),
        ("coll_index", c_int),
        ("links_start", c_int),
        ("v_count", c_int),
        ("e_count", c_int),
        ("n_count", c_int),
        ("origin", c_float * 3),
        ("vertices", POINTER(c_float)),
        ("edges", POINTER(c_int)),
        ("cell_links", POINTER(c_int)),
    ]


def _overlap(bb_a, bb_b):
    return bool(
        bb_a[1, 0] > bb_b[0, 0]
        and bb_a[0, 0] < bb_b[1, 0]
        and bb_a[1, 1] > bb_b[0, 1]
        and bb_a[0, 1] < bb_b[1, 1]
        and bb_a[1, 2] > bb_b[0, 2]
        and bb_a[0, 2] < bb_b[1, 2]
    )


def get_bb_intersections(bbox, cell_count, links, link_starts, link_count):
    """Populate candidate links using the same broad-phase test as Cython."""
    for i in range(cell_count):
        points = np.asarray(bbox[i])
        minimum = points.min(axis=0)
        maximum = points.max(axis=0)
        points[0, :] = minimum - 0.002
        points[1, :] = maximum + 0.002

    n_links = 0
    for i in range(cell_count):
        k = 0
        for j in range(cell_count):
            if i == j or k == 30:
                continue

            # The Cython implementation stores each pair once, on the lower
            # index, and skips the reverse pair when it was already recorded.
            if i > j and any(int(links[j, n]) == i for n in range(30)):
                continue

            if _overlap(bbox[i], bbox[j]):
                links[i, k] = j
                k += 1
                if int(link_starts[i]) == -1:
                    link_starts[i] = n_links
                n_links += 1
                link_count[i] += 1

    return n_links


def _distance(a, b):
    dx = a[0] - b[0]
    dy = a[1] - b[1]
    dz = a[2] - b[2]
    return sqrt(dx * dx + dy * dy + dz * dz)


def _segment_distance(p0, p1, q0, q1):
    """Return the shortest distance between two 3D line segments."""
    ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    vx, vy, vz = q1[0] - q0[0], q1[1] - q0[1], q1[2] - q0[2]
    wx, wy, wz = p0[0] - q0[0], p0[1] - q0[1], p0[2] - q0[2]

    a = ux * ux + uy * uy + uz * uz
    b = ux * vx + uy * vy + uz * vz
    c = vx * vx + vy * vy + vz * vz
    d = ux * wx + uy * wy + uz * wz
    e = vx * wx + vy * wy + vz * wz
    denominator = a * c - b * b
    epsilon = 1.0e-12

    if a <= epsilon and c <= epsilon:
        return _distance(p0, q0)
    if a <= epsilon:
        t = min(1.0, max(0.0, e / c)) if c > epsilon else 0.0
        return _distance(p0, (q0[0] + t * vx, q0[1] + t * vy, q0[2] + t * vz))
    if c <= epsilon:
        s = min(1.0, max(0.0, -d / a))
        return _distance((p0[0] + s * ux, p0[1] + s * uy, p0[2] + s * uz), q0)

    if denominator <= epsilon:
        s = 0.0
        t = min(1.0, max(0.0, e / c))
    else:
        s = (b * e - c * d) / denominator
        t = (a * e - b * d) / denominator
        if s < 0.0:
            s = 0.0
            t = min(1.0, max(0.0, e / c))
        elif s > 1.0:
            s = 1.0
            t = min(1.0, max(0.0, (e + b) / c))

    if t < 0.0:
        t = 0.0
        s = min(1.0, max(0.0, -d / a))
    elif t > 1.0:
        t = 1.0
        s = min(1.0, max(0.0, (b - d) / a))

    point_a = (p0[0] + s * ux, p0[1] + s * uy, p0[2] + s * uz)
    point_b = (q0[0] + t * vx, q0[1] + t * vy, q0[2] + t * vz)
    return _distance(point_a, point_b)


def generate_neighbors(cells_p, cell_count, n_links, distance_threshold, use_debug):
    """Evaluate candidate links from the ctypes Cell array built by cy_detect."""
    cells = (_Cell * cell_count).from_address(int(cells_p))
    output = np.full((n_links,), -1.0, dtype=np.float32)

    for cell_idx in range(cell_count):
        cell_a = cells[cell_idx]
        if cell_a.n_count == 0 or not bool(cell_a.cell_links):
            continue

        for neighbor_idx in range(cell_a.n_count):
            other_idx = int(cell_a.cell_links[neighbor_idx])
            cell_b = cells[other_idx]
            is_neighbor = False

            if int(cell_a.coll_index) != int(cell_b.coll_index):
                for edge_a in range(cell_a.e_count):
                    a0 = int(cell_a.edges[edge_a * 2]) * 3
                    a1 = int(cell_a.edges[edge_a * 2 + 1]) * 3
                    p0 = tuple(float(cell_a.vertices[a0 + n]) for n in range(3))
                    p1 = tuple(float(cell_a.vertices[a1 + n]) for n in range(3))
                    for edge_b in range(cell_b.e_count):
                        b0 = int(cell_b.edges[edge_b * 2]) * 3
                        b1 = int(cell_b.edges[edge_b * 2 + 1]) * 3
                        q0 = tuple(float(cell_b.vertices[b0 + n]) for n in range(3))
                        q1 = tuple(float(cell_b.vertices[b1 + n]) for n in range(3))
                        if _segment_distance(p0, p1, q0, q1) < distance_threshold:
                            is_neighbor = True
                            break
                    if is_neighbor:
                        break
            else:
                for vertex_a in range(cell_a.v_count):
                    offset_a = vertex_a * 3
                    p = tuple(float(cell_a.vertices[offset_a + n]) for n in range(3))
                    for vertex_b in range(cell_b.v_count):
                        offset_b = vertex_b * 3
                        q = tuple(float(cell_b.vertices[offset_b + n]) for n in range(3))
                        if _distance(p, q) < distance_threshold:
                            is_neighbor = True
                            break
                    if is_neighbor:
                        break

            if is_neighbor:
                start = int(cell_a.links_start) + neighbor_idx
                output[start] = _distance(
                    tuple(float(cell_a.origin[n]) for n in range(3)),
                    tuple(float(cell_b.origin[n]) for n in range(3)),
                )

    return output
