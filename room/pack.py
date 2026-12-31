"""Baked room -> small files a browser can load. python -I pack.py BAKED OUT [SCALE]"""
import json, os, sys, gzip, numpy as np
from PIL import Image
IN, OUT = sys.argv[1], sys.argv[2]; SC = float(sys.argv[3]) if len(sys.argv) > 3 else 1.0; os.makedirs(OUT, exist_ok=True); V2 = os.path.dirname(os.path.abspath(__file__)) + "/../v2/assets"
K = 64.0; meta = {"k": K, "tex": {}, "geo": {}}; blob = bytearray(); lum = lambda a: a @ np.array([0.2126, 0.7152, 0.0722], np.float32)
def fill(a):   # spread colour into the empty gaps, so nothing dark leaks in when a surface is far away
    m = (a.max(-1) > 0).astype(np.float32)[..., None]; pyr = [(a * m, m)]
    while min(pyr[-1][0].shape[:2]) > 2:
        c, w = pyr[-1]; h, l = c.shape[0] // 2 * 2, c.shape[1] // 2 * 2; f = lambda x: x[:h:2, :l:2] + x[1:h:2, :l:2] + x[:h:2, 1:l:2] + x[1:h:2, 1:l:2]; pyr.append((f(c), f(w)))
    up = pyr[-1][0] / np.maximum(pyr[-1][1], 1e-6)
    for c, w in reversed(pyr[:-1]):
        u = up.repeat(2, 0).repeat(2, 1); u = np.pad(u, ((0, max(0, c.shape[0] - u.shape[0])), (0, max(0, c.shape[1] - u.shape[1])), (0, 0)), "edge")[:c.shape[0], :c.shape[1]]; t = np.clip(w, 0, 1); up = np.where(w > 0, c / np.maximum(w, 1e-6), u) * t + u * (1 - t)
    return up
def tex(name, a, q=90, size=None, gaps=True):
    a = np.maximum(np.nan_to_num(a.astype(np.float32)), 0); a = fill(a) if gaps else a; top = float(np.percentile(a.max(-1), 99.98)) + 1e-3; c = np.log2(1 + K * np.clip(a, 0, top)) / np.log2(1 + K * top)
    c += np.random.default_rng(3).uniform(-0.5, 0.5, c.shape) / 255; im = Image.fromarray((np.clip(c[::-1], 0, 1) * 255 + 0.5).astype("uint8")); s = SC if min(im.size) > 600 else 1
    if s != 1: im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    im.save(f"{OUT}/{name}.webp", quality=q, method=5); meta["tex"][name] = top; print(f"{name:12s} {im.size} {os.path.getsize(f'{OUT}/{name}.webp') / 1e6:.2f} MB")
def put(a): 
    while len(blob) % 4: blob.append(0)
    o = len(blob); blob.extend(a.tobytes()); return o
def geo(name, cols, mat, mats):
    """cols: {attribute: (array per corner, type)}; corners that are the same are shared"""
    keep = []; packed = {}
    for n, (a, t) in cols.items():
        if t == "f4": b = np.round(a, 5).astype("<f4")
        elif t == "i1": b = np.clip(np.round(a * 127), -127, 127).astype("i1"); b = np.c_[b, np.zeros(len(b), "i1")]
        elif t == "u2": b = np.clip(np.round(a * 65535), 0, 65535).astype("<u2")
        else: b = np.clip(np.round(a * 255), 0, 255).astype("u1"); b = np.c_[b, np.zeros((len(b), (-b.shape[1]) % 4), "u1")]
        packed[n] = (b, t); keep.append(np.ascontiguousarray(b).view("u1").reshape(len(b), -1))
    raw = np.ascontiguousarray(np.concatenate(keep, 1)); key = raw.view([("", "u1", raw.shape[1])]).ravel(); _, first, inv = np.unique(key, return_index=True, return_inverse=True); inv = inv.ravel()
    order = np.argsort(mat, kind="stable"); idx = inv.reshape(-1, 3)[order].ravel().astype("<u4"); groups = []; m = mat[order]
    for i in np.unique(m): w = np.nonzero(m == i)[0]; groups.append([str(mats[i]).split(".00")[0], int(w[0] * 3), int(len(w) * 3)])
    meta["geo"][name] = dict(n=len(first), index=[put(idx), len(idx)], groups=groups, attr={n: [put(b[first]), t, b.shape[1]] for n, (b, t) in packed.items()}); print(f"{name:12s} {len(first)} points {len(idx) // 3} triangles")
load = lambda n: np.load(f"{IN}/{n}.npz"); arr = lambda n: np.load(f"{IN}/{n}.npy").astype(np.float32)
for n in ("floor", "carpet", "back", "shelfL", "shelfR", "ceil", "table", "gold", "props"):
    z = load(n); geo(n, dict(position=(z["pos"], "f4"), normal=(z["nrm"], "i1"), uv=(np.clip(z["uv_bake"], 0, 1), "u2")), z["mat"], z["mats"]); tex(n, arr(n), 94 if n in ("table", "floor", "carpet") else 91)
    l = fill(arr(n + ".lit"))[..., :]; h, w = (max(8, s // 4 * 4) for s in l.shape[:2]); l = lum(l[:h, :w]).reshape(h // 4, 4, w // 4, 4).mean((1, 3)); o = np.sqrt(np.clip(l / 1.6, 0, 1)); Image.fromarray((o[::-1] * 255).astype("uint8")).save(f"{OUT}/{n}.occ.webp", quality=88)
for n in ("carpet", "gold", "table"): tex(n + ".spot", arr(n + ".spot"), 84)
for n, q in (("room", 92), ("box", 90)): tex(n, arr(n), q, gaps=False)
for n in ("booksL", "booksR"): tex(n, arr(n), 90, gaps=False)
z = load("glow"); geo("glow", dict(position=(z["pos"], "f4"), normal=(z["nrm"], "i1")), z["mat"], z["mats"])
z = load("plants"); c = np.log2(1 + K * np.clip(z["lit"], 0, 4)) / np.log2(1 + K * 4); geo("plants", dict(position=(z["pos"], "f4"), normal=(z["nrm"], "i1"), lit=(c[z["vi"]], "u1")), z["mat"], z["mats"])
# books: one block each, faced with the photographed spines
b = load("books"); y0, y1, z0, z1 = b["span"]; P, N, U, T = [], [], [], []
for m in b["mw"]:
    side = -1 if m[0, 3] < 0 else 1
    for lo, hi in zip(b["lo"], b["hi"]):
        c = np.array([[x, y, z, 1] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]) @ m.T; a, e = c[:, :3].min(0), c[:, :3].max(0); f = e[0] if side < 0 else a[0]; k = a[0] if side < 0 else e[0]; d = (e[1] - a[1]) * 0.22
        uy = (lambda y: (y - y0) / (y1 - y0)) if side < 0 else (lambda y: (y1 - y) / (y1 - y0)); uz = lambda z: (z - z0) / (z1 - z0); quads = [([(f, a[1], a[2]), (f, e[1], a[2]), (f, e[1], e[2]), (f, a[1], e[2])], (-side, 0, 0), [(a[1], a[2]), (e[1], a[2]), (e[1], e[2]), (a[1], e[2])], 1.0),
            ([(f, a[1], e[2]), (f, e[1], e[2]), (k, e[1], e[2]), (k, a[1], e[2])], (0, 0, 1), [(a[1], e[2] - 0.012), (e[1], e[2] - 0.012)] * 1 + [(e[1], e[2] - 0.02), (a[1], e[2] - 0.02)], 0.35), ([(f, a[1], a[2]), (f, a[1], e[2]), (k, a[1], e[2]), (k, a[1], a[2])], (0, -1, 0), [(a[1] + d, a[2]), (a[1] + d, e[2]), (a[1] + d * 1.6, e[2]), (a[1] + d * 1.6, a[2])], 0.5)]
        for p, n, u, t in quads:
            p = np.array(p); g = np.cross(p[1] - p[0], p[2] - p[0]); o = [0, 1, 2, 0, 2, 3] if g @ np.array(n) > 0 else [0, 2, 1, 0, 3, 2]
            P += [p[i] for i in o]; N += [n] * 6; U += [(uy(u[i][0]), uz(u[i][1])) for i in o]; T += [(t,) * 3] * 6
P = np.array(P, np.float32); s = (P[::3, 0] + P[1::3, 0] > 0).astype(int); geo("books", dict(position=(P, "f4"), normal=(np.array(N, np.float32), "i1"), uv=(np.array(U), "u2"), lit=(np.array(T), "u1")), s, ["L", "R"])
meta["cast"] = json.load(open(f"{IN}/cast.json"))
def heal(l, vi):
    """points tucked just inside another piece of clothing are black; give them their neighbours' light so it can't smear"""
    t = vi.reshape(-1, 3); a = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]); a = np.concatenate([a, a[:, ::-1]]); l = l.astype(np.float32).copy()
    for _ in range(6):
        u = lum(l); top = np.zeros(len(l), np.float32); np.maximum.at(top, a[:, 0], u[a[:, 1]]); ok = u[a[:, 1]] >= 0.75 * top[a[:, 0]]; s = np.zeros_like(l); c = np.zeros(len(l), np.float32); np.add.at(s, a[ok, 0], l[a[ok, 1]]); np.add.at(c, a[ok, 0], 1); bad = u < 0.6 * top; l[bad] = (s / np.maximum(c, 1)[:, None])[bad]
    return l
for k in ("rule", "prec", "comp"):
    z = load(k + ".body"); e = lambda a: np.log2(1 + K * np.clip(a, 0, 6)) / np.log2(1 + K * 6); s = z["skin"]; i = np.argsort(-s, 1)[:, :4]; w = np.take_along_axis(s, i, 1); w /= w.sum(1, keepdims=True); v = z["vi"]
    names = [str(m)[2:].split(".")[0] for m in z["mats"]]; geo(k + ".body", dict(position=(z["pos"], "f4"), normal=(z["nrm"], "i1"), lit=(e(heal(z["lit0"], v))[v], "u1"), lit1=(e(heal(z["lit1"], v))[v], "u1"), skinIndex=(i[v] / 255, "u1"), skinWeight=(w[v], "u1")), z["mat"], names)
    z = load(k + ".head"); geo(k + ".head", dict(position=(z["pos"], "f4"), normal=(z["nrm"], "i1")), z["mat"], ["skull"])
    W, H = 96, 48; az = (np.arange(W) + 0.5) / W * 2 * np.pi - np.pi; el = (np.arange(H) + 0.5) / H * np.pi - np.pi / 2; A, E = np.meshgrid(az, el); D = np.stack([np.sin(A) * np.cos(E), np.cos(A) * np.cos(E), np.sin(E)], -1).reshape(-1, 3); g = np.exp((D @ z["wn"].T - 1) * 260); g /= g.sum(1, keepdims=True); L = np.c_[g @ z["lit"], np.ones(W * H)].astype("<f2"); meta["cast"][k]["light"] = [put(L), W, H]
z = load("rule.glasses"); geo("rule.glasses", dict(position=(z["pos"], "f4"), normal=(z["nrm"], "i1")), z["mat"] * 0, ["brass"])
# cloth weaves, skyline, colour table
for n, f in (("herringbone", "poly_wool_herringbone"), ("plain", "terlenka"), ("thick", "caban")): Image.open(f"{V2}/{f}/Diffuse.jpg").convert("L").resize((1024, 1024), Image.LANCZOS).save(f"{OUT}/{n}.webp", quality=82)
im = Image.open(f"{V2}/skyline/dusk.jpg").convert("RGB"); im.resize((round(4096 * max(SC, 0.5)), round(4096 * max(SC, 0.5) * im.height / im.width)), Image.LANCZOS).save(f"{OUT}/sky.webp", quality=88, method=5)
l = Image.open(f"{IN}/lut.png"); a = np.asarray(l); a = (a / 257).round().astype("uint8") if a.dtype == np.uint16 else a; Image.fromarray(a[..., :3]).save(f"{OUT}/look.png")
meta["mats"] = 1; raw = bytes(blob); open(f"{OUT}/room.bin.gz", "wb").write(gzip.compress(raw, 9)); json.dump(meta, open(f"{OUT}/room.json", "w")); print("shapes", round(len(raw) / 1e6, 1), "MB, squeezed", round(os.path.getsize(f"{OUT}/room.bin.gz") / 1e6, 1)); print("everything", round(sum(os.path.getsize(f"{OUT}/{f}") for f in os.listdir(OUT)) / 1e6, 1), "MB")
