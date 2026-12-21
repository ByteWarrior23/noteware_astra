"use client";
import Wave from "@/components/Wave";
import { documentTypes } from "@/lib/api";

import React, { useState, useEffect } from "react";
import { useTheme } from "next-themes";
import { 
  Sun, Moon, UploadCloud, Loader2, BookOpen,
  Headphones, LayoutList, Zap, ShieldCheck, ArrowRight, Key
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog";

interface LandingPageProps {
  onEnter: () => void;
  onUploadFile: (file: File) => Promise<void>;
  isUploading: boolean;
  apiKey: string;
  onUpdateApiKey: (key: string) => void;
}

export default function LandingPage({
  onEnter,
  onUploadFile,
  isUploading,
  apiKey,
  onUpdateApiKey,
}: LandingPageProps) {
  const { setTheme, theme } = useTheme();
  const [mounted, setMounted] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const [tempApiKey, setTempApiKey] = useState(apiKey);
  const [isKeyDialogOpen, setIsKeyDialogOpen] = useState(false);

  useEffect(() => {
    setMounted(true);
  }, []);

  const onDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const onDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
  };

  const onDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer.files?.length > 0) {
      const file = e.dataTransfer.files[0];
      onUploadFile(file);
    }
  };

  const onFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      const file = e.target.files[0];
      onUploadFile(file);
    }
  };

  const handleSaveApiKey = () => {
    onUpdateApiKey(tempApiKey);
    setIsKeyDialogOpen(false);
  };

  return (
    <div className="min-h-screen flex flex-col bg-white dark:bg-black text-zinc-900 dark:text-zinc-100 font-sans selection:bg-zinc-800 selection:text-white">
      {/* HEADER */}
      <header className="h-16 flex items-center justify-between px-4 md:px-10 border-b border-zinc-200 dark:border-zinc-900 bg-white dark:bg-black z-20">
        <div className="flex items-center gap-2.5">
          <div className="h-7 w-7 rounded-xl bg-black dark:bg-white flex items-center justify-center text-white dark:text-black font-bold text-xs shadow-lg">
            <Zap className="w-4 h-4 fill-current" />
          </div>
          <span className="font-bold text-base tracking-tight">NoteWave</span>
          <span className="hidden md:inline text-[10px] px-2 py-0.5 rounded-full bg-zinc-100 dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-800 text-zinc-400 font-mono">
            RAG Copilot
          </span>
        </div>

        <div className="flex items-center gap-2">
          <Dialog open={isKeyDialogOpen} onOpenChange={setIsKeyDialogOpen}>
            <DialogTrigger asChild>
              <Button
                aria-label="Configure API key"
                variant="ghost"
                size="sm"
                className="text-xs text-zinc-600 dark:text-zinc-300 dark:hover:text-white gap-1.5 h-8 rounded-full border border-zinc-800/80"
              >
                <Key className="w-3.5 h-3.5" />
                <span className="hidden sm:inline">API Key</span>
              </Button>
            </DialogTrigger>
            <DialogContent className="dark:bg-zinc-950 dark:border-zinc-800">
              <DialogHeader>
                <DialogTitle>Configure Google Gemini Key</DialogTitle>
              </DialogHeader>
              <div className="space-y-4 mt-2">
                <p className="text-xs text-zinc-400">
                  Optional Gemini key for this session. Leave it blank to use your server configuration.
                </p>
                <Input
                  type="password"
                  value={tempApiKey}
                  onChange={(e) => setTempApiKey(e.target.value)}
                  placeholder="AIzaSy... or AQ..."
                  className="bg-zinc-900 border-zinc-800 font-mono text-xs"
                />
                <Button onClick={handleSaveApiKey} className="w-full bg-white text-black font-semibold text-xs">
                  Save Credentials
                </Button>
              </div>
            </DialogContent>
          </Dialog>

          <Button
            variant="ghost"
            size="icon"
            onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            aria-label="Switch color theme" className="h-8 w-8 icon-btn"
          >
            {mounted ? (theme === "dark" ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />) : null}
          </Button>

          <Button
            onClick={onEnter}
            variant="outline"
            className="group rounded-full text-xs font-semibold h-9 px-4 bg-black text-white dark:bg-white dark:text-black dark:hover:bg-zinc-200 hover:bg-zinc-800 hover:text-white"
          >
            Open Dashboard <ArrowRight className="w-3.5 h-3.5 ml-1.5 motion-safe:transition-transform motion-safe:group-hover:translate-x-1" />
          </Button>
        </div>
      </header>

      <main className="flex-1 grid place-items-center px-5 py-10 relative overflow-hidden">
        <Wave />
        <div className="relative text-center max-w-3xl mx-auto w-full flex flex-col items-center gap-8">
          <div className="wave-enter space-y-5">
            <div className="flex justify-center items-center gap-3 text-[10px] font-mono uppercase tracking-[.24em] text-zinc-600 dark:text-zinc-400">
              <span className="wave-meter" aria-hidden="true"><i /><i /><i /><i /><i /></span>
              Research workspace
            </div>
            <h1 className="wave-title font-semibold text-black dark:text-white">
              Chat with your<br />documents.
            </h1>
            <p className="text-sm sm:text-base text-zinc-600 dark:text-zinc-400 max-w-md mx-auto leading-relaxed">
              Ask a question, check the source, then turn the answer into notes, flashcards or a podcast.
            </p>
          </div>

          <div
            onDragOver={onDragOver}
            onDragLeave={onDragLeave}
            onDrop={onDrop}
            className={`wave-drop wave-enter w-full max-w-lg py-7 px-4 rounded-3xl relative border border-dashed border-zinc-400 dark:border-zinc-700 bg-white dark:bg-black ${isDragging ? "is-dragging" : ""}`}
          >
            <div className="wave-stack" aria-hidden="true">
              <span /><span /><span>
                {isUploading ? <Loader2 className="w-6 h-6 animate-spin" /> : <UploadCloud className="w-6 h-6" />}
              </span>
            </div>
            <p aria-live="polite" className="text-[15px] font-semibold mt-4">
              {isUploading ? "Reading and indexing your document…" : "Drop a file here or click to browse"}
            </p>
            <p className="mt-1.5 text-xs text-zinc-600 dark:text-zinc-400">PDF · Word · Text · Markdown · CSV · Images</p>
            <input
              type="file"
              aria-label="Upload a document or image"
              accept={documentTypes}
              onChange={onFileChange}
              disabled={isUploading}
              className="absolute inset-0 w-full h-full opacity-0 cursor-pointer disabled:cursor-wait"
            />
          </div>

          <ul className="wave-tools wave-enter grid grid-cols-2 sm:grid-cols-4 gap-2 w-full max-w-xl">
            {[
              { name: "Study notes", Icon: BookOpen },
              { name: "Flashcards", Icon: LayoutList },
              { name: "Podcast", Icon: Headphones },
              { name: "Verified Vault", Icon: ShieldCheck },
            ].map(({ name, Icon }) => (
              <li key={name} className="flex items-center justify-center gap-2 py-2 text-xs text-zinc-700 dark:text-zinc-300">
                <Icon className="w-4 h-4" />{name}
              </li>
            ))}
          </ul>
        </div>
      </main>

      {/* FOOTER */}
      <footer className="py-4 border-t border-zinc-200 dark:border-zinc-900 bg-white/80 dark:bg-black/80 backdrop-blur-sm z-20">
        <div className="max-w-6xl mx-auto px-6 flex flex-col md:flex-row items-center justify-between gap-4 text-xs text-zinc-500">
          <div className="flex items-center gap-2">
            <span className="font-semibold text-zinc-900 dark:text-zinc-200">NoteWave</span>
            <span>/ Document research</span>
          </div>
          <div className="flex items-center gap-4">
            <button onClick={onEnter} className="hover:text-zinc-900 dark:hover:text-white transition-colors">
              Launch Workspace
            </button>
          </div>
        </div>
      </footer>
    </div>
  );
}
