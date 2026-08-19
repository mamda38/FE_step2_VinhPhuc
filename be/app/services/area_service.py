from app.core.database import get_collection
from app.core.cache import (
    cache_delete,
    cache_delete_pattern,
    cache_get,
    cache_set,
    make_cache_key,
    make_cache_pattern,
)
from app.schemas.area import AreaCreate, AreaOut, AreaUpdate
from app.services.nearest_manager import nearest_manager
from shared.logging import get_logger
from typing import List, Optional
from datetime import datetime
from bson import ObjectId

logger = get_logger("camera_ai_app")

AREA_CACHE_TTL = 60 * 30
AREA_RELATION_CACHE_TTL = 60 * 5
MAP_CACHE_TTL = 60 * 60
AREA_CACHE_NAMESPACE = "area"
MAP_CACHE_NAMESPACE = "map"


def _area_cache_key(*parts) -> str:
    return make_cache_key(AREA_CACHE_NAMESPACE, *parts)


def _area_cache_pattern(*parts) -> str:
    return make_cache_pattern(AREA_CACHE_NAMESPACE, *parts)


def _map_cache_key(*parts) -> str:
    return make_cache_key(MAP_CACHE_NAMESPACE, *parts)


async def _invalidate_area_list_cache():
    await cache_delete_pattern(_area_cache_pattern("list", "*"))
    await cache_delete_pattern(_area_cache_pattern("creator", "*"))


async def _invalidate_area_cache(area_id: Optional[str] = None, area_number: Optional[int] = None):
    if area_id:
        await cache_delete(_area_cache_key("id", area_id))
    if area_number is not None:
        await cache_delete(_area_cache_key(area_number, "has_cameras"))
        await cache_delete(_area_cache_key(area_number, "camera_count"))
    await _invalidate_area_list_cache()

async def create_area(area_in: AreaCreate, created_by: str) -> AreaOut:
    """Tạo area mới"""
    areas = get_collection("areas")
    
    # Kiểm tra xem area_id đã tồn tại chưa
    existing_id = await areas.find_one({"area_id": area_in.area_id})
    if existing_id:
        logger.warning(f"Area creation failed: area_id '{area_in.area_id}' already exists")
        raise ValueError("Area ID already exists")
    
    # Kiểm tra xem area_name đã tồn tại chưa
    existing_name = await areas.find_one({"area_name": area_in.area_name})
    if existing_name:
        logger.warning(f"Area creation failed: area_name '{area_in.area_name}' already exists")
        raise ValueError("Area name already exists")
    
    area_data = {
        "area_id": area_in.area_id,
        "area_name": area_in.area_name,
        "created_by": created_by,
        "created_at": datetime.utcnow(),
        "updated_at": datetime.utcnow()
    }
    
    result = await areas.insert_one(area_data)
    logger.info(f"Area created successfully: {area_in.area_id} - {area_in.area_name}")
    
    # Lấy area vừa tạo để trả về
    created_area = await areas.find_one({"_id": result.inserted_id})
    area_out = AreaOut(**created_area, id=str(created_area["_id"]))
    await _invalidate_area_list_cache()
    await cache_set(_area_cache_key("id", area_out.id), area_out, AREA_CACHE_TTL)
    return area_out

async def get_area(area_id: str) -> Optional[AreaOut]:
    """Lấy area theo MongoDB ID"""
    if not ObjectId.is_valid(area_id):
        logger.warning(f"Invalid area ID format: {area_id}")
        return None

    cache_key = _area_cache_key("id", area_id)
    cached_area = await cache_get(cache_key)
    if cached_area is not None:
        return AreaOut(**cached_area)
    
    areas = get_collection("areas")
    
    area = await areas.find_one({"_id": ObjectId(area_id)})
    if not area:
        logger.warning(f"Area not found: {area_id}")
        return None
    
    area_out = AreaOut(**area, id=str(area["_id"]))
    await cache_set(cache_key, area_out, AREA_CACHE_TTL)
    return area_out

async def get_areas(skip: int = 0, limit: int = 100) -> List[AreaOut]:
    """Lấy danh sách tất cả areas"""
    cache_key = _area_cache_key("list", "skip", skip, "limit", limit)
    cached_areas = await cache_get(cache_key)
    if cached_areas is not None:
        return [AreaOut(**area) for area in cached_areas]

    areas = get_collection("areas")
    
    cursor = areas.find().skip(skip).limit(limit)
    area_list = await cursor.to_list(length=limit)
    
    result = [AreaOut(**area, id=str(area["_id"])) for area in area_list]
    await cache_set(cache_key, result, AREA_CACHE_TTL)
    return result

async def update_area(area_id: str, area_update: AreaUpdate) -> Optional[AreaOut]:
    """Cập nhật area"""
    areas = get_collection("areas")
    
    if not ObjectId.is_valid(area_id):
        logger.warning(f"Invalid area ID format: {area_id}")
        return None
    
    # Kiểm tra area có tồn tại không
    existing_area = await areas.find_one({"_id": ObjectId(area_id)})
    if not existing_area:
        logger.warning(f"Area not found for update: {area_id}")
        return None
    
    # Chuẩn bị dữ liệu cập nhật
    update_data = {}
    for field, value in area_update.dict(exclude_unset=True).items():
        if value is not None:
            update_data[field] = value
    
    # Kiểm tra area_id mới có trùng không (nếu có thay đổi)
    if "area_id" in update_data:
        existing_id = await areas.find_one({
            "area_id": update_data["area_id"],
            "_id": {"$ne": ObjectId(area_id)}
        })
        if existing_id:
            logger.warning(f"Area update failed: area_id '{update_data['area_id']}' already exists")
            raise ValueError("Area ID already exists")
    
    # Kiểm tra area_name mới có trùng không (nếu có thay đổi)
    if "area_name" in update_data:
        existing_name = await areas.find_one({
            "area_name": update_data["area_name"],
            "_id": {"$ne": ObjectId(area_id)}
        })
        if existing_name:
            logger.warning(f"Area update failed: area_name '{update_data['area_name']}' already exists")
            raise ValueError("Area name already exists")
    
    # Kiểm tra created_by có tồn tại không (nếu có thay đổi)
    if "created_by" in update_data:
        users = get_collection("users")
        user_exists = await users.find_one({
            "username": update_data["created_by"],
            "is_active": True
        })
        if not user_exists:
            logger.warning(f"Area update failed: user '{update_data['created_by']}' does not exist or is inactive")
            raise ValueError("User does not exist or is inactive")
    
    update_data["updated_at"] = datetime.utcnow()
    
    result = await areas.update_one(
        {"_id": ObjectId(area_id)},
        {"$set": update_data}
    )
    
    if result.modified_count == 0:
        logger.warning(f"No changes made to area: {area_id}")
        return None
    
    # Ghi log nếu có thay đổi created_by
    if "created_by" in update_data:
        old_owner = existing_area.get("created_by", "unknown")
        new_owner = update_data["created_by"]
        logger.info(f"Area '{existing_area['area_name']}' ownership changed from '{old_owner}' to '{new_owner}'")
    
    logger.info(f"Area updated successfully: {area_id}")
    
    # Lấy area đã cập nhật để trả về
    updated_area = await areas.find_one({"_id": ObjectId(area_id)})
    area_out = AreaOut(**updated_area, id=str(updated_area["_id"]))
    await _invalidate_area_cache(
        area_id=area_id,
        area_number=existing_area.get("area_id"),
    )
    if updated_area.get("area_id") != existing_area.get("area_id"):
        await _invalidate_area_cache(area_number=updated_area.get("area_id"))
    await cache_set(_area_cache_key("id", area_out.id), area_out, AREA_CACHE_TTL)
    return area_out

async def delete_area(area_id: str) -> bool:
    """Xóa area và tất cả nodes trong area đó"""
    areas = get_collection("areas")
    
    if not ObjectId.is_valid(area_id):
        logger.warning(f"Invalid area ID format: {area_id}")
        return False
    
    # Lấy thông tin area trước khi xóa
    area = await areas.find_one({"_id": ObjectId(area_id)})
    if not area:
        logger.warning(f"Area not found for deletion: {area_id}")
        return False
    
    area_name = area["area_name"]
    area_number = area.get("area_id")
    
    # Xóa area (không còn xóa nodes vì nodes không còn map với area)
    area_result = await areas.delete_one({"_id": ObjectId(area_id)})
    
    if area_result.deleted_count == 0:
        logger.warning(f"Area not found for deletion: {area_id}")
        return False
    
    logger.info(f"Area '{area_name}' deleted successfully")
    await _invalidate_area_cache(area_id=area_id, area_number=area_number)
    return True

async def get_areas_by_creator(created_by: str) -> List[AreaOut]:
    """Lấy danh sách areas theo người tạo"""
    cache_key = _area_cache_key("creator", created_by)
    cached_areas = await cache_get(cache_key)
    if cached_areas is not None:
        return [AreaOut(**area) for area in cached_areas]

    areas = get_collection("areas")
    
    cursor = areas.find({"created_by": created_by})
    area_list = await cursor.to_list(length=None)
    
    result = [AreaOut(**area, id=str(area["_id"])) for area in area_list]
    await cache_set(cache_key, result, AREA_CACHE_TTL)
    return result

async def check_area_has_cameras(area_id: int) -> bool:
    """Kiểm tra xem area có đang được sử dụng bởi cameras không"""
    cache_key = _area_cache_key(area_id, "has_cameras")
    cached_value = await cache_get(cache_key)
    if cached_value is not None:
        return bool(cached_value)

    cameras = get_collection("cameras")
    
    camera_count = await cameras.count_documents({"area_id": area_id})
    result = camera_count > 0
    await cache_set(cache_key, result, AREA_RELATION_CACHE_TTL)
    return result

async def get_area_camera_count(area_id: int) -> int:
    """Lấy số lượng cameras trong area"""
    cache_key = _area_cache_key(area_id, "camera_count")
    cached_value = await cache_get(cache_key)
    if cached_value is not None:
        return int(cached_value)

    cameras = get_collection("cameras")
    
    result = await cameras.count_documents({"area_id": area_id})
    await cache_set(cache_key, result, AREA_RELATION_CACHE_TTL)
    return result

async def get_available_owners() -> List[str]:
    """Lấy danh sách các user có thể làm owner (từ users collection)"""
    cache_key = _area_cache_key("available_owners")
    cached_owners = await cache_get(cache_key)
    if cached_owners is not None:
        return cached_owners

    users = get_collection("users")
    
    cursor = users.find({"is_active": True}, {"username": 1})
    user_list = await cursor.to_list(length=None)
    
    result = [user["username"] for user in user_list]
    await cache_set(cache_key, result, AREA_RELATION_CACHE_TTL)
    return result

async def save_map(map: dict, area_id: int):
    """Lưu map vào database - xóa map cũ nếu có và thêm map mới"""
    maps = get_collection("maps")
    
    # Kiểm tra xem đã có map của area_id này chưa
    existing_map = await maps.find_one({"area_id": area_id})
    
    if existing_map:
        # Xóa map cũ
        delete_result = await maps.delete_one({"area_id": area_id})
        logger.info(f"Deleted existing map for area_id {area_id} (deleted count: {delete_result.deleted_count})")
    
    # Thêm map mới
    payload = {
        "area_id": area_id,
        "data": map,
        "created_at": datetime.utcnow(),
        "updated_at": datetime.utcnow()
    }
    
    result = await maps.insert_one(payload)
    logger.info(f"Saved new map for area_id {area_id} (map_id: {result.inserted_id})")
    await cache_set(_map_cache_key("area", area_id), map, MAP_CACHE_TTL)
    await nearest_manager.reload_area(area_id)

    return map

async def get_map_by_area_id(area_id: int) -> Optional[dict]:
    """Lấy map theo area_id"""
    cache_key = _map_cache_key("area", area_id)
    cached_map = await cache_get(cache_key)
    if cached_map is not None:
        return cached_map

    maps = get_collection("maps")

    map_data = await maps.find_one({"area_id": area_id})

    if not map_data:
        logger.warning(f"Map not found for area_id: {area_id}")
        return None

    result = map_data["data"]
    await cache_set(cache_key, result, MAP_CACHE_TTL)
    return result


async def get_map_data_as_zip(area_id: Optional[int] = None):
    """
    Lấy trường `data` của collection maps (theo area_id hoặc tất cả), đóng gói thành zip.
    Returns: (zip_bytes: bytes, filename: str) hoặc (None, None) nếu không có map.
    """
    import json
    import zipfile
    from io import BytesIO

    maps = get_collection("maps")
    query = {} if area_id is None else {"area_id": int(area_id)}
    cursor = maps.find(query, {"area_id": 1, "data": 1})
    docs = await cursor.to_list(length=None)

    if not docs:
        return None, None

    def _json_default(obj):
        if isinstance(obj, datetime):
            return obj.isoformat()
        if isinstance(obj, ObjectId):
            return str(obj)
        raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")

    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for doc in docs:
            aid = doc.get("area_id", "unknown")
            data = doc.get("data")
            if data is None:
                continue
            json_str = json.dumps(data, ensure_ascii=False, default=_json_default)
            zf.writestr(f"map_area_{aid}.json", json_str.encode("utf-8"))

    buf.seek(0)
    ts = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    suffix = f"_area_{area_id}" if area_id is not None else ""
    filename = f"map_export{suffix}_{ts}.zip"
    return buf.getvalue(), filename