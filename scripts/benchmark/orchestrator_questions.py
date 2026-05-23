"""60-question labeled set for evaluating the Orchestrator's intent classifier.

Each entry has the expected intent (`sql`, `analysis`, `schema`, `brainstorm`,
`planner`, `chat`). Mix of Vietnamese and English to reflect real usage. The
planner mode in production is user-enabled, so planner-cue questions are
expected to route to `chat` (per orchestrator design); we still label them
"planner_cue" to track the cue-detection behavior separately.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class IntentQuestion:
    question: str
    expected_intent: str  # sql | analysis | schema | brainstorm | chat | planner_cue
    locale: str = "vi"
    note: str = ""


ORCHESTRATOR_QUESTIONS: list[IntentQuestion] = [
    # ---------- SQL (10) ----------
    IntentQuestion("Có bao nhiêu nhân viên đang active?", "sql"),
    IntentQuestion("Liệt kê 5 khách hàng có doanh số cao nhất tháng 5.", "sql"),
    IntentQuestion("Đếm số đơn hàng theo từng tháng năm 2025.", "sql"),
    IntentQuestion("Tổng lương trung bình của nhân viên phòng kỹ thuật.", "sql"),
    IntentQuestion("How many customers signed up last week?", "sql", "en"),
    IntentQuestion("List the top 10 products by revenue.", "sql", "en"),
    IntentQuestion("Show me employees with salary greater than 50000.", "sql", "en"),
    IntentQuestion("Min và max age của tất cả singer là bao nhiêu?", "sql"),
    IntentQuestion("Lấy danh sách project có deadline trước 30/06.", "sql"),
    IntentQuestion("count(*) from orders where status = 'completed' group by month", "sql"),

    # ---------- ANALYSIS (10) ----------
    IntentQuestion("Tại sao doanh thu quý 2 giảm so với quý 1?", "analysis"),
    IntentQuestion("Phân tích xu hướng đơn hàng 6 tháng gần nhất.", "analysis"),
    IntentQuestion("So sánh chi phí marketing năm nay với năm trước.", "analysis"),
    IntentQuestion("Tìm các giao dịch có giá trị bất thường so với mặt bằng chung.", "analysis"),
    IntentQuestion("Phòng ban nào đóng góp lớn nhất vào sự tăng trưởng doanh thu?", "analysis"),
    IntentQuestion("Why did our customer churn rate spike in March?", "analysis", "en"),
    IntentQuestion("Compare Q1 and Q2 performance year over year.", "analysis", "en"),
    IntentQuestion("Find anomalies in the daily transaction volume.", "analysis", "en"),
    IntentQuestion("Có gì đáng chú ý trong dữ liệu bán hàng tháng này không?", "analysis"),
    IntentQuestion("Diễn giải vì sao chỉ số NPS lại thấp trong khảo sát mới nhất.", "analysis"),

    # ---------- SCHEMA (10) ----------
    IntentQuestion("Khóa chính của bảng employees là gì?", "schema"),
    IntentQuestion("Nên đánh index vào cột nào của bảng orders để truy vấn nhanh hơn?", "schema"),
    IntentQuestion("Bảng products đã chuẩn hóa 3NF chưa?", "schema"),
    IntentQuestion("Mô tả thiết kế bảng users hiện tại.", "schema"),
    IntentQuestion("What are the foreign keys of the assignments table?", "schema", "en"),
    IntentQuestion("Should I add an index on customer_email for faster lookups?", "schema", "en"),
    IntentQuestion("Kiểu dữ liệu của cột created_at trong bảng logs là gì?", "schema"),
    IntentQuestion("Bảng nào trong DB chưa có primary key?", "schema"),
    IntentQuestion("Đánh giá thiết kế normalization của schema hiện tại.", "schema"),
    IntentQuestion("Có nên alter table thêm cột email_verified vào bảng users không?", "schema"),

    # ---------- BRAINSTORM (10) ----------
    IntentQuestion("Gợi ý cho tôi một số câu hỏi tiếp theo về dữ liệu khách hàng.", "brainstorm"),
    IntentQuestion("Tôi nên hỏi gì tiếp để khám phá dữ liệu này?", "brainstorm"),
    IntentQuestion("Đề xuất câu hỏi phân tích cho bảng transactions.", "brainstorm"),
    IntentQuestion("Suggest some follow-up questions about employee turnover.", "brainstorm", "en"),
    IntentQuestion("What other angles should I explore in this sales data?", "brainstorm", "en"),
    IntentQuestion("Hỏi gì tiếp theo bây giờ?", "brainstorm"),
    IntentQuestion("Cho tôi vài hướng khám phá dữ liệu marketing.", "brainstorm"),
    IntentQuestion("Gợi ý các câu hỏi follow-up sau khi đã xem doanh thu theo tháng.", "brainstorm"),
    IntentQuestion("Recommend next questions to dig into the customer churn dataset.", "brainstorm", "en"),
    IntentQuestion("Tôi cần gợi ý câu hỏi để khám phá schema mới.", "brainstorm"),

    # ---------- CHAT (10) ----------
    IntentQuestion("Xin chào", "chat"),
    IntentQuestion("Cảm ơn bạn", "chat"),
    IntentQuestion("Hi", "chat", "en"),
    IntentQuestion("Thanks!", "chat", "en"),
    IntentQuestion("Bạn làm được gì?", "chat"),
    IntentQuestion("What can you do?", "chat", "en"),
    IntentQuestion("Hãy trả lời tôi bằng tiếng Việt từ giờ.", "chat"),
    IntentQuestion("Answer me in English please.", "chat", "en"),
    IntentQuestion("Help me", "chat", "en"),
    IntentQuestion("Hướng dẫn cách dùng hệ thống.", "chat"),

    # ---------- PLANNER CUES (10) — should route to chat unless plan mode enabled ----------
    IntentQuestion("Lập kế hoạch từng bước phân tích dữ liệu doanh thu.", "planner_cue",
                   note="Plan mode cue — should route to chat per orchestrator design"),
    IntentQuestion("Chia thành các bước nhỏ để tính tỷ lệ churn.", "planner_cue"),
    IntentQuestion("Hãy phân rã yêu cầu thành nhiều bước nhỏ.", "planner_cue"),
    IntentQuestion("Step by step, show me the trend then compute YoY growth.", "planner_cue", "en"),
    IntentQuestion("Multistep: lấy schema rồi sau đó truy vấn doanh thu.", "planner_cue"),
    IntentQuestion("Decompose this question into smaller subtasks.", "planner_cue", "en"),
    IntentQuestion("Plan mode: phân tích dữ liệu này nhiều bước.", "planner_cue"),
    IntentQuestion("Hãy lập một kế hoạch nhiều bước.", "planner_cue"),
    IntentQuestion("Từng bước hướng dẫn tôi truy vấn rồi phân tích.", "planner_cue"),
    IntentQuestion("Multi-step plan for analyzing customer cohort retention.", "planner_cue", "en"),
]
