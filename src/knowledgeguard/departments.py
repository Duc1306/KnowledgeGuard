"""Chia kho theo phòng ban (`KG_DEPARTMENTS`). Mặc định tắt, khi đó cả kho dùng chung như trước.

Tên phòng ban mặc định được ghi vào kho ở lần bật đầu tiên. Mọi tài liệu và tài khoản có từ trước thuộc
phòng ban đó. Quên cấu hình hoặc ghi sai tên thì máy chủ dừng lại, vì mở kho lúc đó sẽ xóa ranh giới giữa
các phòng ban mà không ai biết.
"""

from knowledgeguard.accounts import Accounts
from knowledgeguard.ingest import Role
from knowledgeguard.settings import SettingsError
from knowledgeguard.store import Store


def prepare(store: Store, accounts: Accounts | None, names: tuple[str, ...]) -> None:
    """Bật, giữ nguyên hoặc tắt việc chia phòng ban của kho theo cấu hình. Gọi một lần lúc khởi động."""
    default = store.default_department
    known = accounts.all() if accounts else []
    used = store.departments_in_use() | (accounts.departments_in_use() if accounts else set()) - {default}
    if not names:
        if default is not None:
            if used or any(account.is_admin != (account.role is Role.HR) for account in known):
                raise SettingsError(
                    f"Kho này đang chia phòng ban ({', '.join([default, *sorted(used)])}), nhưng"
                    " KG_DEPARTMENTS đang trống. Mở như vậy thì mọi HR đọc được tài liệu của mọi phòng ban."
                    f" Đặt lại KG_DEPARTMENTS với {default} đứng đầu."
                )
            store.set_default_department(None)
            if accounts:
                accounts.forget_departments()
        return
    if accounts is None:
        raise SettingsError(
            "KG_DEPARTMENTS cần đăng nhập, vì ở bản demo ai cũng tự chọn được vai. Đặt KG_AUTH=password."
        )
    if default is None:
        store.set_default_department(names[0])
        default = names[0]
    if names[0] != default:
        raise SettingsError(
            f"Phòng ban mặc định của kho này là {default}, nhưng KG_DEPARTMENTS ghi {names[0]} ở đầu. Đổi"
            f" chỗ này sẽ chuyển mọi tài liệu cũ sang phòng ban khác. Đặt {default} đứng đầu."
        )
    if missing := used - set(names):
        raise SettingsError(
            f"KG_DEPARTMENTS thiếu {', '.join(sorted(missing))}, trong khi kho còn tài liệu hoặc tài khoản"
            " thuộc phòng ban này. Thêm tên đó, hoặc chuyển chúng sang phòng ban khác trước khi bỏ."
        )
