#!/usr/bin/env python3
"""Sentinel-2 L2A (ESA Copernicus, via the public Earth Search STAC on AWS) helpers.

chip(lat, lon, km, start, end, out_png): least-cloudy true-colour image of a km x km box.
indices(lat, lon, km, start, end): per-pixel NDVI and NDBI arrays for the least-cloudy scene.
No login, no bot protection: the archive is an AWS Open Data public bucket.
"""
import json, math, os, subprocess
import numpy as np, rasterio
from rasterio.windows import from_bounds
from rasterio.warp import transform_bounds

STAC = "https://earth-search.aws.element84.com/v1/search"
os.environ.setdefault("GDAL_DISABLE_READDIR_ON_OPEN", "EMPTY_DIR")
os.environ.setdefault("AWS_NO_SIGN_REQUEST", "YES")


def bbox(lat, lon, km):
    dlat = km / 2 / 110.574
    dlon = km / 2 / (111.320 * math.cos(math.radians(lat)))
    return [lon - dlon, lat - dlat, lon + dlon, lat + dlat]


def scenes(lat, lon, km, start, end, max_cloud=10):
    b = bbox(lat, lon, km)
    body = {"collections": ["sentinel-2-l2a"], "bbox": b, "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z", "limit": 100}
    r = subprocess.run(["curl", "-sS", "-m", "90", "-X", "POST", STAC, "-H", "Content-Type: application/json", "-d", json.dumps(body)], capture_output=True, text=True)
    fs = json.loads(r.stdout).get("features", [])
    # must fully contain the box and be (nearly) cloud free
    ok = []
    for f in fs:
        c = f["properties"].get("eo:cloud_cover", 100)
        if c > max_cloud:
            continue
        g = f["bbox"]
        if g[0] <= b[0] and g[1] <= b[1] and g[2] >= b[2] and g[3] >= b[3]:
            ok.append(f)
    return sorted(ok, key=lambda f: f["properties"]["eo:cloud_cover"]), b


def read(href, b):
    with rasterio.open(href) as src:
        bb = transform_bounds("EPSG:4326", src.crs, *b)
        w = from_bounds(*bb, transform=src.transform)
        return src.read(window=w, boundless=True, fill_value=0)


def chip(lat, lon, km, start, end, out_png):
    from PIL import Image
    fs, b = scenes(lat, lon, km, start, end)
    if not fs:
        return None
    f = fs[0]
    a = read(f["assets"]["visual"]["href"], b)
    Image.fromarray(np.moveaxis(a[:3], 0, -1)).save(out_png)
    return dict(scene=f["id"], date=f["properties"]["datetime"][:10], cloud=round(f["properties"]["eo:cloud_cover"], 2))


def indices(lat, lon, km, start, end):
    fs, b = scenes(lat, lon, km, start, end, max_cloud=5)
    for f in fs[:3]:
        try:
            red = read(f["assets"]["red"]["href"], b)[0].astype("f4")
            nir = read(f["assets"]["nir"]["href"], b)[0].astype("f4")
            sw = read(f["assets"]["swir16"]["href"], b)[0].astype("f4")
            scl = read(f["assets"]["scl"]["href"], b)[0]
        except Exception:
            continue
        # SWIR is 20 m; upsample by repetition to the 10 m grid
        sw = np.kron(sw, np.ones((2, 2), "f4"))[: red.shape[0], : red.shape[1]]
        scl = np.kron(scl, np.ones((2, 2), scl.dtype))[: red.shape[0], : red.shape[1]]
        if sw.shape != red.shape or scl.shape != red.shape:
            continue
        valid = np.isin(scl, [4, 5, 6, 7, 11]) & (red > 0)  # vegetation, bare, water, unclassified, snow; excludes cloud/shadow
        ndvi = (nir - red) / np.maximum(nir + red, 1)
        ndbi = (sw - nir) / np.maximum(sw + nir, 1)
        return dict(scene=f["id"], date=f["properties"]["datetime"][:10], cloud=f["properties"]["eo:cloud_cover"], ndvi=ndvi, ndbi=ndbi, valid=valid, scl=scl)
    return None
