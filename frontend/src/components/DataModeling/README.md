# Data Modeling Components

Thư mục này chứa các component và helper cho màn hình trực quan hóa schema database.

## File chính

- `DataModelingCanvas.jsx`: canvas chính.
- `TableNode.jsx`: hiển thị một bảng dưới dạng node.
- `RelationshipEdge.jsx`: hiển thị quan hệ giữa các bảng.
- `TableInspector.jsx`: panel xem chi tiết bảng, cột và preview.
- `CanvasToolbar.jsx`: điều khiển zoom, fit, refresh, layout.
- `layout.js`: tính toán vị trí node.
- `relationshipModel.js`: chuẩn hóa quan hệ từ schema introspection.
- `persistence.js`: lưu và đọc layout canvas.

## Dữ liệu đầu vào

Canvas thường nhận schema đã introspect từ backend. Dữ liệu nên gồm:

- schema name.
- danh sách bảng.
- danh sách cột.
- khóa chính.
- khóa ngoại.
- kiểu dữ liệu.
- metadata bổ sung nếu có.

## Nguyên tắc hiển thị

- Node bảng cần gọn, dễ scan.
- Cột khóa chính và khóa ngoại cần dễ nhận biết.
- Bảng nhiều cột phải có giới hạn chiều cao hoặc cơ chế thu gọn.
- Quan hệ nên rõ hướng nhưng không làm canvas rối.
- Inspector là nơi hiển thị chi tiết, không nhồi toàn bộ thông tin vào node.

## Persistence

`persistence.js` chỉ nên lưu preference UI như vị trí node, zoom hoặc filter. Không lưu dữ liệu preview, secret hoặc kết quả truy vấn nhạy cảm.

Key lưu trữ nên chứa:

- user ID.
- workspace ID.
- connection ID.
- schema name.

## Admin schema

`TableInspector` cũng có thể được dùng trong trang admin schema với callback preview riêng. Khi xem schema nội bộ, dữ liệu đi qua Admin API, không đi qua SQL agent.

## Kiểm thử thủ công

- Mở schema nhỏ và schema lớn.
- Search bảng/cột.
- Chọn bảng và xem inspector.
- Preview dữ liệu nếu có quyền.
- Refresh schema.
- Reload trang và kiểm tra layout được giữ đúng connection.
