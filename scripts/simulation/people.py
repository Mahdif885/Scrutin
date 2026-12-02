"""Load one character of the Quaternius Animated Men / Women packs (FBX) as a flat-shaded, skinned triangle mesh."""
import sys, os, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fbxio import Scene

KEEP = ['Bone', 'Body', 'Hips', 'Abdomen', 'Torso', 'Neck', 'Head'] + [b + s for s in ('.L', '.R') for b in ('Shoulder', 'UpperArm', 'LowerArm', 'Palm', 'UpperLeg', 'LowerLeg', 'Foot')]

class Person:
    def __init__(s, path):
        sc = s.sc = Scene(path); geo = next(iter(sc.geoms.values())); gid = next(iter(sc.geoms))
        V = geo.val('Vertices').reshape(-1, 3); pvi = geo.val('PolygonVertexIndex'); nrm = geo.get('LayerElementNormal').val('Normals').reshape(-1, 3)
        lm = geo.get('LayerElementMaterial'); pm = lm.val('Materials'); mesh = next(m for m, _ in sc.up[gid] if m in sc.models)
        mats = [sc.mats[m] for m, _ in sc.down[mesh] if m in sc.mats]
        # dense weights per control point, gathered from the skin's clusters
        byname = {m['name']: i for i, m in sc.models.items()}; s.bones = [n for n in KEEP if n in byname]; slot = {}
        for n in s.bones: slot[byname[n]] = s.bones.index(n)
        Wd = np.zeros((len(V), len(s.bones))); s.bind = {}
        for cid, c in sc.clusters.items():
            bone = next(m for m, _ in sc.down[cid] if m in sc.models); b = bone
            while b not in slot: b = sc.models[b]['parent']   # fingers and thumbs ride on the palm
            if sc.models[bone]['name'] in s.bones: s.bind[slot[bone]] = c.val('Transform').reshape(4, 4).T
            if c.val('Indexes') is not None: np.add.at(Wd[:, slot[b]], c.val('Indexes'), c.val('Weights'))
        s.ids = [byname[n] for n in s.bones]
        G0 = sc.globals(); Mg = G0[mesh]
        for k, i in enumerate(s.ids):
            if k not in s.bind: s.bind[k] = np.linalg.inv(G0[i]) @ Mg
        # polygons -> flat triangles, one vertex per corner so every facet keeps its own normal
        P, N, W, M = [], [], [], []; poly = []; pi = 0
        for c, v in enumerate(pvi):
            poly.append((v if v >= 0 else ~v, c))
            if v < 0:
                for k in range(1, len(poly) - 1):
                    for vi, ci in (poly[0], poly[k], poly[k + 1]): P.append(V[vi]); N.append(nrm[ci]); W.append(Wd[vi])
                    M.append(mats[pm[pi] if len(pm) > 1 else pm[0]])
                poly = []; pi += 1
        s.P = np.array(P); s.N = np.array(N); W = np.array(W); s.W = W / W.sum(1, keepdims=True); s.M = M
        s.anims = {k.split('_', 1)[-1]: k for k in sc.anims}; s.dur = {k: sc.anims[v][1] for k, v in s.anims.items()}
    def skinmats(s, anim=None, t=0.0):
        G = s.sc.globals(s.anims[anim] if anim else None, t); return np.stack([G[i] @ s.bind[k] for k, i in enumerate(s.ids)])
    def posed(s, anim=None, t=0.0):
        S = s.skinmats(anim, t); h = np.concatenate([s.P, np.ones((len(s.P), 1))], 1)
        return np.einsum('nk,kij,nj->ni', s.W, S, h)[:, :3]
