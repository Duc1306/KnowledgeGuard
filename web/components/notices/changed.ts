const CHANGED = "kg-notices-changed";

/** Báo cho số đếm trên thanh điều hướng biết là thông báo vừa được đọc. */
export function announceNoticesChanged() {
	window.dispatchEvent(new Event(CHANGED));
}

export function onNoticesChanged(listener: () => void) {
	window.addEventListener(CHANGED, listener);
	return () => window.removeEventListener(CHANGED, listener);
}
