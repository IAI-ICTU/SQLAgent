# Agent tools

Thư mục `tools` chứa các tool mà agent có thể gọi.

## File

- `sql_tools.py`: introspect schema, chạy SQL hoặc thao tác liên quan database phân tích.
- `chart_tools.py`: tạo cấu hình biểu đồ hoặc artifact phân tích.

## Nguyên tắc chung

- Tool phải là lớp kiểm soát an toàn, không chỉ là wrapper mỏng.
- Mọi truy vấn SQL phải đi qua guardrail.
- Tool chỉ dùng active connection đã được service layer cho phép.
- Không cho tool mở metadata DB nội bộ theo prompt người dùng.
- Tool cần timeout, limit và lỗi rõ ràng.

## SQL tool

SQL tool nên xử lý:

- dialect PostgreSQL/MySQL/SQLite.
- schema introspection.
- query execution.
- result limit.
- error mapping.
- artifact SQL nếu cần copy/lưu.

Không nên:

- chạy multi-statement tùy tiện.
- cho phép DDL/DML khi user không có quyền.
- log secret connection.
- trả dữ liệu quá lớn vào message.

## Chart tool

Chart tool nên tạo cấu hình frontend có thể render:

- loại biểu đồ.
- title.
- trục X/Y.
- series.
- dữ liệu đã giới hạn.
- metadata nguồn.

Nếu dữ liệu không phù hợp, tool nên trả fallback rõ thay vì tạo biểu đồ sai.

## Kiểm thử

- SELECT hợp lệ.
- SQL sai cú pháp.
- Query bị guardrail chặn.
- Connection timeout.
- Dataset lớn bị limit.
- Chart với dữ liệu thiếu cột số.
