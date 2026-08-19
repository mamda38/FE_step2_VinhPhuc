"""
Dieu tra cau truc map/path trong collection `maps`.

Chay tu thu muc be:
  python "test\\inspect_map_paths.py"
  python "test\\inspect_map_paths.py" --area-id 2
  python "test\\inspect_map_paths.py" --coord-x 70100 --coord-y 60000
  python "test\\inspect_map_paths.py" --start 10603376 --end 18082546
"""

import argparse
import asyncio
import math
import os
import sys
from collections import Counter, defaultdict, deque

BE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BE_DIR not in sys.path:
    sys.path.insert(0, BE_DIR)

try:
    from dotenv import load_dotenv

    # Ho tro ca .env o be/.env va be/app/.env truoc khi import settings.
    load_dotenv(os.path.join(BE_DIR, ".env"))
    load_dotenv(os.path.join(BE_DIR, "app", ".env"))
except Exception:
    pass

from app.core.config import settings
from app.core.database import close_mongo_connection, connect_to_mongo, get_collection


def as_key(value):
    if value is None:
        return None
    return str(value).strip()


def normalize_node(raw, index):
    if isinstance(raw, dict):
        key = raw.get("key", raw.get("content", raw.get("id", index)))
        name = raw.get("name", raw.get("content", key))
        return {
            "raw": raw,
            "index": index,
            "key": as_key(key),
            "name": name,
            "x": raw.get("x"),
            "y": raw.get("y"),
            "type": raw.get("type"),
            "isTurn": raw.get("isTurn", 0),
            "shelfIsTurn": raw.get("shelfIsTurn", 0),
            "extraTypes": raw.get("extraTypes", []),
        }

    if isinstance(raw, list) and len(raw) >= 4:
        key = raw[3]
        return {
            "raw": raw,
            "index": index,
            "key": as_key(key),
            "name": raw[4] if len(raw) > 4 else key,
            "x": raw[0],
            "y": raw[1],
            "type": raw[2],
            "isTurn": raw[5] if len(raw) > 5 else 0,
            "shelfIsTurn": raw[6] if len(raw) > 6 else 0,
            "extraTypes": raw[7] if len(raw) > 7 else [],
        }

    return None


def normalize_line(raw, index):
    if isinstance(raw, dict):
        return {
            "raw": raw,
            "index": index,
            "startNode": as_key(raw.get("startNode")),
            "endNode": as_key(raw.get("endNode")),
            "leftWidth": raw.get("leftWidth", 0),
            "rightWidth": raw.get("rightWidth", 0),
            "startExpandDistance": raw.get("startExpandDistance", 0),
            "endExpandDistance": raw.get("endExpandDistance", 0),
            "path": raw.get("path") or [],
        }

    if isinstance(raw, list) and len(raw) >= 2:
        return {
            "raw": raw,
            "index": index,
            "startNode": as_key(raw[0]),
            "endNode": as_key(raw[1]),
            "leftWidth": raw[2] if len(raw) > 2 else 0,
            "rightWidth": raw[3] if len(raw) > 3 else 0,
            "startExpandDistance": raw[4] if len(raw) > 4 else 0,
            "endExpandDistance": raw[5] if len(raw) > 5 else 0,
            "path": raw[6] if len(raw) > 6 else [],
        }

    return None


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def is_coord_pair(value):
    return (
        isinstance(value, (list, tuple))
        and len(value) >= 2
        and is_number(value[0])
        and is_number(value[1])
    )


def normalize_path(path):
    if not isinstance(path, list) or not path:
        return []
    if is_coord_pair(path):
        # Dang [x, y] phang: coi la 1 diem, khong du de ve 1 doan line rieng.
        return [tuple(path[:2])]
    return [tuple(point[:2]) for point in path if is_coord_pair(point)]


def same_coord(a, b, tolerance=1e-6):
    if not a or not b:
        return False
    return abs(float(a[0]) - float(b[0])) <= tolerance and abs(float(a[1]) - float(b[1])) <= tolerance


def node_coord(node):
    if not node or not is_number(node.get("x")) or not is_number(node.get("y")):
        return None
    return (node["x"], node["y"])


def count_bends(points):
    if len(points) < 3:
        return 0

    bends = 0
    for i in range(1, len(points) - 1):
        ax = points[i][0] - points[i - 1][0]
        ay = points[i][1] - points[i - 1][1]
        bx = points[i + 1][0] - points[i][0]
        by = points[i + 1][1] - points[i][1]
        cross = ax * by - ay * bx
        if abs(cross) > 1e-6:
            bends += 1
    return bends


def point_on_segment(point, a, b, tolerance=1e-6):
    px, py = point
    ax, ay = a
    bx, by = b
    cross = (px - ax) * (by - ay) - (py - ay) * (bx - ax)
    if abs(cross) > tolerance:
        return False
    return (
        min(ax, bx) - tolerance <= px <= max(ax, bx) + tolerance
        and min(ay, by) - tolerance <= py <= max(ay, by) + tolerance
    )


def path_contains_coord(points, coord, tolerance=1e-6):
    if not points:
        return False
    if any(same_coord(point, coord, tolerance) for point in points):
        return True
    return any(point_on_segment(coord, points[i], points[i + 1], tolerance) for i in range(len(points) - 1))


def distance(a, b):
    return math.hypot(float(a[0]) - float(b[0]), float(a[1]) - float(b[1]))


def find_node_by_key(nodes_by_key, key):
    key = as_key(key)
    if key in nodes_by_key:
        return nodes_by_key[key]
    return None


def shortest_path(graph, start, end):
    start = as_key(start)
    end = as_key(end)
    if start not in graph or end not in graph:
        return None

    queue = deque([start])
    parent = {start: None}
    while queue:
        current = queue.popleft()
        if current == end:
            break
        for neighbor in graph[current]:
            if neighbor not in parent:
                parent[neighbor] = current
                queue.append(neighbor)

    if end not in parent:
        return None

    result = []
    current = end
    while current is not None:
        result.append(current)
        current = parent[current]
    return list(reversed(result))


def describe_line(line, nodes_by_key):
    start = find_node_by_key(nodes_by_key, line["startNode"])
    end = find_node_by_key(nodes_by_key, line["endNode"])
    points = normalize_path(line["path"])
    start_coord = node_coord(start)
    end_coord = node_coord(end)
    first = points[0] if points else start_coord
    last = points[-1] if points else end_coord
    length = 0
    for i in range(len(points) - 1):
        length += distance(points[i], points[i + 1])

    return {
        "index": line["index"],
        "start": line["startNode"],
        "end": line["endNode"],
        "start_name": start.get("name") if start else None,
        "end_name": end.get("name") if end else None,
        "start_coord": start_coord,
        "end_coord": end_coord,
        "path_points": len(points),
        "path_first": first,
        "path_last": last,
        "path_coords": points,
        "path_bends": count_bends(points),
        "path_length": round(length, 3),
        "path_first_matches_start": same_coord(first, start_coord),
        "path_last_matches_end": same_coord(last, end_coord),
    }


def print_line_detail(info, prefix="  "):
    print(
        f"{prefix}line#{info['index']}: {info['start']} ({info['start_name']})"
        f" -> {info['end']} ({info['end_name']})"
    )
    print(
        f"{prefix}  node: {info['start_coord']} -> {info['end_coord']} | "
        f"path: {info['path_first']} -> {info['path_last']} | "
        f"points={info['path_points']}, bends={info['path_bends']}, length={info['path_length']}"
    )
    print(
        f"{prefix}  path khop node dau/cuoi: "
        f"{info['path_first_matches_start']} / {info['path_last_matches_end']}"
    )
    if 0 < info["path_points"] <= 8:
        print(f"{prefix}  full path: {info['path_coords']}")


async def inspect_maps(args):
    maps = get_collection("maps")
    query = {}
    if args.area_id is not None:
        query["area_id"] = int(args.area_id) if str(args.area_id).isdigit() else args.area_id

    docs = await maps.find(query, {"area_id": 1, "data": 1}).sort("area_id", 1).to_list(length=None)
    if not docs:
        print(f"[inspect_map_paths] Khong tim thay map voi query={query}")
        return

    print(f"[inspect_map_paths] DB: {settings.mongo_db}; so map tim thay: {len(docs)}")

    for doc in docs:
        data = doc.get("data") or {}
        raw_nodes = data.get("nodeArr") or []
        raw_lines = data.get("lineArr") or []
        nodes = [n for i, raw in enumerate(raw_nodes) if (n := normalize_node(raw, i)) is not None]
        lines = [l for i, raw in enumerate(raw_lines) if (l := normalize_line(raw, i)) is not None]
        nodes_by_key = {node["key"]: node for node in nodes if node["key"] is not None}

        graph = defaultdict(set)
        path_len_counter = Counter()
        flat_path_count = 0
        missing_node_count = 0
        endpoint_mismatch_count = 0
        bend_counter = Counter()
        line_infos = []

        for line in lines:
            start = find_node_by_key(nodes_by_key, line["startNode"])
            end = find_node_by_key(nodes_by_key, line["endNode"])
            if not start or not end:
                missing_node_count += 1
            else:
                graph[line["startNode"]].add(line["endNode"])
                graph[line["endNode"]].add(line["startNode"])

            raw_path = line["path"]
            if isinstance(raw_path, list) and raw_path and is_coord_pair(raw_path):
                flat_path_count += 1

            info = describe_line(line, nodes_by_key)
            path_len_counter[info["path_points"]] += 1
            bend_counter[info["path_bends"]] += 1
            if info["path_points"] > 0 and (
                not info["path_first_matches_start"] or not info["path_last_matches_end"]
            ):
                endpoint_mismatch_count += 1
            line_infos.append(info)

        degree_counter = Counter(len(graph[node["key"]]) for node in nodes if node["key"] in graph)
        type_counter = Counter(str(node.get("type")) for node in nodes)
        is_turn_counter = Counter(str(node.get("isTurn")) for node in nodes)

        print("")
        print(f"=== area_id={doc.get('area_id')} ===")
        print(f"kich thuoc map: width={data.get('width')}, height={data.get('height')}")
        print(f"nodes={len(nodes)}, lines={len(lines)}, chargeCoor={len(data.get('chargeCoor') or [])}")
        print(f"node type counts: {dict(type_counter)}")
        print(f"node isTurn counts: {dict(is_turn_counter)}")
        print(f"degree counts trong graph: {dict(sorted(degree_counter.items()))}")
        print(f"path point counts: {dict(sorted(path_len_counter.items()))}")
        print(f"path bend counts: {dict(sorted(bend_counter.items()))}")
        print(f"line path dang [x,y] phang: {flat_path_count}")
        print(f"line thieu start/end node: {missing_node_count}")
        print(f"line co path nhung endpoint khong khop node: {endpoint_mismatch_count}")

        print("")
        print("Top line co nhieu diem path nhat:")
        for info in sorted(line_infos, key=lambda item: (item["path_points"], item["path_bends"]), reverse=True)[: args.limit]:
            print_line_detail(info)

        if args.coord_x is not None and args.coord_y is not None:
            coord = (args.coord_x, args.coord_y)
            matches = [
                info
                for info in line_infos
                if path_contains_coord(
                    normalize_path(lines[info["index"]]["path"]),
                    coord,
                    tolerance=args.tolerance,
                )
            ]
            print("")
            print(f"Line co path chua toa do {coord}: {len(matches)}")
            for info in matches[: args.limit]:
                print_line_detail(info)

        if args.start is not None and args.end is not None:
            route = shortest_path(graph, args.start, args.end)
            print("")
            if not route:
                print(f"Khong tim thay duong node graph tu {args.start} den {args.end}")
            else:
                print(f"Shortest node route {args.start} -> {args.end}: {len(route)} node, {len(route) - 1} line")
                print("  " + " -> ".join(route[:80]))
                if len(route) > 80:
                    print("  ...")


async def main():
    parser = argparse.ArgumentParser(description="Dieu tra map path trong MongoDB")
    parser.add_argument("--area-id", default=None, help="Chi dieu tra mot area_id")
    parser.add_argument("--coord-x", type=float, default=None, help="Tim line co path chua toa do x")
    parser.add_argument("--coord-y", type=float, default=None, help="Tim line co path chua toa do y")
    parser.add_argument("--start", default=None, help="Node key bat dau de tim shortest route")
    parser.add_argument("--end", default=None, help="Node key ket thuc de tim shortest route")
    parser.add_argument("--limit", type=int, default=10, help="So dong detail toi da moi nhom")
    parser.add_argument("--tolerance", type=float, default=1e-6, help="Sai so khi so toa do")
    args = parser.parse_args()

    await connect_to_mongo(settings.mongo_url, settings.mongo_db)
    try:
        await inspect_maps(args)
    finally:
        await close_mongo_connection()


if __name__ == "__main__":
    asyncio.run(main())
