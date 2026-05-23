# Routers backend

Thư mục `src/routers` chứa FastAPI routers cho API chính của ứng dụng. Router nên mỏng: nhận request, gọi dependency/service, trả response.

## File

- `api.py`: endpoint query/chat không streaming hoặc API chung.
- `streaming.py`: SSE streaming cho chat.
- `connections.py`: database connection.
- `schemas.py`: schema user database.
- `threads.py`: conversation threads.
- `knowledge.py`: Knowledge.
- `dashboard.py`: Dashboard.
- `workspaces.py`: workspace list/switch.
- `admin_schema.py`: Admin API xem metadata schema nội bộ.

## Nguyên tắc router

- Không đặt logic nghiệp vụ phức tạp trực tiếp trong router.
- Dùng dependency auth/permission rõ ràng.
- Validate input bằng Pydantic model nếu response/request phức tạp.
- Không trả secret.
- Không expose metadata DB qua endpoint user thường.

## Chat endpoints

Chat route phải:

- yêu cầu user đăng nhập.
- resolve workspace.
- kiểm tra quyền `chat.run`.
- kiểm tra active connection nếu prompt cần database.
- stream event theo contract frontend đang dùng.

## Schema endpoints

`schemas.py` dành cho user database. `admin_schema.py` dành cho metadata DB nội bộ và yêu cầu admin.

Điểm quan trọng:

- User database có bảng tên `users` vẫn phải visible.
- Metadata DB bị chặn với non-admin.
- Admin schema dùng `APP_DB_SCHEMA`, mặc định `app`.

## Lỗi HTTP

- `401`: chưa đăng nhập.
- `403`: thiếu quyền.
- `404`: không tìm thấy resource hoặc không thuộc workspace.
- `409`: thiếu active connection hoặc conflict trạng thái.
- `500`: lỗi server không mong muốn.

## Kiểm thử

Khi thêm route mới:

- test auth required.
- test permission.
- test tenant isolation.
- test response không chứa secret.
- test lỗi phổ biến.
