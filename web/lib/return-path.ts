export const LOGIN_PATH = "/dang-nhap";
export const RETURN_PARAM = "tiep";
export const CHANGED_PARAM = "da-doi-mat-khau";

const PROBE = "http://noi-bo.invalid";

/** Nơi quay về sau khi đăng nhập. Mọi giá trị không phải đường dẫn trong chính trang này đều đổi thành "/". */
export function safeReturnPath(raw: string | null): string {
	if (raw === null || !raw.startsWith("/") || !URL.canParse(raw, PROBE)) return "/";
	const { origin, pathname, search } = new URL(raw, PROBE);
	// "/.//khac.example" được rút gọn thành "//khac.example", tức là một trang khác.
	if (origin !== PROBE || pathname.startsWith("//") || pathname === LOGIN_PATH) return "/";
	return pathname + search;
}

/**
 * Mở `path` bằng cách tải lại cả trang. Đổi người dùng thì phải làm vậy, để bộ nhớ của trình duyệt không còn
 * dữ liệu và ghi chú dở của người trước.
 */
export function openFresh(path: string) {
	window.location.assign(path);
}

export function loginHref(from: string): string {
	const path = safeReturnPath(from);
	return path === "/" ? LOGIN_PATH : `${LOGIN_PATH}?${new URLSearchParams({ [RETURN_PARAM]: path })}`;
}
