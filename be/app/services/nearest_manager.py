from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set

from app.core.database import get_collection
from shared.logging import get_logger

logger = get_logger("camera_ai_app")


# ---------------------------------------------------------------------------
# Map helpers (ported from test/inspect_map_paths.py)
# ---------------------------------------------------------------------------

def as_key(value: Any) -> Optional[str]:
    if value is None:
        return None
    return str(value).strip()


def normalize_node(raw: Any, index: int) -> Optional[Dict[str, Any]]:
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


def normalize_line(raw: Any, index: int) -> Optional[Dict[str, Any]]:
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


def find_node_by_key(nodes_by_key: Dict[str, Dict[str, Any]], key: Any) -> Optional[Dict[str, Any]]:
    key = as_key(key)
    if key in nodes_by_key:
        return nodes_by_key[key]
    return None


def build_graph(
    nodes_by_key: Dict[str, Dict[str, Any]],
    lines: List[Dict[str, Any]],
) -> Dict[str, Set[str]]:
    graph: Dict[str, Set[str]] = defaultdict(set)
    for line in lines:
        start = find_node_by_key(nodes_by_key, line["startNode"])
        end = find_node_by_key(nodes_by_key, line["endNode"])
        if start and end:
            graph[line["startNode"]].add(line["endNode"])
            graph[line["endNode"]].add(line["startNode"])
    return dict(graph)


def shortest_path(
    graph: Dict[str, Set[str]],
    start: Any,
    end: Any,
) -> Optional[List[str]]:
    start = as_key(start)
    end = as_key(end)
    if not start or not end or start not in graph or end not in graph:
        return None

    queue = deque([start])
    parent: Dict[str, Optional[str]] = {start: None}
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

    result: List[str] = []
    current: Optional[str] = end
    while current is not None:
        result.append(current)
        current = parent[current]
    return list(reversed(result))


def _build_area_cache(area_id: int, data: Dict[str, Any]) -> "AreaMapCache":
    raw_nodes = data.get("nodeArr") or []
    raw_lines = data.get("lineArr") or []
    nodes = [n for i, raw in enumerate(raw_nodes) if (n := normalize_node(raw, i)) is not None]
    lines = [l for i, raw in enumerate(raw_lines) if (l := normalize_line(raw, i)) is not None]
    nodes_by_key = {node["key"]: node for node in nodes if node["key"] is not None}
    graph = build_graph(nodes_by_key, lines)
    return AreaMapCache(
        area_id=area_id,
        nodes_by_key=nodes_by_key,
        lines=lines,
        graph=graph,
    )


# ---------------------------------------------------------------------------
# Cache + service
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AreaMapCache:
    area_id: int
    nodes_by_key: Dict[str, Dict[str, Any]]
    lines: List[Dict[str, Any]]
    graph: Dict[str, Set[str]]


class NearestManagerService:
    def __init__(self) -> None:
        self._areas: Dict[int, AreaMapCache] = {}
        self._ready = False

    @property
    def is_ready(self) -> bool:
        return self._ready

    async def start(self) -> None:
        """Load toàn bộ maps từ DB và build graph khi BE startup."""
        maps = get_collection("maps")
        docs = await maps.find({}, {"area_id": 1, "data": 1}).sort("area_id", 1).to_list(length=None)

        new_cache: Dict[int, AreaMapCache] = {}
        for doc in docs:
            area_id = doc["area_id"]
            data = doc.get("data") or {}
            new_cache[area_id] = _build_area_cache(area_id, data)

        self._areas = new_cache
        self._ready = True
        logger.info(f"NearestManager loaded {len(new_cache)} area map(s)")

    async def stop(self) -> None:
        self._areas.clear()
        self._ready = False

    async def reload_all(self) -> None:
        await self.start()

    async def reload_area(self, area_id: int) -> None:
        """Reload một area sau khi save/update map."""
        maps = get_collection("maps")
        doc = await maps.find_one({"area_id": area_id}, {"area_id": 1, "data": 1})
        if doc:
            data = doc.get("data") or {}
            self._areas[area_id] = _build_area_cache(area_id, data)
            logger.info(f"NearestManager reloaded area_id={area_id}")
        else:
            self._areas.pop(area_id, None)
            logger.info(f"NearestManager removed area_id={area_id} (no map in DB)")
        self._ready = bool(self._areas)

    def get_area(self, area_id: int) -> Optional[AreaMapCache]:
        return self._areas.get(area_id)

    def get_node_name(self, area_id: int, key: Any) -> Optional[str]:
        area = self.get_area(area_id)
        if not area:
            return None
        node = area.nodes_by_key.get(as_key(key) or "")
        return node.get("name") if node else None

    def shortest_path_for_area(self, area_id: int, start: Any, end: Any) -> Optional[List[str]]:
        area = self.get_area(area_id)
        if not area:
            return None
        return shortest_path(area.graph, start, end)


nearest_manager = NearestManagerService()
