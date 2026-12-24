import type { Metadata, Viewport } from "next";
import { Archivo, Tinos } from "next/font/google";
import type { ReactNode } from "react";
import { Shell } from "@/components/shell";
import "./globals.css";

const tinos = Tinos({
	subsets: ["vietnamese", "latin"],
	weight: ["400", "700"],
	variable: "--font-tinos",
});

const archivo = Archivo({ subsets: ["vietnamese", "latin"], variable: "--font-archivo" });

export const metadata: Metadata = {
	title: { default: "Hàng chờ | KnowledgeGuard", template: "%s | KnowledgeGuard" },
	description: "Đối chiếu tài liệu nhân sự với chính sách mới và quyết định sửa hay giữ.",
};

export const viewport: Viewport = { themeColor: "#e6ebee" };

export default function RootLayout({ children }: { children: ReactNode }) {
	return (
		<html lang="vi" className={`${tinos.variable} ${archivo.variable}`}>
			<body>
				<Shell>{children}</Shell>
			</body>
		</html>
	);
}
