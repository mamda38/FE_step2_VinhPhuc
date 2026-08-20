# Health Event Alarm

Module độc lập nhận health event, lưu lịch sử MongoDB và điều khiển đèn/còi
qua HTTP cho bốn area.

## API

- `POST /health-events/batch`
- `GET /health-events/history`
- `GET /health-events/history/{id}`
- `GET /health-events/active`
- `GET /health-events/status`
- `WS /health-events/ws`

Endpoint nhận batch không yêu cầu xác thực. Event được chống trùng bằng
`events[i].event_id`.

## Cấu hình camera-area

Điền camera ID dạng số nguyên vào `config/camera_area_mapping.json`:

```json
{
  "AREA_01": [10, 11, 12],
  "AREA_02": [],
  "AREA_03": [],
  "AREA_04": []
}
```

Một camera chỉ được xuất hiện trong một area. Thay đổi cấu hình cần khởi động
lại backend.

## Cấu hình HTTP alarm output

Các bộ đèn/còi được khai báo trong `config/alarm_outputs.json`:

```json
{
  "AREA_01": {
    "enabled": true,
    "base_url": "http://192.168.1.72",
    "on_path": "/AllOn",
    "off_path": "/AllOff",
    "timeout_seconds": 3
  }
}
```

Ba area chưa có thiết bị phải giữ `enabled: false`. Khi có IP mới, điền
`base_url` tương ứng rồi mới bật area đó.

## Biến môi trường tùy chọn

```text
HEALTH_ALARM_DURATION_SECONDS=30
HEALTH_ALARM_HISTORY_RETENTION_DAYS=90
HEALTH_ALARM_ON_RETRY_INITIAL_SECONDS=1
HEALTH_ALARM_ON_RETRY_MAX_SECONDS=5
HEALTH_ALARM_OFF_RETRY_SECONDS=5
HEALTH_ALARM_CAMERA_MAPPING_PATH=<path>
HEALTH_ALARM_OUTPUT_CONFIG_PATH=<path>
```

Khi khởi động và dừng bình thường, module gửi HTTP OFF đến mọi output đã
enable. Sau restart, cảnh báo logic được đọc từ MongoDB nhưng đèn/còi cũ không
được bật lại.

Module dùng bộ đếm thời gian trong memory và được thiết kế cho một Uvicorn
worker. Không chạy nhiều worker nếu chưa bổ sung distributed lock theo area.

## Chạy test

Từ thư mục `be`:

```powershell
.\.venv\Scripts\python.exe -m pytest test\health_alarm -q
```
