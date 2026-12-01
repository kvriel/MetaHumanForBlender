"""Read Epic's face board (head_gui.ma, from the user's own MetaHuman for Maya) into plain data.

The add-on ships no Epic files. When the user points the add-on at their MetaHuman for Maya, the
board is read from their copy at assembly time, so the board in Blender is the one they know from
Maya: the same drawing, knob shapes, slider angles and positions.

The file is Maya ASCII. Only what the board needs is read: transforms (translate, rotate, scale,
shear, pivots, rotate order, visibility), mesh shapes (vertices with their tweaks, edges, faces) and
each control's translate limits. Everything is returned in Maya world space (centimetres, Y up, the
board facing +Z); the Blender side maps it onto its own board.

Pure Python and numpy, so it can be checked without Blender.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

ROOT = "GRP_faceGUI"            # the board's top group
CONTROL_PREFIX = "CTRL_"
PLANE_TOLERANCE = 5.0           # cm: parts further than this in front of or behind the board are left out


@dataclass
class MeshData:
    verts: np.ndarray                    # (n, 3), Maya world space
    faces: list[list[int]]
    edges: list[tuple[int, int]]
    colour: int = -1                     # Maya override colour index, -1 = none
    name: str = ""                       # the Maya transform it hangs under


@dataclass
class Control:
    name: str
    rest: np.ndarray                     # 4x4 world matrix of the knob at rest (translate 0)
    frame: np.ndarray                    # 4x4 world matrix of the space the knob moves in (its parent)
    limits: tuple[tuple[float, float], tuple[float, float]]    # (tx min, max), (ty min, max)
    shape: list[MeshData] = field(default_factory=list)       # the knob's own meshes, world space at rest
    # from rest to where the file stores the knob: Epic stores its switches switched on (moved away
    # from 0, with their labels on them), and a few face knobs away from 0 too
    stored: np.ndarray = field(default_factory=lambda: np.eye(4))


@dataclass
class Board:
    controls: dict[str, Control]
    drawing: list[MeshData]              # everything else: frames, outlines, labels
    # the convergence switch, which Epic parks in front of the board and hangs under the eye aim
    convergence: dict[str, Control] = field(default_factory=dict)
    convergence_drawing: list[MeshData] = field(default_factory=list)


class _Node:
    __slots__ = ("type", "name", "parent", "children", "attrs")

    def __init__(self, typ: str, name: str, parent: "_Node | None"):
        self.type, self.name, self.parent = typ, name, parent
        self.children: list[_Node] = []
        self.attrs: dict[str, list[str]] = {}


_TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|(\S+)')


def _tokens(stmt: str) -> list[str]:
    return [b if b else q for q, b in _TOKEN.findall(stmt)]


def _parse(text: str) -> list[_Node]:
    nodes: list[_Node] = []
    by_name: dict[str, _Node] = {}
    cur: _Node | None = None
    for stmt in re.split(r";[ \t]*\r?\n", text):
        stmt = stmt.strip()
        if stmt.startswith("createNode "):
            tok = _tokens(stmt)
            name = tok[tok.index("-n") + 1] if "-n" in tok else ""
            pname = tok[tok.index("-p") + 1] if "-p" in tok else ""
            parent = by_name.get(pname.split("|")[-1]) if pname else None
            cur = _Node(tok[1], name, parent)
            if parent is not None:
                parent.children.append(cur)
            nodes.append(cur)
            if name:
                by_name[name] = cur
        elif stmt.startswith("setAttr") and cur is not None:
            tok = _tokens(stmt)[1:]
            i = 0
            while i < len(tok) and tok[i].startswith("-") and not tok[i].startswith("."):
                i += 1 if tok[i] in ("-cb", "-av") else 2      # flags with a value: -k on, -s 10, -l on...
            if i >= len(tok):
                continue
            attr, values = tok[i], tok[i + 1:]
            if len(values) >= 2 and values[0] == "-type":
                values = values[2:]
            if attr.startswith("."):
                # array pieces (".vt[0:9]", ".vt[10:19]") are kept in order under their base name
                cur.attrs.setdefault(attr, []).extend(values) if "[" in attr else cur.attrs.__setitem__(attr, values)
        elif not stmt.startswith(("setAttr", "rename", "addAttr", "lockNode")):
            cur = None                                          # connectAttr, select...: the node is done
    return nodes


def _floats(node: _Node, attr: str, default):
    v = node.attrs.get(attr)
    if not v:
        return default
    try:
        return [float(x) for x in v[:len(default)]]
    except ValueError:
        return default


def _flag(node: _Node, attr: str, default: bool) -> bool:
    v = node.attrs.get(attr)
    return default if not v else v[0] in ("yes", "1", "on", "true")


def _rot(rx: float, ry: float, rz: float, order: int) -> np.ndarray:
    rx, ry, rz = map(math.radians, (rx, ry, rz))
    cx, sx, cy, sy, cz, sz = math.cos(rx), math.sin(rx), math.cos(ry), math.sin(ry), math.cos(rz), math.sin(rz)
    X = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    Y = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    Z = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    m = {"x": X, "y": Y, "z": Z}
    first, second, third = "xyz yzx zxy xzy yxz zyx".split()[order]      # Maya's rotateOrder enum
    return m[third] @ m[second] @ m[first]                                # first axis applied first


def _local(node: _Node, translate=True) -> np.ndarray:
    """Maya's transform matrix, column-vector form:
    T * Rpt * Rp * R * Ra * Rp^-1 * Spt * Sp * Sh * S * Sp^-1."""
    def tr(v):
        m = np.eye(4)
        m[:3, 3] = v
        return m

    def m3(a):
        m = np.eye(4)
        m[:3, :3] = a
        return m
    t = _floats(node, ".t", [0.0, 0.0, 0.0]) if translate else [0.0, 0.0, 0.0]
    r = _floats(node, ".r", [0.0, 0.0, 0.0])
    s = _floats(node, ".s", [1.0, 1.0, 1.0])
    sh = _floats(node, ".sh", [0.0, 0.0, 0.0])
    ra = _floats(node, ".ra", [0.0, 0.0, 0.0])
    rp, rpt = np.array(_floats(node, ".rp", [0.0] * 3)), np.array(_floats(node, ".rpt", [0.0] * 3))
    sp, spt = np.array(_floats(node, ".sp", [0.0] * 3)), np.array(_floats(node, ".spt", [0.0] * 3))
    order = int(_floats(node, ".ro", [0.0])[0])
    shear = np.eye(3)
    shear[0, 1], shear[0, 2], shear[1, 2] = sh            # xy, xz, yz
    return (tr(t) @ tr(rpt) @ tr(rp) @ m3(_rot(*r, order)) @ m3(_rot(*ra, 0)) @ tr(-rp)
            @ tr(spt) @ tr(sp) @ m3(shear) @ m3(np.diag(s)) @ tr(-sp))


def _world(node: _Node | None) -> np.ndarray:
    m = np.eye(4)
    while node is not None:
        if node.type in ("transform", "joint"):
            m = _local(node) @ m
        node = node.parent
    return m


def _shown(node: _Node) -> bool:
    return _flag(node, ".v", True) and _flag(node, ".lodv", True) and not _flag(node, ".io", False)


def _ints(values: list[str]) -> list[int]:
    out = []
    for v in values:
        try:
            out.append(int(v))
        except ValueError:
            pass
    return out


def _mesh(node: _Node, matrix: np.ndarray) -> MeshData | None:
    vt = [float(x) for k, v in node.attrs.items() if k.startswith(".vt[") for x in v]
    if not vt:
        return None
    verts = np.array(vt, np.float64).reshape(-1, 3)
    pt = [float(x) for k, v in node.attrs.items() if k.startswith(".pt[") for x in v]
    if len(pt) == verts.size:                               # vertex tweaks, added on top
        verts = verts + np.array(pt).reshape(-1, 3)
    ed = _ints([x for k, v in node.attrs.items() if k.startswith(".ed[") for x in v])
    edges = [(ed[i], ed[i + 1]) for i in range(0, len(ed) - 2, 3)]
    faces = []
    fc = [x for k, v in node.attrs.items() if k.startswith(".fc[") for x in v]
    i = 0
    while i < len(fc):
        if fc[i] == "f":
            n = int(fc[i + 1])
            loop = []
            for e in (int(x) for x in fc[i + 2:i + 2 + n]):
                a, b = edges[e] if e >= 0 else edges[-e - 1][::-1]
                loop.append(a)
            faces.append(loop)
            i += 2 + n
        elif fc[i] in ("h",):                              # a hole in the face before: left out
            i += 2 + int(fc[i + 1])
        elif fc[i] == "mu":                                 # mu <uv set> <n> <uv ids...>
            i += 3 + int(fc[i + 2])
        elif fc[i] in ("mc", "fc"):                         # colours: mc <set> <n> <ids...>
            i += 3 + int(fc[i + 2])
        else:
            i += 1
    world = (matrix @ np.c_[verts, np.ones(len(verts))].T).T[:, :3]
    colour = int(_floats(node, ".ovc", [-1])[0]) if _flag(node, ".ove", False) else -1
    if colour < 0 and node.parent is not None and _flag(node.parent, ".ove", False):
        colour = int(_floats(node.parent, ".ovc", [-1])[0])
    return MeshData(world, faces, edges, colour, node.parent.name if node.parent is not None else "")


def read_board(path: str | Path) -> Board:
    """Read head_gui.ma. Raises ValueError when the file has no face board."""
    nodes = _parse(Path(path).read_text(encoding="latin-1"))
    root = next((n for n in nodes if n.name == ROOT and n.type == "transform"), None)
    if root is None:
        raise ValueError(f"{Path(path).name} has no {ROOT}: not a MetaHuman face board")
    controls: dict[str, Control] = {}
    drawing: list[MeshData] = []

    def has_control_below(node: _Node) -> bool:
        return any((c.type == "transform" and c.name.startswith(CONTROL_PREFIX)) or has_control_below(c)
                   for c in node.children)

    def walk(node: _Node, control: Control | None):
        if not _shown(node):
            return
        # a knob is a CTRL_ transform with no other CTRL_ below it (CTRL_faceGUI, for one, holds the board)
        if (node.type == "transform" and node.name.startswith(CONTROL_PREFIX) and control is None
                and not has_control_below(node)):
            mn = _floats(node, ".mntl", [0.0, 0.0, 0.0])
            mx = _floats(node, ".mxtl", [0.0, 0.0, 0.0])
            frame = _world(node.parent)
            rest = frame @ _local(node, translate=False)
            control = Control(node.name, rest, frame, ((mn[0], mx[0]), (mn[1], mx[1])),
                              stored=_world(node) @ np.linalg.inv(rest))
            controls[node.name] = control
        if node.type == "mesh":
            # the shape sits in its transform's space; a knob's shape is taken at rest
            if control is not None:
                md = _mesh(node, control.rest @ _rel(node.parent, _find_ctrl(node)))
                if md is not None:
                    control.shape.append(md)
            else:
                md = _mesh(node, _world(node.parent))
                if md is not None:
                    drawing.append(md)
        for c in node.children:
            walk(c, control)

    walk(root, None)
    # the board is what lies on its plane: Epic parks the convergence switch well in front of it
    conv, conv_drawing = {}, []
    if controls:
        plane = float(np.median([c.rest[2, 3] for c in controls.values()]))
        near = lambda md: abs(float(np.median(md.verts[:, 2])) - plane) < PLANE_TOLERANCE
        conv = {n: c for n, c in controls.items() if abs(c.rest[2, 3] - plane) >= PLANE_TOLERANCE}
        controls = {n: c for n, c in controls.items() if n not in conv}
        conv_drawing = [md for md in drawing if not near(md)]
        drawing = [md for md in drawing if near(md)]
    return Board(controls, drawing, conv, conv_drawing)


def _find_ctrl(node: _Node) -> _Node:
    """The knob a mesh belongs to: its nearest CTRL_ transform."""
    while node is not None and not (node.type == "transform" and node.name.startswith(CONTROL_PREFIX)):
        node = node.parent
    return node


def _rel(node: _Node, ancestor: _Node) -> np.ndarray:
    """Matrix of node relative to ancestor (both transforms)."""
    m = np.eye(4)
    while node is not None and node is not ancestor:
        if node.type in ("transform", "joint"):
            m = _local(node) @ m
        node = node.parent
    return m


# ----------------------------------------------------------------------------- bundled data
# The add-on ships the board as data (data/faceboard.npz), made once from head_gui.ma by
# _internal/tools/make_faceboard_data.py, so no Maya file is read at assembly time.


def _pack_meshes(prefix: str, meshes: list[MeshData], out: dict):
    out[f"{prefix}_counts"] = np.array([len(m.verts) for m in meshes], np.int32)
    out[f"{prefix}_verts"] = np.concatenate([m.verts for m in meshes]) if meshes else np.zeros((0, 3))
    out[f"{prefix}_face_counts"] = np.array([len(m.faces) for m in meshes], np.int32)
    out[f"{prefix}_face_sizes"] = np.array([len(f) for m in meshes for f in m.faces], np.int32)
    out[f"{prefix}_face_index"] = np.array([i for m in meshes for f in m.faces for i in f], np.int32)
    out[f"{prefix}_edge_counts"] = np.array([0 if m.faces else len(m.edges) for m in meshes], np.int32)
    out[f"{prefix}_edges"] = np.array([e for m in meshes if not m.faces for e in m.edges], np.int32).reshape(-1, 2)
    out[f"{prefix}_colours"] = np.array([m.colour for m in meshes], np.int32)
    out[f"{prefix}_names"] = np.array([m.name for m in meshes])


def _unpack_meshes(prefix: str, data) -> list[MeshData]:
    meshes = []
    v = f = s = e = 0
    sizes, index = data[f"{prefix}_face_sizes"], data[f"{prefix}_face_index"]
    for k, (nv, nf, ne) in enumerate(zip(data[f"{prefix}_counts"], data[f"{prefix}_face_counts"],
                                         data[f"{prefix}_edge_counts"])):
        verts = data[f"{prefix}_verts"][v:v + nv].astype(np.float64)
        faces = []
        for size in sizes[s:s + nf]:
            faces.append([int(i) for i in index[f:f + size]])
            f += size
        s += nf
        edges = [tuple(int(i) for i in pair) for pair in data[f"{prefix}_edges"][e:e + ne]]
        e += ne
        v += nv
        meshes.append(MeshData(verts, faces, edges, int(data[f"{prefix}_colours"][k]), str(data[f"{prefix}_names"][k])))
    return meshes


def _pack_controls(prefix: str, controls: dict[str, Control], out: dict):
    names = list(controls)
    out[f"{prefix}_names"] = np.array(names)
    out[f"{prefix}_rest"] = np.array([controls[n].rest for n in names], np.float64).reshape(-1, 4, 4)
    out[f"{prefix}_frame"] = np.array([controls[n].frame for n in names], np.float64).reshape(-1, 4, 4)
    out[f"{prefix}_stored"] = np.array([controls[n].stored for n in names], np.float64).reshape(-1, 4, 4)
    out[f"{prefix}_limits"] = np.array([controls[n].limits for n in names], np.float64).reshape(-1, 2, 2)
    out[f"{prefix}_shape_counts"] = np.array([len(controls[n].shape) for n in names], np.int32)
    _pack_meshes(f"{prefix}_shape" if prefix != "control" else "shape",
                 [m for n in names for m in controls[n].shape], out)


def _unpack_controls(prefix: str, data) -> dict[str, Control]:
    if f"{prefix}_names" not in data:
        return {}
    shapes = _unpack_meshes(f"{prefix}_shape" if prefix != "control" else "shape", data)
    controls: dict[str, Control] = {}
    k = 0
    for i, name in enumerate(data[f"{prefix}_names"]):
        n = int(data[f"{prefix}_shape_counts"][i])
        lim = data[f"{prefix}_limits"][i]
        controls[str(name)] = Control(str(name), data[f"{prefix}_rest"][i], data[f"{prefix}_frame"][i],
                                      ((float(lim[0][0]), float(lim[0][1])), (float(lim[1][0]), float(lim[1][1]))),
                                      shapes[k:k + n], data[f"{prefix}_stored"][i])
        k += n
    return controls


def save_board(board: Board, path: str | Path) -> None:
    out: dict = {}
    _pack_controls("control", board.controls, out)
    _pack_meshes("drawing", board.drawing, out)
    _pack_controls("conv", board.convergence, out)
    _pack_meshes("conv_drawing", board.convergence_drawing, out)
    np.savez_compressed(path, **out)


def load_board(path: str | Path) -> Board:
    data = np.load(path, allow_pickle=False)
    conv_drawing = _unpack_meshes("conv_drawing", data) if "conv_drawing_counts" in data else []
    return Board(_unpack_controls("control", data), _unpack_meshes("drawing", data),
                 _unpack_controls("conv", data), conv_drawing)
