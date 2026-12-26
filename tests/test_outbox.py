"""Email thông báo: mặc định tắt, chỉ có mã việc, luôn mã hóa, và chỉ tới người còn giữ việc."""

import time
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from smtp_sandbox import CERTIFICATE, SmtpSandbox, smtp_sandbox
from test_access import markdown, upload
from test_tasks import DUE, JOINED, Site, add_people, fill

from knowledgeguard.accounts import AccountError, checked_email
from knowledgeguard.api import create_app
from knowledgeguard.deployment import salvage
from knowledgeguard.mailer import MailError, MailLine, SmtpMailer, compose
from knowledgeguard.outbound import OutboundPolicy, SmtpEndpoint
from knowledgeguard.outbox import MAX_ATTEMPTS, RETRY_AFTER
from knowledgeguard.settings import Settings, SettingsError
from knowledgeguard.tasks_api import mailer_from

ENV = {
    "KG_SMTP_HOST": "127.0.0.1",
    "KG_EMAIL_FROM": "kg@congty.vn",
    "KG_EMAIL_DOMAINS": "congty.vn",
}
ORIGIN = "https://kg.congty.vn"
ALLOWED = OutboundPolicy(frozenset({"email"}))


def endpoint(box: SmtpSandbox | None = None, **env: str) -> SmtpEndpoint:
    port = {"KG_SMTP_PORT": str(box.port)} if box else {}
    found = SmtpEndpoint.from_env(ENV | port | env)
    assert found
    return found


@pytest.fixture(autouse=True)
def trusted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SSL_CERT_FILE", str(CERTIFICATE))
    monkeypatch.setenv("KG_SMTP_PASSWORD", "mật khẩu thư")


@pytest.fixture
def box() -> Iterator[SmtpSandbox]:
    with smtp_sandbox() as box:
        yield box


class MailSite(Site):
    """Như `Site`, có kênh email tới máy chủ thư giả. An có địa chỉ, Bình thì không."""

    def __init__(self, folder: Path, box: SmtpSandbox, outbound: OutboundPolicy = ALLOWED) -> None:
        add_people(folder / "kho.db")
        super().__init__(folder / "kho.db", smtp=endpoint(box), outbound=outbound)
        self.now = super().clock()
        self["lan"].patch("/api/accounts/an", json={"email": "an@congty.vn"})

    def clock(self):  # noqa: ANN201
        return getattr(self, "now", None) or super().clock()

    def post(self) -> None:
        self.app.state.notifier.step()

    def emails(self) -> list[tuple[str, str]]:
        return self.rows("SELECT username, status FROM outbox WHERE channel = 'email' ORDER BY id")


def as_server(monkeypatch: pytest.MonkeyPatch) -> None:
    """Chế độ server đòi cookie https, nên ở đây chỉ mở phần chọn kênh thư như ở chế độ đó."""
    monkeypatch.setattr(
        "knowledgeguard.tasks_api.mailer_from",
        lambda settings: mailer_from(Settings(**{**vars(settings), "mode": "server", "public_url": ORIGIN})),
    )


@pytest.fixture
def site(tmp_path: Path, box: SmtpSandbox, monkeypatch: pytest.MonkeyPatch) -> Iterator[MailSite]:
    as_server(monkeypatch)
    site = MailSite(tmp_path, box)
    fill(site)
    yield site
    site.service.store.close()
    site.app.state.accounts.close()


def test_email_carries_only_the_code_the_deadline_and_a_link(site: MailSite, box: SmtpSandbox) -> None:
    case_id = site.case()["case_id"]
    assert box.connections == 0, "chỉ luồng nền mới gửi thư"

    site.post()
    site.post()

    [mail] = box.inbox
    assert (mail.recipients, mail.is_encrypted) == (["an@congty.vn"], True)
    text = mail.message.get_content()
    for part in (case_id, "Việc mới", DUE.strftime("%d/%m/%Y"), f"{ORIGIN}/?case={case_id}"):
        assert part in text
    whole = mail.raw.decode() + text + str(mail.message["Subject"])
    for secret in ("FAQ", "P-02", "ngày/tuần", JOINED, "An (", "Binh", "Tài liệu"):
        assert secret not in whole.replace("Nội dung tài liệu không được gửi", "")
    assert not mail.message.is_multipart()
    assert site.emails() == [("an", "sent")]


def test_nothing_is_sent_by_default(tmp_path: Path, box: SmtpSandbox) -> None:
    add_people(tmp_path / "kho.db")
    site = Site(tmp_path / "kho.db")
    site["lan"].patch("/api/accounts/an", json={"email": "an@congty.vn"})
    fill(site)
    site.app.state.notifier.step()

    assert site.rows("SELECT DISTINCT channel, status FROM outbox") == [("app", "sent")]
    shown = site["lan"].get("/api/outbox").json()
    assert shown["problem"] and shown["counts"]["waiting"] == 0
    assert Settings.from_env({}).smtp is None


def test_declared_server_without_permission_sends_nothing(
    tmp_path: Path, box: SmtpSandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    as_server(monkeypatch)
    site = MailSite(tmp_path, box, OutboundPolicy(frozenset({"chatbot"})))
    fill(site)
    site.post()

    assert (site.emails(), box.connections) == ([], 0)
    assert "KG_OUTBOUND_PROVIDERS" in site["lan"].get("/api/outbox").json()["problem"]


def test_email_permission_does_not_open_the_llm() -> None:
    assert ALLOWED.is_on and not ALLOWED.allows_llm


def test_hr_switch_holds_the_mail(site: MailSite, box: SmtpSandbox) -> None:
    switch = {"stopped": True, "note": "kiểm tra"}
    site["lan"].put("/api/outbound/stop", json=switch)
    site.post()
    assert (box.connections, site.emails()) == (0, [("an", "waiting")])

    site["lan"].put("/api/outbound/stop", json={**switch, "stopped": False})
    site.post()
    assert len(box.inbox) == 1


@pytest.mark.parametrize(
    "change", ["transferred", "settled", "locked", "unit", "address", "domain", "closed"]
)
def test_person_who_no_longer_holds_the_task_gets_no_mail(
    site: MailSite, box: SmtpSandbox, change: str
) -> None:
    """Quyền được xét lại ngay trước khi gửi, không theo lúc thông báo được ghi."""
    if change == "transferred":
        site.transfer("an", "binh")
    elif change == "settled":
        site.decide("binh", "exception")
    elif change == "closed":
        site["lan"].put("/api/documents/P-01/versions/v1/access", json={"visible_to": ["hr"]})
    else:
        fields = {
            "locked": {"active": False},
            "unit": {"unit": "Phòng khác"},
            "address": {"email": ""},
            "domain": {"email": "an@noikhac.vn"},
        }
        site.account("an", **fields[change])

    site.post()

    assert box.connections == 0
    assert site.emails()[0] == ("an", "dropped")


def test_each_absence_sends_hr_one_mail(site: MailSite, box: SmtpSandbox) -> None:
    site["lan"].patch("/api/accounts/lan", json={"email": "lan@congty.vn"})
    site.transfer("an", "binh")
    site.post()
    before = len(box.inbox)

    for active, sent in ((False, 1), (True, 1), (False, 2)):
        site.account("binh", active=active)
        for _ in range(2):
            site.app.state.notifier.recheck()
            site.post()
        assert len(box.inbox) - before == sent


def test_several_tasks_go_in_one_mail(site: MailSite, box: SmtpSandbox) -> None:
    site.on(DUE + timedelta(days=1))
    site.now = site.now + timedelta(days=8)
    site.account("tu", email="tu@congty.vn")
    for doc_id in ("F-1", "F-2"):
        upload(site["lan"], markdown(doc_id, 2, owner="Phòng Chính sách"))
    site["lan"].post("/api/scans", json={"doc_id": "P-02", "as_of": "2027-01-12"})
    site.post()

    [mail] = [mail for mail in box.inbox if mail.recipients == ["tu@congty.vn"]]
    assert mail.message["Subject"] == "KnowledgeGuard: 3 việc cần xem"
    assert mail.message.get_content().count("Mã vụ việc") == 3
    assert "Việc quá hạn" in mail.message.get_content()


def test_temporary_refusal_is_retried_a_few_times_then_waits_for_hr(site: MailSite, box: SmtpSandbox) -> None:
    box.replies = ["451 thu lai sau"] * MAX_ATTEMPTS
    for attempt in range(MAX_ATTEMPTS):
        site.post()
        site.post()  # chưa tới lượt thì không gửi thêm
        assert box.connections == attempt + 1
        site.now += RETRY_AFTER * 2 ** (attempt + 1)
    site.post()
    assert box.connections == MAX_ATTEMPTS and box.inbox == []

    shown = site["lan"].get("/api/outbox").json()
    [problem] = shown["problems"]
    assert (problem["status"], problem["username"], "451" in problem["problem"]) == ("failed", "an", True)
    assert "congty.vn" not in problem["problem"]

    assert site["an"].post(f"/api/outbox/{problem['id']}/retry").status_code == 403
    assert site["lan"].post(f"/api/outbox/{problem['id']}/retry").json()["counts"]["waiting"] == 1
    site.post()
    assert len(box.inbox) == 1
    assert site["lan"].post(f"/api/outbox/{problem['id']}/retry").status_code == 409


def test_unknown_address_is_not_tried_again(site: MailSite, box: SmtpSandbox) -> None:
    box.replies = ["550 khong co"]
    site.post()
    site.now += timedelta(days=1)
    site.post()
    assert (box.connections, site.emails()) == (1, [("an", "failed")])


def test_mail_interrupted_by_a_crash_keeps_its_identity(
    site: MailSite, box: SmtpSandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    class PowerCut(BaseException):
        pass

    def cut(*_: object) -> None:
        raise PowerCut

    with monkeypatch.context() as patch:
        patch.setattr(site.service.outbox, "finish", cut)
        with pytest.raises(PowerCut):
            site.post()
    site.post()
    assert len(box.inbox) == 1, "chưa tới lượt thử lại"
    site.now += RETRY_AFTER * 2
    site.post()

    first, second = box.inbox
    assert first.message["Message-ID"] == second.message["Message-ID"]


def test_turning_email_off_drops_what_was_waiting(site: MailSite) -> None:
    site.app.state.notifier.use(None)
    assert site.emails() == [("an", "dropped")]


# Kết nối


LINE = MailLine("VV-1", "opened", date(2027, 1, 11))


def test_connection_is_encrypted_from_the_start_when_asked() -> None:
    with smtp_sandbox(wrapped=True) as box:
        SmtpMailer(endpoint(box, KG_SMTP_SECURITY="tls"), "", ORIGIN).send("an@congty.vn", "k", [LINE])
    assert box.inbox[0].is_encrypted


def test_password_is_only_used_after_encryption(box: SmtpSandbox) -> None:
    SmtpMailer(endpoint(box, KG_SMTP_USER="kg"), "mat-khau", ORIGIN).send("an@congty.vn", "k", [LINE])
    assert box.inbox[0].user and box.inbox[0].is_encrypted


def test_server_without_tls_gets_nothing() -> None:
    with smtp_sandbox(offers_tls=False) as box, pytest.raises(MailError, match="TLS"):
        SmtpMailer(endpoint(box), "", ORIGIN).send("an@congty.vn", "k", [LINE])
    assert box.inbox == []


def test_unknown_certificate_gets_nothing(box: SmtpSandbox, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SSL_CERT_FILE")
    with pytest.raises(MailError, match="chứng chỉ"):
        SmtpMailer(endpoint(box), "", ORIGIN).send("an@congty.vn", "k", [LINE])
    assert box.inbox == []


@pytest.mark.parametrize("address", ["an@congty.vn\r\nBcc: ke-xau@noikhac.vn", "an@congty.vn\nX: y"])
def test_address_can_not_add_a_header(address: str) -> None:
    with pytest.raises(ValueError):
        compose("kg@congty.vn", address, "k", [LINE], ORIGIN)
    with pytest.raises(AccountError):
        checked_email(address)


@pytest.mark.parametrize(
    "address",
    ["an", "an@", "an@congty", "a,b@congty.vn", '"an"@congty.vn', "An <an@congty.vn>", "ân@congty.vn"],
)
def test_account_takes_only_one_plain_address(address: str) -> None:
    with pytest.raises(AccountError, match="email"):
        checked_email(address)


@pytest.mark.parametrize(
    ("address", "is_allowed"),
    [
        ("an@congty.vn", True),
        ("an@CONGTY.VN", True),
        ("an@con.congty.vn", False),
        ("an@congty.vn.noikhac.vn", False),
        ("an@xcongty.vn", False),
    ],
)
def test_only_named_domains_receive_mail(address: str, is_allowed: bool) -> None:
    assert endpoint().allows(address) is is_allowed


# Cấu hình


@pytest.mark.parametrize(
    ("change", "name"),
    [
        ({"KG_SMTP_SECURITY": "none"}, "KG_SMTP_SECURITY"),
        ({"KG_SMTP_PORT": "abc"}, "KG_SMTP_PORT"),
        ({"KG_EMAIL_DOMAINS": ""}, "KG_EMAIL_DOMAINS"),
        ({"KG_EMAIL_DOMAINS": "*"}, "KG_EMAIL_DOMAINS"),
        ({"KG_EMAIL_FROM": "kg@congty.vn\nBcc: x@y.vn"}, "KG_EMAIL_FROM"),
        ({"KG_SMTP_HOST": "smtp://congty"}, "KG_SMTP_HOST"),
    ],
)
def test_unsafe_mail_settings_stop_startup(change: dict[str, str], name: str) -> None:
    with pytest.raises(SettingsError, match=name):
        Settings.from_env(ENV | change)


def test_server_lists_a_mail_problem_next_to_the_others() -> None:
    _, broken = salvage({**ENV, "KG_SMTP_SECURITY": "none", "KG_MAX_USD": "abc"})
    assert set(broken) == {"KG_SMTP_HOST", "KG_MAX_USD"}
    good, broken = salvage({**ENV, "KG_SMTP_PASSWORD": "x"})
    assert good.smtp == endpoint() and broken == {}


def test_email_needs_the_public_address(tmp_path: Path) -> None:
    with pytest.raises(SettingsError, match="KG_MODE=server"):
        create_app(Settings(db=str(tmp_path / "x.db"), auth="password", smtp=endpoint(), outbound=ALLOWED))
    assert not (tmp_path / "x.db").exists()


def test_mail_user_needs_a_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("KG_SMTP_PASSWORD")
    settings = Settings(mode="server", public_url=ORIGIN, smtp=endpoint(KG_SMTP_USER="kg"), outbound=ALLOWED)
    with pytest.raises(SettingsError, match="KG_SMTP_PASSWORD"):
        mailer_from(settings)


def test_background_thread_sends_without_anyone_opening_a_page(site: MailSite, box: SmtpSandbox) -> None:
    with TestClient(site.app):
        for _ in range(200):
            if box.inbox:
                break
            time.sleep(0.05)
    assert len(box.inbox) == 1
