import nextVitals from "eslint-config-next/core-web-vitals";
import nextTypescript from "eslint-config-next/typescript";

const config = [
	{ ignores: [".next/**", "next-env.d.ts"] },
	...nextVitals,
	...nextTypescript,
	{
		rules: {
			"@typescript-eslint/no-explicit-any": "error",
			"@typescript-eslint/no-non-null-assertion": "error",
		},
	},
];

export default config;
