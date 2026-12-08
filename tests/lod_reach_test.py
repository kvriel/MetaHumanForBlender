"""Tests for core/expression.lod_reach against RigLogic itself: python tests/lod_reach_test.py <head.dna> [lod ...]

For every raw expression and each LOD (default 0, 1 and 2), RigLogic is evaluated with that one control at 1
(and, for wrinkle maps, at several values from -1 to 1). The blend shapes, joints and wrinkle maps that change (and
that a mesh or the LOD's lists can show) must be the ones lod_reach counts, and the joint total must be the joints
RigLogic can move at that LOD.

The same comparison then runs on edited copies of the rig:
- LOD 0 keeps half its rows (RigLogic reads a LOD's first rows, whatever its lists hold);
- a wrinkle map row that can never give anything (slope 0, cut 0), and one shadowed by such a row before it;
- two rows driving one blend shape channel (the last one wins);
- a joint row with all-zero coefficients, and a joint attribute written again by a later group (the last one wins);
- a LOD that lists no mesh;
- a sculpt on an expression that has no shape: the new channel gets a mapping row at every LOD but a target on the
  LOD 0 head only, so it must count at LOD 0 and nowhere else;
- a twist setup on a joint an expression only rotates: the twist overwrites that rotation; then two more twists on
  the same driver, of which RigLogic keeps the last; a twist from another driver on that last joint, which then
  takes it; and a twist with blend weight 1 on a joint expressions only rotate: it always gives the joint its rest
  rotation, so the joint no longer moves.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _plainpath  # noqa: E402,F401  (mfb.dna / mfb.core without Blender)
from mfb.core import dna_edit as E  # noqa: E402
from mfb.core import expression as X  # noqa: E402
from mfb.core.riglogic import RigLogic  # noqa: E402
from mfb.dna.reader import read_dna  # noqa: E402

SWEEP = (-1.0, -0.5, 0.1, 0.25, 0.5, 0.75, 1.0)
ok = True


def check(label, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(f"[{'PASS' if cond else 'FAIL'}] {label}{' - ' + detail if detail else ''}")


def compare(dna, lod, controls, label):
    """lod_reach against what RigLogic changes when each control alone is set."""
    d = dna.definition
    graph = X.expression_graph(dna)
    reach = X.lod_reach(dna, lod)
    rl = RigLogic(dna, lod)
    shown = {t.channel for m in d.lod_meshes.for_lod(lod) for t in dna.meshes[int(m)].blend_shapes}
    joints = set(int(j) for j in d.lod_joints.for_lod(lod))
    maps = set(int(m) for m in d.lod_animated_maps.for_lod(lod))
    base = rl.evaluate_raw(np.zeros(rl.raw_count, np.float32))
    bad = {"shapes": [], "joints": [], "maps": []}
    for c in controls:
        moved_maps = set()
        for v in SWEEP:
            x = np.zeros(rl.raw_count, np.float32)
            x[c] = v
            res = rl.evaluate_raw(x)
            moved_maps |= {int(m) for m in np.nonzero(res.animated_maps != base.animated_maps)[0] if m in maps}
            if v == 1.0:
                moved_shapes = sum(1 for ch in np.nonzero(res.blend_shapes != base.blend_shapes)[0] if ch in shown)
                moved = np.nonzero(np.any(res.joint_deltas != base.joint_deltas, axis=1))[0]
                moved_joints = sum(1 for j in moved if j in joints)
        name = graph[c].name if c in graph else str(c)
        if moved_shapes != reach.shapes[c]:
            bad["shapes"].append(f"{name} {moved_shapes}/{reach.shapes[c]}")
        if moved_joints != reach.joints[c]:
            bad["joints"].append(f"{name} {moved_joints}/{reach.joints[c]}")
        if len(moved_maps) != reach.maps[c]:
            bad["maps"].append(f"{name} {len(moved_maps)}/{reach.maps[c]}")
    for kind, wrong in bad.items():
        check(f"{label} LOD{lod}: {kind} per expression match RigLogic", not wrong,
              f"{len(controls)} expressions" + (f", {len(wrong)} differ, e.g. {wrong[:3]}" if wrong else ""))
    moving = moving_joints(rl) & joints
    check(f"{label} LOD{lod}: joint total matches what RigLogic can move", reach.joints_total == len(moving),
          f"{reach.joints_total} counted, RigLogic can move {len(moving)}")
    return reach


def moving_joints(rl) -> set[int]:
    """Joints RigLogic can move at its LOD: the last write of one of their attributes has a nonzero coefficient
    (evaluate_raw assigns each group's rows in turn), except a rotation that a twist or swing overwrites, or their
    rotation changes when a driver joint turns. driven_joints() also lists joints whose last writes are all zero."""
    twisted = rl.twist_swing.output_joints()
    final = {}
    for values, _, outputs in rl._joint_groups:
        for row, o in enumerate(outputs):
            final[int(o)] = bool(np.any(values[row] != 0))
    moved = {o // 9 for o, nonzero in final.items() if nonzero and not (o // 9 in twisted and o % 9 in (3, 4, 5))}
    for k in range(len(rl.quat_inputs)):
        moved |= turned_by(rl, k) & twisted
    return moved


TURN = np.array([0.3, 0.2, 0.1, 0.927], np.float32) / np.linalg.norm([0.3, 0.2, 0.1, 0.927])


def turned_by(rl, k: int) -> set[int]:
    """Joints whose rotation changes when driver joint k turns (about no particular axis) and the others don't."""
    zero = np.zeros(rl.raw_count, np.float32)
    rest = np.tile(np.float32([0, 0, 0, 1]), (len(rl.quat_inputs), 1))
    turned = rest.copy()
    turned[k] = TURN
    a, b = rl.evaluate_raw(zero, rest).joint_deltas, rl.evaluate_raw(zero, turned).joint_deltas
    return set(np.nonzero(np.any(np.abs(a[:, 3:6] - b[:, 3:6]) > 1e-4, axis=1))[0].tolist())


def driver_check(dna, label: str) -> None:
    """Each driver joint's quaternion controls count the twist and swing joints RigLogic turns with it, at LOD 0
    (what its RBF poses move counts under the pose controls)."""
    rl, reach = RigLogic(dna, 0), X.lod_reach(dna, 0)
    listed = set(int(j) for j in dna.definition.lod_joints.for_lod(0)) & rl.twist_swing.output_joints()
    wrong = []
    for k, (joint, idx) in enumerate(rl.quat_inputs):
        moved = len(turned_by(rl, k) & listed)
        wrong += [f"{joint} {moved}/{int(reach.joints[i])}" for i in idx if reach.joints[i] != moved]
    check(f"{label} each driver's controls count the joints it turns", not wrong,
          f"{len(rl.quat_inputs)} drivers" + (f", {len(wrong)} differ, e.g. {wrong[:3]}" if wrong else ""))


dna = read_dna(sys.argv[1])
lods = [int(a) for a in sys.argv[2:]] or [0, 1, 2]
d, b = dna.definition, dna.behavior
graph = X.expression_graph(dna)
raw = sorted(c for c, e in graph.items() if not e.is_psd)
for lod in lods:
    reach = compare(dna, lod, raw, "DNA as read:")
    still = sum(1 for c in raw if not (reach.shapes[c] + reach.joints[c] + reach.maps[c]))
    print(f"       LOD{lod}: {reach.shapes_total} shapes, {reach.joints_total} joints, {reach.maps_total} maps; "
          f"expressions moving nothing: {still}")
targets0 = {t.channel for m in d.lod_meshes.for_lod(0) for t in dna.meshes[int(m)].blend_shapes}
rows0 = set(b.blend_shape_outputs[:int(b.blend_shape_lods[0])].tolist())
check("LOD0 counts every channel a LOD0 row drives and a LOD0 mesh shows",
      X.lod_reach(dna, 0).shapes_total == len(targets0 & rows0), f"{len(targets0 & rows0)} channels")

# RigLogic reads only a LOD's first rows, whatever its lists hold: give LOD 0 half its rows
saved = (b.blend_shape_lods.copy(), b.animated_map_lods.copy(), [g.lods.copy() for g in b.joint_groups])
b.blend_shape_lods[0] //= 2
b.animated_map_lods[0] //= 2
for g in b.joint_groups:
    g.lods[0] //= 2
compare(dna, 0, raw, "half the rows at LOD0:")
b.blend_shape_lods, b.animated_map_lods = saved[0], saved[1]
for g, kept in zip(b.joint_groups, saved[2]):
    g.lods = kept

# a wrinkle map row that can never give anything
am = b.animated_maps
n_am = int(b.animated_map_lods[0])
pair = next(((int(am.input_indices[r]), int(am.output_indices[r])) for r in range(n_am)
             if int(am.input_indices[r]) in raw), None)
if pair is None:
    print("       (no wrinkle map row at LOD0: no dead row case)")
else:
    saved = (am.slope_values.copy(), am.cut_values.copy())
    dead = (am.input_indices == pair[0]) & (am.output_indices == pair[1])
    am.slope_values = np.where(dead, 0, am.slope_values).astype(saved[0].dtype)
    am.cut_values = np.where(dead, 0, am.cut_values).astype(saved[1].dtype)
    compare(dna, 0, raw, f"a dead wrinkle map row for {graph[pair[0]].name}:")
    am.slope_values, am.cut_values = saved

# two rows driving one channel: RigLogic keeps the last
n0 = int(b.blend_shape_lods[0])
first = {}
for r in range(n0):
    first.setdefault(int(b.blend_shape_inputs[r]), []).append(int(b.blend_shape_outputs[r]))
a_ctrl = next((c for c in raw if len(first.get(c, [])) == 1 and first[c][0] in targets0), None)
b_ctrl = next((c for c in raw if c != a_ctrl), None)
if a_ctrl is None:
    print("       (no expression with a single shape: no repeated output case)")
else:
    saved = (b.blend_shape_inputs.copy(), b.blend_shape_outputs.copy(), b.blend_shape_lods.copy())
    b.blend_shape_inputs = np.insert(b.blend_shape_inputs, n0, b_ctrl).astype(saved[0].dtype)
    b.blend_shape_outputs = np.insert(b.blend_shape_outputs, n0, first[a_ctrl][0]).astype(saved[1].dtype)
    b.blend_shape_lods = np.where(saved[2] >= n0, saved[2] + 1, saved[2]).astype(saved[2].dtype)
    compare(dna, 0, raw, f"{graph[b_ctrl].name} also driving {graph[a_ctrl].name}'s shape:")
    b.blend_shape_inputs, b.blend_shape_outputs, b.blend_shape_lods = saved

# a wrinkle map row shadowed by a dead row before it, over the same interval: the first matching row wins
row = next((r for r in range(int(b.animated_map_lods[0])) if int(am.input_indices[r]) in raw), None)
if row is None:
    print("       (no wrinkle map row at LOD0: no shadowed row case)")
else:
    c = int(am.input_indices[row])
    before = X.lod_reach(dna, 0).maps[c]
    names = ("input_indices", "output_indices", "from_values", "to_values", "slope_values", "cut_values")
    saved = {n: getattr(am, n).copy() for n in names} | {"lods": b.animated_map_lods.copy()}
    for n in names:
        a = getattr(am, n)
        setattr(am, n, np.insert(a, row, 0 if n in ("slope_values", "cut_values") else a[row]).astype(a.dtype))
    b.animated_map_lods = np.where(saved["lods"] > row, saved["lods"] + 1, saved["lods"]).astype(saved["lods"].dtype)
    reach = compare(dna, 0, raw, f"a dead row shadowing a wrinkle map row of {graph[c].name}:")
    check(f"a dead row shadowing a wrinkle map row of {graph[c].name}: that map isn't counted",
          reach.maps[c] == before - 1, f"{before} maps before, {reach.maps[c]} after")
    for n in names:
        setattr(am, n, saved[n])
    b.animated_map_lods = saved["lods"]

# joint rows: one written with all-zero coefficients, one attribute written again by a later group
writes: dict[int, list[tuple[int, int]]] = {}         # joint -> (group, row) written at LOD0
for gi, g in enumerate(b.joint_groups):
    for r in range(int(g.lods[0]) if len(g.lods) else 0):
        writes.setdefault(int(g.output_indices[r]) // 9, []).append((gi, r))
lone = next((j for j, w in sorted(writes.items()) if len(w) == 1 and np.any(b.joint_groups[w[0][0]].values[w[0][1]])),
            None)
if lone is None:
    print("       (no joint written by a single row: no all-zero row case)")
else:
    gi, r = writes[lone][0]
    g = b.joint_groups[gi]
    saved = g.values.copy()
    g.values = g.values.copy()
    g.values[r] = 0
    total = X.lod_reach(dna, 0).joints_total
    compare(dna, 0, raw, f"an all-zero row on {d.joint_names[lone]}:")
    check(f"an all-zero row on {d.joint_names[lone]}: RigLogic still lists it as driven, it isn't counted",
          bool(RigLogic(dna, 0).driven_joints()[lone]) and lone not in moving_joints(RigLogic(dna, 0)),
          f"{total} joints counted")
    g.values = saved
    # the same attribute written again, with a zero coefficient, by a group after it: the later write wins
    c = next(int(g.input_indices[k]) for k in np.nonzero(saved[r])[0])
    before = X.lod_reach(dna, 0).joints[c]
    later = type(g)(lods=np.full(len(g.lods), 1, g.lods.dtype), input_indices=np.array([c], g.input_indices.dtype),
                    output_indices=g.output_indices[r:r + 1].copy(), values=np.zeros((1, 1), g.values.dtype),
                    joint_indices=np.array([lone], g.joint_indices.dtype))
    b.joint_groups.append(later)
    reach = compare(dna, 0, raw, f"{d.joint_names[lone]} written again by a later group:")
    check(f"{d.joint_names[lone]} written again by a later group: {graph[c].name} no longer counts it",
          reach.joints[c] == before - 1, f"{before} joints before, {reach.joints[c]} after")
    b.joint_groups.pop()

# a LOD that lists no mesh shows no shape
lm = d.lod_meshes
saved = (lm.lods.copy(), list(lm.indices))
lm.indices = list(lm.indices) + [np.zeros(0, np.uint16)]
lm.lods = lm.lods.copy()
lm.lods[0] = len(lm.indices) - 1
reach = compare(dna, 0, raw, "LOD0 listing no mesh:")
check("LOD0 listing no mesh: no shape counted", reach.shapes_total == 0, str(reach.shapes_total))
lm.lods, lm.indices = saved

# a sculpt on an expression without a shape, as Apply Sculpt makes it
bare = next((c for c in raw if not X.channels_for(dna, c)), None)
if bare is None:
    print("       (every expression has a shape: no sculpt case)")
else:
    head = int(d.lod_meshes.for_lod(0)[0])
    ch = X.ensure_channel(dna, bare, graph[bare].name)
    X.set_target_delta(dna, head, ch, np.full((len(dna.meshes[head].positions), 3), 0.1, np.float32))
    for lod in lods:
        reach = compare(dna, lod, raw, f"after a sculpt on {graph[bare].name}:")
        check(f"after a sculpt on {graph[bare].name}: its shape counts at LOD{lod} only if LOD{lod} has the target",
              reach.shapes[bare] == (1 if lod == 0 else 0), str(reach.shapes[bare]))

# a twist setup (Pose Editor) on a joint that an expression only rotates: the twist overwrites the rotation
listed0 = set(int(j) for j in d.lod_joints.for_lod(0))
channels: dict[tuple[int, int], set[int]] = {}
for g in b.joint_groups:
    rows = int(g.lods[0]) if len(g.lods) else 0
    r, k = np.nonzero(g.values[:rows])
    for o, c in zip(g.output_indices[r].astype(int), g.input_indices[k].astype(int)):
        channels.setdefault((int(c), int(o) // 9), set()).add(int(o) % 9)
rl0 = RigLogic(dna, 0)
driver = rl0.quat_inputs[0][0] if rl0.quat_inputs else d.joint_names[0]
only_rot = next(((c, j) for (c, j), chans in sorted(channels.items()) if c in raw and j in listed0
                 and chans <= {3, 4, 5} and d.joint_names[j] != driver), None)
if only_rot is None:
    print("       (no joint that an expression only rotates: no twist case)")
else:
    c, j = only_rot
    before = sum(1 for (cc, jj) in channels if cc == c and jj in listed0)
    E.add_twist_setup(dna, driver, [d.joint_names[j]])
    for lod in lods:
        compare(dna, lod, raw, f"twist on {d.joint_names[j]}:")
    after = X.lod_reach(dna, 0).joints[c]
    check(f"twist on {d.joint_names[j]}: {graph[c].name} no longer counts it", after == before - 1,
          f"{before} joints before, {after} after")

    # two more twists on the same driver: RigLogic keeps the last one for that driver
    others = [k for k in sorted(listed0) if k != j and d.joint_names[k] != driver][:2]
    E.add_twist_setup(dna, driver, [d.joint_names[others[0]]])
    E.add_twist_setup(dna, driver, [d.joint_names[others[1]]])
    for lod in lods:
        compare(dna, lod, raw, f"two more twists on {driver}:")
    quat = [int(i) for i in dna.twist_swing.twists[-1].input_control_indices]
    reach = X.lod_reach(dna, 0)
    check(f"two more twists on {driver}: its quaternion controls move only the last twist's joint",
          all(reach.joints[i] == 1 for i in quat), str([int(reach.joints[i]) for i in quat]))
    driver_check(dna, f"two more twists on {driver}:")

    # a twist from another driver on that last joint: RigLogic evaluates that driver later, so it takes the joint
    second = next(n for n in d.joint_names if n not in (driver, d.joint_names[j], *(d.joint_names[k] for k in others))
                  and d.joint_names.index(n) in listed0)
    E.add_twist_setup(dna, second, [d.joint_names[others[1]]])
    for lod in lods:
        compare(dna, lod, raw, f"twist from {second} on {d.joint_names[others[1]]}:")
    reach = X.lod_reach(dna, 0)
    check(f"twist from {second}: {driver}'s quaternion controls no longer count {d.joint_names[others[1]]}",
          all(reach.joints[i] == 0 for i in quat), str([int(reach.joints[i]) for i in quat]))
    driver_check(dna, f"twist from {second}:")

    # a twist with blend weight 1 always gives its joint the rest rotation: on a joint expressions only rotate,
    # the joint no longer moves
    rot_only: dict[int, set[int]] = {}
    for (cc, jj), chans in channels.items():
        rot_only.setdefault(jj, set()).update(chans)
    twisted = RigLogic(dna, 0).twist_swing.output_joints()
    still = next((k for k, chans in sorted(rot_only.items()) if chans <= {3, 4, 5} and k in listed0
                  and k not in twisted and d.joint_names[k] not in (driver, second)), None)
    third = next(n for n in d.joint_names if d.joint_names.index(n) in listed0 and d.joint_names.index(n) != still
                 and n not in (driver, second) and d.joint_names.index(n) not in twisted)
    if still is None:
        print("       (no other joint that expressions only rotate: no weight 1 case)")
    else:
        total = X.lod_reach(dna, 0).joints_total
        E.add_twist_setup(dna, third, [d.joint_names[still]], weights=[1.0])
        for lod in lods:
            compare(dna, lod, raw, f"twist with weight 1 on {d.joint_names[still]}:")
        reach = X.lod_reach(dna, 0)
        check(f"twist with weight 1 on {d.joint_names[still]}: the joint no longer counts",
              reach.joints_total == total - 1 and still not in moving_joints(RigLogic(dna, 0)),
              f"{total} joints before, {reach.joints_total} after")
    driver_check(dna, "twist with weight 1:")
sys.exit(0 if ok else 1)
