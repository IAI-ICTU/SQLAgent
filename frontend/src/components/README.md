# Components frontend

Thư mục `frontend/src/components` chứa các thành phần giao diện dùng lại trong workspace chính và các trang phụ.

## Component chính

- `ChatPanel.jsx`: khung chat, composer, streaming status và message actions.
- `ResultsPanel.jsx`: hiển thị kết quả truy vấn.
- `SchemaPanel.jsx`: xem schema của active connection.
- `SchemaAdvisorPanel.jsx`: gợi ý cải thiện schema.
- `AnalysisPanel.jsx`: trải nghiệm Analysis Agent.
- `BrainstormPanel.jsx`: trải nghiệm Brainstorm Agent.
- `KnowledgePanel.jsx`: lưu và xem Knowledge.
- `DashboardPanel.jsx`: dashboard pin.
- `OrchestratorView.jsx`: hiển thị luồng điều phối agent.
- `Components.jsx`: các primitive UI dùng chung.
- `AppLogo.jsx`: logo ứng dụng.

## Nhóm con

- `admin`: component cho Admin UI.
- `charts`: biểu đồ inline.
- `databases`: form/card quản lý connection.
- `DataModeling`: canvas schema.
- `help`: component trang trợ giúp.
- `workspace`: header, sidebar hội thoại và menu user.

## Quy tắc viết component

- Component nên nhận props rõ ràng, tránh đọc quá nhiều global store nếu không cần.
- Các action có side effect nên được đặt tên cụ thể.
- Text người dùng nhìn thấy nên lấy từ i18n khi có sẵn.
- Không đặt secret hoặc token vào DOM.
- Với component tương tác nhiều, cần state loading/error rõ.

## Chat UX

`ChatPanel.jsx` là component nhạy cảm nhất về trải nghiệm:

- Enter gửi prompt, Shift+Enter xuống dòng.
- Textarea tự giãn nhưng không làm nút gửi/stop nhảy.
- Streaming status hiển thị agent, phase, tool và elapsed time.
- Auto-scroll chỉ chạy khi user đang gần cuối.
- Message action row phải ổn định: copy, copy SQL, save, pin, reuse.

## Admin UX

Admin component chỉ hiển thị khi backend xác nhận user có quyền. Không dựa vào việc ẩn nút frontend để bảo mật.
