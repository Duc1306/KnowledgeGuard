"""Cấu hình tạo ra kết luận của một tác vụ nền.

Hai kết luận chỉ được nằm chung một tác vụ khi cấu hình này giống nhau. Ngân sách, thời gian chạy, khóa API và
địa chỉ dịch vụ không thuộc cấu hình, nên không được thêm vào đây.
"""

import hashlib
import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path

# Mọi module mà luồng đối chiếu nạp vào phải nằm ở một trong hai danh sách. Test tự dò và báo module còn sót.
JUDGING = (
    *("audit", "case_store", "cases", "coverage", "diff", "gaps", "index_cache", "llm_judge", "models"),
    *("pipeline", "privacy", "retrieve", "rule_reader", "rules_judge", "stance", "store", "units", "verify"),
    "work_calendar",
)
# Không góp vào kết luận: đọc file lúc tải lên, tạo bảng, đọc cấu hình, ghi trace và cổng gửi ra ngoài.
NOT_JUDGING = (
    *("background_schema", "ingest", "observability", "outbound", "settings", "sync_questions"),
    "task_schema",
)

_JUDGES = {"rules": "bộ luật", "llm": "LLM"}


def hash_sources(folder: Path) -> str:
    """Mã băm mã nguồn của `JUDGING`. Kiểu xuống dòng không ảnh hưởng, vì Git trên Windows tự đổi nó."""
    content = hashlib.sha256()
    for name in JUDGING:
        content.update(f"{name}\n{(folder / f'{name}.py').read_text(encoding='utf-8')}\n".encode())
    return content.hexdigest()


# Tính ngay khi nạp, để mã này đúng với code đang chạy dù file trên đĩa được thay sau đó.
RULES_VERSION = hash_sources(Path(__file__).parent)


@dataclass(frozen=True)
class JudgeConfig:
    judge: str
    provider: str | None  # ba trường này là None khi không dùng LLM
    model: str | None
    prompt: str | None  # mã băm chỉ dẫn và schema
    rules: str  # mã băm luật và các bước kiểm tra
    embeddings: str | None  # tên mô hình embedding, None khi chỉ tìm theo từ khóa
    page_size: int  # số đoạn đọc trong một trang kết quả tìm
    max_candidates: int  # số đoạn tối đa được đọc cho mỗi điều khoản

    def dump(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def load(cls, text: str) -> "JudgeConfig":
        """Trường thêm sau này là None ở cấu hình đã lưu, nên không bằng cấu hình đang chạy."""
        data = json.loads(text)
        return cls(**{field.name: data.get(field.name) for field in fields(cls)})

    def changes_to(self, now: "JudgeConfig") -> list[str]:
        """Những gì đã đổi, viết cho người dùng đọc."""
        if self.judge != now.judge:
            return [judge_change(self.judge, now.judge)]
        values = (
            ("nhà cung cấp LLM", self.provider or "không rõ", now.provider or "không rõ"),
            ("mô hình LLM", self.model, now.model),
            ("mô hình tìm đoạn liên quan", self.embeddings or "tắt", now.embeddings or "tắt"),
            ("số đoạn mỗi trang tìm", self.page_size, now.page_size),
            ("số đoạn tối đa cho mỗi điều khoản", self.max_candidates, now.max_candidates),
        )
        changes = [f"{name} từ {old} sang {new}" for name, old, new in values if old != new]
        if self.prompt != now.prompt:
            changes.append("chỉ dẫn gửi cho LLM")
        if self.rules != now.rules:
            changes.append("luật đối chiếu của phần mềm")
        return changes


def judge_change(before: str, now: str) -> str:
    return f"bộ đối chiếu từ {_JUDGES.get(before, before)} sang {_JUDGES.get(now, now)}"
