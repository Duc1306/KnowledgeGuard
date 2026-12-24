/** Lưu nội dung đã tải từ API thành file trên máy người dùng. */
export function saveFile(content: Blob, name: string) {
	const url = URL.createObjectURL(content);
	const link = document.createElement("a");
	link.href = url;
	link.download = name;
	link.click();
	URL.revokeObjectURL(url);
}
