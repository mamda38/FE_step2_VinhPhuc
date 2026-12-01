# Health Event → HTTP Alarm Flow

## 1. Mục tiêu

Tài liệu này mô tả luồng xử lý cảnh báo đèn/còi HTTP cho 5 area dựa trên health event của camera và client.

- Mỗi camera có một area cố định trong file cấu hình `camera_id → area`.
- Mỗi area tương ứng với một bộ đèn/còi có HTTP controller riêng.
- Client không có area cố định. Area bị ảnh hưởng được suy ra từ các camera mà client quản lý ngay trước khi mất kết nối.
- Trạng thái cảnh báo logic được giữ đến khi nhận event `CONNECTED` tương ứng.
- Đèn và còi của một area luôn đi cùng nhau, bật theo chu kỳ 30 giây rồi tự tắt; chúng không phải là bản sao trực tiếp của trạng thái cảnh báo logic.
- Nếu area nhận thêm một event disconnect hợp lệ trong lúc đang bật, thời hạn tắt được đặt lại thành 30 giây kể từ event mới.
- Lịch sử cảnh báo, trạng thái active và dữ liệu chống duplicate được lưu bền vững trong MongoDB.

## 2. Luồng nhận event và lưu MongoDB

```mermaid
flowchart TD
    A[Nhận health_alert_batch] --> B{Batch hợp lệ?}
    B -- Không --> B1[Ghi log lỗi và trả response lỗi]
    B -- Có --> C[Xử lý tuần tự từng event trong events]

    C --> D{event_id đã có trong MongoDB?}
    D -- Có --> D1[Bỏ qua event duplicate]
    D -- Không --> E{Loại event}

    E -- CAMERA_DISCONNECTED --> F[Tra camera_id trong file camera-area]
    F --> G{Tìm thấy area?}
    G -- Không --> G1[Ghi log ERROR, không bật area]
    G -- Có --> H[Tạo alarm episode camera:ID trong MongoDB]
    H --> H1[Lưu area và trạng thái ACTIVE]
    H1 --> H2[Đưa yêu cầu cảnh báo area vào worker output]

    E -- CAMERA_CONNECTED --> I[Tìm cảnh báo active camera:ID]
    I --> J[Cập nhật episode thành RESOLVED và lưu resolved_at]

    E -- CLIENT_DISCONNECTED --> K[Lấy last_camera_ids]
    K --> L{Danh sách có dữ liệu?}
    L -- Không --> M[Dùng camera_ids]
    L -- Có --> N[Ánh xạ camera IDs sang tập area]
    M --> N
    N --> O{Tìm được ít nhất một area?}
    O -- Không --> O1[Ghi log ERROR, không bật area]
    O -- Có --> P[Tạo alarm episode client:ID trong MongoDB]
    P --> Q[Lưu snapshot area và trạng thái ACTIVE]
    Q --> Q1[Đưa yêu cầu cảnh báo các area vào worker output]

    E -- CLIENT_CONNECTED --> R[Đọc snapshot area của client:ID]
    R --> S[Cập nhật episode thành RESOLVED và lưu resolved_at]

    H2 --> U[Lưu event_id đã xử lý trong MongoDB]
    J --> U
    Q1 --> U
    S --> U
    G1 --> U
    O1 --> U
    D1 --> V{Còn event trong batch?}
    U --> V
    V -- Có --> C
    V -- Không --> W[Commit dữ liệu MongoDB]
    W --> X[Trả HTTP success]
```

Việc ghi MongoDB và deduplicate thuộc luồng nhận health event. Việc gửi HTTP đến bộ đèn/còi được tách sang worker nội bộ để lỗi thiết bị không làm Health Service gửi lại cùng một event.

## 3. Luồng điều khiển đèn/còi 30 giây

Đèn và còi của mỗi area dùng chung một trạng thái output. Chúng luôn được bật hoặc tắt cùng nhau.

```mermaid
flowchart TD
    A[Nhận yêu cầu cảnh báo area] --> B{Yêu cầu đến từ event duplicate?}
    B -- Có --> B1[Bỏ qua, không reset thời gian]
    B -- Không --> C[Đặt alarm_until = now + 30 giây]
    C --> D{Đèn/còi đang ON?}
    D -- Không --> E[Gửi HTTP POST /AllOn]
    D -- Có --> F[Giữ ON và cập nhật alarm_until]
    E --> G[Theo dõi deadline]
    F --> G
    G --> H{Đã tới alarm_until?}
    H -- Chưa --> G
    H -- Rồi --> I[Gửi HTTP POST /AllOff]
    I --> J[Lưu output_state = OFF]
```

Ví dụ: `DCC` còn 10 giây thì nhận thêm một disconnect hợp lệ. Hệ thống giữ đèn/còi ON và đặt lại thời hạn tắt thành 30 giây kể từ event mới.

Event `CONNECTED` cập nhật trạng thái logic và lịch sử trong MongoDB, nhưng không kéo dài chu kỳ đèn/còi. Đèn/còi tự tắt khi tới `alarm_until`.

## 4. Xử lý client và snapshot area

Khi client mất kết nối, camera có thể được phân tải lại cho các client còn sống. Vì vậy, area của cảnh báo client phải được chụp và lưu tại thời điểm nhận `CLIENT_DISCONNECTED`.

```mermaid
sequenceDiagram
    participant HS as Health Service
    participant AC as Alarm Controller
    participant MAP as Camera-Area Config
    participant OUT as HTTP Alarm Outputs

    HS->>AC: CLIENT_DISCONNECTED client:3, last_camera_ids=[10,11,22]
    AC->>MAP: Tra area của camera 10, 11, 12
    MAP-->>AC: DCC, DCC, MS2-2
    AC->>AC: Lưu MongoDB snapshot client:3=[DCC, MS2-2]
    AC->>OUT: POST /AllOn cho DCC và MS2-2

    Note over AC: Camera có thể được phân tải lại trong thời gian client lỗi

    HS->>AC: CLIENT_CONNECTED client:3
    AC->>AC: Đọc snapshot client:3 từ MongoDB
    AC->>AC: Cập nhật episode thành RESOLVED
    Note over OUT: Đèn/còi vẫn tự tắt theo deadline 30 giây
```

Không dùng danh sách camera trong `CLIENT_CONNECTED` để quyết định area cần clear, vì danh sách đó có thể đã thay đổi sau failover.

## 5. Dữ liệu lưu trong MongoDB

### 5.1. Collection `health_alarm_history`

Mỗi document biểu diễn một episode từ disconnect đến connected. Collection này đồng thời phục vụ truy vấn lịch sử trên giao diện và phục hồi trạng thái active sau khi backend restart.

```json
{
  "_id": "...",
  "resource_key": "client:3",
  "resource_type": "client",
  "resource_id": 3,
  "areas": ["DCC", "MS2-2"],
  "status": "ACTIVE",
  "disconnect_event_id": "client_3_disconnected_1787020000123",
  "connect_event_id": null,
  "started_at": 1787020000.123,
  "resolved_at": null,
  "duration_seconds": null,
  "message": "Client 3 disconnected",
  "disconnect_details": {
    "last_camera_ids": [10, 11, 12],
    "reason": "heartbeat_timeout"
  },
  "connect_details": null,
  "created_at": "MongoDB UTC datetime",
  "updated_at": "MongoDB UTC datetime"
}
```

Khi nhận event connected tương ứng:

```text
status           = RESOLVED
connect_event_id = event_id của CONNECTED
resolved_at      = thời điểm connected
duration_seconds = resolved_at - started_at
connect_details  = details của event CONNECTED
```

Lịch sử không bị xóa khi cảnh báo được giải quyết. Giao diện có thể lọc theo thời gian, area, loại resource và trạng thái.

### 5.2. Collection `health_event_receipts`

Lưu từng `events[i].event_id` đã xử lý để chống duplicate sau khi backend restart.

```json
{
  "event_id": "camera_12_disconnected_1787020000123",
  "event_type": "CAMERA_DISCONNECTED",
  "resource_key": "camera:12",
  "processed_at": "MongoDB UTC datetime"
}
```

Tạo unique index cho `event_id`. Thời gian lưu receipt có thể cấu hình sau; không được ngắn hơn cửa sổ retry tối đa dự kiến.

## 6. Quy tắc xử lý event

| Event | Hành động |
|---|---|
| `CAMERA_DISCONNECTED` | Tra area cố định, tạo history `ACTIVE` và kích hoạt HTTP output 30 giây |
| `CAMERA_CONNECTED` | Cập nhật history camera thành `RESOLVED` |
| `CLIENT_DISCONNECTED` | Ánh xạ camera sang area, lưu snapshot và kích hoạt HTTP output 30 giây cho từng area |
| `CLIENT_CONNECTED` | Dùng snapshot đã lưu và cập nhật history client thành `RESOLVED` |

Các event trong batch phải được xử lý đúng thứ tự. Ví dụ, batch chứa `DISCONNECTED → CONNECTED` phải tạo rồi xóa cảnh báo, để trạng thái cuối cùng là connected.

## 7. Chống duplicate và gửi HTTP output

- Deduplicate bằng `events[i].event_id`, không dùng `event_id` của batch.
- Tạo unique index MongoDB cho `health_event_receipts.event_id`.
- Event duplicate không tạo history mới và không reset bộ đếm 30 giây.
- Chỉ event disconnect hợp lệ, chưa xử lý mới được reset `alarm_until` của area.
- Nếu HTTP request thất bại, giữ nguyên lịch sử trong MongoDB và retry lệnh output; không làm mất event health.
- Nếu lệnh ON vẫn chưa gửi thành công khi đã quá `alarm_until`, bỏ lệnh ON quá hạn và bảo đảm output được đưa về OFF.
- Một HTTP controller mất kết nối phải được ghi log/monitor riêng, tránh nhầm với trạng thái camera hoặc client.

## 8. Phục hồi sau khi backend restart

```mermaid
flowchart TD
    A[Backend khởi động] --> B[Kết nối MongoDB]
    B --> C[Đọc các history có status ACTIVE]
    C --> D[Khôi phục resource và snapshot area logic]
    D --> E[Gửi HTTP POST /AllOff cho output đã enable]
    E --> F[Đặt output_state của 5 area = OFF]
    F --> G[Không phát lại cảnh báo cũ]
    G --> H[Chờ health event mới]
```

Trạng thái logic và lịch sử được phục hồi từ MongoDB, nhưng thời gian đèn/còi còn lại không được tiếp tục sau restart. Backend chủ động tắt các output đã enable và chỉ event disconnect mới mới tạo chu kỳ cảnh báo tiếp theo.

## 9. API lịch sử cho giao diện

API lịch sử nên hỗ trợ phân trang và các bộ lọc:

- Khoảng thời gian `started_at`.
- `area`.
- `resource_type`: `camera` hoặc `client`.
- `resource_id`.
- `status`: `ACTIVE` hoặc `RESOLVED`.

Mỗi dòng lịch sử nên hiển thị tối thiểu:

| Trường | Nội dung |
|---|---|
| Thời gian bắt đầu | `started_at` |
| Thời gian phục hồi | `resolved_at` |
| Thời lượng lỗi | `duration_seconds` |
| Đối tượng | `resource_type` và `resource_id` |
| Area | Một area của camera hoặc nhiều area của client |
| Trạng thái | `ACTIVE` / `RESOLVED` |
| Lý do | `disconnect_details.reason` |
| Nội dung | `message` |

## 10. Các quyết định đã thống nhất

1. Khi `last_camera_ids` và `camera_ids` đều rỗng: ghi log `ERROR`, không bật area nào.
2. Khi camera không tồn tại trong file mapping: ghi log `ERROR`, không bật area nào.
3. Đèn và còi luôn đi cùng nhau, bật tối đa 30 giây rồi tự tắt.
4. Event disconnect mới trong cùng area sẽ đặt lại thời hạn tắt thành 30 giây; event duplicate không đặt lại thời gian.
5. Lưu history, trạng thái active, snapshot area của client và event receipt trong MongoDB.
6. Sau backend restart: khôi phục trạng thái logic, tắt output của các area đã enable và không phát lại cảnh báo cũ.

## 11. Cấu hình HTTP output

| Area | Base URL | ON path | OFF path | Enabled |
|---|---|---|---|---|
| `DCC` | `http://192.168.1.73` | `/AllOn` | `/AllOff` | `true` |
| `MS2-1` |  | `/AllOn` | `/AllOff` | `false` |
| `MS2-2` |  | `/AllOn` | `/AllOff` | `false` |
| `PA` |  | `/AllOn` | `/AllOff` | `false` |
| `WE` |  | `/AllOn` | `/AllOff` | `false` |
