import type { Metadata } from "next";
import { ChatbotScreen } from "@/components/chatbot/chatbot-screen";

export const metadata: Metadata = { title: "Kiểm tra chatbot" };

export default function Page() {
	return <ChatbotScreen />;
}
