"""Minimal reader for binary FBX files as written by Blender: meshes, materials, skin clusters, bones and baked animation."""
import struct, zlib, numpy as np

class Node:
    __slots__ = ('name', 'props', 'kids')
    def __init__(s, name, props, kids): s.name, s.props, s.kids = name, props, kids
    def all(s, name): return [k for k in s.kids if k.name == name]
    def get(s, name): return next((k for k in s.kids if k.name == name), None)
    def val(s, name, d=None):
        k = s.get(name); return k.props[0] if k and k.props else d

def parse(path):
    b = open(path, 'rb').read(); assert b[:20] == b'Kaydara FBX Binary  ', 'not a binary FBX'
    ver = struct.unpack_from('<I', b, 23)[0]; W = 8 if ver >= 7500 else 4; F = '<Q' if W == 8 else '<I'
    def prop(o):
        t = chr(b[o]); o += 1
        if t in 'YCIFDL':
            f, n = {'Y': ('<h', 2), 'C': ('<?', 1), 'I': ('<i', 4), 'F': ('<f', 4), 'D': ('<d', 8), 'L': ('<q', 8)}[t]; return struct.unpack_from(f, b, o)[0], o + n
        if t in 'fdlib':
            n, enc, ln = struct.unpack_from('<III', b, o); o += 12; raw = b[o:o + ln]
            if enc: raw = zlib.decompress(raw)
            return np.frombuffer(raw, {'f': '<f4', 'd': '<f8', 'l': '<i8', 'i': '<i4', 'b': 'u1'}[t], n), o + ln
        if t in 'SR':
            n = struct.unpack_from('<I', b, o)[0]; o += 4; raw = b[o:o + n]; return (raw.decode('utf8', 'replace') if t == 'S' else raw), o + n
        raise ValueError('unknown property type ' + t)
    def node(o):
        end, nprops, _ = [struct.unpack_from(F, b, o + i * W)[0] for i in range(3)]; nl = b[o + 3 * W]; o += 3 * W + 1
        if end == 0: return None, o
        name = b[o:o + nl].decode(); o += nl; props = []
        for _ in range(nprops): v, o = prop(o); props.append(v)
        kids = []
        while o < end:
            k, o = node(o)
            if k: kids.append(k)
        return Node(name, props, kids), end
    o = 27; kids = []
    while o < len(b) - 200:
        k, o = node(o)
        if k is None: break
        kids.append(k)
    return Node('', [ver], kids)

def euler(r):  # FBX default order XYZ, in degrees: R = Rz * Ry * Rx
    x, y, z = np.radians(r); cx, sx, cy, sy, cz, sz = np.cos(x), np.sin(x), np.cos(y), np.sin(y), np.cos(z), np.sin(z)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]]); Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]); Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return Rz @ Ry @ Rx
def trs(t, r, s, pre=(0, 0, 0)):
    M = np.eye(4); M[:3, :3] = euler(pre) @ euler(r) @ np.diag(s); M[:3, 3] = t; return M

SEC = 46186158000  # FBX time units per second

class Scene:
    def __init__(s, path):
        root = parse(path); objs = root.get('Objects'); s.root = root
        clean = lambda n: n.split('\x00')[0]
        s.models = {}; s.geoms = {}; s.clusters = {}; s.skins = {}; s.mats = {}; s.curves = {}; s.cnodes = {}; s.stacks = {}; s.layers = {}
        for n in objs.kids:
            i = n.props[0]
            if n.name == 'Model':
                P = {p.props[0]: p.props[4:] for p in (n.get('Properties70').kids if n.get('Properties70') else [])}
                s.models[i] = dict(name=clean(n.props[1]), kind=n.props[2], t=np.array(P.get('Lcl Translation', (0, 0, 0)), float), r=np.array(P.get('Lcl Rotation', (0, 0, 0)), float),
                                   s=np.array(P.get('Lcl Scaling', (1, 1, 1)), float), pre=np.array(P.get('PreRotation', (0, 0, 0)), float), order=P.get('RotationOrder', (0,))[0], parent=None, P=P)
            elif n.name == 'Geometry': s.geoms[i] = n
            elif n.name == 'Material': s.mats[i] = clean(n.props[1])
            elif n.name == 'Deformer' and n.props[2] == 'Cluster': s.clusters[i] = n
            elif n.name == 'Deformer': s.skins[i] = n
            elif n.name == 'AnimationCurve': s.curves[i] = (n.val('KeyTime').astype(float) / SEC, n.val('KeyValueFloat').astype(float))
            elif n.name == 'AnimationCurveNode': s.cnodes[i] = clean(n.props[1])
            elif n.name == 'AnimationStack': s.stacks[i] = clean(n.props[1])
            elif n.name == 'AnimationLayer': s.layers[i] = clean(n.props[1])
        s.conn = [(c.props[0], c.props[1], c.props[2], c.props[3] if len(c.props) > 3 else None) for c in root.get('Connections').kids]
        s.up = {}; s.down = {}
        for kind, a, b_, p in s.conn: s.up.setdefault(a, []).append((b_, p)); s.down.setdefault(b_, []).append((a, p))
        for i in s.models:
            for b_, _ in s.up.get(i, []):
                if b_ in s.models: s.models[i]['parent'] = b_
        # animation: stack -> layer -> curve node (T/R/S of one model) -> curves (d|X, d|Y, d|Z)
        s.anims = {}
        for st, sname in s.stacks.items():
            ch = {}; dur = 0.0
            for ly, _ in s.down.get(st, []):
                if ly not in s.layers: continue
                for cn, _ in s.down.get(ly, []):
                    if cn not in s.cnodes: continue
                    tgt = [(m, p) for m, p in s.up[cn] if m in s.models]
                    if not tgt: continue
                    m, p = tgt[0]; key = {'Lcl Translation': 't', 'Lcl Rotation': 'r', 'Lcl Scaling': 's'}.get(p)
                    if not key: continue
                    for cv, ax in s.down.get(cn, []):
                        if cv in s.curves and ax in ('d|X', 'd|Y', 'd|Z'):
                            ch.setdefault((m, key), {})['XYZ'.index(ax[2])] = s.curves[cv]; dur = max(dur, s.curves[cv][0][-1])
            s.anims[sname] = (ch, dur)
    def local(s, i, anim=None, t=0.0):
        m = s.models[i]; v = {'t': m['t'].copy(), 'r': m['r'].copy(), 's': m['s'].copy()}
        if anim:
            ch = s.anims[anim][0]
            for k in 'trs':
                for ax, (kt, kv) in ch.get((i, k), {}).items(): v[k][ax] = np.interp(t, kt, kv)
        return trs(v['t'], v['r'], v['s'], m['pre'])
    def globals(s, anim=None, t=0.0):
        G = {}
        def g(i):
            if i not in G: p = s.models[i]['parent']; L = s.local(i, anim, t); G[i] = g(p) @ L if p else L
            return G[i]
        for i in s.models: g(i)
        return G
