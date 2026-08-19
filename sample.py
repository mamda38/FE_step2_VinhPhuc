async def _run_dashboard_task(task_obj):
    """Poll kết quả Celery qua asyncio.sleep thay vì pub/sub.

    result.get() dùng Redis pub/sub nội bộ — khi nhiều request đồng thời chia sẻ
    connection pool sẽ gây InvalidResponse. Cách này kiểm tra task.ready() rồi
    mới gọi .get() (lúc đó kết quả đã có sẵn, không cần pub/sub).
    """
    loop = asyncio.get_event_loop()
    start = loop.time()
    while True:
        ready = await loop.run_in_executor(None, task_obj.ready)
        # logger.info(">>> POLL: task=%s ready=%s", task_obj.id, ready)
        if ready:
            logger.info(f"Can return")
            return await loop.run_in_executor(None, task_obj.get)
        # if loop.time() - start > _DASHBOARD_TASK_TIMEOUT:
        #     task_obj.revoke()
        #     raise TimeoutError(f"Dashboard task timed out after {_DASHBOARD_TASK_TIMEOUT}s")
        await asyncio.sleep(_DASHBOARD_POLL_INTERVAL)


def _dispatch(task_fn, *args, **kwargs):
    key = f"dashboard:pending:{task_fn.name}:{hashlib.md5(json.dumps(args, default=str).encode()).hexdigest()}"

    cached_id = _redis_dedup.get(key)
    if cached_id:
        task_obj = celery_app.AsyncResult(cached_id)
        if not task_obj.ready():
            return task_obj  # Tái sử dụng task đang chờ

    task_obj = task_fn.apply_async(args=list(args), kwargs=kwargs, queue=settings.celery_dashboard_queue)
    _redis_dedup.setex(key, _DISPATCH_DEDUP_TTL, task_obj.id)
    return task_obj


@router.post("/robot-data", status_code=status.HTTP_202_ACCEPTED)
async def receive_robot_data(request: Request):
    """
    Nhận dữ liệu từ robot và đưa vào Celery worker để xử lý nền.
    """
    payload = await request.json()
    task = enqueue_robot_data(payload)
    logger.info(f"Queued robot-data task: {task.id}")
    return {"status": "queued", "task_id": task.id}


@router.get("/task-dashboard")
async def get_task_dashboard_endpoint(
    area_id: Optional[str] = Query(None, description="ID khu vực (area_id). Mặc định '0' = tổng tất cả"),
):
    # logger.info(">>> ENDPOINT HIT, area_id=%s", area_id) 
    task = _dispatch(get_task_dashboard_task, area_id or "0")
    # logger.info(">>> TASK DISPATCHED, task.id=%s", task.id) 
    result = await _run_dashboard_task(task)
    # logger.info(f"-------- Debug: {result} ----------")
    if result["status"] == "error":
        raise HTTPException(status_code=500, detail=result["message"])
    return result