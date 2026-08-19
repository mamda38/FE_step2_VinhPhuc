import asyncio
import hashlib
import json
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request, status

from app.core.cache import cache_get, cache_set, make_cache_key
from app.core.celery_app import celery_app
from app.core.config import settings
from app.core.redis import get_redis
from app.tasks.dashboard import (
    get_all_robots_payload_data_task,
    get_area_efficiency_by_8d_task,
    get_data_by_time_task,
    get_robot_data_by_task_task,
    get_success_task_by_hour_task,
    get_system_efficiency_hourly_8h_task,
    get_system_payload_efficiency_hourly_8h_task,
    get_system_speed_and_payload_daily_7d_task,
    get_task_dashboard_task,
    get_task_details_stats_task,
    get_task_duration_distribution_task,
)
from app.tasks.ingestion import enqueue_robot_data
from shared.logging import get_logger

logger = get_logger("camera_ai_app")

router = APIRouter()

_DASHBOARD_POLL_INTERVAL = 0.3
_DEDUP_TTL = 55          # giây — dedup task đang chạy (ngắn hơn task timeout)
_RESULT_TTL = 30         # giây — cache kết quả realtime
_REFRESH_THRESHOLD = 8   # giây — khi TTL còn < 8s thì kick background refresh
_DEDUP_NAMESPACE = "dashboard:pending"
_RESULT_NAMESPACE = "dashboard:result"


async def _poll_task(task_obj) -> any:
    """Poll Celery task qua asyncio.sleep thay vì pub/sub.

    Tránh dùng result.get() trực tiếp vì nó dùng Redis pub/sub nội bộ —
    khi nhiều request đồng thời chia sẻ connection pool sẽ gây InvalidResponse.
    """
    loop = asyncio.get_event_loop()
    while True:
        ready = await loop.run_in_executor(None, task_obj.ready)
        if ready:
            return await loop.run_in_executor(None, task_obj.get)
        await asyncio.sleep(_DASHBOARD_POLL_INTERVAL)


async def _refresh_in_background(task_fn, args, kwargs, pending_key, result_key):
    """Fire Celery task trong nền và ghi đè result cache khi xong.

    Được gọi khi TTL của result_key sắp hết — tránh user phải đợi ở lần request tiếp theo.
    Kiểm tra pending_key trước để không tạo task trùng khi nhiều request cùng kick refresh.
    """
    try:
        cached_id = await cache_get(pending_key)
        if cached_id and not celery_app.AsyncResult(cached_id).ready():
            return  # Đã có task refresh đang chạy

        task_obj = task_fn.apply_async(
            args=list(args), kwargs=kwargs, queue=settings.celery_dashboard_queue
        )
        await cache_set(pending_key, task_obj.id, _DEDUP_TTL)
        result = await _poll_task(task_obj)
        if isinstance(result, dict) and result.get("status") != "error":
            await cache_set(result_key, result, _RESULT_TTL)
    except Exception as e:
        logger.warning("Background refresh failed for %s: %s", task_fn.name, e)


async def _dispatch(task_fn, *args, **kwargs) -> dict:
    """Hai tầng cache với Stale-While-Revalidate cho dữ liệu realtime.

    Tầng 1 — result cache (dashboard:result:...):
        Trả ngay kết quả đã tính. Khi TTL còn < _REFRESH_THRESHOLD giây,
        kick background refresh để data luôn sẵn sàng cho request tiếp theo.

    Tầng 2 — dedup cache (dashboard:pending:...):
        Nhiều request đồng thời cùng tham số dùng chung 1 Celery task,
        tránh tạo task trùng lặp.

    Key bao gồm first_arg (thường là area_id) để dễ đọc và phân biệt theo khu vực.
    """
    first_arg = str(args[0]) if args else "global"
    args_hash = hashlib.md5(json.dumps(args, default=str).encode()).hexdigest()
    result_key = make_cache_key(_RESULT_NAMESPACE, task_fn.name, first_arg, args_hash)
    pending_key = make_cache_key(_DEDUP_NAMESPACE, task_fn.name, first_arg, args_hash)

    # Tầng 1: trả ngay nếu đã có kết quả cache
    cached_result = await cache_get(result_key)
    if cached_result is not None:
        redis = get_redis()
        if redis is not None:
            ttl = await redis.ttl(result_key)
            if ttl < _REFRESH_THRESHOLD:
                asyncio.ensure_future(
                    _refresh_in_background(task_fn, args, kwargs, pending_key, result_key)
                )
        return cached_result

    # Tầng 2: tái sử dụng task đang chờ (dedup đồng thời)
    task_obj = None
    cached_id = await cache_get(pending_key)
    if cached_id:
        candidate = celery_app.AsyncResult(cached_id)
        if not candidate.ready():
            task_obj = candidate

    # Fire task mới nếu không có task hợp lệ nào đang chạy
    if task_obj is None:
        task_obj = task_fn.apply_async(
            args=list(args), kwargs=kwargs, queue=settings.celery_dashboard_queue
        )
        await cache_set(pending_key, task_obj.id, _DEDUP_TTL)

    # Chờ kết quả từ Celery worker
    result = await _poll_task(task_obj)

    # Lưu kết quả thành công vào cache để trả ngay cho các request sau
    if isinstance(result, dict) and result.get("status") != "error":
        await cache_set(result_key, result, _RESULT_TTL)

    return result


@router.post("/robot-data", status_code=status.HTTP_202_ACCEPTED)
async def receive_robot_data(request: Request):
    """Nhận dữ liệu từ robot và đưa vào Celery worker để xử lý nền."""
    payload = await request.json()
    task = enqueue_robot_data(payload)
    logger.info(f"Queued robot-data task: {task.id}")
    return {"status": "queued", "task_id": task.id}


@router.get("/task-dashboard")
async def get_task_dashboard_endpoint(
    area_id: Optional[str] = Query(None, description="ID khu vực (area_id). Mặc định '0' = tổng tất cả"),
):
    result = await _dispatch(get_task_dashboard_task, area_id or "0")
    if result["status"] == "error":
        raise HTTPException(status_code=500, detail=result["message"])
    return result


@router.get("/robot-data-by-task")
async def get_robot_data_by_task_endpoint(
    order_id: str = Query(..., description="ID order (order_id)"),
):
    try:
        result = await _dispatch(get_robot_data_by_task_task, order_id)
        if isinstance(result, dict) and result.get("status") == "error":
            raise HTTPException(status_code=500, detail=result.get("message", "Unknown error"))
        return {"status": "success", "result": result}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/success-task-by-hour")
async def get_success_task_by_hour_endpoint(
    area_id: Optional[str] = Query(None, description="ID khu vực (area_id) tùy chọn"),
    group_id: Optional[str] = Query(None, description="Lọc theo group (MS=2, PA=4). Có thể dùng cùng area_id"),
):
    return await _dispatch(get_success_task_by_hour_task, area_id, group_id)


@router.get("/efficiency-hour")
async def get_efficency_by_hour_endpoint(
    area_id: Optional[str] = Query(None, description="ID khu vực (area_id) tùy chọn"),
    group_id: Optional[str] = Query(None, description="ID nhóm (group_id) tùy chọn"),
):
    return await _dispatch(get_system_efficiency_hourly_8h_task, area_id, group_id)


@router.get("/efficiency-payload-hour")
async def get_efficency_payload_by_hour_endpoint(
    area_id: Optional[str] = Query(None, description="ID khu vực (area_id) tùy chọn"),
    group_id: Optional[str] = Query(None, description="ID nhóm (group_id) tùy chọn"),
):
    return await _dispatch(get_system_payload_efficiency_hourly_8h_task, area_id, group_id)


@router.get("/robot-speed")
async def get_robot_speed_7days(
    area_id: Optional[str] = Query(None, description="ID khu vực (area_id) tùy chọn"),
    group_id: Optional[str] = Query(None, description="ID nhóm (group_id) tùy chọn"),
):
    return await _dispatch(get_system_speed_and_payload_daily_7d_task, area_id, group_id)


@router.get("/work-status")
async def get_work_status(
    time_filter: str = Query(..., description="Time filter: 'd', 'w', 'm'"),
    device_code: str = Query(None, description="Filter by device code(s) (optional). Có thể truyền nhiều mã, ngăn cách bởi dấu phẩy: AGV_01,AGV_02"),
):
    """
    Get AGV work status statistics (InTask vs Idle).

    Args:
        time_filter: Time range filter ("d"=7 days, "w"=7 weeks, "m"=7 months)
        device_code: Optional specific device code(s)

    Returns:
        dict: Time series data with work status statistics by day/week/month
    """
    try:
        result = await _dispatch(get_data_by_time_task, time_filter, device_code)
        if result["status"] == "error":
            raise HTTPException(status_code=500, detail=result["message"])
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.get("/all-robots-payload-statistics")
async def get_all_robots_payload_statistics(
    area_id: Optional[str] = Query(None, description="Lọc theo area_id (optional)"),
    start_date: Optional[str] = Query(None, description="Start date: 'YYYY-MM-DD'. Không truyền thì lấy ngày mới nhất có trong DB"),
    end_date: Optional[str] = Query(None, description="End date: 'YYYY-MM-DD'. Không truyền thì lấy ngày mới nhất có trong DB"),
    device_code: Optional[str] = Query(None, description="Filter by device code(s) (optional). Có thể truyền nhiều mã, ngăn cách bởi dấu phẩy"),
):
    """Thống kê Loaded, No load, InTask, Idle cho tất cả robot (1 API chung, từ agv_hourly_work_duration)."""
    try:
        result = await _dispatch(get_all_robots_payload_data_task, area_id, start_date, end_date, device_code)
        if result["status"] == "error":
            raise HTTPException(status_code=500, detail=result["message"])
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.get("/task-details-statistics")
async def get_task_details_statistics(
    area_id: Optional[str] = Query(None, description="Lọc theo area_id (optional)"),
    start_date: Optional[str] = Query(None, description="Ngày bắt đầu YYYY-MM-DD. Không truyền → mặc định ngày hôm qua"),
    end_date: Optional[str] = Query(None, description="Ngày kết thúc YYYY-MM-DD. Không truyền → mặc định ngày hôm qua"),
    device_code: Optional[str] = Query(None, description="Lọc theo device_num, nhiều mã phân cách bởi dấu phẩy (optional)"),
):
    """
    Thống kê task_details theo từng robot (device_num).
    Mặc định trả về dữ liệu ngày hôm qua khi không truyền ngày.
    Mỗi robot trả về: total_tasks, cancel_count, total_duration,
    avg_total_duration, avg/sum của từng phase (Get_shelf, Transition,
    Shelf_lifting, Shelf_transport, Shelf_release).
    """
    try:
        result = await _dispatch(get_task_details_stats_task, area_id, start_date, end_date, device_code)
        if result["status"] == "error":
            raise HTTPException(status_code=500, detail=result["message"])
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.get("/task-duration-distribution")
async def get_task_duration_distribution_endpoint(
    area_id: Optional[str] = Query(None, description="Lọc theo area_id (optional)"),
    start_date: Optional[str] = Query(None, description="Ngày bắt đầu YYYY-MM-DD. Không truyền → mặc định ngày hôm qua"),
    end_date: Optional[str] = Query(None, description="Ngày kết thúc YYYY-MM-DD. Không truyền → mặc định ngày hôm qua"),
    device_code: Optional[str] = Query(None, description="Lọc theo device_num, nhiều mã phân cách bởi dấu phẩy (optional)"),
):
    """Phân bổ số lệnh theo khoảng thời gian: <2p, 2-3p, 3-4p, 4-5p, >5p.
    Mặc định trả về dữ liệu ngày hôm qua khi không truyền ngày.
    """
    try:
        result = await _dispatch(get_task_duration_distribution_task, area_id, start_date, end_date, device_code)
        if result["status"] == "error":
            raise HTTPException(status_code=500, detail=result["message"])
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.get("/area-efficiency-8d")
async def get_area_efficiency_8d_endpoint(
    area_id: str = Query(..., description="ID khu vực (area_id) để lấy hiệu suất 8 ngày"),
    group_id: str = Query(None, description="ID nhóm (group_id) tùy chọn để lọc theo nhóm"),
):
    result = await _dispatch(get_area_efficiency_by_8d_task, area_id, group_id)
    if result["status"] == "error":
        raise HTTPException(status_code=500, detail=result["message"])
    return result
