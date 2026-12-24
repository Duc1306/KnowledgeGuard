import Link from "next/link";
import { Notice } from "@/components/notice";

export default function NotFound() {
	return (
		<Notice title="Không có trang này">
			<Link href="/">Mở hàng chờ</Link>
		</Notice>
	);
}
