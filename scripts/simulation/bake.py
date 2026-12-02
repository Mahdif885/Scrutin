"""Bake the characters (skinned, with sampled animations) and the furniture (static) into models.json.
Characters: Quaternius "Animated Men" and "Animated Women" packs (FBX). Furniture: Kenney Furniture Kit (GLB). All CC0.
usage: python bake.py <Men pack FBX folder> <Women pack FBX folder> <Kenney "GLTF format" folder> <output folder>"""
import sys, os, json, base64, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from people import Person
from gltfio import Scene, smooth_normals

if len(sys.argv) != 5: sys.exit(__doc__)
MEN, WOMEN, KN_DIR, OUT = [os.path.join(p, '') for p in sys.argv[1:5]]
CHARS = ['Male_Casual', 'Male_LongSleeve', 'Male_Shirt', 'Male_Suit', 'Female_Casual', 'Female_Alternative', 'Female_TankTop', 'Female_Dress']
FURN = ['desk', 'chairDesk', 'laptop', 'books', 'bookcaseClosedWide', 'bookcaseClosedDoors', 'cardboardBoxClosed', 'pottedPlant', 'plantSmall1', 'plantSmall2',
        'bench', 'benchCushion', 'coatRackStanding', 'trashcan', 'rugRectangle', 'rugDoormat', 'lampRoundFloor', 'sideTableDrawers', 'computerScreen', 'computerKeyboard', 'table', 'lampWall',
        'loungeSofa', 'tableCoffee', 'televisionModern', 'bookcaseOpen', 'kitchenCoffeeMachine', 'sideTable', 'plantSmall3', 'pillowBlue', 'radio', 'lampSquareFloor', 'rugRound', 'loungeChair']
BONES = 23; HEIGHT = 1.74
blob = bytearray(); man = {'chars': {}, 'furn': {}}
def put(arr):
    while len(blob) % 4: blob.append(0)
    off = len(blob); blob.extend(np.ascontiguousarray(arr).tobytes()); return off

def prims(sc, mesh):
    P, N, J, W, I, groups = [], [], [], [], [], []; base = 0; ioff = 0
    for p in mesh['primitives']:
        a = p['attributes']; pos = sc.A(a['POSITION']); P.append(pos); N.append(sc.A(a['NORMAL']))
        if 'JOINTS_0' in a: J.append(sc.A(a['JOINTS_0']).astype(int)); W.append(sc.A(a['WEIGHTS_0']).astype(float))
        idx = sc.A(p['indices'])[:, 0].astype(np.int64) if 'indices' in p else np.arange(len(pos))
        I.append(idx + base); mat = sc.g['materials'][p['material']]['name'] if 'material' in p else '_defaultMat'
        groups.append([mat, ioff, len(idx)]); base += len(pos); ioff += len(idx)
    return np.concatenate(P), np.concatenate(N), (np.concatenate(J) if J else None), (np.concatenate(W) if W else None), np.concatenate(I), groups

for name in CHARS:
    p = Person((MEN if name.startswith('Male') else WOMEN) + name + '.fbx'); nb = len(p.bones)
    p0 = p.posed('Idle', 0); k = HEIGHT / (p0[:, 1].max() - p0[:, 1].min())
    hips = p.posed('Idle', 0)[p.W[:, p.bones.index('Hips')] > 0.5].mean(0)
    Nm = np.diag([k, k, k, 1.0]) @ np.array([[1, 0, 0, -hips[0]], [0, 1, 0, -p0[:, 1].min()], [0, 0, 1, -hips[2]], [0, 0, 0, 1.0]])
    def frame(anim, t):
        S = np.stack([np.eye(4)] * BONES); S[:nb] = Nm @ p.skinmats(anim, t); return S[:, :3, :]
    def mix(a, b, u): return a * (1 - u) + b * u
    d = p.dur; slump = frame('Death', 0.17 * d['Death']); idle0 = frame('Idle', 0)
    ease = lambda x: x * x * (3 - 2 * x)
    seq = {'Idle': ([frame('Idle', i / 8) for i in range(int(round(d['Idle'] * 8)))], 8),
           'Walk': ([frame('Walk', d['Walk'] * i / 20) for i in range(20)], 16),      # one cycle in 1.25 s, as the page expects
           'Reach': ([frame('Clapping', 0.9 * d['Clapping'])], 1),
           'Victory': ([frame('Jump', i / 12) if i / 12 < d['Jump'] else frame('Idle', i / 12 - d['Jump']) for i in range(23)], 12),
           'Defeat': ([mix(idle0, slump, ease(min(1, i / 12 / 0.45, max(0, (2.45 - i / 12) / 0.5)))) for i in range(30)], 12)}
    anims = {a: [put(np.stack(F).astype(np.float32)), len(F), fps] for a, (F, fps) in seq.items()}
    walk = np.array([p.posed('Walk', d['Walk'] * i / 8)[p.W[:, p.bones.index('Hips')] > 0.5].mean(0) for i in range(8)])
    # triangles grouped by material
    mats = sorted(set(p.M), key=p.M.index); tri = np.arange(len(p.P)).reshape(-1, 3); I = []; groups = []; o = 0
    for m in mats:
        t = tri[[x == m for x in p.M]].reshape(-1); I.append(t); groups.append([m, o, len(t)]); o += len(t)
    I = np.concatenate(I); J = np.argsort(-p.W, 1)[:, :4]; W = np.take_along_axis(p.W, J, 1); W /= W.sum(1, keepdims=True)
    N = p.N / np.linalg.norm(p.N, axis=1, keepdims=True)
    vb = np.zeros(len(p.P), dtype=[('p', '<f4', 3), ('n', 'i1', 4), ('o', 'i1', 4), ('j', 'u1', 4), ('w', 'u1', 4)])
    vb['p'] = p.P; vb['n'][:, :3] = np.round(N * 127); vb['o'][:, :3] = np.round(smooth_normals(p.P, N) * 127); vb['j'] = J; vb['w'] = np.round(W * 255)
    hand = p.P[p.W[:, p.bones.index('Palm.R')] > 0.5].mean(0)
    man['chars'][name] = {'v': put(vb), 'vn': len(p.P), 'i': put(I.astype('<u2')), 'in': len(I), 'groups': groups, 'anims': anims, 'handJoint': p.bones.index('Palm.R'), 'hand': [round(float(x), 4) for x in hand]}
    print(name, len(p.P) // 3, 'tris', [g[0] for g in groups], 'walk drift', (walk.max(0) - walk.min(0)).round(1))
for name in FURN:
    sc = Scene(KN_DIR + name + '.glb'); G = sc.globals(); Ps, Ns, Is, groups = [], [], [], []; base = 0; ioff = 0
    for i in sc.order:
        n = sc.nodes[i]
        if 'mesh' not in n: continue
        P, N, _, _, I, gr = prims(sc, sc.g['meshes'][n['mesh']])
        M = G[i]; P = P @ M[:3, :3].T + M[:3, 3]; N = N @ np.linalg.inv(M[:3, :3]); N /= np.linalg.norm(N, axis=1, keepdims=True)
        if np.linalg.det(M[:3, :3]) < 0: I = I.reshape(-1, 3)[:, ::-1].reshape(-1)
        Ps.append(P); Ns.append(N); Is.append(I + base); groups += [[m, o + ioff, c] for m, o, c in gr]; base += len(P); ioff += len(I)
    P = np.concatenate(Ps); N = np.concatenate(Ns); I = np.concatenate(Is); assert len(P) < 65536
    mn, mx = P.min(0), P.max(0); P = P - [(mn[0] + mx[0]) / 2, mn[1], (mn[2] + mx[2]) / 2]
    # merge groups that share a material so each model draws in as few calls as possible
    order = {}; 
    for m, o, c in groups: order.setdefault(m, []).append(I[o:o + c])
    I2 = []; g2 = []; o = 0
    for m, parts in order.items(): a = np.concatenate(parts); I2.append(a); g2.append([m, o, len(a)]); o += len(a)
    vb = np.concatenate([P, N, smooth_normals(P, N)], 1).astype('<f4')
    man['furn'][name] = {'v': put(vb), 'vn': len(P), 'i': put(np.concatenate(I2).astype('<u2')), 'in': int(o), 'groups': g2, 'size': [round(float(x), 4) for x in (mx - mn)]}
    print(name, len(P), 'verts', [g_[0] for g_ in g2], 'size', (mx - mn).round(2))

# the page loads one JSON file: the manifest plus the binary as base64
json.dump({'manifest': man, 'data': base64.b64encode(bytes(blob)).decode()}, open(OUT + 'models.json', 'w'), separators=(',', ':'))
print('models.json written,', len(blob), 'bytes of model data')
