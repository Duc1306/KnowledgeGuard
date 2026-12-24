import { NextResponse, type NextRequest } from "next/server";

/**
 * Chuyển `/api` sang FastAPI. Đặt ở đây thay vì `rewrites` trong next.config.ts, vì `rewrites` ghi cứng
 * địa chỉ lúc build còn chỗ này đọc `KG_API_URL` lúc chạy.
 */
export function proxy({ nextUrl }: NextRequest) {
	const api = process.env.KG_API_URL ?? "http://127.0.0.1:8000";
	return NextResponse.rewrite(new URL(nextUrl.pathname + nextUrl.search, api));
}

export const config = { matcher: "/api/:path*" };
