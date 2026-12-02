"""Minimal glTF / GLB reader: accessors, node hierarchy, skins and animation sampling (numpy only)."""
import json, struct, base64, os
import numpy as np

CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
NC = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}

def load(path):
    raw = open(path, 'rb').read()
    if raw[:4] == b'glTF':
        jl = struct.unpack('<I', raw[12:16])[0]; g = json.loads(raw[20:20 + jl]); o = 20 + jl
        bl = struct.unpack('<I', raw[o:o + 4])[0]; bufs = [raw[o + 8:o + 8 + bl]]
    else:
        g = json.loads(raw); bufs = []
        for b in g['buffers']:
            u = b['uri']
            if u.startswith('data:'): bufs.append(base64.b64decode(u.split(',', 1)[1]))
            else:  # a sibling file next to the .gltf (never outside its folder)
                from urllib.parse import unquote
                name = os.path.basename(unquote(u)); bufs.append(open(os.path.join(os.path.dirname(path), name), 'rb').read())
    return g, bufs

def acc(g, bufs, i):
    a = g['accessors'][i]; bv = g['bufferViews'][a['bufferView']]; dt = np.dtype(CT[a['componentType']]); nc = NC[a['type']]
    off = bv.get('byteOffset', 0) + a.get('byteOffset', 0); stride = bv.get('byteStride') or dt.itemsize * nc
    buf = bufs[bv['buffer']]
    if stride == dt.itemsize * nc:
        arr = np.frombuffer(buf, dt, a['count'] * nc, off).reshape(a['count'], nc)
    else:
        arr = np.stack([np.frombuffer(buf, dt, nc, off + k * stride) for k in range(a['count'])])
    arr = arr.astype(np.float64 if dt == np.float32 else arr.dtype)
    if a.get('normalized') and dt != np.float32:
        arr = arr.astype(np.float64) / np.iinfo(dt).max
    return arr

def quat_mat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])

def trs(t, r, s):
    m = np.eye(4); m[:3, :3] = quat_mat(r) * np.asarray(s)[None, :]; m[:3, 3] = t; return m

def node_trs(n):
    if 'matrix' in n: return None
    return [np.array(n.get('translation', [0, 0, 0]), float), np.array(n.get('rotation', [0, 0, 0, 1]), float), np.array(n.get('scale', [1, 1, 1]), float)]

def slerp(a, b, u):
    d = float(np.dot(a, b))
    if d < 0: b = -b; d = -d
    if d > 0.9995: q = a + (b - a) * u
    else:
        th = np.arccos(d); q = (np.sin((1 - u) * th) * a + np.sin(u * th) * b) / np.sin(th)
    return q / np.linalg.norm(q)

class Scene:
    def __init__(self, path):
        self.g, self.bufs = load(path); g = self.g
        self.nodes = g.get('nodes', []); self.parent = {}
        for i, n in enumerate(self.nodes):
            for c in n.get('children', []): self.parent[c] = i
        self.rest = [node_trs(n) for n in self.nodes]
        self.order = []
        def visit(i):
            self.order.append(i)
            for c in self.nodes[i].get('children', []): visit(c)
        for r in g['scenes'][g.get('scene', 0)]['nodes']: visit(r)
        self.anims = {}
        for a in g.get('animations', []):
            ch = []
            for c in a['channels']:
                s = a['samplers'][c['sampler']]
                ch.append((c['target']['node'], c['target']['path'], acc(g, self.bufs, s['input'])[:, 0], acc(g, self.bufs, s['output']), s.get('interpolation', 'LINEAR')))
            self.anims[a['name']] = (ch, max(c[2][-1] for c in ch))
    def A(self, i): return acc(self.g, self.bufs, i)
    def globals(self, anim=None, t=0.0, loc=None):
        if loc is None: loc = self.locals(anim, t)
        G = [None] * len(self.nodes)
        for i in self.order:
            m = np.array(self.nodes[i]['matrix'], float).reshape(4, 4).T if loc[i] is None else trs(*loc[i])
            G[i] = G[self.parent[i]] @ m if i in self.parent else m
        return G
    def locals(self, anim=None, t=0.0):
        loc = [None if r is None else [r[0].copy(), r[1].copy(), r[2].copy()] for r in self.rest]
        if anim:
            for node, path, tin, out, interp in self.anims[anim][0]:
                k = int(np.searchsorted(tin, t, side='right')) - 1
                if interp == 'CUBICSPLINE': out = out.reshape(len(tin), 3, -1)[:, 1, :]
                if k < 0: v = out[0]
                elif k >= len(tin) - 1 or interp == 'STEP': v = out[min(k, len(tin) - 1)]
                else:
                    u = (t - tin[k]) / (tin[k + 1] - tin[k])
                    v = slerp(out[k], out[k + 1], u) if path == 'rotation' else out[k] + (out[k + 1] - out[k]) * u
                loc[node][{'translation': 0, 'rotation': 1, 'scale': 2}[path]] = np.array(v, float)
        return loc

def qmul(a, b):
    ax, ay, az, aw = a; bx, by, bz, bw = b
    return np.array([aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx, aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz])

def qinv(q): return np.array([-q[0], -q[1], -q[2], q[3]]) / float(np.dot(q, q))

class Retarget:
    """Play an animation made on one rig (src) on another rig with the same bone names (dst):
    each bone keeps dst's own length and rest pose and takes src's rotation relative to src's rest pose."""
    def __init__(self, dst, src, hips='pelvis'):
        self.dst, self.src = dst, src
        sname = {n.get('name'): i for i, n in enumerate(src.nodes)}
        self.pair = [(i, sname[n.get('name')]) for i, n in enumerate(dst.nodes) if n.get('name') in sname and dst.rest[i] is not None and src.rest[sname[n.get('name')]] is not None and 'mesh' not in n]
        self.hips = next(i for i, n in enumerate(dst.nodes) if n.get('name') == hips)
        self.ratio = float(np.linalg.norm(dst.rest[self.hips][0]) / np.linalg.norm(src.rest[sname[hips]][0]))
    def globals(self, anim, t): return self.dst.globals(loc=self.locals(anim, t))
    def locals(self, anim, t):
        sl = self.src.locals(anim, t); loc = [None if r is None else [r[0].copy(), r[1].copy(), r[2].copy()] for r in self.dst.rest]
        for d, s_ in self.pair:
            loc[d][1] = qmul(self.dst.rest[d][1], qmul(qinv(self.src.rest[s_][1]), sl[s_][1]))
            if d == self.hips: loc[d][0] = self.dst.rest[d][0] + (sl[s_][0] - self.src.rest[s_][0]) * self.ratio
        return loc

def smooth_normals(pos, nrm):
    keys = np.round(pos * 2000).astype(np.int64)
    _, inv = np.unique(keys, axis=0, return_inverse=True); inv = inv.reshape(-1)
    acc_ = np.zeros((inv.max() + 1, 3)); np.add.at(acc_, inv, nrm)
    out = acc_[inv]; l = np.linalg.norm(out, axis=1, keepdims=True); l[l < 1e-9] = 1
    out = out / l; bad = np.linalg.norm(out, axis=1) < 0.5; out[bad] = nrm[bad]
    return out
