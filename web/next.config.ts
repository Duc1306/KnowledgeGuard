import type { NextConfig } from "next";

const config: NextConfig = {
	devIndicators: false,
	turbopack: { root: import.meta.dirname },
	experimental: {
		// Một lượt quét bằng LLM có thể dài hơn 30 giây mặc định của proxy.
		proxyTimeout: 10 * 60 * 1000,
	},
};

export default config;
