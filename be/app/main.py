"""
CameraAI Backend Application
Main FastAPI application with authentication
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from shared import setup_logger
# import asyncio  # Disabled: only used to preload the YOLO model.
from app.core.config import settings
from app.api import auth, users, permissions, websocket, node, roles, area, caller, notification, camera, task_status, monitor, route, agv_websocket, vhl_api
# from app.api import agv_dashboard  # Disabled: dashboard tasks require Celery/Redis.
from app.core.database import connect_to_mongo, close_mongo_connection
# from app.core.redis import connect_to_redis, close_redis_connection
from app.scheduler.agv_scheduler import start_scheduler as start_agv_scheduler, shutdown_scheduler as shutdown_agv_scheduler
from app.scheduler.clean_up_scheduler import start_scheduler as start_cleanup_scheduler, shutdown_scheduler as shutdown_cleanup_scheduler
from app.routers.parts_summary import router as parts_router
from app.routers.part_detail import router as part_detail_router
from app.routers.update_parts import router as update_router
from app.routers.sum_parts_replace import router as sum_parts_router
from app.routers.update_part_with_log import router as update_part_log_router
from app.routers.maintenance_check import router as maintenance_check_router
from app.routers.update_amr_name import router as update_amr_name_router
from app.routers.pdf import router as pdf_router
from app.health_alarm.router import router as health_alarm_router
from app.services.role_service import initialize_default_permissions, initialize_default_roles
from app.services.notification_service import notification_service
from app.services.heartbeat_service import websocket_heartbeat_service
from app.services.task_service import task_service
from app.services.websocket_service import manager as websocket_manager
from app.services.modbusTCP_service import modbus_device_manager
from app.services.VHL_service import vhl_service
# from app.services.realtime_event_bridge import realtime_event_bridge  # Requires Redis.
from app.services.nearest_manager import nearest_manager

logger = setup_logger("camera_ai_app", "INFO", "app")

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events"""
    # Startup
    logger.info("Starting CameraAI Backend...")
    await connect_to_mongo(settings.mongo_url, settings.mongo_db)
    # Redis is not used in this deployment.
    # await connect_to_redis()
    await nearest_manager.start()
    logger.info("Nearest manager started")
    # Redis realtime bridge is disabled with Redis.
    # await realtime_event_bridge.start()
    # logger.info("Realtime event bridge started")
    
    # Khởi tạo default permissions và roles (nếu chưa có)
    try:
        logger.info("Initializing default permissions...")
        await initialize_default_permissions()
        logger.info("Default permissions initialized")
        
        logger.info("Initializing default roles...")
        await initialize_default_roles()
        logger.info("Default roles initialized")
    except Exception as e:
        logger.error(f"Error initializing default permissions/roles: {e}")
    
    # Khởi động scheduler
    if settings.app_scheduler_enabled:
        start_agv_scheduler()
        start_cleanup_scheduler()
        logger.info("Schedulers started")
    else:
        logger.info("APScheduler disabled by APP_SCHEDULER_ENABLED")
    await notification_service.start()
    logger.info("Notification service started")
    await task_service.start()
    logger.info("Task service started")
    await websocket_heartbeat_service.start()
    logger.info("Heartbeat service started")
    await modbus_device_manager.start()
    logger.info("Modbus device manager started")
    await vhl_service.start()
    logger.info("VHL service started")

    # YOLO is not used in this deployment; do not load the ONNX model at startup.
    # try:
    #     from app.services import camera_service
    #     loop = asyncio.get_event_loop()
    #     await loop.run_in_executor(None, camera_service.get_yolo_model)
    #     logger.info("YOLO model loaded at startup")
    # except Exception as e:
    #     logger.error(f"Failed to preload YOLO model: {e}")
    yield
    
    # Shutdown - Thứ tự quan trọng: đóng connections trước, sau đó stop services
    logger.info("Shutting down CameraAI Backend...")
    
    # 1. Dừng heartbeat service trước (để tránh gửi heartbeat đến connections đang đóng)
    await websocket_heartbeat_service.stop()
    logger.info("Heartbeat service stopped")
    
    # 2. Đóng tất cả WebSocket connections
    await websocket_manager.disconnect_all()
    logger.info("All WebSocket connections closed")
    # await realtime_event_bridge.stop()
    # logger.info("Realtime event bridge stopped")
    
    # 3. Dừng các background services (notification và task service)
    await notification_service.stop()
    logger.info("Notification service stopped")
    await task_service.stop()
    logger.info("Task service stopped")

    await modbus_device_manager.stop()
    logger.info("Modbus device manager stopped")
    await nearest_manager.stop()
    logger.info("Nearest manager stopped")
    await vhl_service.stop()
    logger.info("VHL service stopped")
    
    # 4. Dừng scheduler (đợi jobs đang chạy hoàn thành với timeout)
    if settings.app_scheduler_enabled:
        shutdown_agv_scheduler()
        shutdown_cleanup_scheduler()
        logger.info("Schedulers stopped")
    
    # 5. Đóng database/cache connections cuối cùng
    # await close_redis_connection()
    # logger.info("Redis connection closed")
    await close_mongo_connection()
    logger.info("MongoDB connection closed")
    
    logger.info("CameraAI Backend shutdown completed")

# Create FastAPI app
app = FastAPI(
    title="Camera AI System",
    description="AI-powered camera management system with permission management",
    version="1.0.0",
    lifespan=lifespan
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API Routers
app.include_router(auth.router, prefix="/auth", tags=["Authentication"])
app.include_router(users.router, prefix="/users", tags=["User Management"])
app.include_router(permissions.router, prefix="/permissions", tags=["Permission Management"])
app.include_router(roles.router, prefix="/roles", tags=["Role Management"])
app.include_router(area.router, prefix="/areas", tags=["Area Management"])
app.include_router(route.router, prefix="/routes", tags=["Route Management"])
app.include_router(node.router, prefix="/nodes", tags=["Node Management"])
app.include_router(camera.router, prefix="/cameras", tags=["Camera Management"])
# Disabled because these endpoints dispatch Celery tasks through Redis.
# app.include_router(agv_dashboard.router, tags=["AGV Dashboard"])
app.include_router(websocket.router, tags=["WebSocket"])
app.include_router(agv_websocket.router, tags=["WebSocket"])
app.include_router(caller.router, prefix="/caller", tags=["Caller"])
app.include_router(notification.router, tags=["Notification"])
app.include_router(task_status.router, tags=["Task Status"])
# Add Maintenance API
app.include_router(parts_router, prefix="/api", tags=["Parts Summary"])
app.include_router(part_detail_router, prefix="/api", tags=["Part Detail"])
app.include_router(update_router, prefix="/api", tags=["Update Parts"])
app.include_router(sum_parts_router, prefix="/api", tags=["Sum Parts Replace"])
app.include_router(update_part_log_router, prefix="/api", tags=["Update Part With Log"])
app.include_router(maintenance_check_router, prefix="/api", tags=["Maintenance Check"])
app.include_router(update_amr_name_router, prefix="/api", tags=["Update AMR Name"])
#API monitor


app.include_router(pdf_router, tags=["PDF"])
app.include_router(notification.router, tags=["Notification"])
app.include_router(task_status.router, tags=["Task Status"])
app.include_router(monitor.router, prefix="/monitor", tags=["Monitor Management"])
app.include_router(vhl_api.router, prefix="/vhl", tags=["VHL API"])
app.include_router(health_alarm_router)


@app.get("/")
async def root():
    return {"message": "Camera AI System API", "version": "1.0.0"}

@app.get("/health")
async def health_check():
    return {"status": "healthy"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "main:app",
        host=settings.app_host,
        port=settings.app_port,
        reload=settings.app_debug
    )
