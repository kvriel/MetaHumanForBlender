"""Push Out maths: move a garment's vertices that go under the skin back above it. No bpy: the skin queries and the
garment's matrices come from blender/pushout.py.

1. Seeds (`seeds`): the vertices under the skin (as the Penetration Report counts them) at one or more frames,
   neither protected nor frozen (ambiguous at any frame). Each takes its deepest frame, the earliest on a tie.
2. Move (`push`), in world space at the seed's frame: each step moves the point by (gap - clearance) along the unit
   pseudo-normal at its nearest skin point, then measures again, up to STEPS steps, until the clearance is within
   TOL_MM of the gap. Otherwise the seed keeps its best measured, unambiguous candidate, its start included: no
   step better than the start, it is skipped.
3. Back to the mesh (`blend`, `jacobians`, `mesh_moves`): with A and O the world matrices of the rig and the
   garment and B the vertex's blend of its bones' pose x inverse rest matrices in armature space (linear skinning,
   as Blender's Armature modifier does it), a mesh move d shows as J d in world space, J the linear part of
   A B A^-1 O. The seed is skipped when J is near singular (condition number above MAX_COND) or when the mesh move
   it gives, at rest in world space (O d), is more than MAX_AMPLIFY times the world move.
4. Falloff (`falloff`): a vertex k rings from a seed along the garment's edges (k = 1..rings) moves by the seed's
   mesh move times (1 - k / (rings + 1))^2; reached by several seeds, it takes the longest move, the lowest seed
   index on a tie. Seeds, and vertices that never move (protected, frozen), take no falloff move.
"""
from __future__ import annotations

import numpy as np

from .penetration import UNDER_MM

TOL_MM = 0.05              # a seed this close under the gap has reached it
STEPS = 4                  # moves per seed, each measured again
MAX_COND = 100.0           # J's condition number above this: near singular, the seed is skipped
MAX_AMPLIFY = 3.0          # a mesh move more than this many times the world move (at rest): skipped
CONTRIB_MIN = 1e-4         # Blender's Armature modifier deforms a vertex only when its weights add up to more
WARN_MM = 10.0             # a move longer than this may make the garment puffy in other poses

CLEARED, SHORT, UNDER, SKIPPED = 0, 1, 2, 3     # what became of a seed


def seeds(signed_mm, ambiguous, protected):
    """From the measurement at F frames (signed_mm, ambiguous: (F, V)) and the protected vertices (V,): (seed (V,)
    bool, the index of each vertex's deepest frame (V,), frozen (V,) bool, under at any frame (V,) bool)."""
    s = np.atleast_2d(np.asarray(signed_mm, np.float64))
    amb = np.atleast_2d(np.asarray(ambiguous, bool))
    under = (s < -UNDER_MM) & ~amb
    frozen = amb.any(0)
    under_any = under.any(0)
    seed = under_any & ~np.asarray(protected, bool) & ~frozen
    frame = np.argmin(np.where(under, s, np.inf), axis=0)      # the first of equal minima: the earliest frame
    return seed, frame, frozen, under_any


def trail(points, query, gap_mm: float, mm_per_unit: float, steps: int = STEPS):
    """The iterated move of world points (N, 3) above the skin. query(points (M, 3)) gives (signed_mm (M,),
    ambiguous (M,), unit pseudo-normal (M, 3), zero where there is none). Each step moves a point by (gap -
    clearance) along the normal, then measures it again; a point stops once within TOL_MM of the gap, or after an
    ambiguous query or one with no normal. Returns (candidates (N, steps + 1, 3), the start first; their clearance
    in mm (N, steps + 1); whether each was measured and unambiguous (N, steps + 1))."""
    start = np.array(points, np.float64).reshape(-1, 3)
    n = len(start)
    cand = np.repeat(start[:, None], steps + 1, axis=1)
    clear = np.full((n, steps + 1), -np.inf)
    valid = np.zeros((n, steps + 1), bool)
    c, amb, nrm = query(start)
    c, amb, nrm = np.asarray(c, np.float64), np.asarray(amb, bool), np.asarray(nrm, np.float64)
    clear[:, 0], valid[:, 0] = c, ~amb
    cur, cur_c, cur_n = start.copy(), c.copy(), nrm.copy()
    active = ~amb & (np.linalg.norm(cur_n, axis=1) > 0.5) & (cur_c < gap_mm - TOL_MM)
    for k in range(1, steps + 1):
        idx = np.flatnonzero(active)
        if not len(idx):
            break
        nxt = cur[idx] + ((gap_mm - cur_c[idx]) / mm_per_unit)[:, None] * cur_n[idx]
        c2, a2, n2 = query(nxt)
        c2, a2, n2 = np.asarray(c2, np.float64), np.asarray(a2, bool), np.asarray(n2, np.float64)
        cand[idx, k], clear[idx, k], valid[idx, k] = nxt, c2, ~a2
        cur[idx], cur_c[idx], cur_n[idx] = nxt, c2, n2
        active[idx] = ~a2 & (np.linalg.norm(n2, axis=1) > 0.5) & (c2 < gap_mm - TOL_MM)
    return cand, clear, valid


def status_of(clearance_mm, gap_mm: float, moved) -> np.ndarray:
    """What became of seeds measured at `clearance_mm` (N,): CLEARED, SHORT (not under the skin, short of the gap,
    a clearance of 0 included) or UNDER; SKIPPED where not `moved`."""
    c = np.asarray(clearance_mm, np.float64)
    out = np.where(c >= gap_mm - TOL_MM, CLEARED, np.where(c >= -UNDER_MM, SHORT, UNDER))
    out[~np.asarray(moved, bool)] = SKIPPED
    return out


def push(points, query, gap_mm: float, mm_per_unit: float, steps: int = STEPS):
    """Move world points (N, 3) above the skin (`trail`); each keeps its best measured, unambiguous candidate, its
    start included. Returns (the point each keeps (N, 3), its clearance in mm (N,), its status (N,): CLEARED, SHORT
    (not under the skin, short of the gap), UNDER (better, still under) or SKIPPED (no candidate better than its
    start: it keeps its place))."""
    cand, clear, valid = trail(points, query, gap_mm, mm_per_unit, steps)
    score = np.where(valid, clear, -np.inf)
    score[:, 0] = np.where(np.isfinite(clear[:, 0]), clear[:, 0], -np.inf)      # the start, as measured
    best = np.argmax(score, axis=1)                    # the first of equal ones: the start wins a tie
    rows = np.arange(len(cand))
    return cand[rows, best], clear[rows, best], status_of(clear[rows, best], gap_mm, best > 0)


def storable(co, moves):
    """Mesh moves (N, 3) as a float32 mesh holds them: from its coordinates co (N, 3), float32 values, to the float32
    nearest each new place."""
    co = np.asarray(co, np.float64)
    return (co + np.asarray(moves, np.float64)).astype(np.float32).astype(np.float64) - co


def carry(start, cand, valid, J, O, co, max_cond: float = MAX_COND, max_amplify: float = MAX_AMPLIFY):
    """Each seed's candidates (`trail`, the start first and left out) as mesh moves: carried back to the mesh (J d =
    candidate - start, `mesh_moves`), made storable (`storable`, from the mesh coordinates co (N, 3)) and checked
    again for amplification (O d against the move the candidate asked for). start (N, 3) world, J (N, 3, 3), O 4x4.
    Returns (D (N, steps + 1, 3), ok (N, steps + 1)): ok where a measured, unambiguous candidate gives a stored
    move that isn't zero; the start (column 0) is never ok."""
    start = np.asarray(start, np.float64).reshape(-1, 3)
    n, k = cand.shape[:2]
    D = np.zeros((n, k, 3))
    ok = np.zeros((n, k), bool)
    lin = np.asarray(O, np.float64)[:3, :3]
    for step in range(1, k):
        idx = np.flatnonzero(valid[:, step])
        if not len(idx):
            continue
        asked = cand[idx, step] - start[idx]
        d, good = mesh_moves(asked, J[idx], O, max_cond, max_amplify)
        d = storable(co[idx], d)
        good &= d.any(1) & (np.linalg.norm(d @ lin.T, axis=1)
                            <= max_amplify * np.linalg.norm(asked, axis=1) * (1.0 + 1e-9))
        D[idx, step], ok[idx, step] = np.where(good[:, None], d, 0.0), good
    return D, ok


def pick(D, ok, clear_mm, start_mm):
    """Each seed's move of its candidates D (N, K, 3) that are ok (N, K), by their clearance where they land,
    measured (N, K) (-inf for ambiguous): the clearest, if clearer than the start (start_mm (N,)); else none.
    Returns (d (N, 3), the clearance it lands at, or the start's)."""
    score = np.where(ok, np.asarray(clear_mm, np.float64), -np.inf)
    best = np.argmax(score, axis=1)
    rows = np.arange(len(D))
    c = score[rows, best]
    take = c > np.asarray(start_mm, np.float64)
    return np.where(take[:, None], D[rows, best], 0.0), np.where(take, c, start_mm)


def blend(groups, weights, bone_mats):
    """(V, 4, 4) each vertex's blend B of its bones' matrices, as Blender's Armature modifier makes it (linear
    skinning): groups (V, K) bone indices into bone_mats (N, 4, 4) (pose x inverse rest, armature space), -1 for
    none; weights (V, K). Weights above 0 count, normalized over their sum; a vertex whose weights add up to
    CONTRIB_MIN or less isn't deformed (B = identity)."""
    g = np.asarray(groups, np.int64).reshape(len(groups), -1)
    w = np.where(g >= 0, np.asarray(weights, np.float64).reshape(g.shape), 0.0)
    w = np.where(w > 0.0, w, 0.0)
    mats = np.asarray(bone_mats, np.float64).reshape(-1, 4, 4)
    out = np.tile(np.eye(4), (len(g), 1, 1))
    if not len(mats) or not g.shape[1]:
        return out
    m = mats[np.clip(g, 0, len(mats) - 1)]
    contrib = w.sum(1)
    on = contrib > CONTRIB_MIN
    out[on] = np.einsum("vk,vkij->vij", w[on], m[on]) / contrib[on, None, None]
    return out


def jacobians(B, A, O):
    """(N, 3, 3): the linear part of A B A^-1 O for each blend B (N, 4, 4); A and O are 4x4."""
    A = np.asarray(A, np.float64)
    return A[:3, :3] @ np.asarray(B, np.float64)[:, :3, :3] @ np.linalg.inv(A)[:3, :3] @ np.asarray(O)[:3, :3]


def posed(B, A, O, co):
    """World points (N, 3) of mesh points co (N, 3) deformed by blends B (N, 4, 4): A B A^-1 O co."""
    A, O = np.asarray(A, np.float64), np.asarray(O, np.float64)
    M = A @ np.asarray(B, np.float64) @ np.linalg.inv(A) @ O
    return np.einsum("nij,nj->ni", M[:, :3, :3], np.asarray(co, np.float64)) + M[:, :3, 3]


def mesh_moves(world, J, O, max_cond: float = MAX_COND, max_amplify: float = MAX_AMPLIFY):
    """The mesh moves d (N, 3) that show as the world moves (N, 3) through J (N, 3, 3): J d = world. Returns (d,
    ok (N,)): not ok (d = 0) where J's condition number is above max_cond, or where O d (the move at rest, O the
    garment's 4x4 world matrix) is longer than max_amplify times the world move."""
    world = np.asarray(world, np.float64).reshape(-1, 3)
    J = np.asarray(J, np.float64).reshape(-1, 3, 3)
    d = np.zeros_like(world)
    if not len(world):
        return d, np.zeros(0, bool)
    sv = np.linalg.svd(J, compute_uv=False)
    ok = (sv[:, -1] > 0) & (sv[:, 0] <= max_cond * sv[:, -1])
    if ok.any():
        d[ok] = np.linalg.solve(J[ok], world[ok][:, :, None])[:, :, 0]
    at_rest = np.linalg.norm(d @ np.asarray(O, np.float64)[:3, :3].T, axis=1)
    ok &= at_rest <= max_amplify * np.linalg.norm(world, axis=1) * (1.0 + 1e-9)
    d[~ok] = 0.0
    return d, ok


def adjacency(edges, n: int) -> list:
    """Each vertex's neighbours along `edges` (E, 2)."""
    e = np.asarray(edges, np.int64).reshape(-1, 2)
    out = [[] for _ in range(n)]
    for a, b in e.tolist():
        out[a].append(b)
        out[b].append(a)
    return out


def falloff(neighbours, seed_ids, moves, rings: int, fixed):
    """The falloff moves (V, 3) of the vertices around seeds `seed_ids` (S,), in that order, whose mesh moves are
    `moves` (S, 3) (a zero move, as a skipped seed's, moves no neighbour), up to `rings` rings along the edges
    (`neighbours`, from `adjacency`). Seeds and `fixed` (V,) vertices take none. Also (V,) the index into seed_ids
    of the seed each falloff move comes from, -1 for none."""
    n = len(neighbours)
    out = np.zeros((n, 3))
    length = np.full(n, -1.0)
    source = np.full(n, -1, np.int64)
    if rings <= 0:
        return out, source
    closed = np.asarray(fixed, bool).copy()
    closed[np.asarray(seed_ids, np.int64)] = True
    for i, (s, m) in enumerate(zip(np.asarray(seed_ids, np.int64).tolist(), np.asarray(moves, np.float64))):
        if not m.any():
            continue
        seen, frontier = {s}, [s]
        for k in range(1, rings + 1):
            nxt = []
            for v in frontier:
                for u in neighbours[v]:
                    if u not in seen:
                        seen.add(u)
                        nxt.append(u)
            d = (1.0 - k / (rings + 1)) ** 2 * m
            size = float(np.linalg.norm(d))
            for u in nxt:
                if not closed[u] and size > length[u]:          # strictly longer: a tie keeps the lower index
                    out[u], length[u], source[u] = d, size, i
            frontier = nxt
    return out, source


def put_back(moved, seed, under_before, under_after) -> np.ndarray:
    """(V,) bool: the moved neighbours (not seeds) that are under the skin at some frame after the push and were at
    none before: they keep their place."""
    return (np.asarray(moved, bool) & ~np.asarray(seed, bool) & np.asarray(under_after, bool)
            & ~np.asarray(under_before, bool))


def after(under_before, under_after, seed, fixed) -> dict:
    """The vertices under the skin after the push, split: seeds still under, vertices newly under (not under at
    any frame before), and protected or frozen vertices (`fixed`) that were under before and stay. (V,) bool each."""
    before, now = np.asarray(under_before, bool), np.asarray(under_after, bool)
    return {"seeds": now & np.asarray(seed, bool), "new": now & ~before,
            "fixed": now & before & np.asarray(fixed, bool)}
