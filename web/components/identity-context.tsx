"use client";

import { createContext, use, useSyncExternalStore } from "react";
import { api, type ApiError } from "@/lib/api";
import { HR, IDENTITIES, type Identity } from "@/lib/identity";
import { useResource } from "./use-resource";

const STORAGE_KEY = "kg-identity";
const CHANGED = "kg-identity-changed";

const IdentityContext = createContext<Identity | null>(null);
export const IdentityProvider = IdentityContext;

export function useIdentity(): Identity {
	const identity = use(IdentityContext);
	if (identity === null) throw new Error("useIdentity cần nằm trong IdentityProvider");
	return identity;
}

function subscribe(onChange: () => void) {
	window.addEventListener(CHANGED, onChange);
	window.addEventListener("storage", onChange);
	return () => {
		window.removeEventListener(CHANGED, onChange);
		window.removeEventListener("storage", onChange);
	};
}

export function selectIdentity(id: string) {
	localStorage.setItem(STORAGE_KEY, id);
	window.dispatchEvent(new Event(CHANGED));
}

function usePersona(): Identity {
	const id = useSyncExternalStore(
		subscribe,
		() => localStorage.getItem(STORAGE_KEY),
		() => null,
	);
	return IDENTITIES.find((option) => option.id === id) ?? HR;
}

async function readAccess(signal: AbortSignal): Promise<{ auth: "demo" } | { auth: "password"; identity: Identity }> {
	const { auth } = await api.health(null, signal);
	if (auth === "demo") return { auth };
	const { username, display_name, role, must_change_password, department, is_admin } = await api.session(signal);
	return {
		auth,
		identity: {
			id: username,
			user: display_name,
			role,
			demo: false,
			mustChangePassword: must_change_password,
			...(department === "" ? {} : { department }),
			isAdmin: is_admin,
		},
	};
}

type Access = { identity: Identity | null; error: ApiError | null; reload: () => void };

/** Người đang dùng. API quyết định đó là vai xem thử hay tài khoản đã đăng nhập. */
export function useAccess(enabled: boolean): Access {
	const persona = usePersona();
	const { data, error, reload } = useResource(enabled ? "access" : null, readAccess);
	return { identity: data === null ? null : data.auth === "demo" ? persona : data.identity, error, reload };
}
