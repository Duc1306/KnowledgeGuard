"""Chính sách quyền dùng chung: ai được đọc, thêm phiên bản, đổi người xem, xác nhận, quyết định và xuất.

Quyền dựa trên người phụ trách ĐANG LƯU trong kho. Trường `owner` của file tải lên chỉ cho biết người tải
muốn ghi gì, không cho họ thêm quyền nào.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from functools import cached_property

from knowledgeguard.accounts import same_unit
from knowledgeguard.errors import ApiError, forbidden
from knowledgeguard.ingest import Role
from knowledgeguard.models import Alert, DocVersion, Observation
from knowledgeguard.store import Store

DECIDERS = frozenset({Role.HR, Role.DOC_OWNER})
EDITORS = DECIDERS | {Role.AI_TEAM}


@dataclass(frozen=True)
class Viewer:
    user: str
    role: Role
    unit: str  # đơn vị phụ trách, so với người phụ trách ghi trong tài liệu
    store: Store
    holds_unclassified: bool  # tài liệu chưa ghi ai được xem thì chỉ HR và người phụ trách thấy
    advice: str = "Chọn vai trò HR hoặc chủ tài liệu."
    # Chỉ dùng khi kho chia phòng ban. Để trống thì người này không đọc được tài liệu nào.
    department: str = ""
    is_admin: bool = False
    account: str = ""  # tên đăng nhập. Trống ở bản demo và với việc do hệ thống tự chạy

    @property
    def administers(self) -> bool:
        """Quản trị hệ thống. Khi kho không chia phòng ban thì mọi HR đều là quản trị."""
        return self.role is Role.HR if self.store.default_department is None else self.is_admin

    def require_role(self, allowed: frozenset[Role], action: str) -> None:
        if self.role not in allowed:
            raise forbidden(f"Vai trò này không được {action}. {self.advice}")

    @property
    def arbiter(self) -> str:
        """Cách gọi vai `hr` trong câu báo. Khi chia phòng ban, mỗi phòng ban có người phân xử riêng."""
        return "HR" if self.store.default_department is None else "người phân xử của phòng ban đó"

    def reaches(self, doc_id: str) -> bool:
        """Phòng ban của người này giữ tài liệu hoặc được chia sẻ. Luôn đúng khi kho không chia phòng ban."""
        return self.store.default_department is None or self.department in self.store.audience(doc_id)

    def _is_home(self, doc_id: str) -> bool:
        return self.store.default_department is None or self.department == self.store.department_of(doc_id)

    def _holds(self, owner: str) -> bool:
        """HR phụ trách mọi tài liệu. Chủ tài liệu chỉ phụ trách tài liệu ghi tên đơn vị của họ."""
        if self.role is Role.DOC_OWNER and self.unit:
            return same_unit(self.unit, owner)
        return self.role is Role.HR

    def in_charge_of(self, *doc_ids: str) -> bool:
        """Phụ trách ít nhất một tài liệu. Tài liệu được chia sẻ sang phòng ban khác chỉ để đọc.

        Mã chưa có trong kho được coi là việc của người phân xử ở phòng ban mặc định.
        """
        known = [doc for doc in map(self.store.current_version, doc_ids) if doc]
        if not known:
            return self.role is Role.HR and self._is_home("")
        return any(self._is_home(doc.doc_id) and self._holds(doc.owner) for doc in known)

    # Đọc

    def awaits_classification(self, doc: DocVersion) -> bool:
        return self.holds_unclassified and not doc.visible_to

    def can_read(self, doc: DocVersion) -> bool:
        if not self.reaches(doc.doc_id):
            return False
        if self.store.is_withdrawn(doc):
            return self.in_charge_of(doc.doc_id)
        if self.awaits_classification(doc):
            return self.in_charge_of(doc.doc_id)
        return not doc.visible_to or self.role.value in doc.visible_to

    def require_read(self, *docs: DocVersion) -> None:
        for doc in docs:
            if self.can_read(doc):
                continue
            if not self.reaches(doc.doc_id):
                raise forbidden(
                    f"{doc.doc_id} thuộc phòng ban khác và chưa được chia sẻ với phòng ban của bạn. Liên hệ"
                    f" {doc.owner} để xin chia sẻ."
                )
            if self.store.is_withdrawn(doc):
                raise forbidden(
                    f"{doc.doc_id} {doc.version} đã bị thu hồi khỏi kho nguồn. Chỉ {self.arbiter} và"
                    f" {doc.owner} còn xem được lịch sử."
                )
            if self.awaits_classification(doc):
                raise forbidden(
                    f"{doc.doc_id} đang chờ phân loại ai được xem. Nhờ {self.arbiter} hoặc {doc.owner} phân"
                    " loại ở trang của tài liệu."
                )
            raise forbidden(f"Vai trò này không được xem {doc.doc_id}. Liên hệ {doc.owner} để xin quyền.")

    @cached_property
    def reads_everything(self) -> bool:
        """Đọc được mọi phiên bản trong kho, nên xem được cả câu trả lời không rõ lấy từ tài liệu nào."""
        return all(
            self.can_read(version)
            for doc in self.store.list_documents()
            for version in self.store.versions(doc.doc_id)
        )

    # Tạo, thêm phiên bản, đổi người phụ trách, khai báo thay thế

    def may_update(self, doc_id: str) -> bool:
        return self.in_charge_of(doc_id)

    def may_replace_reading(self, doc: DocVersion) -> bool:
        """Người phụ trách tài liệu, hoặc phụ trách đơn vị ghi trong tài liệu sắp được tạo."""
        is_new = self.store.current_version(doc.doc_id) is None
        return self._holds(doc.owner) if is_new else self.may_update(doc.doc_id)

    def require_add(self, doc: DocVersion) -> None:
        """Cho tạo tài liệu mới. Phiên bản mới cần người đang phụ trách, kể cả khi file ghi tên người khác."""
        self.require_role(EDITORS, "tải tài liệu lên")
        before = self.store.current_version(doc.doc_id)
        if before and not self.may_update(doc.doc_id):
            raise forbidden(
                f"{doc.doc_id} do {before.owner} phụ trách. Chỉ họ hoặc {self.arbiter} được thêm phiên bản,"
                " thay bản Word gốc hoặc đổi người phụ trách. Gửi file cho họ để tải lên."
            )
        replaced = self.store.current_version(doc.supersedes) if doc.supersedes else None
        if replaced and not self.may_update(replaced.doc_id) and not self._already_replaces(doc):
            raise forbidden(
                f"{replaced.doc_id} do {replaced.owner} phụ trách. Chỉ họ hoặc {self.arbiter} được khai báo"
                " tài liệu khác thay thế nó. Bỏ trường 'supersedes' hoặc nhờ họ tải lên."
            )
        if doc.supersedes and replaced is None and self.store.default_department is not None:
            raise ApiError(
                400,
                "invalid_document",
                f"Kho chưa có {doc.supersedes}, nên chưa biết phòng ban nào phụ trách nó. Tải"
                f" {doc.supersedes} lên trước, hoặc bỏ trường 'supersedes'.",
            )

    def _already_replaces(self, doc: DocVersion) -> bool:
        return any(
            known.supersedes == doc.supersedes and known.effective_from <= doc.effective_from
            for known in self.store.versions(doc.doc_id)
        )

    def inherited_readers(self, doc: DocVersion) -> frozenset[str]:
        """Ai được xem khi file không ghi: theo bản hiện tại và tài liệu bị thay thế, lấy phần chung.

        Rỗng khi không có gì để theo, hoặc khi một trong hai còn chờ phân loại.
        """
        known = [self.store.versions(doc_id) for doc_id in (doc.doc_id, doc.supersedes) if doc_id]
        sources = [self._readers_of(versions) for versions in known if versions]
        if self.holds_unclassified and not all(sources):
            return frozenset()
        stated = [readers for readers in sources if readers]
        shared = frozenset.intersection(*stated) if stated else frozenset()
        if stated and not shared:
            raise ApiError(
                400,
                "invalid_document",
                f"{doc.doc_id} và {doc.supersedes} dành cho hai nhóm vai khác nhau. Thêm dòng 'visible_to'"
                " ghi rõ vai được xem rồi tải lại.",
            )
        return shared

    def _readers_of(self, versions: list[DocVersion]) -> frozenset[str]:
        """Người xem của bản hiện tại. Bản demo không ghi thì theo bản gần nhất có ghi."""
        latest = versions[-1].visible_to
        if latest or self.holds_unclassified:
            return latest
        return next((version.visible_to for version in reversed(versions) if version.visible_to), latest)

    # Đổi người được xem

    def may_change_access(self, doc: DocVersion) -> bool:
        """HR luôn được đổi. Người phụ trách chỉ được đổi khi chính họ còn được xem."""
        return self.may_update(doc.doc_id) and (self.role is Role.HR or self.can_read(doc))

    def require_change_access(self, doc: DocVersion) -> None:
        if not self.user:
            raise forbidden("Thiếu tên người thay đổi. Gửi header X-KG-User.")
        if not self.may_change_access(doc):
            owners = " và ".join(self._owners(doc.doc_id))
            raise forbidden(
                f"{doc.doc_id} do {owners} phụ trách. Nhờ họ hoặc {self.arbiter} đổi người được xem."
            )

    # Phòng ban

    def may_move(self, doc: DocVersion) -> bool:
        return self.role is Role.HR and self.may_update(doc.doc_id)

    def require_change_department(self, doc: DocVersion, department: str) -> None:
        """Chia sẻ thì như đổi người được xem. Chuyển hẳn sang phòng ban khác thì cần người phân xử."""
        self.require_change_access(doc)
        if department != self.store.department_of(doc.doc_id) and not self.may_move(doc):
            raise forbidden(
                f"Chỉ {self.arbiter} được chuyển {doc.doc_id} sang phòng ban khác. Bạn vẫn chia sẻ được."
            )

    # Xác nhận nguồn chuẩn

    def source_owners(self, doc: DocVersion) -> list[str]:
        """Người phụ trách tài liệu và tài liệu mà nó thay thế. Xác nhận nguồn chuẩn ảnh hưởng tới cả hai."""
        known = self._owners(doc.doc_id, *([doc.supersedes] if doc.supersedes else []))
        return list(dict.fromkeys([doc.owner, *known]))

    def may_confirm(self, doc: DocVersion) -> bool:
        known = [
            doc_id
            for doc_id in (doc.doc_id, doc.supersedes)
            if doc_id and self.store.current_version(doc_id) is not None
        ]
        return self._holds(doc.owner) and all(map(self.in_charge_of, known))

    def require_confirm(self, doc: DocVersion) -> None:
        self.require_role(DECIDERS, "xác nhận nguồn chuẩn")
        if not self.user:
            raise forbidden("Thiếu tên người xác nhận. Gửi header X-KG-User.")
        if not self.may_confirm(doc):
            owners = " và ".join(self.source_owners(doc))
            raise forbidden(
                f"{doc.doc_id} do {owners} phụ trách. Nhờ họ hoặc {self.arbiter} xác nhận nguồn chuẩn."
            )

    # Cảnh báo: quyết định, tải bản nháp, kiểm tra lại

    def may_see(self, alert: Alert | Observation) -> bool:
        """Có ít nhất một bên thuộc hoặc được chia sẻ với phòng ban của người này. Nội dung vẫn che riêng."""
        return self.reaches(alert.source.doc_id) or self.reaches(alert.target.doc_id)

    def _deciding_side(self, alert: Alert | Observation) -> tuple[str, ...]:
        """Tài liệu mà người phụ trách được quyết định cảnh báo.

        Hai bên cùng phòng ban thì ai phụ trách một bên cũng quyết định được. Khác phòng ban thì chỉ bên có
        đoạn cần sửa, vì mọi quyết định ở đây là sửa hoặc giữ đoạn đó. Họ vẫn phải đọc được cả hai bên.
        """
        source, target = alert.source.doc_id, alert.target.doc_id
        is_same = self.store.department_of(source) == self.store.department_of(target)
        return (source, target) if is_same else (target,)

    def alert_owners(self, alert: Alert | Observation) -> list[str]:
        """Người đang phụ trách hai tài liệu. Bên nguồn xử lý khi cảnh báo quá hạn hoặc cần phân xử."""
        return self._owners(alert.source.doc_id, alert.target.doc_id)

    def may_decide(self, alert: Alert | Observation) -> bool:
        return self.in_charge_of(*self._deciding_side(alert))

    def require_decide(self, alert: Alert | Observation) -> None:
        if not self.may_decide(alert):
            owners = " và ".join(self._owners(*self._deciding_side(alert)))
            raise forbidden(f"Cảnh báo này do {owners} phụ trách. Nhờ họ hoặc {self.arbiter} quyết định.")

    # Giao việc

    def may_take(self, alert: Alert | Observation, evidence: Iterable[DocVersion]) -> bool:
        """Nhận hoặc chuyển được việc: có quyền quyết định và đọc được mọi tài liệu làm bằng chứng."""
        return self.role in DECIDERS and self.may_decide(alert) and all(map(self.can_read, evidence))

    def require_transfer(self, alert: Alert, evidence: Iterable[DocVersion]) -> None:
        self.require_role(DECIDERS, "chuyển việc cho người khác")
        self.require_read(*evidence)
        self.require_decide(alert)

    def arbitrates(self, alert: Alert | Observation) -> bool:
        """Người phân xử giữ những việc không còn ai nhận, kể cả khi chính họ chưa được chia sẻ tài liệu."""
        return self.role is Role.HR and self.may_decide(alert)

    def require_calendar(self) -> None:
        """Lịch làm việc dùng chung cho cả công ty, nên khi chia phòng ban thì thuộc về quản trị."""
        if not self.administers:
            who = "HR" if self.store.default_department is None else "quản trị"
            raise forbidden(f"Chỉ {who} được khai báo ngày nghỉ. Nhờ họ thêm.")
        if not self.user:
            raise forbidden("Thiếu tên người khai báo. Gửi header X-KG-User.")

    def require_outbox(self) -> None:
        if not self.administers:
            raise forbidden(f"Vai trò này không được xem tình trạng gửi thông báo. {self.advice}")

    def require_rescan(self, doc_id: str) -> None:
        """Kiểm tra lại có thể đóng cảnh báo, nên chỉ người được sửa tài liệu mới khởi chạy."""
        self.require_role(EDITORS, "chạy lượt quét")
        if not self.may_update(doc_id):
            owners = " và ".join(self._owners(doc_id))
            raise forbidden(
                f"{doc_id} do {owners} phụ trách. Kiểm tra lại có thể đóng cảnh báo, nên chỉ họ hoặc"
                f" {self.arbiter} được chạy."
            )

    # Quét, rà soát, chatbot và báo cáo. Kết quả vẫn được che theo quyền đọc của người nhận.

    def require_run(self, action: str) -> None:
        self.require_role(EDITORS, action)

    def may_review_answer(self, expected_id: str | None) -> bool:
        """Người phụ trách nguồn mong đợi chốt câu trả lời của chatbot. Câu không có nguồn thì HR chốt."""
        return self.in_charge_of(*([expected_id] if expected_id else []))

    def require_review_answer(self, expected_id: str | None) -> None:
        self.require_role(DECIDERS, "xác nhận câu trả lời của chatbot")
        if not self.user:
            raise forbidden("Thiếu tên người xác nhận. Gửi header X-KG-User.")
        if not self.may_review_answer(expected_id):
            owners = " và ".join(self._owners(expected_id)) if expected_id else ""
            who = f"{owners} hoặc {self.arbiter}" if owners else self.arbiter
            raise forbidden(f"Chỉ {who} được xác nhận câu trả lời này. Nhờ họ xác nhận.")

    def sees_question(self, expected_id: str | None) -> bool:
        """Câu hỏi về tài liệu của phòng ban khác thì không được nêu cả mã."""
        return expected_id is None or self.reaches(expected_id)

    def may_waive_question(self, doc_id: str, expected_id: str | None) -> bool:
        """Bỏ một câu khỏi việc đồng bộ của `doc_id`: đúng người được chốt câu trả lời của câu đó.

        Câu không có nguồn mong đợi, hoặc không còn rõ nguồn, thì HR đang giữ `doc_id` quyết định.
        """
        if expected_id is None:
            return self.role is Role.HR and self.in_charge_of(doc_id)
        return self.may_review_answer(expected_id) and all(
            map(self.can_read, self.store.versions(expected_id))
        )

    def require_waive_question(self, doc_id: str, expected_id: str | None) -> None:
        self.require_role(DECIDERS, "bỏ câu hỏi khỏi việc đồng bộ chatbot")
        if not self.user:
            raise forbidden("Thiếu tên người quyết định. Gửi header X-KG-User.")
        if not self.may_waive_question(doc_id, expected_id):
            owners = " và ".join(self._owners(expected_id)) if expected_id else ""
            who = f"{owners} hoặc {self.arbiter}" if owners else self.arbiter
            raise forbidden(f"Chỉ {who} được bỏ câu hỏi này. Nhờ họ quyết định.")

    def require_report(self) -> None:
        self.require_role(EDITORS, "tải báo cáo")

    # Tác vụ nền và việc gửi ra ngoài

    def require_jobs(self, action: str) -> None:
        """Quản trị theo dõi được tác vụ và việc gửi ra ngoài dù vai của họ chỉ được xem."""
        if not self.administers:
            self.require_run(action)

    def may_see_job(self, doc_id: str | None, requester: str) -> bool:
        """Người ngoài phòng ban giữ tài liệu không được biết có tác vụ về nó. Quản trị thấy phần đã che."""
        is_known = doc_id is None or self.reaches(doc_id)
        return is_known or self.administers or self.user == requester

    def may_start_job(self, doc_id: str | None, is_rescan: bool) -> bool:
        doc = self.store.current_version(doc_id) if doc_id else None
        can_read = doc is None or self.can_read(doc)
        return self.role in EDITORS and can_read and (not is_rescan or self.may_update(doc_id or ""))

    def may_cancel_job(self, doc_id: str | None, requester: str) -> bool:
        """Người tạo, người phân xử của phòng ban giữ tài liệu, và quản trị."""
        is_arbiter = self.role is Role.HR and doc_id is not None and self._is_home(doc_id)
        return self.administers or is_arbiter or (self.role in EDITORS and self.user == requester)

    def require_cancel_job(self, doc_id: str | None, requester: str) -> None:
        if not self.may_cancel_job(doc_id, requester):
            who = "HR" if self.store.default_department is None else "quản trị"
            raise forbidden(f"Tác vụ này do {requester} tạo. Nhờ họ hoặc {who} hủy hoặc chạy tiếp.")

    def may_resume_job(self, doc_id: str | None, requester: str, is_rescan: bool) -> bool:
        """Khi chia phòng ban, chạy tiếp cần đúng quyền như lúc tạo, nên quản trị không tự có quyền này."""
        may_start = self.store.default_department is None or self.may_start_job(doc_id, is_rescan)
        return self.may_cancel_job(doc_id, requester) and may_start

    def require_resume_job(self, doc_id: str | None, requester: str, is_rescan: bool) -> None:
        self.require_cancel_job(doc_id, requester)
        if not self.may_resume_job(doc_id, requester, is_rescan):
            raise forbidden(f"Bạn không có quyền chạy việc này. Nhờ {requester} chạy tiếp.")

    def may_set_outbound(self, stopped: bool) -> bool:
        """Dừng là việc an toàn nên người phân xử nào cũng làm được. Mở lại thì cần quản trị."""
        return self.administers or (stopped and self.role is Role.HR)

    def require_set_outbound(self, stopped: bool) -> None:
        if not self.may_set_outbound(stopped):
            if self.role is Role.HR:
                raise forbidden("Bạn dừng được việc gửi ra ngoài, nhưng chỉ quản trị mở lại được. Nhờ họ mở.")
            raise forbidden(f"Vai trò này không được đổi công tắc gửi ra ngoài. {self.advice}")
        if not self.user:
            raise forbidden("Thiếu tên người thay đổi. Gửi header X-KG-User.")

    # Kho nguồn được đồng bộ

    def require_source(self, action: str) -> None:
        if not self.administers:
            self.require_role(DECIDERS, action)

    def require_sync(self) -> None:
        if not self.administers:
            raise forbidden(f"Vai trò này không được đồng bộ thư mục. {self.advice}")

    def may_handle_file(self, doc_id: str | None) -> bool:
        """Tệp chưa rõ thuộc tài liệu nào sẽ vào phòng ban mặc định, nên người phân xử ở đó xử lý."""
        return self.role in DECIDERS and self.in_charge_of(*([doc_id] if doc_id else []))

    def _owners(self, *doc_ids: str) -> list[str]:
        """Người phụ trách ở phiên bản hiện tại của từng tài liệu có trong kho."""
        known: Iterable[DocVersion | None] = map(self.store.current_version, doc_ids)
        return list(dict.fromkeys(doc.owner for doc in known if doc))
