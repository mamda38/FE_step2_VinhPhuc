"""
Debug script: kiểm tra Celery result backend và UUID mismatch.

Cách dùng:
  1. Lấy 1 UUID từ worker log đã "succeeded"
  2. cd be
  3. python debug_celery.py <UUID>
"""

import sys
import asyncio
import os

# 1. Inject path TRƯỚC
BE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BE_DIR not in sys.path:
    sys.path.insert(0, BE_DIR)

# Load .env
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# 2. SAU ĐÓ mới import app.*
from app.core.celery_app import celery_app
from app.core.config import settings

def check_result_backend_url():
    print("=" * 60)
    print("[1] CELERY CONFIG")
    print(f"  broker   : {celery_app.conf.broker_url}")
    print(f"  backend  : {celery_app.conf.result_backend}")
    print(f"  settings.redis_url          : {settings.redis_url}")
    print(f"  settings.celery_broker_url  : {settings.celery_broker_url}")
    print(f"  settings.celery_result_backend: {settings.celery_result_backend}")


def check_uuid(uuid: str):
    print("=" * 60)
    print(f"[2] KIỂM TRA UUID: {uuid}")
    result = celery_app.AsyncResult(uuid)
    print(f"  status : {result.status}")
    print(f"  ready  : {result.ready()}")
    if result.ready():
        try:
            value = result.get(timeout=5)
            print(f"  result : {str(value)[:300]}")
        except Exception as e:
            print(f"  get() raised: {type(e).__name__}: {e}")


def dispatch_test_task_and_poll():
    """Dispatch 1 task thật, poll bằng get_running_loop(), in kết quả."""
    from app.tasks.dashboard import get_task_dashboard_task

    print("=" * 60)
    print("[3] DISPATCH 1 TASK TEST (area_id='1')")

    task_obj = get_task_dashboard_task.apply_async(
        args=["1"], queue=settings.celery_dashboard_queue
    )
    print(f"  dispatched UUID : {task_obj.id}")

    async def poll():
        loop = asyncio.get_running_loop()
        start = loop.time()
        for i in range(120):  # poll tối đa 60s
            ready = await loop.run_in_executor(None, task_obj.ready)
            elapsed = round(loop.time() - start, 1)
            print(f"  [{elapsed}s] ready={ready}  status={task_obj.status}")
            if ready:
                try:
                    val = await loop.run_in_executor(None, task_obj.get)
                    print(f"  RESULT (truncated): {str(val)[:300]}")
                except Exception as e:
                    print(f"  task.get() raised: {type(e).__name__}: {e}")
                return
            await asyncio.sleep(0.5)
        print("  TIMEOUT: task không ready sau 60s")

    asyncio.run(poll())


if __name__ == "__main__":
    check_result_backend_url()

    if len(sys.argv) > 1:
        check_uuid(sys.argv[1])
    else:
        print("\n[!] Không có UUID truyền vào → bỏ qua bước 2")
        print("    Dùng: python debug_celery.py <UUID_từ_worker_log>\n")

    dispatch_test_task_and_poll()