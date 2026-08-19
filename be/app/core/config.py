from pydantic_settings import BaseSettings
from dotenv import load_dotenv

load_dotenv()

class Settings(BaseSettings):
    # Database
    mongo_url: str = "mongodb+srv://CamAI_DB:Xinhzai1102%40%40@cluster0.1xazymq.mongodb.net/"
    # mongo_url: str = "mongodb://localhost:27017"
    mongo_db: str = "CamAI_Honda"
    
    # JWT
    jwt_secret: str = "your-secret-key"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    
    # Password
    hashing_algorithm: str = "bcrypt"
    hashing_rounds: int = 12
    
    # CORS
    cors_origins: str = "http://localhost:5175"
    
    # Environment
    app_env: str = "development"
    app_debug: bool = True
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    
    # Logging
    log_level: str = "INFO"

    #RCS
    ics_host: str = "192.168.50.39"

    # Redis cache
    redis_enabled: bool = True
    redis_url: str = "redis://localhost:6379/0"

    # Celery
    celery_broker_url: str | None = None
    celery_result_backend: str | None = None
    celery_ingestion_queue: str = "ingestion"
    celery_analytics_queue: str = "analytics"
    celery_io_queue: str = "io"
    celery_dashboard_queue: str = "dashboard"
    celery_task_default_retry_delay: int = 5
    celery_task_max_retries: int = 3
    celery_result_expires: int = 3600

    # Runtime switches
    app_scheduler_enabled: bool = True
    realtime_events_channel: str = "realtime:events"
    
    class Config:
        env_file = ".env"
        case_sensitive = False
        extra = "ignore"

settings = Settings()
