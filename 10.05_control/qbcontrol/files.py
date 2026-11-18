"""FILES page: browse, download, upload, edit and delete files on disk images
that no running emulation is using. RT-11 volumes only, for now."""
import os
import re
import shutil
import time

from . import core
from . import rt11fs

BACKUP_DIR = os.path.join(core.DATA_DIR, "backups")
BACKUP_MAX = 64 * 1024 * 1024       # images bigger than this are not copied first
UPLOAD_MAX = 16 * 1024 * 1024
IMAGE_RE = re.compile(r"^\s*p\s+(image|img)\s+(\S+)", re.I)


class FilesError(Exception):
    pass


def _config_images():
    """Image paths named in the panel's configurations."""
    out = []
    for c in core.list_configs():
        try:
            cfg = core.load_config(c["id"])
        except Exception:
            continue
        wd = cfg.get("workdir") or os.path.join(core.DATA_DIR, "work", c["id"])
        for cc in (cfg.get("controllers") or {}).values():
            for d in cc.get("drives", []) or []:
                img = (d.get("image") or "").strip()
                if img:
                    out.append((os.path.join(wd, img) if not os.path.isabs(img) else img, cfg.get("name", c["id"])))
    return out


def images():
    found = {}
    for e in core.scan_images(core.load_settings()):
        if not e.get("compressed_only") and e["name"] != "core":     # not demo's crash dumps
            found[os.path.realpath(e["path"])] = {"path": e["path"], "name": e["name"], "size": e["size"], "used_by": []}
    for p, cname in _config_images():
        rp = os.path.realpath(p)
        if os.path.isfile(rp):
            e = found.setdefault(rp, {"path": p, "name": os.path.basename(p), "size": os.path.getsize(rp), "used_by": []})
            e["used_by"].append(cname)
    return sorted(found.values(), key=lambda e: e["path"].lower())


def in_use(status):
    """Real paths of the images the running emulation has open."""
    if not status or status.get("state") == "stopped":
        return set()
    used = set()
    cmd, cwd = status.get("cmdfile"), status.get("cwd") or "/"
    try:
        lines = open(cmd).read().splitlines() if cmd else []
    except OSError:
        lines = []
    for ln in lines:
        m = IMAGE_RE.match(ln.split("#", 1)[0])
        if m:
            used.add(os.path.realpath(os.path.join(cwd, m.group(2))))
    if status.get("target") == "diag":
        return set()
    return used


def _check_path(path):
    rp = os.path.realpath(path or "")
    known = {os.path.realpath(e["path"]) for e in images()}
    if rp not in known or not os.path.isfile(rp):
        raise FilesError("Not a disk image the panel knows: %s" % path)
    return rp


def _check_free(rp, status):
    if rp in in_use(status):
        raise FilesError("\"%s\" is running and uses this image: stop it first" % (status.get("label") or "?"))


def _backup(rp):
    if os.path.getsize(rp) > BACKUP_MAX:
        return ""
    os.makedirs(BACKUP_DIR, exist_ok=True)
    dst = os.path.join(BACKUP_DIR, rp.strip("/").replace("/", "_") + ".bak")
    shutil.copy2(rp, dst)
    return dst


def directory(path, status):
    rp = _check_path(path)
    with rt11fs.Volume(rp) as v:
        try:
            lst = v.listing()
        except rt11fs.Rt11Error as e:
            return {"path": path, "fs": None, "error": str(e), "in_use": rp in in_use(status)}
    lst.update({"path": path, "fs": "RT-11", "in_use": rp in in_use(status),
                "size": os.path.getsize(rp), "mtime": os.path.getmtime(rp)})
    return lst


def read(path, name):
    rp = _check_path(path)
    with rt11fs.Volume(rp) as v:
        data = v.read_file(name)
    return rt11fs.from_rt11_text(data) if rt11fs.is_text(name) else data


def write(path, name, data, status):
    rp = _check_path(path)
    _check_free(rp, status)
    if len(data) > UPLOAD_MAX:
        raise FilesError("File too large (%d bytes, limit %d)" % (len(data), UPLOAD_MAX))
    rt11fs.split_name(name)
    if rt11fs.is_text(name):
        data = rt11fs.to_rt11_text(data)
    bak = _backup(rp)
    with rt11fs.Volume(rp, write=True) as v:
        r = v.write_file(name, data)
    r["backup"] = bak
    r["time"] = time.time()
    return r


def delete(path, name, status):
    rp = _check_path(path)
    _check_free(rp, status)
    bak = _backup(rp)
    with rt11fs.Volume(rp, write=True) as v:
        v.delete_file(name)
    return {"ok": True, "backup": bak}
