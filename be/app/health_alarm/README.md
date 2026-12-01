# Health Event Alarm

Module nhận health event, lưu lịch sử MongoDB và điều khiển đèn/còi
qua HTTP theo area, đồng thời cập nhật thông báo trên web qua WebSocket.

## Các file có sẵn cần sửa để tích hợp chức năng

Phạm vi phần này là các file có sẵn của hệ thống cần chỉnh khi đưa chức năng
đèn/còi và thông báo vào dự án. Các file mới của module, giao diện và test
được giả định đã có, nên không liệt kê lại.

### Bảng tổng hợp

| Phần | File có sẵn | Cần sửa gì | Mức độ |
|---|---|---|---|
| BE | `be/app/main.py` | Import và đăng ký router health alarm. | Bắt buộc |
| FE | `fe/src/components/DashboardLayout.jsx` | Gắn nút thông báo và giữ menu dẫn tới lịch sử. | Bắt buộc nếu dùng thông báo trên web |
| FE | `fe/src/Router.jsx` | Gắn trang lịch sử vào route /notification. | Bắt buộc nếu dùng lịch sử trên web |
| FE | `fe/.env.development` hoặc file môi trường triển khai | VITE_API_URL trỏ đúng máy backend. | Chỉ sửa khi URL chưa đúng |
| BE | `be/app/.env` | Ghi đè thời gian cảnh báo, retry hoặc đường dẫn cấu hình. | Tùy chọn |
| BE | `be/requirements.txt`, `be/app/requirements.txt` | Bổ sung dependency còn thiếu vào file thực tế dùng để cài môi trường. | Hiện đã đủ, không cần sửa thêm |

Các đoạn code dưới đây đã có trong bản hiện tại. Khi tích hợp sang bản khác,
chèn vào đúng vị trí hoặc thay đoạn cũ tương ứng; không thêm trùng router/menu.

### BE — be/app/main.py

Thêm import cùng các import router:

```python
from app.health_alarm.router import router as health_alarm_router
```

Thêm vào nhóm đăng ký router, sau khi đã tạo app FastAPI:

```python
app.include_router(health_alarm_router)
```

Router tự có prefix /health-events; không thêm prefix /api hoặc /health-events
ở include_router. Module tự khởi tạo/dừng qua lifespan của router, không cần
thêm lời gọi start/stop service vào main.py. Giữ kết nối MongoDB trong lifespan
của ứng dụng trước khi module khởi tạo:

```python
await connect_to_mongo(settings.mongo_url, settings.mongo_db)
```

### FE — fe/src/components/DashboardLayout.jsx

Thêm import:

```jsx
import HealthAlarmBadge from "@/features/healthAlarm/HealthAlarmBadge";
```

Trong component, dùng thông tin người dùng và đường dẫn hiện có:

```jsx
const { auth, logout } = useAuth();
const isDashboardPage = pathname === "/dashboard";
```

Gắn nút thông báo trong thanh header, trước LanguageSwitcher:

```jsx
{isDashboardPage && <HealthAlarmBadge user={auth.user} />}
<LanguageSwitcher />
```

Cách gắn hiện tại hiển thị nút trên trang /dashboard. Nếu bản cũ có nút thông
báo tĩnh tại vị trí này, thay nút đó bằng HealthAlarmBadge. Truyền auth.user để
lưu trạng thái đã đọc theo từng tài khoản.

Trong navigation, giữ hoặc thêm mục lịch sử nếu chưa có:

```jsx
{ nameKey: "navigation.notification", href: "/notification", icon: Bell },
```

Bell, useAuth, pathname và LanguageSwitcher đã có trong layout hiện tại;
không khai báo hoặc import lại.

### FE — fe/src/Router.jsx

Thêm import:

```jsx
import HealthAlarmHistoryPage from "./features/healthAlarm/HealthAlarmHistoryPage.jsx";
```

Thay phần tử của route /notification cũ, hoặc thêm nếu chưa có:

```jsx
{
  path: "/notification",
  element: withPrivate(
    withAdminLayout(<HealthAlarmHistoryPage />),
    ["admin", "operator"]
  ),
},
```

Giữ các wrapper withPrivate và withAdminLayout sẵn có để trang lịch sử dùng
layout chung và quyền admin/operator. Nếu import trang thông báo cũ không còn
được dùng sau khi thay route, xóa import đó.

### FE — cấu hình địa chỉ backend

Trong fe/.env.development hoặc file môi trường dùng khi build:

```dotenv
VITE_API_URL=http://<IP_BACKEND>:6868
```

Thay <IP_BACKEND> bằng IP máy chạy BE. Giá trị đang có trong môi trường dev
là http://192.168.1.17:6868; chỉ giữ nếu BE thực sự chạy trên máy này.
FE lấy cùng URL này để gọi REST và tạo kết nối WebSocket /health-events/ws.
Sau khi sửa, khởi động lại Vite; với bản triển khai, build lại frontend.
Không đặt VITE_API_URL thành IP bộ đèn/còi.

### BE — cấu hình và dependency tùy chọn

be/app/.env không bắt buộc thêm biến mới. Nếu muốn khai báo tường minh thời
gian đèn/còi và thời gian lưu lịch sử, thêm hoặc cập nhật:

```dotenv
HEALTH_ALARM_DURATION_SECONDS=30
HEALTH_ALARM_HISTORY_RETENTION_DAYS=90
```

Các biến retry và đường dẫn JSON nằm ở phần Biến môi trường tùy chọn bên dưới.
Không cần khai báo những biến đó nếu dùng cấu hình mặc định.

Trong file requirements dùng để cài môi trường, kiểm tra có FastAPI,
Pydantic v2, Motor/PyMongo và HTTPX. Hai file requirements hiện tại đã khai báo
các dependency này (PyMongo được Motor cài kèm). pytest và pytest-asyncio chỉ
cần cho việc chạy test. Không cần thêm thư viện npm cho FE vì giao diện dùng
các dependency sẵn có.

### Thành phần dùng lại và kiểm tra sau tích hợp

Kết nối MongoDB, HTTP client FE, cơ chế đăng nhập, ngôn ngữ và UI component
được dùng lại. Các collection/index MongoDB do module tự tạo.

Sau khi tích hợp, khởi động lại BE và kiểm tra /health-events/status có
started: true. Với DCC, kiểm tra operation là http_post, output_state là OFF
sau khi gửi lệnh tắt thành công và last_error không có lỗi. Trên FE, kiểm tra
nút thông báo ở /dashboard và trang lịch sử /notification.

Chỉ BE gửi POST tới controller đèn/còi. FE nhận trạng thái và hiển thị lịch sử
qua API/WebSocket của BE. Năm area hiện tại là DCC, MS2-1, MS2-2, PA, WE.

## MongoDB lưu thông báo ở đâu?

Cấu hình hiện tại trong be/app/.env, qua MONGO_URL và MONGO_DB:

```text
MongoDB Atlas: cluster0.1xazymq.mongodb.net
Database:     Honda_AI
Collections:
  Honda_AI.health_alarm_history   (cảnh báo, trạng thái, lịch sử)
  Honda_AI.health_event_receipts  (event đã xử lý và payload gốc)
```

URI đã ẩn thông tin đăng nhập:
```text
mongodb+srv://<username>:<password>@cluster0.1xazymq.mongodb.net/
```

Trong MongoDB Compass/Atlas, mở database Honda_AI rồi chọn collection
health_alarm_history. Đây là nguồn dữ liệu cho nút cảnh báo và trang /notification.
Biến môi trường của tiến trình có thể ghi đè giá trị trong .env.

### Khu vực cũ và thời gian hiển thị

- Camera ACTIVE có area cũ như AREA_01 được API hiển thị theo mapping hiện
  tại (ví dụ DCC); recorded_areas giữ giá trị gốc trong response. Cách đọc này
  không sửa dữ liệu lịch sử đã lưu. Bộ lọc DCC cũng nhận các camera cũ này.
- Lịch sử RESOLVED và snapshot area của client được giữ nguyên.
- Khi nhận disconnect mới cho camera còn ACTIVE, lưu area hiện tại cùng
  last_disconnect_at, last_disconnect_received_at, last_disconnect_details và
  last_disconnect_message. started_at vẫn là thời điểm bắt đầu episode.
- Giao diện tách Server nhận lần cuối và Mất kết nối (nguồn). Với bản ghi cũ
  còn ACTIVE, thời gian nhận dùng updated_at; với bản ghi RESOLVED cũ không
  có trường mới, dùng created_at để tránh nhầm thời gian kết nối lại.
- timestamp là Unix seconds từ nguồn. Nếu gửi lại timestamp mẫu
  1787020000.123, thời gian sự kiện vẫn là 18/08/2026, dù server nhận vào tháng
  10. Health Service phải gửi timestamp/time thực tế và event_id riêng cho
  mỗi chuyển trạng thái; không thay timestamp gốc bằng giờ hiện tại ở FE.
- Một episode có thể có nhiều disconnect trước CONNECTED. API lịch sử sắp
  xếp theo updated_at để bản ghi vừa cập nhật xuất hiện trước.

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
  "DCC": [10, 11, 12],
  "MS2-1": [],
  "MS2-2": [],
  "PA": [],
  "WE": []
}
```

Một camera chỉ được xuất hiện trong một area. Thay đổi cấu hình cần khởi động
lại backend.

## Cấu hình HTTP alarm output

Các bộ đèn/còi được khai báo trong `config/alarm_outputs.json`:

```json
{
  "DCC": {
    "enabled": true,
    "base_url": "http://192.168.1.73",
    "on_path": "/AllOn",
    "off_path": "/AllOff",
    "timeout_seconds": 3
  }
}
```

Area chưa có thiết bị phải giữ `enabled: false`. Khi có IP mới, điền
`base_url` tương ứng rồi mới bật area đó. Key area phải thuộc `AREA_NAMES` và
khớp với key trong file camera-area. Thay đổi cấu hình cần khởi động lại backend.

Trong JSON hiện tại, DCC bật và trỏ tới `http://192.168.1.73`; MS2-1, MS2-2,
PA, WE đang tắt. Các area chưa có thiết bị tiếp tục giữ enabled: false.

Controller dùng **HTTP POST, port 80** nếu base_url không ghi port:

- Bật: `http://192.168.1.73/AllOn`.
- Tắt: `http://192.168.1.73/AllOff`.
- Nếu thiết bị dùng port khác, ghi trong base_url, ví dụ `http://192.168.1.73:8080`.

Backend hiện cấu hình `APP_PORT=6868` trong `be/app/.env`. Đây là port nhận
health event và phục vụ API/WebSocket; port gửi tới controller do base_url quyết định.

### Kiểm tra lệnh điều khiển thiết bị

Controller hiện tại nhận POST không có body cho cả hai lệnh. Có thể kiểm tra
thủ công bằng PowerShell (các lệnh này sẽ bật/tắt đèn và còi thật):

```powershell
curl.exe -i -X POST http://192.168.1.73/AllOn
curl.exe -i -X POST http://192.168.1.73/AllOff
```

Nếu curl POST thành công nhưng backend báo 404, kiểm tra backend đã dùng bản
code gửi POST và đã khởi động lại. Không dùng GET cho hai endpoint điều khiển
này. Các API đọc lịch sử/trạng thái /health-events vẫn dùng GET như bình thường.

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

Mặc định disconnect hợp lệ, chưa xử lý kích hoạt đèn/còi 30 giây. Disconnect
mới trong cùng area đặt lại thời hạn; event trùng không gia hạn. CONNECTED cập
nhật logic thành RESOLVED; đèn/còi tắt theo thời hạn của worker. Với client,
ưu tiên last_camera_ids, nếu rỗng mới dùng camera_ids để xác định area.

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
