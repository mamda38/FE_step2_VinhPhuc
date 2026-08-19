from fastapi import APIRouter, Request, HTTPException, Query, status
from app.services.task_service import get_tasks_from_db, get_task_details_by_total_duration_gt, get_task_details_by_order_id, analyze_start_target
from app.tasks.ingestion import enqueue_task_status
from shared.logging import get_logger

router = APIRouter()
logger = get_logger("camera_ai_app")

@router.post("/task-status", status_code=status.HTTP_202_ACCEPTED)
async def receive_task_status(request: Request):
    payload = await request.json()
    task = enqueue_task_status(payload)
    logger.info(f"Queued task-status task: {task.id}")
    return {"status": "queued", "task_id": task.id}


@router.get("/tasks")
async def get_tasks(
    page: int = 1,
    limit: int = 20,
    area_id: str | None = Query(None, description="Lọc theo area_id (để trống = tất cả)"),
    today_only: bool = Query(False, description="True = chỉ lấy task trong ngày hôm nay, không giới hạn số lượng"),
):
    try:
        return await get_tasks_from_db(page=page, limit=limit, area_id=area_id, today_only=today_only)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/task-details/by-order")
async def get_task_details_by_order(
    order_id: str = Query(..., description="Mã đơn cần tra cứu trong task_details"),
):
    """
    Lấy document duy nhất trong task_details theo order_id.
    Trả về đúng dữ liệu DB: order_id, Get_shelf, Transition, Shelf_lifting,
    Shelf_transport, Shelf_release, total_duration (hoặc Cancel).
    """
    try:
        doc = await get_task_details_by_order_id(order_id=order_id)
        if doc is None:
            raise HTTPException(status_code=404, detail=f"Không tìm thấy order_id: {order_id}")
        return {"success": True, "data": doc}
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("get_task_details_by_order error: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/task-details/long-duration")
async def get_task_details_long_duration(
    page: int = Query(1, ge=1, description="Trang"),
    limit: int = Query(50, ge=1, le=1000, description="Số bản ghi mỗi trang"),
    area_id: str | None = Query(None, description="Lọc theo area_id (để trống = tất cả khu vực)"),
):
    """
    Lấy danh sách task_details mới nhất, sắp xếp theo updated_at giảm dần.
    Trả về: order_id, Get_shelf, Transition, Shelf_lifting, Shelf_transport,
    Shelf_release, total_duration, (Cancel nếu có), area_id, group_id, route_id ...
    """
    try:
        result = await get_task_details_by_total_duration_gt(
            page=page,
            limit=limit,
            area_id=area_id,
        )
        return {"success": True, **result}
    except Exception as e:
        logger.exception("get_task_details_long_duration error: %s", e)
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/task-details/analyze-start-target")
async def analyze_start_target_endpoint(
    page: int = Query(1, ge=1, description="Trang"),
    limit: int = Query(50, ge=1, le=1000, description="Số bản ghi mỗi trang"),
    area_id: str | None = Query(None, description="Lọc theo area_id (để trống = tất cả khu vực)"),
):
    try:
        result = await analyze_start_target(page=page, limit=limit, area_id=area_id)
        return {"success": True, **result}
    except Exception as e:
        logger.exception("analyze_start_target error: %s", e)
        raise HTTPException(status_code=500, detail=str(e))