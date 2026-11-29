import "./globals.css";
import ClientShell from "@/components/layout/ClientShell";

export const metadata = {
  title: "X Intelligence — Twitter/X AI Sentiment Intelligence Platform",
  description:
    "Enterprise social listening and AI sentiment intelligence platform. Analyze X/Twitter conversations, public opinion, triage urgency, and customer feedback in real-time.",
};

export default function RootLayout({ children }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link
          rel="preconnect"
          href="https://fonts.gstatic.com"
          crossOrigin="anonymous"
        />
      </head>
      <body>
        <ClientShell>{children}</ClientShell>
      </body>
    </html>
  );
}
