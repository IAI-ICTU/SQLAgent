# Guardrails service

Thư mục `src/services/guardrails` chứa lớp bảo vệ trước khi agent hoặc tool thực hiện hành động nhạy cảm, đặc biệt là SQL.

## File

- `manager.py`: điều phối kiểm tra guardrail.
- `policies.py`: chính sách.
- `models.py`: kiểu dữ liệu guardrail.
- `audit.py`: ghi audit cho quyết định guardrail.

## Mục tiêu

- Chặn SQL nguy hiểm.
- Chặn truy cập ngoài phạm vi workspace/connection.
- Chặn metadata DB với user thường.
- Ghi lý do khi block.
- Trả lỗi dễ hiểu cho UI.

## Chính sách SQL

Mặc định nên cho phép:

- `SELECT`
- truy vấn đọc có limit hợp lý
- introspection an toàn

Mặc định nên chặn hoặc yêu cầu quyền đặc biệt:

- `DROP`
- `TRUNCATE`
- `ALTER`
- `CREATE`
- `INSERT`
- `UPDATE`
- `DELETE`
- `GRANT`
- `REVOKE`
- multi-statement

## Boundary metadata

Không dùng tên bảng global để xác định dữ liệu nội bộ. Boundary đúng là metadata database riêng và schema `APP_DB_SCHEMA`.

Ví dụ: user database có bảng `users` vẫn là dữ liệu business và phải visible nếu connection đó cho phép.

## Audit

Guardrail nên ghi audit khi:

- block query.
- phát hiện truy cập metadata DB.
- phát hiện DDL/DML không được phép.
- policy bị bypass attempt.

Audit không được ghi secret hoặc full payload nhạy cảm.

## Kiểm thử

- SELECT hợp lệ được cho qua.
- DDL bị chặn.
- Multi-statement bị chặn.
- Bảng `users` ở user DB không bị ẩn sai.
- Metadata DB bị chặn với non-admin.
- Audit được ghi khi block.
