# Memory service

Thư mục `src/services/memory` xử lý memory dài hạn cho agent. Memory giúp hệ thống nhớ thông tin hữu ích qua các cuộc hội thoại trong phạm vi user/workspace.

## File

- `models.py`: kiểu dữ liệu memory.
- `repository.py`: truy cập metadata DB.
- `manager.py`: orchestration thêm, tìm và cập nhật memory.
- `extractor.py`: trích xuất memory từ hội thoại.
- `context_builder.py`: tạo context memory đưa vào agent.

## Storage v2

Memory nên lưu trong metadata DB schema `app`, gắn với:

- `organization_id`
- `workspace_id`
- `user_id` nếu memory cá nhân
- metadata/version
- `deleted_at` nếu soft delete

Embedding dùng pgvector nếu có. Cấu hình mặc định:

```text
EMBEDDING_DIMENSIONS=1536
```

## Nguyên tắc

- Memory không phải transcript đầy đủ.
- Chỉ lưu thông tin có giá trị tái sử dụng.
- Tôn trọng workspace boundary.
- Không lưu secret hoặc dữ liệu nhạy cảm không cần thiết.
- Có fallback khi vector search không khả dụng.

## Luồng thêm memory

1. Conversation tạo ra nội dung mới.
2. Extractor quyết định có thông tin đáng nhớ không.
3. Manager chuẩn hóa memory item.
4. Repository lưu item và embedding nếu có.
5. Audit hoặc metadata ghi source nếu cần.

## Luồng truy xuất memory

1. Agent chuẩn bị trả lời prompt.
2. Context builder nhận user/workspace/query.
3. Memory manager tìm memory liên quan.
4. Kết quả được giới hạn số lượng và đưa vào prompt.

## Retention

Memory cần có chính sách:

- xóa mềm khi user/workspace yêu cầu.
- purge theo policy nếu cần.
- không giữ memory của workspace đã bị xóa vĩnh viễn.

## Kiểm thử

- Insert memory item.
- Search semantic bằng embedding.
- Fallback text search khi vector unavailable.
- Workspace A không đọc memory workspace B.
- Soft delete làm memory không được truy xuất.
