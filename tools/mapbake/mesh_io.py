"""Edit static whitebox GLB triangles without rewriting unchanged buffers."""
import json
import re
import struct
import numpy as np
import glb_mesh


def encode(doc, binary):
    if len(doc.get("buffers", [])) > 1:
        raise ValueError("multiple buffers are unsupported")
    if not doc.get("buffers"):
        doc["buffers"] = [{}]
    doc["buffers"][0]["byteLength"] = len(binary)
    text = json.dumps(doc, separators=(",", ":"), allow_nan=False).encode()
    text += b" " * (-len(text) % 4)
    binary = bytes(binary) + bytes(-len(binary) % 4)
    size = 28 + len(text) + len(binary)
    return (struct.pack("<4sIII4s", b"glTF", 2, size, len(text), b"JSON") + text
            + struct.pack("<I4s", len(binary), b"BIN\0") + binary)


def load(blob):
    doc, data = glb_mesh.read_glb(blob)
    origin = doc.get("asset", {}).get("extras", {}).get("render_origin_m", [0, 0])
    if np.any(np.asarray(origin) != 0):
        raise ValueError("nonzero render origin")
    return doc, data


def triangles(glb, primitive):
    if primitive.get("mode", 4) != 4:
        raise ValueError("unsupported topology")
    xyz = glb_mesh.accessor(glb, primitive["attributes"]["POSITION"])
    indices = (glb_mesh.accessor(glb, primitive["indices"]).ravel()
               if "indices" in primitive else np.arange(len(xyz)))
    if len(indices) % 3 or (len(indices) and indices.max() >= len(xyz)):
        raise ValueError("invalid triangle indices")
    return np.asarray(xyz[indices], dtype=np.float32).reshape(-1, 3, 3)


def read_mesh(blob):
    doc, data = load(blob)
    result = {}
    for node in doc["nodes"]:
        if "mesh" not in node:
            continue
        if set(node) - {"name", "mesh", "extras"}:
            raise ValueError("unsupported node transform or hierarchy")
        name = node["name"]
        if name in result:
            raise ValueError("duplicate node name")
        primitives = doc["meshes"][node["mesh"]]["primitives"]
        result[name] = np.concatenate([triangles((doc, data), p) for p in primitives])
    return result


def append_accessor(doc, binary, values):
    values = np.asarray(values, dtype="<f4").reshape(-1, 3)
    binary.extend(bytes(-len(binary) % 4))
    offset = len(binary)
    binary.extend(values.tobytes())
    doc["bufferViews"].append({"buffer": 0, "byteOffset": offset,
                               "byteLength": values.nbytes, "target": 34962})
    doc["accessors"].append({"bufferView": len(doc["bufferViews"]) - 1,
        "componentType": 5126, "count": len(values), "type": "VEC3",
        "min": values.min(axis=0).tolist(), "max": values.max(axis=0).tolist()})
    return len(doc["accessors"]) - 1


def append_indices(doc, binary, indices):
    component = 5123 if int(indices.max()) < 65535 else 5125
    values = np.asarray(indices, dtype="<u2" if component == 5123 else "<u4")
    binary.extend(bytes(-len(binary) % 4))
    offset = len(binary)
    binary.extend(values.tobytes())
    doc["bufferViews"].append({"buffer": 0, "byteOffset": offset,
                               "byteLength": values.nbytes, "target": 34963})
    doc["accessors"].append({"bufferView": len(doc["bufferViews"]) - 1,
                             "componentType": component, "count": len(values),
                             "type": "SCALAR"})
    return len(doc["accessors"]) - 1


def compact_mesh(doc, binary, values, *, terrain=False):
    flat = values.reshape(-1, 3)
    if terrain:
        # Dense approach tiles are continuous height fields. A separate normal
        # per triangle corner can overflow the overview's native vertex limit.
        points, indices = np.unique(flat, axis=0, return_inverse=True)
        normals = glb_mesh.derive_normal(points, indices.reshape(-1, 3))
    else:
        normals = glb_mesh.derive_normal(flat, np.arange(len(flat)).reshape(-1, 3))
        vertices = np.concatenate((flat, normals.astype(np.float32)), axis=1)
        unique, indices = np.unique(vertices, axis=0, return_inverse=True)
        points, normals = unique[:, :3], unique[:, 3:]
    return {"attributes": {"POSITION": append_accessor(doc, binary, points),
                           "NORMAL": append_accessor(doc, binary, normals)},
            "indices": append_indices(doc, binary, indices)}


def remove_nodes(doc, names):
    if not names:
        return
    if any("children" in node or "skin" in node for node in doc["nodes"]):
        raise ValueError("unsupported node hierarchy")
    if doc.get("animations") or doc.get("skins"):
        raise ValueError("unsupported node references")
    kept = [i for i, node in enumerate(doc["nodes"]) if node.get("name") not in names]
    mapping = {old: new for new, old in enumerate(kept)}
    doc["nodes"] = [doc["nodes"][i] for i in kept]
    for scene in doc.get("scenes", []):
        scene["nodes"] = [mapping[i] for i in scene.get("nodes", []) if i in mapping]


def role_material(doc, node):
    role = node.get("extras", {}).get("role")
    for other in doc["nodes"]:
        if other is node or other.get("extras", {}).get("role") != role or "mesh" not in other:
            continue
        primitive = doc["meshes"][other["mesh"]]["primitives"][0]
        if "material" in primitive:
            return primitive["material"]
    return None


def new_extras(name):
    match = re.fullmatch(r"(City|Low)_(\d+_\d+)", name)
    if match:
        return {"role": "ground" if match[1] == "Low" else "massing", "tile": match[2]}
    match = re.fullmatch(r"([a-z]+)_(-?\d+)", name)
    if not match or match[1] not in glb_mesh.ROLES:
        raise ValueError("cannot infer node role: " + name)
    return {"role": match[1], "level": int(match[2])}


def checked_triangles(values):
    values = np.asarray(values, dtype=np.float32)
    if values.ndim != 3 or values.shape[1:] != (3, 3) or not np.isfinite(values).all():
        raise ValueError("expected finite triangles with shape [N,3,3]")
    return values


def replace_mesh(blob, updates):
    doc, data = load(blob)
    read_mesh(blob)
    binary = bytearray(data)
    nodes = {node["name"]: node for node in doc["nodes"] if "name" in node}
    removed = set()
    for name, values in updates.items():
        values = checked_triangles(values)
        node = nodes.get(name)
        if not len(values):
            if node is not None:
                removed.add(name)
            continue
        if node is None:
            node = {"name": name, "extras": new_extras(name)}
            doc["nodes"].append(node)
            doc["scenes"][doc.get("scene", 0)]["nodes"].append(len(doc["nodes"]) - 1)
        old = doc["meshes"][node["mesh"]]["primitives"][0] if "mesh" in node else {}
        primitive = compact_mesh(doc, binary, values, terrain=name.startswith("Low_"))
        material = old.get("material", role_material(doc, node))
        if material is not None:
            primitive["material"] = material
        doc["meshes"].append({"name": name, "primitives": [primitive]})
        node["mesh"] = len(doc["meshes"]) - 1
    remove_nodes(doc, removed)
    return encode(doc, binary)
