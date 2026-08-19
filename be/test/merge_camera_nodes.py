"""
Script merge camera nodes từ DB cũ (Honda_AI.maps.json) vào map mới (map1 (1).zip).
Cập nhật CẢ HAI file: compress/compress.json (FE) và topo.json (ứng dụng hãng).

Cách chạy:
    python merge_camera_nodes.py

Output:
    be/test/map1_with_cameras.zip  — sẵn sàng upload lên FE và dùng với tool hãng
"""

import json
import zipfile
import os

# ── Đường dẫn ──────────────────────────────────────────────────────────────────
BASE_DIR   = os.path.dirname(os.path.abspath(__file__))
DB_EXPORT  = os.path.join(BASE_DIR, "Honda_AI.maps.json")
SOURCE_ZIP = os.path.join(BASE_DIR, "map1 (1).zip")
OUTPUT_ZIP = os.path.join(BASE_DIR, "map1_with_cameras.zip")

COMPRESS_PATH = "compress/compress.json"
TOPO_PATH     = "topo.json"

# ── Template node cho topo.json (dựa trên node đơn giản nhất trong map1) ───────
# Các field camera-specific (content, name, id, coordinate) sẽ được override
TOPO_NODE_TEMPLATE = {
    "type": 0,
    "extraTypes": [],
    "isTurn": 0,
    "shelfModel": 1,
    "evadeNode": 1,
    "shelfIsTurn": 0,
    "isHandoverArea": 0,
    "isVirtualPoint": False,
    "isTurnRotatableRange": [0, 360000],
    "QRCodeAngle": 90000,
    "isNavigationMarkPoint": 0,
    "contentEdges": [],
    "isTextureInitPoint": True,
    "navigationMarkPoint": 1,
    "navTypeV3": ["QRCode"],
    "isIgnorePayload": True,
    "isIgnoreAGV": False,
    "machineAngle": 0,
    "slopeDistance": [1000, 1000, 1000, 1000],
    "actionObstacleType": [],
    "obstacleType": [0, 0, 0, 0, 7, 8],
    "slope": [0, 0, 0, 0],
    "shelfModelAndAngles": [
        {"model": 1,   "angle": [999000], "forkToothRadio": "front", "forkToothFrontToStackDistance": 0, "forkToothBackToStackDistance": 999},
        {"model": 105, "angle": [999000], "forkToothRadio": "front", "forkToothFrontToStackDistance": 0, "forkToothBackToStackDistance": 999},
        {"model": 100, "angle": [999000], "forkToothRadio": "front", "forkToothFrontToStackDistance": 0, "forkToothBackToStackDistance": 999},
        {"model": 101, "angle": [999000], "forkToothRadio": "front", "forkToothFrontToStackDistance": 0, "forkToothBackToStackDistance": 999},
        {"model": 102, "angle": [999000], "forkToothRadio": "front", "forkToothFrontToStackDistance": 0, "forkToothBackToStackDistance": 999},
        {"model": 103, "angle": [999000], "forkToothRadio": "front", "forkToothFrontToStackDistance": 0, "forkToothBackToStackDistance": 999},
        {"model": 104, "angle": [999000], "forkToothRadio": "front", "forkToothFrontToStackDistance": 0, "forkToothBackToStackDistance": 999},
        {"model": 2,   "angle": [999000], "forkToothRadio": "front", "forkToothFrontToStackDistance": 0, "forkToothBackToStackDistance": 999},
    ],
    "movPrecExpand": False,
    "areaType": 1,
    "driftSet": {"x": 0, "y": 0},
    "identifyType": [6, 4],
    "pickupRelease": 0,
    "extraRotExpansion": True,
    "palletAlignment": "center",
    "palletAlignmentType": 0,
    "navSignType": "QRCode",
    "isNavSignPoint": True,
    "shelfMode": 1,
    "code": "0",
    "desp": 0,
    "shelfAngle": [999000],
    "SafetyDistance": [[3000, 1000], [3000, 1000], [3000, 1000], [3000, 1000]],
    "SafetyShape": [["Rectage"], ["Rectage"], ["Rectage"], ["Rectage"]],
    "barrierSwitch": 1,
    "edges": [],
}

# ── 1. Đọc camera nodes từ DB export ──────────────────────────────────────────
print("[1] Doc camera nodes tu DB export...")
with open(DB_EXPORT, "r", encoding="utf-8") as f:
    db_docs = json.load(f)

db_node_arr = db_docs[0]["data"]["nodeArr"]
camera_nodes_dict = [
    n for n in db_node_arr
    if "camera" in str(n.get("name", "")).lower()
]
print(f"    Tim thay {len(camera_nodes_dict)} camera nodes trong DB")

# ── 2. Đọc cả hai file từ ZIP gốc ─────────────────────────────────────────────
print("[2] Doc compress.json va topo.json tu ZIP goc...")
with zipfile.ZipFile(SOURCE_ZIP, "r") as zf:
    with zf.open(COMPRESS_PATH) as cf:
        compress_data = json.load(cf)
    topo_bytes = zf.read(TOPO_PATH)

topo_data = json.loads(topo_bytes.decode("utf-8"))

node_keys = compress_data["nodeKeys"]
print(f"    compress.json - nodes hien tai: {len(compress_data['nodeArr'])}")
print(f"    topo.json - nodes hien tai: {len(topo_data['nodes'])}")

# Tập hợp content IDs đã có (tránh trùng)
content_idx = node_keys.index("content")
existing_in_compress = {str(n[content_idx]) for n in compress_data["nodeArr"]}
existing_in_topo     = {str(n.get("content", "")) for n in topo_data["nodes"]}

# ── 3. Tạo camera nodes cho compress.json (array format) ──────────────────────
print("[3] Merge vao compress.json...")
KEY_MAP = {"x": "x", "y": "y", "type": "type", "content": "content",
           "name": "name", "isTurn": "isTurn", "shelfIsTurn": "shelfIsTurn", "extraTypes": "extraTypes"}

new_compress_nodes = []
new_topo_nodes     = []
skipped = 0

for cam in camera_nodes_dict:
    content_val = str(cam.get("content", ""))

    # --- compress.json ---
    if content_val not in existing_in_compress:
        node_array = [cam.get(KEY_MAP.get(k, k), 0) for k in node_keys]
        new_compress_nodes.append(node_array)
        existing_in_compress.add(content_val)

    # --- topo.json ---
    if content_val not in existing_in_topo:
        topo_node = dict(TOPO_NODE_TEMPLATE)
        topo_node["content"]    = content_val
        topo_node["name"]       = str(cam.get("name", content_val))
        topo_node["id"]         = content_val
        topo_node["coordinate"] = {"x": cam.get("x", 0), "y": cam.get("y", 0)}
        topo_node["isTurn"]     = cam.get("isTurn", 0)
        topo_node["shelfIsTurn"]= cam.get("shelfIsTurn", 0)
        topo_node["extraTypes"] = cam.get("extraTypes", [])
        new_topo_nodes.append(topo_node)
        existing_in_topo.add(content_val)
    else:
        skipped += 1

compress_data["nodeArr"] = compress_data["nodeArr"] + new_compress_nodes
topo_data["nodes"]       = topo_data["nodes"] + new_topo_nodes

print(f"    Da them {len(new_compress_nodes)} nodes vao compress.json")
print(f"    Tong nodes compress.json: {len(compress_data['nodeArr'])}")

print("[4] Merge vao topo.json...")
print(f"    Da them {len(new_topo_nodes)} nodes vao topo.json")
print(f"    Tong nodes topo.json: {len(topo_data['nodes'])}")
print(f"    Bo qua (trung ID): {skipped}")

# ── 5. Tạo ZIP mới ─────────────────────────────────────────────────────────────
print("[5] Tao ZIP output...")

new_compress_bytes = json.dumps(compress_data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
new_topo_bytes     = json.dumps(topo_data,     ensure_ascii=False, separators=(",", ":")).encode("utf-8")

with zipfile.ZipFile(SOURCE_ZIP, "r") as src_zf:
    with zipfile.ZipFile(OUTPUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as dst_zf:
        for item in src_zf.infolist():
            if item.filename == COMPRESS_PATH:
                dst_zf.writestr(item, new_compress_bytes)
            elif item.filename == TOPO_PATH:
                dst_zf.writestr(item, new_topo_bytes)
            else:
                dst_zf.writestr(item, src_zf.read(item.filename))

print(f"    Da tao: {OUTPUT_ZIP}")

# ── 6. Xác nhận ────────────────────────────────────────────────────────────────
print("[6] Xac nhan output...")

with zipfile.ZipFile(OUTPUT_ZIP, "r") as zf:
    with zf.open(COMPRESS_PATH) as cf:
        v_compress = json.load(cf)
    with zf.open(TOPO_PATH) as tf:
        v_topo = json.loads(tf.read().decode("utf-8"))

compress_cams = [n for n in v_compress["nodeArr"] if "camera" in str(n[node_keys.index("name")]).lower()]
topo_cams     = [n for n in v_topo["nodes"] if "camera" in str(n.get("name", "")).lower()]

print(f"    compress.json - tong nodes: {len(v_compress['nodeArr'])}, camera nodes: {len(compress_cams)}")
print(f"    topo.json     - tong nodes: {len(v_topo['nodes'])}, camera nodes: {len(topo_cams)}")
print()
print("    Sample topo camera nodes:")
for n in topo_cams[:3]:
    print(f"      name={n['name']}, content={n['content']}, x={n['coordinate']['x']}, y={n['coordinate']['y']}")

print()
print("Done! Upload file sau len FE:")
print(f"  {OUTPUT_ZIP}")
