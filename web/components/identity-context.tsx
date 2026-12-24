"use client";

import { createContext, use, useSyncExternalStore, type ReactNode } from "react";
import { HR, IDENTITIES, type Identity } from "@/lib/identity";

const STORAGE_KEY = "kg-identity";
const CHANGED = "kg-identity-changed";

const IdentityContext = createContext<Identity>(HR);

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

export function IdentityProvider({ children }: { children: ReactNode }) {
	const id = useSyncExternalStore(
		subscribe,
		() => localStorage.getItem(STORAGE_KEY),
		() => null,
	);
	const identity = IDENTITIES.find((option) => option.id === id) ?? HR;
	return <IdentityContext value={identity}>{children}</IdentityContext>;
}

export function useIdentity(): Identity {
	return use(IdentityContext);
}
