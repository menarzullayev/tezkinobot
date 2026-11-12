"""Generate the Liquid Glass displacement map used by #tlg-bevel.

Physics, following the same model Apple's bevel implies (and kube.io documents):
a convex squircle lip runs from the rim inward; a ray entering orthogonally
refracts once at that surface (Snell, n_air=1 -> n_glass=1.5); the lateral part
of the refracted ray is how far the backdrop pixel shifts.

Output is an RGBA PNG where R encodes the x-shift and G the y-shift, 128 = no
displacement -- exactly what feDisplacementMap reads with xChannelSelector="R"
and yChannelSelector="G".
"""

import base64
import io
import numpy as np
from PIL import Image

SIZE = 192  # map resolution
BEVEL = 0.22  # lip width as a fraction of the half-extent
THICK = 0.55  # glass depth, relative to the bevel width
IOR = 1.5  # refractive index of the glass
CORNER = 0.5  # 0.5 => circle; lower => rounded square

# ---- signed distance field for a rounded rectangle -------------------------
lin = (np.arange(SIZE) + 0.5) / SIZE * 2.0 - 1.0  # [-1, 1]
px, py = np.meshgrid(lin, lin, indexing="xy")

half = 1.0 - 1e-6
qx = np.abs(px) - (half - CORNER)
qy = np.abs(py) - (half - CORNER)
outside = np.hypot(np.maximum(qx, 0.0), np.maximum(qy, 0.0))
inside = np.minimum(np.maximum(qx, qy), 0.0)
sdf = outside + inside - CORNER  # <0 inside the shape

depth = -sdf  # distance inward from the rim
mask = depth > 0

# ---- surface profile: convex squircle lip, y = (1 - (1-x)^4)^(1/4) ---------
x = np.clip(depth / BEVEL, 0.0, 1.0)


def profile(t):
    return np.power(np.clip(1.0 - np.power(1.0 - t, 4.0), 0.0, 1.0), 0.25)


eps = 1e-3
dhdx = (profile(np.clip(x + eps, 0, 1)) - profile(np.clip(x - eps, 0, 1))) / (2 * eps)
dhdx = np.where(x >= 1.0, 0.0, dhdx)  # plateau is flat

# ---- inward direction = normalised gradient of the distance field ----------
gy, gx = np.gradient(depth)
glen = np.hypot(gx, gy) + 1e-9
gx, gy = gx / glen, gy / glen  # unit vector pointing inward

# ---- surface normal, then Snell ------------------------------------------
slope = dhdx * (THICK / BEVEL)
nlen = np.sqrt(slope**2 + 1.0)
nx, ny, nz = -gx * slope / nlen, -gy * slope / nlen, 1.0 / nlen

eta = 1.0 / IOR
cos_i = nz  # incident ray is (0, 0, -1)
k = 1.0 - eta**2 * (1.0 - cos_i**2)
k = np.clip(k, 0.0, None)
coeff = eta * cos_i - np.sqrt(k)

tx = coeff * nx
ty = coeff * ny
tz = -eta + coeff * nz  # eta * I_z, I_z = -1

# lateral travel over the glass depth = how far the sampled pixel moves
shift = THICK / np.maximum(np.abs(tz), 1e-6)
dx = np.where(mask, tx * shift, 0.0)
dy = np.where(mask, ty * shift, 0.0)

peak = float(max(np.abs(dx).max(), np.abs(dy).max()))
dx, dy = dx / peak, dy / peak

# ---- encode ---------------------------------------------------------------
r = np.clip(128.0 + dx * 127.0, 0, 255)
g = np.clip(128.0 + dy * 127.0, 0, 255)
b = np.full_like(r, 128.0)
a = np.where(mask, 255.0, 0.0)

rgba = np.stack([r, g, b, a], axis=-1).astype(np.uint8)
img = Image.fromarray(rgba, mode="RGBA")

buf = io.BytesIO()
img.save(buf, format="PNG", optimize=True)
raw = buf.getvalue()
b64 = base64.b64encode(raw).decode("ascii")

print(f"png bytes      : {len(raw)}")
print(f"base64 chars   : {len(b64)}")
print(f"peak shift     : {peak:.4f} (of half-extent)")
out = Path(__file__).resolve().parents[1] / "platform/cinema/src/lib/bevel.b64"
with open(out, "w") as fh:
    fh.write(b64)
