"""Bake the chosen characters (skinned, with sampled animations) and furniture (static) into one binary + manifest."""
import sys, os, json, base64, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gltfio import Scene, smooth_normals

if len(sys.argv) != 4:
    sys.exit('usage: python bake.py <Quaternius glTF folder> <Kenney "GLTF format" folder> <output folder>')
CH_DIR, KN_DIR, OUT = [os.path.join(p, '') for p in sys.argv[1:4]]
CHARS = ['Casual_Male', 'Casual_Female', 'Casual2_Male', 'Casual2_Female', 'Casual3_Male', 'Casual_Bald', 'Suit_Male', 'Suit_Female']
ANIMS = [('Idle', 'Idle', 8, None), ('Walk', 'Walk', 16, None), ('Reach', 'Shoot_OneHanded', 0, 0.3), ('Victory', 'Victory', 12, None), ('Defeat', 'Defeat', 12, None)]
FURN = ['desk', 'chairDesk', 'laptop', 'books', 'bookcaseClosedWide', 'bookcaseClosedDoors', 'cardboardBoxClosed', 'pottedPlant', 'plantSmall1', 'plantSmall2',
        'bench', 'benchCushion', 'coatRackStanding', 'trashcan', 'rugRectangle', 'rugDoormat', 'lampRoundFloor', 'sideTableDrawers', 'computerScreen', 'computerKeyboard', 'table', 'lampWall',
        'loungeSofa', 'tableCoffee', 'televisionModern', 'bookcaseOpen', 'kitchenCoffeeMachine', 'sideTable', 'plantSmall3', 'pillowBlue', 'radio', 'lampSquareFloor', 'rugRound', 'loungeChair']
HEIGHT = 1.74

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
    sc = Scene(CH_DIR + name + '.gltf'); g = sc.g
    node = next(n for n in sc.nodes if 'skin' in n); skin = g['skins'][node['skin']]; joints = skin['joints']
    ibm = sc.A(skin['inverseBindMatrices']).reshape(-1, 4, 4).transpose(0, 2, 1)
    P, N, J, W, I, groups = prims(sc, g['meshes'][node['mesh']])
    assert len(P) < 65536 and len(joints) == 23
    W = W / W.sum(1, keepdims=True)
    def skinmats(anim, t):
        G = sc.globals(anim, t); return np.stack([G[j] @ ibm[k] for k, j in enumerate(joints)])
    S0 = skinmats('Idle', 0); h = np.concatenate([P, np.ones((len(P), 1))], 1)
    p0 = np.einsum('nij,nj->ni', (S0[J] * W[:, :, None, None]).sum(1), h)[:, :3]
    k = HEIGHT / (p0[:, 1].max() - p0[:, 1].min())
    names = [sc.nodes[j]['name'] for j in joints]; hips = S0[names.index('Hips')] @ np.linalg.inv(ibm[names.index('Hips')])
    Nm = np.diag([k, k, k, 1.0]) @ np.array([[1, 0, 0, -hips[0, 3]], [0, 1, 0, -p0[:, 1].min()], [0, 0, 1, 0], [0, 0, 0, 1.0]])
    anims = {}
    for out, src, fps, at in ANIMS:
        dur = sc.anims[src][1]
        times = [at] if at is not None else [i / fps for i in range(int(round(dur * fps)))]
        frames = np.stack([(Nm @ skinmats(src, t))[:, :3, :] for t in times]).astype(np.float32)  # frames x 23 x 3 x 4, row-major
        anims[out] = [put(frames), len(times), fps or 1]
    vb = np.zeros(len(P), dtype=[('p', '<f4', 3), ('n', 'i1', 4), ('o', 'i1', 4), ('j', 'u1', 4), ('w', 'u1', 4)])
    vb['p'] = P; vb['n'][:, :3] = np.round(N / np.linalg.norm(N, axis=1, keepdims=True) * 127); vb['o'][:, :3] = np.round(smooth_normals(P, N) * 127)
    vb['j'] = J; vb['w'] = np.round(W * 255)
    fist = names.index('Fist.R'); hand = (np.linalg.inv(ibm[fist]) @ [0, 0, 0, 1])[:3]
    man['chars'][name] = {'v': put(vb), 'vn': len(P), 'i': put(I.astype('<u2')), 'in': len(I), 'groups': groups, 'anims': anims, 'handJoint': fist, 'hand': [round(float(x), 4) for x in hand]}
    print(name, len(P), 'verts', len(I) // 3, 'tris', [g_[0] for g_ in groups], 'scale', round(k, 3))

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
