"use client";

import React from "react";
import { 
  ArrowUpRight, Headphones, LayoutList, BrainCircuit,
  MessageSquare, ShieldCheck, Mic, BookOpen 
} from "lucide-react";
import PodcastStudio from "./studios/PodcastStudio";
import FlashcardsStudio from "./studios/FlashcardsStudio";
import DebateStudio from "./studios/DebateStudio";
import VaultStudio from "./studios/VaultStudio";
import QuizStudio from "./studios/QuizStudio";
import VoiceStudio from "./studios/VoiceStudio";
import SettingsStudio from "./studios/SettingsStudio";
import SummaryStudio from "./studios/SummaryStudio";

export type StudioType =
  | "podcast"
  | "flashcards"
  | "debate"
  | "vault"
  | "quiz"
  | "notes"
  | "summary"
  | "voice"
  | "settings"
  | "none";

interface SidebarRightProps {
  activeStudio: StudioType;
  showRightSidebar: boolean;
  isWide: boolean;
  onSelectStudio: (studio: StudioType) => void;
  podcastProps: any;
  flashcardProps: any;
  debateProps: any;
  vaultProps: any;
  quizProps: any;
  voiceProps: any;
  settingsProps: any;
  summaryProps: any;
}

export default function SidebarRight({
  activeStudio,
  showRightSidebar,
  isWide,
  onSelectStudio,
  podcastProps,
  flashcardProps,
  debateProps,
  vaultProps,
  quizProps,
  voiceProps,
  settingsProps,
  summaryProps,
}: SidebarRightProps) {
  const widthClass = !showRightSidebar
    ? "w-0 border-l-0"
    : isWide
    ? "w-[680px]"
    : "w-[380px]";

  return (
    <div
      className={`relative h-full bg-white dark:bg-black border-l border-zinc-200 dark:border-zinc-800 flex flex-col transition-all duration-300 ease-in-out shrink-0 ${widthClass}`}
    >
      <div
        className={`wave-panel flex flex-col h-full overflow-hidden ${
          !showRightSidebar ? "opacity-0 invisible pointer-events-none" : "opacity-100 visible"
        }`}
      >
        {activeStudio === "none" && (
          <div className="wave-enter flex-1 flex flex-col p-5 gap-5 overflow-y-auto">
            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <h3 className="text-xl font-semibold tracking-tight">Studio Hub</h3>
                <span className="wave-meter" aria-hidden="true"><i /><i /><i /><i /><i /></span>
              </div>
              <p className="text-xs text-zinc-600 dark:text-zinc-400 leading-relaxed">
                Choose a tool or type <kbd className="rounded border px-1.5 py-0.5">/</kbd> in chat.
              </p>
            </div>

            <div className="grid gap-2.5">
              <FeatureCard
                icon={<Headphones className="w-4 h-4" />}
                title="Podcast Studio"
                desc="Listen to a two-host discussion"
                onClick={() => onSelectStudio("podcast")}
              />
              <FeatureCard
                icon={<LayoutList className="w-4 h-4" />}
                title="3D Flashcards"
                desc="Review key ideas with flip cards"
                onClick={() => onSelectStudio("flashcards")}
              />
              <FeatureCard
                icon={<MessageSquare className="w-4 h-4" />}
                title="Agentic Debate"
                desc="Compare three perspectives"
                onClick={() => onSelectStudio("debate")}
              />
              <FeatureCard
                icon={<ShieldCheck className="w-4 h-4" />}
                title="Verified Vault"
                desc="Review claims and potential bias"
                onClick={() => onSelectStudio("vault")}
              />
              <FeatureCard
                icon={<BrainCircuit className="w-4 h-4" />}
                title="Adaptive Quiz"
                desc="Test yourself and review answers"
                onClick={() => onSelectStudio("quiz")}
              />
              <FeatureCard
                icon={<BookOpen className="w-4 h-4" />}
                title="Executive Summary"
                desc="Read five key takeaways"
                onClick={() => onSelectStudio("summary")}
              />
              <FeatureCard
                icon={<BookOpen className="w-4 h-4" />}
                title="Study Notes"
                desc="Organize concepts and facts"
                onClick={() => onSelectStudio("notes")}
              />
              <FeatureCard
                icon={<Mic className="w-4 h-4" />}
                title="Voice Immersion"
                desc="Ask a question by voice"
                onClick={() => onSelectStudio("voice")}
              />
            </div>
          </div>
        )}

        {activeStudio === "podcast" && <PodcastStudio {...podcastProps} />}
        {activeStudio === "flashcards" && <FlashcardsStudio {...flashcardProps} />}
        {activeStudio === "debate" && <DebateStudio {...debateProps} />}
        {activeStudio === "vault" && <VaultStudio {...vaultProps} />}
        {activeStudio === "quiz" && <QuizStudio {...quizProps} />}
        {activeStudio === "voice" && <VoiceStudio {...voiceProps} />}
        {activeStudio === "settings" && <SettingsStudio {...settingsProps} />}
        {(activeStudio === "summary" || activeStudio === "notes") && <SummaryStudio {...summaryProps} />}
      </div>
    </div>
  );
}

function FeatureCard({
  icon,
  title,
  desc,
  onClick,
}: {
  icon: React.ReactNode;
  title: string;
  desc: string;
  onClick: () => void;
}) {
  return (
    <button type="button" onClick={onClick}
      className="wave-tool flex items-center text-left gap-3 p-3 rounded-2xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-black">
      <span className="wave-tool-icon shrink-0 p-2.5 rounded-xl bg-zinc-100 dark:bg-zinc-900">{icon}</span>
      <span className="min-w-0 flex-1">
        <span className="block text-[13px] font-semibold">{title}</span>
        <span className="block text-xs text-zinc-600 dark:text-zinc-400">{desc}</span>
      </span>
      <ArrowUpRight className="h-4 w-4 shrink-0 text-zinc-500" />
    </button>
  );
}
