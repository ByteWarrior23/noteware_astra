import type { Metadata } from "next";

import "katex/dist/katex.min.css";
import "./globals.css";
import { Providers } from "./providers"; 



export const metadata: Metadata = {
  title: "NoteWave | AI Research Copilot",
  description: "Second brain & research ecosystem powered by RAG, 3D studios, and voice immersion.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning className="dark">
      <body className="font-sans bg-black text-zinc-100">
        <Providers>
          {children}
        </Providers>
      </body>
    </html>
  );
}
