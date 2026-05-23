# `frontend/src`

Đây là thư mục mã nguồn chính của frontend React. Mã ở đây được Vite build thành SPA cho SQL Agents.

## Điểm vào ứng dụng

- `main.jsx`: khởi tạo React app.
- `App.jsx`: định nghĩa layout và route cấp cao.
- `styles/global.css`: style nền tảng.
- `styles/tokens.css`: design token.

## Nhóm thư mục

- `api`: client gọi backend.
- `components`: component dùng lại.
- `components/DataModeling`: canvas schema.
- `help`: dữ liệu nội dung trợ giúp.
- `hooks`: custom hook.
- `i18n`: dịch ngôn ngữ.
- `routes`: trang theo route.
- `store`: Zustand store.
- `styles`: CSS.
- `utils`: helper nhỏ.

## Route quan trọng

- `HomePage.jsx`: workspace chat chính.
- `DatabasesPage.jsx`: quản lý connection.
- `AdminUsersPage.jsx`: quản lý user.
- `AdminSchemaPage.jsx`: xem schema metadata nội bộ.
- `HelpPage.jsx`: trợ giúp.
- `LoginPage.jsx`, `RegisterPage.jsx`, `AuthCallbackPage.jsx`: auth.

## Quy tắc phát triển

- Ưu tiên giữ component nhỏ, rõ trách nhiệm.
- API call nên nằm trong `api`, không rải trực tiếp trong component lớn nếu dùng lại nhiều nơi.
- Text hiển thị cho người dùng nên đi qua i18n nếu có khả năng cần song ngữ.
- Không lưu secret trong store hoặc localStorage.
- Cache hoặc setting local phải có phân tách user/workspace khi liên quan dữ liệu.

## Kiểm tra trước khi commit

```bash
cd frontend
npm run build
```

Nếu thay đổi route hoặc API response, kiểm tra thủ công các luồng:

- Đăng nhập.
- Tạo connection.
- Chat.
- Schema.
- Knowledge.
- Dashboard.
- Admin.
