# Health Event API - Frontend Integration Guide

## 1. Cách hoạt động cơ bản

### 1.1. Camera

Camera chỉ được theo dõi health khi:

- Camera đang enable.
- Camera nằm trong một area có `enable = true`.

Camera phải mất kết nối liên tục đủ `30` giây mới phát event:

```text
CAMERA_DISCONNECTED
```

Trong đó `30` được cấu hình bởi:

```text
camera_disconnect_event_sec
```

```text
CONNECTED
    |
    | mất kết nối
    v
chờ đủ 30s
    |
    v
CAMERA_DISCONNECTED
    |
    | vẫn mất kết nối
    | -> không gửi lặp
    |
    | camera kết nối lại
    v
CAMERA_CONNECTED
```

Nếu camera chỉ mất kết nối ngắn hơn `30` giây rồi kết nối lại thì:

```text
Không gửi CAMERA_DISCONNECTED
Không gửi CAMERA_CONNECTED
```

`CAMERA_CONNECTED` chỉ được gửi sau khi camera đó đã có một lần `CAMERA_DISCONNECTED`.

> Lưu ý: nếu camera/area bị disable sau khi đã phát sinh cảnh báo `CAMERA_DISCONNECTED`, backend vẫn có thể gửi `CAMERA_CONNECTED` khi camera hồi phục để frontend đóng notification đang active. Việc disable chỉ ngăn tạo cảnh báo disconnect mới.

---

### 1.2. Client

Client hoạt động tương tự camera.

Client phải mất kết nối liên tục đủ `30` giây mới phát:

```text
CLIENT_DISCONNECTED
```

Trong đó `30` được cấu hình bởi:

```text
client_disconnect_event_sec
```

Flow:

```text
CONNECTED / ACTIVE
        |
        | mất kết nối
        v
     chờ đủ 30s
        |
        v
CLIENT_DISCONNECTED
        |
        | vẫn mất
        | -> không gửi lặp
        |
        | client kết nối lại
        v
CLIENT_CONNECTED
```

`CLIENT_CONNECTED` chỉ được gửi sau một `CLIENT_DISCONNECTED` tương ứng.

---

## 2. Cơ chế chống gửi lặp

Một camera/client đang ở trạng thái mất kết nối chỉ phát `DISCONNECTED` đúng một lần.

Ví dụ camera `12`:

```text
10:00:00  Camera connected
10:00:10  Camera disconnect
10:00:40  Đủ ngưỡng 30s -> CAMERA_DISCONNECTED
10:01:00  Vẫn disconnect -> không gửi
10:02:00  Vẫn disconnect -> không gửi
10:03:00  Camera connect -> CAMERA_CONNECTED
10:05:00  Camera disconnect lần mới
10:05:30  Đủ ngưỡng 30s -> CAMERA_DISCONNECTED lần mới
```

Frontend nên xác định một notification đang active bằng:

```text
resource_type + resource_id
```

Ví dụ:

```text
camera:12
client:3
```

Khi nhận `*_DISCONNECTED`, frontend mở/duy trì notification.

Khi nhận `*_CONNECTED`, frontend đóng notification tương ứng.

Cơ chế trên chống tạo **event transition mới bị lặp** khi trạng thái không đổi. Tuy nhiên HTTP retry có thể gửi lại cùng một event nếu request trước đã tới frontend nhưng backend không nhận được response thành công. Cách frontend xử lý duplicate được mô tả ở mục 10.

---

## 3. Batch gửi event

Hiện tại worker chạy định kỳ mỗi `5s`.

Các transition event được gom lại và gửi trong một HTTP request.

Cấu trúc ngoài cùng:

```json
{
  "event_id": "health_alert_batch_1787020000123",
  "event_type": "health_alert_batch",
  "timestamp": 1787020000.123,
  "time": "26/08/18_10:06:40.123",
  "events": []
}
```

### Ý nghĩa

| Field | Type | Mô tả |
|---|---|---|
| `event_id` | string | ID của batch |
| `event_type` | string | Luôn là `health_alert_batch` |
| `timestamp` | number | Unix timestamp của thời điểm tạo batch |
| `time` | string | Thời gian dạng `yy/MM/dd_HH:mm:ss.fff` |
| `events` | array | Danh sách health event |

Format `time`:

```text
yy/MM/dd_HH:mm:ss.fff
```

Ví dụ:

```text
26/08/18_10:06:40.123
```

Timezone phía Health Service sử dụng UTC+7.

---

## 4. Các loại event frontend có thể nhận

Hiện tại có 4 loại:

```text
CAMERA_DISCONNECTED
CAMERA_CONNECTED
CLIENT_DISCONNECTED
CLIENT_CONNECTED
```

---

## 5. Ví dụ một batch có nhiều event

Frontend phải xử lý từng phần tử trong `events`, không giả định một HTTP request chỉ chứa một event.

```json
{
  "event_id": "health_alert_batch_1787020200000",
  "event_type": "health_alert_batch",
  "timestamp": 1787020200.0,
  "time": "26/08/18_10:10:00.000",
  "events": [
    {
      "event_id": "camera_12_disconnected_1787020198000",
      "type": "CAMERA_DISCONNECTED",
      "resource_type": "camera",
      "resource_id": 12,
      "status": "DISCONNECTED",
      "timestamp": 1787020198.0,
      "time": "26/08/18_10:09:58.000",
      "threshold_seconds": 30.0,
      "detected_at": 1787020198.0,
      "disconnected_since": 1787020168.0,
      "disconnected_time": "26/08/18_10:09:28.000",
      "disconnected_seconds": 30.0,
      "message": "Camera 12 disconnected",
      "details": {
        "cameraId": 12,
        "area_name": "AREA_01",
        "source_owner": 2,
        "running_on_client": 3,
        "last_seen_at": 1787020168.0,
        "reason": "timeout"
      }
    },
    {
      "event_id": "client_5_connected_1787020199000",
      "type": "CLIENT_CONNECTED",
      "resource_type": "client",
      "resource_id": 5,
      "status": "CONNECTED",
      "timestamp": 1787020199.0,
      "time": "26/08/18_10:09:59.000",
      "threshold_seconds": 30.0,
      "connected_at": 1787020199.0,
      "recovered_after_seconds": 85.0,
      "message": "Client 5 connected",
      "details": {
        "client_id": 5,
        "last_seen_at": 1787020199.0,
        "camera_ids": [],
        "last_camera_ids": [],
        "reason": "connected"
      }
    }
  ]
}
```

---

## 6. CAMERA_DISCONNECTED

Ví dụ:

```json
{
  "event_id": "camera_12_disconnected_1787020000123",
  "type": "CAMERA_DISCONNECTED",
  "resource_type": "camera",
  "resource_id": 12,
  "status": "DISCONNECTED",
  "timestamp": 1787020000.123,
  "time": "26/08/18_10:06:40.123",
  "threshold_seconds": 30.0,
  "detected_at": 1787020000.123,
  "disconnected_since": 1787019970.123,
  "disconnected_time": "26/08/18_10:06:10.123",
  "disconnected_seconds": 30.0,
  "message": "Camera 12 disconnected",
  "details": {
    "cameraId": 12,
    "area_name": "AREA_01",
    "source_owner": 2,
    "running_on_client": 3,
    "last_seen_at": 1787019970.123,
    "reason": "timeout"
  }
}
```

### Field quan trọng

| Field | Mô tả |
|---|---|
| `type` | `CAMERA_DISCONNECTED` |
| `resource_type` | `camera` |
| `resource_id` | Camera ID |
| `status` | `DISCONNECTED` |
| `threshold_seconds` | Ngưỡng 30s |
| `disconnected_since` | Timestamp bắt đầu episode mất kết nối |
| `disconnected_time` | Thời gian bắt đầu mất kết nối |
| `disconnected_seconds` | Số giây đã mất kết nối tại lúc tạo event |
| `details.area_name` | Area của camera |
| `details.source_owner` | Client owner/source của camera |
| `details.running_on_client` | Client đang xử lý camera |
| `details.last_seen_at` | Lần cuối camera được thấy |
| `details.reason` | Nguyên nhân xác định disconnect |

Frontend nên tạo/bật notification cho:

```text
camera:<resource_id>
```

---

## 7. CAMERA_CONNECTED

Event này dùng để frontend đóng notification camera đang mất kết nối.

Ví dụ:

```json
{
  "event_id": "camera_12_connected_1787020150456",
  "type": "CAMERA_CONNECTED",
  "resource_type": "camera",
  "resource_id": 12,
  "status": "CONNECTED",
  "timestamp": 1787020150.456,
  "time": "26/08/18_10:09:10.456",
  "threshold_seconds": 30.0,
  "connected_at": 1787020150.456,
  "recovered_after_seconds": 180.333,
  "message": "Camera 12 connected",
  "details": {
    "cameraId": 12,
    "area_name": "AREA_01",
    "source_owner": 2,
    "running_on_client": 3,
    "last_seen_at": 1787020150.000,
    "reason": "connected"
  }
}
```

Frontend xử lý:

```text
Tìm notification key camera:12
-> đóng / clear notification
```

`recovered_after_seconds` là thời gian tính từ lúc bắt đầu episode disconnect đến lúc camera kết nối lại.

---

## 8. CLIENT_DISCONNECTED

Ví dụ:

```json
{
  "event_id": "client_3_disconnected_1787020000123",
  "type": "CLIENT_DISCONNECTED",
  "resource_type": "client",
  "resource_id": 3,
  "status": "DISCONNECTED",
  "timestamp": 1787020000.123,
  "time": "26/08/18_10:06:40.123",
  "threshold_seconds": 30.0,
  "detected_at": 1787020000.123,
  "disconnected_since": 1787019970.123,
  "disconnected_time": "26/08/18_10:06:10.123",
  "disconnected_seconds": 30.0,
  "message": "Client 3 disconnected",
  "details": {
    "client_id": 3,
    "last_seen_at": 1787019970.123,
    "camera_ids": [10, 11, 12],
    "last_camera_ids": [10, 11, 12],
    "reason": "heartbeat_timeout"
  }
}
```

Frontend nên tạo/bật notification cho:

```text
client:<resource_id>
```

---

## 9. CLIENT_CONNECTED

Ví dụ:

```json
{
  "event_id": "client_3_connected_1787020150456",
  "type": "CLIENT_CONNECTED",
  "resource_type": "client",
  "resource_id": 3,
  "status": "CONNECTED",
  "timestamp": 1787020150.456,
  "time": "26/08/18_10:09:10.456",
  "threshold_seconds": 30.0,
  "connected_at": 1787020150.456,
  "recovered_after_seconds": 180.333,
  "message": "Client 3 connected",
  "details": {
    "client_id": 3,
    "last_seen_at": 1787020150.000,
    "camera_ids": [10, 11, 12],
    "last_camera_ids": [10, 11, 12],
    "reason": "connected"
  }
}
```

Frontend xử lý:

```text
Tìm notification key client:3
-> đóng / clear notification
```

---

## 10. Cơ chế retry khi frontend/API lỗi

Một event chỉ được coi là **đã gửi thành công** sau khi HTTP POST thành công.

Nếu POST thất bại:

```text
Không đánh dấu event là notified
Không xóa event pending
Giữ event để gửi lại
```

Retry hiện tại:

```text
Lần fail thứ 1 -> retry sau 5 giây
Lần fail thứ 2 -> retry sau 10 giây
Các lần tiếp theo -> retry sau 20 giây
```

Tức là:

```text
POST
 |
 +-- success
 |      -> đánh dấu event đã gửi
 |      -> xóa pending batch
 |
 +-- fail
        -> giữ nguyên pending
        -> 5s retry
             |
             +-- fail -> 10s retry
                            |
                            +-- fail -> 20s retry
                                         |
                                         +-- fail -> tiếp tục 20s
```

Trong thời gian backend chưa nhận được response POST thành công, backend không coi event đó là đã notify.

### Lưu ý về duplicate khi retry

Cơ chế gửi có tính chất **at-least-once**: trong trường hợp frontend đã nhận và xử lý request nhưng response bị timeout/mất trên đường về, backend vẫn coi lần gửi đó là thất bại và sẽ retry.

Vì vậy frontend nên deduplicate theo `event_id` của **từng phần tử trong `events`**:

```text
events[i].event_id
```

Không nên deduplicate theo `event_id` của batch, vì batch mới được dựng lại ở mỗi lần gửi/retry và có thể có `event_id` khác.

Nếu nhận lại một `events[i].event_id` đã xử lý trước đó, frontend có thể bỏ qua event duplicate đó.

> Lưu ý thêm: nếu trong lúc đang backoff có transition mới được thêm vào pending, backend có thể thử gửi lại toàn bộ pending batch sớm ở vòng notifier kế tiếp thay vì chờ hết khoảng backoff hiện tại.

---

## 11. Trường hợp disconnect chưa gửi được nhưng thiết bị đã connect lại

Ví dụ:

```text
CAMERA_DISCONNECTED
        |
        | POST lỗi
        v
event DISCONNECTED vẫn pending

Camera kết nối lại
        |
        v
CAMERA_CONNECTED được thêm vào pending
```

Backend giữ đúng thứ tự transition:

```text
1. CAMERA_DISCONNECTED
2. CAMERA_CONNECTED
```

Khi frontend/API hoạt động lại, batch có thể chứa cả hai event theo thứ tự thời gian.

Frontend phải xử lý tuần tự các event trong `events`.

Kết quả:

```text
CAMERA_DISCONNECTED -> mở notify
CAMERA_CONNECTED    -> đóng notify
```

Trạng thái cuối cùng trên frontend vẫn chính xác.

---


## 12. Tóm tắt

| Event | Ý nghĩa | Frontend |
|---|---|---|
| `CAMERA_DISCONNECTED` | Camera mất kết nối đủ 30 giây | Hiển thị cảnh báo |
| `CAMERA_CONNECTED` | Camera kết nối lại | Đóng cảnh báo camera |
| `CLIENT_DISCONNECTED` | Client mất kết nối đủ 30 giây | Hiển thị cảnh báo |
| `CLIENT_CONNECTED` | Client kết nối lại | Đóng cảnh báo client |

Các event:

- Được gom batch định kỳ 5 giây.
- Không gửi lặp khi trạng thái không đổi.
- Có trường `time` dạng `yy/MM/dd_HH:mm:ss.fff`.
- Chỉ đánh dấu đã gửi khi POST thành công.
- POST lỗi sẽ retry theo `5s -> 10s -> 20s`.
- Frontend nên deduplicate retry bằng `events[i].event_id`.
- Giữ thứ tự `DISCONNECTED -> CONNECTED` nếu cả hai cùng đang pending.