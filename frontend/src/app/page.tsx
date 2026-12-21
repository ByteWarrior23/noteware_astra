"use client";
import Wave from "@/components/Wave";

import React, { useState, useRef, useEffect } from "react";
import MathText from "@/components/MathText";
import { useTheme } from "next-themes";
import axios from "axios";
import { 
  Bot, User, Mic, ArrowUp, Loader2, ChevronLeft, ChevronRight, 
  Maximize2, Minimize2, Sparkles, FileText, CheckCircle2 
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import { Input } from "@/components/ui/input";

import SidebarLeft, { DocumentItem } from "@/components/dashboard/SidebarLeft";
import SidebarRight, { StudioType } from "@/components/dashboard/SidebarRight";
import CommandPalette from "@/components/dashboard/CommandPalette";
import LandingPage from "@/components/landing/LandingPage";
import { COMMANDS, Command } from "@/lib/commands";
import { API_BASE, getApiErrorMessage } from "@/lib/api";
import { ToastContainer, ToastMessage } from "@/components/ui/toast";
import type { QuizQuestion } from "@/components/dashboard/studios/QuizStudio";
import type { Flashcard } from "@/components/dashboard/studios/FlashcardsStudio";
import type { ScriptLine } from "@/components/dashboard/studios/PodcastStudio";
import type { DebateTurn } from "@/components/dashboard/studios/DebateStudio";
import type { VaultAudit } from "@/components/dashboard/studios/VaultStudio";

interface Source {
  number: number;
  filename: string;
  page: number | null;
  section: string;
  excerpt: string;
}

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  sources?: Source[];
}

interface StudioData {
  podcast: ScriptLine[];
  flashcards: Flashcard[];
  debate: DebateTurn[];
  vault: VaultAudit;
  quiz: QuizQuestion[];
  summary: string;
  notes: string;
}

type Task = keyof StudioData;
const resultKeys: Record<Task, string> = {
  podcast: "script", flashcards: "flashcards", debate: "transcript",
  quiz: "questions", summary: "summary", notes: "notes", vault: "",
};

export default function RootPage() {
  const { setTheme, theme } = useTheme();
  const [mounted, setMounted] = useState(false);
  const [hasEntered, setHasEntered] = useState(false);

  // --- CORE STATE ---
  const [apiKey, setApiKey] = useState("");
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [activeDoc, setActiveDoc] = useState<DocumentItem | null>(null);
  const [chats, setChats] = useState<Record<string, ChatMessage[]>>({});
  const [results, setResults] = useState<Record<string, Partial<StudioData>>>({});
  const [pending, setPending] = useState<Record<string, boolean>>({});
  const docId = activeDoc?.document_id ?? "";
  const messages = chats[docId] ?? [];
  const data = results[docId] ?? {};
  const busy = (task: Task) => !!pending[`${docId}:${task}`];
  const [input, setInput] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [chatStatus, setChatStatus] = useState("");

  // --- APPLICATION SETTINGS ---
  const [appSettings, setAppSettings] = useState({
    focusMode: false,
    autoAudit: false,
    spacedRepetition: false,
  });

  const [toasts, setToasts] = useState<ToastMessage[]>([]);
  const toastIdRef = useRef(0);

  const showToast = (message: string, type: ToastMessage["type"] = "info") => {
    const id = ++toastIdRef.current;
    setToasts((prev) => [...prev, { id, message, type }]);
  };

  const dismissToast = (id: number) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  };

  // --- STUDIO STATES ---
  const [activeStudio, setActiveStudio] = useState<StudioType>("none");
  // --- UI STATES ---
  const [showLeftSidebar, setShowLeftSidebar] = useState(true);
  const [showRightSidebar, setShowRightSidebar] = useState(true);
  const [leftSidebarWide, setLeftSidebarWide] = useState(false);
  const [rightSidebarWide, setRightSidebarWide] = useState(false);
  const [isUploadOpen, setIsUploadOpen] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [filteredCommands, setFilteredCommands] = useState<Command[]>([]);
  const [selectedCommandIndex, setSelectedCommandIndex] = useState(0);

  const messagesEndRef = useRef<HTMLDivElement>(null);

  // Scroll chat to bottom
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, isLoading]);

  // Load persistence
  useEffect(() => {
    setMounted(true);
    const savedSettings = localStorage.getItem("notewave_settings");
    if (savedSettings) {
      try {
        setAppSettings(JSON.parse(savedSettings));
      } catch (e) {
        console.error("Failed to load settings", e);
      }
    }

    // Sync documents from backend
    axios.get(`${API_BASE}/api/documents`)
      .then((res) => {
        const backendDocs = res.data?.documents;
        if (Array.isArray(backendDocs)) {
          setDocuments(backendDocs);
          setActiveDoc(backendDocs[0] ?? null);
          if (backendDocs.length) setHasEntered(true);
        }
      })
      .catch((error) => showToast(getApiErrorMessage(error), "error"));
  }, []);

  // Sync settings
  useEffect(() => {
    if (mounted) {
      localStorage.setItem("notewave_settings", JSON.stringify(appSettings));
    }
  }, [appSettings, mounted]);

  const updateApiKey = (key: string) => setApiKey(key.trim());

  async function generate(task: Task, count = 5, id = docId) {
    if (!id) return showToast("Select a document first.", "error");
    const key = `${id}:${task}`;
    if (pending[key]) return;
    setPending((prev) => ({ ...prev, [key]: true }));
    try {
      const response = await axios.post(`${API_BASE}/api/${task}`, {
        fileId: id, api_key: apiKey, count,
      });
      const value = task === "vault" ? response.data : response.data[resultKeys[task]];
      if (!value) throw new Error("Missing studio result.");
      setResults((prev) => ({ ...prev, [id]: { ...prev[id], [task]: value } }));
    } catch (error) {
      showToast(getApiErrorMessage(error), "error");
    } finally {
      setPending((prev) => ({ ...prev, [key]: false }));
    }
  }

  function openStudio(studio: StudioType) {
    setActiveStudio(studio);
    setShowRightSidebar(true);
    if (studio in resultKeys && studio !== "quiz" && !data[studio as Task]) {
      void generate(studio as Task);
    }
  }

  function handleSwitchFile(doc: DocumentItem) {
    setActiveDoc(doc);
    setInput("");
    setActiveStudio("none");
  }

  async function processUpload(file: File) {
    setIsUploading(true);
    const form = new FormData();
    form.append("file", file);
    if (apiKey) form.append("api_key", apiKey);
    try {
      const response = await axios.post(`${API_BASE}/api/upload`, form);
      const doc: DocumentItem = response.data;
      setDocuments((prev) => [doc, ...prev.filter((item) => item.id !== doc.id)]);
      handleSwitchFile(doc);
      setHasEntered(true);
      setIsUploadOpen(false);
      showToast(response.data.warning || `Indexed ${doc.chunks} chunks.`, "info");
      if (appSettings.autoAudit) await generate("vault", 5, doc.document_id);
    } catch (error) {
      showToast(getApiErrorMessage(error), "error");
    } finally {
      setIsUploading(false);
    }
  }

  async function handleDeleteFile(event: React.MouseEvent, doc: DocumentItem) {
    event.stopPropagation();
    try {
      await axios.delete(`${API_BASE}/api/documents/${doc.document_id}`);
      const remaining = documents.filter((item) => item.id !== doc.id);
      setDocuments(remaining);
      setChats((prev) => ({ ...prev, [doc.document_id]: [] }));
      setResults((prev) => ({ ...prev, [doc.document_id]: {} }));
      if (doc.document_id === docId) {
        setActiveDoc(remaining[0] ?? null);
        setActiveStudio("none");
      }
    } catch (error) {
      showToast(getApiErrorMessage(error), "error");
    }
  }

  function executeCommand(cmd: Command) {
    setFilteredCommands([]);
    setInput("");
    openStudio(cmd.id as StudioType);
  }

  const handleInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const val = e.target.value;
    setInput(val);
    if (val.startsWith("/")) {
      const query = val.slice(1).toLowerCase();
      setFilteredCommands(
        COMMANDS.filter((c) => c.id.includes(query) || c.label.includes(query))
      );
      setSelectedCommandIndex(0);
    } else {
      setFilteredCommands([]);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (filteredCommands.length > 0) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setSelectedCommandIndex((prev) => (prev + 1) % filteredCommands.length);
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setSelectedCommandIndex((prev) => (prev - 1 + filteredCommands.length) % filteredCommands.length);
      } else if (e.key === "Enter") {
        e.preventDefault();
        executeCommand(filteredCommands[selectedCommandIndex]);
      } else if (e.key === "Escape") {
        setFilteredCommands([]);
      }
    }
  };

  // --- SEND CHAT MESSAGE ---
  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const query = input.trim();
    if (!query || !activeDoc || isLoading) return;
    const history: ChatMessage[] = [...messages, { role: "user", content: query }];
    const saveChat = (chat: ChatMessage[]) => setChats((prev) => ({ ...prev, [docId]: chat }));
    saveChat(history);
    setInput("");
    setIsLoading(true);
    setChatStatus("Searching documents...");
    try {
      const response = await axios.post(`${API_BASE}/api/chat`, {
        messages: history.slice(-12).map(({ role, content }) => ({ role, content })),
        fileId: docId,
        api_key: apiKey,
      });
      const jobId = response.data.job_id;
      const deadline = Date.now() + 300000;
      while (Date.now() < deadline) {
        await new Promise((resolve) => setTimeout(resolve, 900));
        const { data } = await axios.get(`${API_BASE}/api/chat/status/${jobId}`);
        if (data.status === "done") {
          saveChat([...history, { role: "assistant", content: data.content, sources: data.sources }]);
          return;
        }
        setChatStatus(data.message);
      }
      throw new Error("Timed out waiting for an answer.");
    } catch (error) {
      showToast(getApiErrorMessage(error), "error");
    } finally {
      setIsLoading(false);
      setChatStatus("");
    }
  };

  const textStudio = activeStudio === "notes" ? "notes" : "summary";
  if (!mounted) return null;

  // Render Landing Page if user has no documents or chooses to land
  if (!hasEntered) {
    return (
      <>
      <LandingPage
        onEnter={() => setHasEntered(true)}
        onUploadFile={processUpload}
        isUploading={isUploading}
        apiKey={apiKey}
        onUpdateApiKey={updateApiKey}
      />
      <ToastContainer toasts={toasts} onDismiss={dismissToast} />
      </>
    );
  }

  return (
    <div
      className={`h-screen flex bg-white dark:bg-black overflow-hidden font-sans transition-all duration-700 ${
        appSettings.focusMode ? "grayscale-[0.8] brightness-90" : ""
      }`}
    >
      {/* LEFT SIDEBAR: SOURCES & LIBRARY */}
      <SidebarLeft
        documents={documents}
        activeDoc={activeDoc}
        isUploading={isUploading}
        isUploadOpen={isUploadOpen}
        setIsUploadOpen={setIsUploadOpen}
        handleUploadForm={processUpload}
        handleSwitchFile={handleSwitchFile}
        handleDeleteFile={handleDeleteFile}
        setTheme={setTheme}
        theme={theme}
        showLeftSidebar={showLeftSidebar}
        isWide={leftSidebarWide}
        toggleSidebar={() => setShowLeftSidebar(!showLeftSidebar)}
        onOpenSettings={() => {
          setActiveStudio("settings");
          setShowRightSidebar(true);
        }}
      />

      {/* CENTER STAGE: COPILOT CHAT */}
      <div className="flex-1 flex flex-col h-full bg-white dark:bg-black relative overflow-hidden transition-all duration-300 min-w-0">
        {/* HEADER BAR */}
        <header className="h-16 flex-none flex items-center justify-between px-6 border-b border-zinc-200 dark:border-zinc-800 z-30">
          <div className="flex items-center gap-2">
            <Button
              variant="ghost"
              size="icon"
              onClick={() => setShowLeftSidebar(!showLeftSidebar)}
              className="h-8 w-8 icon-btn"
            >
              <ChevronLeft className={`h-4 w-4 transition-transform ${!showLeftSidebar ? "rotate-180" : ""}`} />
            </Button>
            {showLeftSidebar && (
              <Button
                variant="ghost"
                size="icon"
                onClick={() => setLeftSidebarWide(!leftSidebarWide)}
                className="h-8 w-8 icon-btn"
              >
                {leftSidebarWide ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
              </Button>
            )}
            {!showLeftSidebar && (
              <span className="font-bold text-sm tracking-tight text-zinc-900 dark:text-white ml-1">
                NoteWave
              </span>
            )}
          </div>

          {/* ACTIVE CONTEXT PILL */}
          <div className="flex items-center gap-2.5 px-4 py-1.5 rounded-full bg-zinc-100 dark:bg-zinc-900/90 border border-zinc-200 dark:border-zinc-800 shadow-sm">
            <span className="text-[10px] font-bold uppercase tracking-wider text-zinc-400">Context</span>
            <div className="h-3 w-px bg-zinc-300 dark:bg-zinc-700" />
            <span className="text-xs font-semibold truncate max-w-[200px] text-zinc-800 dark:text-zinc-200">
              {activeDoc?.name || "No Document Active"}
            </span>
          </div>

          <div className="flex items-center gap-2">
            {showRightSidebar && (
              <Button
                variant="ghost"
                size="icon"
                onClick={() => setRightSidebarWide(!rightSidebarWide)}
                className="h-8 w-8 icon-btn"
              >
                {rightSidebarWide ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
              </Button>
            )}
            <Button
              variant="ghost"
              size="icon"
              onClick={() => setShowRightSidebar(!showRightSidebar)}
              className="h-8 w-8 icon-btn"
            >
              <ChevronRight className={`h-4 w-4 transition-transform ${showRightSidebar ? "" : "rotate-180"}`} />
            </Button>
          </div>
        </header>

        {/* CHAT SCROLL AREA */}
        <div className={`flex-1 overflow-hidden relative ${appSettings.focusMode ? "opacity-75" : "opacity-100"}`}>
          <ScrollArea className="h-full w-full">
            <div className="max-w-3xl mx-auto px-6 py-10 space-y-8">
              {messages.length === 0 ? (
                <div className="wave-enter flex flex-col items-center justify-center py-16 text-center space-y-4">
                  <Wave compact />
                  <h2 className="text-2xl font-semibold tracking-tight">
                    {activeDoc ? "What would you like to know?" : "Start with a document."}
                  </h2>
                  <p className="text-sm text-zinc-600 dark:text-zinc-400 max-w-sm">
                    {activeDoc ? "Ask a question or type / to open a studio." : "Choose New Source to add a file to your library."}
                  </p>
                  {activeDoc && (
                    <div className="flex flex-wrap justify-center gap-2 pt-2">
                      {["What are the main findings?", "Which details support them?"].map((prompt) => (
                        <button type="button" key={prompt} onClick={() => setInput(prompt)}
                          className="rounded-full border border-zinc-200 dark:border-zinc-800 py-2 px-4 text-xs hover:border-zinc-500 transition-colors">
                          {prompt}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ) : (
                messages.map((m, i) => {
                  const isUser = m.role === "user";
                  return (
                    <div
                      key={i}
                      className={`flex gap-4 wave-enter ${
                        isUser ? "flex-row-reverse" : "flex-row"
                      }`}
                    >
                      <Avatar className={`h-8 w-8 mt-1 shrink-0 ${isUser ? "bg-zinc-800" : "bg-zinc-900 dark:bg-white"}`}>
                        <AvatarFallback className="text-xs">
                          {isUser ? (
                            <User className="w-4 h-4 text-white" />
                          ) : (
                            <Bot className="w-4 h-4 text-black dark:text-black" />
                          )}
                        </AvatarFallback>
                      </Avatar>

                      <div className={`flex-1 min-w-0 ${isUser ? "text-right" : ""}`}>
                        <div
                          className={`inline-block text-left ${
                            isUser
                              ? "bg-zinc-100 dark:bg-zinc-900 px-4 py-2.5 rounded-2xl text-zinc-900 dark:text-zinc-100 text-sm shadow-sm"
                              : "markdown-content w-full"
                          }`}
                        >
                          {isUser ? (
                            <p>{m.content}</p>
                          ) : (
                            <>
                            <MathText>{m.content}</MathText>
                            {m.sources?.map((source) => (
                              <details key={source.number} className="wave-source mt-3 rounded-xl border border-zinc-200 dark:border-zinc-800 text-[13px] text-zinc-700 dark:text-zinc-300">
                                <summary className="cursor-pointer px-4 py-2.5 font-medium">
                                  [{source.number}] {source.filename} · {source.page ? `Page ${source.page}` : source.section}
                                </summary>
                                <div className="wave-enter whitespace-pre-wrap px-4 pb-3 leading-relaxed"><MathText inline>{source.excerpt}</MathText></div>
                              </details>
                            ))}
                            </>
                          )}
                        </div>
                      </div>
                    </div>
                  );
                })
              )}

              {isLoading && (
                <div className="flex items-center gap-3 text-xs text-zinc-400">
                  <Loader2 className="w-4 h-4 animate-spin text-zinc-400" />
                  <span>{chatStatus || "Preparing your answer…"}</span>
                </div>
              )}
              <div ref={messagesEndRef} className="h-10" />
            </div>
          </ScrollArea>
        </div>

        {/* BOTTOM INPUT BAR WITH COMMAND PALETTE */}
        <footer className="flex-none p-6 pt-2">
          <div className="max-w-3xl mx-auto relative">
            <CommandPalette
              commands={filteredCommands}
              selectedIndex={selectedCommandIndex}
              onSelect={executeCommand}
            />

            <form onSubmit={handleSubmit} className="relative group">
              <Input
                value={input}
                onChange={handleInputChange}
                onKeyDown={handleKeyDown}
                aria-label="Ask about the selected document" placeholder="Ask about document or type / for studios..."
                className="h-14 pl-12 pr-14 rounded-2xl border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-950 shadow-2xl text-zinc-900 dark:text-zinc-100 text-sm focus-visible:ring-1 focus-visible:ring-zinc-400"
              />
              <button
                type="button"
                onClick={() => {
                  setActiveStudio("voice");
                  setShowRightSidebar(true);
                }}
                aria-label="Ask by voice" className="absolute left-4 top-4 icon-btn transition-colors"
              >
                <Mic className="w-5 h-5" />
              </button>
              <Button
                type="submit"
                aria-label="Send question"
                disabled={isLoading || !input.trim()}
                size="icon"
                className="absolute right-2.5 top-2.5 h-9 w-9 rounded-xl bg-black dark:bg-white text-white dark:text-black hover:opacity-90 transition-opacity"
              >
                <ArrowUp className="w-4 h-4" />
              </Button>
            </form>
          </div>
        </footer>
      </div>

      <SidebarRight
        key={docId}
        activeStudio={activeStudio}
        showRightSidebar={showRightSidebar}
        isWide={rightSidebarWide}
        onSelectStudio={openStudio}
        podcastProps={{
          script: data.podcast ?? [],
          isLoading: busy("podcast"),
          onGenerate: () => generate("podcast"),
          onClose: () => setActiveStudio("none"),
        }}
        flashcardProps={{
          cards: data.flashcards ?? [],
          prioritizeReview: appSettings.spacedRepetition,
          isLoading: busy("flashcards"),
          onGenerate: () => generate("flashcards"),
          onClose: () => setActiveStudio("none"),
          onAddCard: (card: Flashcard) => setResults((prev) => ({
            ...prev, [docId]: { ...prev[docId], flashcards: [...(prev[docId]?.flashcards ?? []), card] },
          })),
        }}
        debateProps={{
          transcript: data.debate ?? [],
          isLoading: busy("debate"),
          onRestart: () => generate("debate"),
          onClose: () => setActiveStudio("none"),
        }}
        vaultProps={{
          audit: data.vault ?? null,
          isLoading: busy("vault"),
          onAudit: () => generate("vault"),
          onClose: () => setActiveStudio("none"),
        }}
        quizProps={{
          questions: data.quiz ?? [],
          isLoading: busy("quiz"),
          onGenerate: (count: number) => generate("quiz", count),
          onClose: () => setActiveStudio("none"),
        }}
        summaryProps={{
          notes: textStudio === "notes",
          summary: data[textStudio] ?? "",
          isLoading: busy(textStudio),
          onGenerate: () => generate(textStudio),
          onClose: () => setActiveStudio("none"),
        }}
        voiceProps={{
          onTranscription: (text: string) => {
            setInput(text);
          },
          onClose: () => setActiveStudio("none"),
        }}
        settingsProps={{
          settings: appSettings,
          apiKey: apiKey,
          onUpdateSettings: setAppSettings,
          onUpdateApiKey: updateApiKey,
          onClose: () => setActiveStudio("none"),
        }}
      />
      <ToastContainer toasts={toasts} onDismiss={dismissToast} />
    </div>
  );
}
