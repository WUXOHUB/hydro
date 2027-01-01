# hydro_versions.py
# Downloads Minecraft versions, libraries, assets, and Fabric loader profiles.
import os, json, hashlib, zipfile, urllib.request
from concurrent.futures import ThreadPoolExecutor

MANIFEST_URL = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
ASSETS_URL   = "https://resources.download.minecraft.net/"
FABRIC_META  = "https://meta.fabricmc.net/v2"


def fetch_json(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.loads(r.read().decode())


def _sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def download(url, dest, sha1=None, progress=None):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.exists(dest) and sha1 and _sha1(dest) == sha1:
        if progress:
            progress(dest, True)
        return
    tmp = dest + ".part"
    with urllib.request.urlopen(url, timeout=60) as r, open(tmp, "wb") as f:
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
    os.replace(tmp, dest)
    if progress:
        progress(dest, False)


class VersionInstaller:
    """Downloads a vanilla Minecraft version into a game directory."""

    def __init__(self, game_dir, version_id, manifest=None):
        self.game_dir = game_dir
        self.version_id = version_id
        self.manifest = manifest or fetch_json(MANIFEST_URL)

    def version_json(self):
        for v in self.manifest["versions"]:
            if v["id"] == self.version_id:
                return fetch_json(v["url"])
        raise ValueError(f"version {self.version_id} not in manifest")

    def install(self, progress=None):
        vj = self.version_json()
        vdir = os.path.join(self.game_dir, "versions", self.version_id)
        os.makedirs(vdir, exist_ok=True)

        # 1. client jar
        jar = os.path.join(vdir, f"{self.version_id}.jar")
        download(vj["downloads"]["client"]["url"], jar,
                 vj["downloads"]["client"]["sha1"], progress)

        # 2. libraries
        lib_dir = os.path.join(self.game_dir, "libraries")
        for lib in vj.get("libraries", []):
            dl = lib.get("downloads", {})
            if "artifact" in dl:
                a = dl["artifact"]
                download(a["url"], os.path.join(lib_dir, a["path"]),
                         a.get("sha1"), progress)
            for extra in dl.get("classifiers", {}).values():
                download(extra["url"], os.path.join(lib_dir, extra["path"]),
                         extra.get("sha1"), progress)

        # 3. assets
        assets = os.path.join(self.game_dir, "assets")
        idx = vj["assetIndex"]
        idx_path = os.path.join(assets, "indexes", idx["id"] + ".json")
        download(idx["url"], idx_path, idx["sha1"], progress)
        index = fetch_json(idx["url"])
        objs = os.path.join(assets, "objects")

        def one_object(h):
            sub = h[:2]
            dest = os.path.join(objs, sub, h)
            if not os.path.exists(dest):
                download(ASSETS_URL + f"{sub}/{h}", dest, h, progress)

        with ThreadPoolExecutor(max_workers=8) as pool:
            for h in index["objects"]:
                pool.submit(one_object, h)

        return vj


def install_fabric(game_dir, mc_version, loader_version="latest",
                   progress=None):
    """
    Returns a Fabric 'version JSON'-shaped dict that can be used like a
    vanilla version JSON (mainClass + libraries).
    """
    if loader_version == "latest":
        data = fetch_json(f"{FABRIC_META}/versions/loader/{mc_version}")
        loader_version = data[0]["loader"]["version"]
        profile_url = data[0]["loader"]["url"]  # not used directly

    profile = fetch_json(
        f"{FABRIC_META}/versions/loader/{mc_version}/{loader_version}/profile/json"
    )

    lib_dir = os.path.join(game_dir, "libraries")
    for lib in profile.get("libraries", []):
        dl = lib.get("downloads", {})
        if "artifact" in dl:
            a = dl["artifact"]
            download(a["url"], os.path.join(lib_dir, a["path"]),
                     a.get("sha1"), progress)
        else:
            # Fallback: build maven URL from `name`
            name = lib["name"]  # group:artifact:version
            parts = name.split(":")
            if len(parts) >= 3:
                group, artifact, ver = parts[0], parts[1], parts[2]
                path = group.replace(".", "/") + "/" + artifact + "/" + \
                       ver + "/" + artifact + "-" + ver + ".jar"
                url = f"https://maven.fabricmc.net/{path}"
                download(url, os.path.join(lib_dir, path), None, progress)

    return profile


def extract_natives(vj, lib_dir, out_dir, platform="windows"):
    """
    Extracts native jars (LWJGL etc.) into `out_dir`. Platform is one of
    'windows', 'linux', 'osx'. Returns the natives directory path.
    """
    os.makedirs(out_dir, exist_ok=True)
    for lib in vj.get("libraries", []):
        classifiers = lib.get("downloads", {}).get("classifiers", {})
        key = f"natives-{platform}"
        if key in classifiers:
            p = os.path.join(lib_dir, classifiers[key]["path"])
            if os.path.exists(p):
                with zipfile.ZipFile(p) as z:
                    z.extractall(out_dir)
    return out_dir


def current_platform():
    import sys
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "osx"
    return "linux"
