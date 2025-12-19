"use client";

import { useEffect, useMemo, useRef, useState } from "react";

type Role = "user" | "assistant";

type Message = {
  role: Role;
  content: string;
};

type Preferences = {
  time_budget_min?: number;
  focus_tags?: string[];
  constraints?: string[];
};

type Action = {
  id: string;
  title: string;
  duration_min: number;
  when: string;
  steps: string[];
  why_this_helps: string;
  safety_notes?: string | null;
  source_content_id?: string | null;
};

type ResponseBody = {
  session_id: string;
  run_id: string;
  reply: string;
  plan: { actions: Action[] } | null;
  reflection: { sentiment: { label: string; score: number }; themes: string[] };
  content_refs: string[];
  safety: { is_crisis: boolean; matched_terms: string[] };
};

function pill(text: string) {
  return (
    <span
      key={text}
      className="inline-flex items-center rounded-full bg-white/5 px-2.5 py-1 text-xs text-white/80 ring-1 ring-white/10"
    >
      {text}
    </span>
  );
}

export default function HomePage() {
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([
    {
      role: "assistant",
      content:
        "Hi — tell me how you’re feeling today, and I’ll suggest 1–2 small actions for the day ahead.",
    },
  ]);
  const [input, setInput] = useState("");
  const [timeBudget, setTimeBudget] = useState<number>(10);
  const [focusTags, setFocusTags] = useState<string>("stress,sleep");
  const [constraints, setConstraints] = useState<string>("no intense exercise");
  const [loading, setLoading] = useState(false);
  const [lastResponse, setLastResponse] = useState<ResponseBody | null>(null);
  const [error, setError] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  function resetSession() {
    setSessionId(null);
    setLastResponse(null);
    setError(null);
    setMessages([
      {
        role: "assistant",
        content:
          "Hi — tell me how you’re feeling today, and I’ll suggest 1–2 small actions for the day ahead.",
      },
    ]);
    setInput("");
  }

  const parsedPrefs: Preferences = useMemo(() => {
    const tags = focusTags
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    const cons = constraints
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    return {
      time_budget_min: timeBudget || undefined,
      focus_tags: tags.length ? tags : undefined,
      constraints: cons.length ? cons : undefined,
    };
  }, [timeBudget, focusTags, constraints]);

  async function send() {
    const trimmed = input.trim();
    if (!trimmed || loading) return;

    setError(null);
    setLoading(true);

    const nextMessages = [...messages, { role: "user", content: trimmed } satisfies Message];
    setMessages(nextMessages);
    setInput("");

    try {
      const res = await fetch("/api/respond", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: sessionId ?? undefined,
          messages: nextMessages
            .filter((m) => m.role !== "assistant" || m.content.length > 0)
            .map((m) => ({ role: m.role, content: m.content })),
          preferences: parsedPrefs,
        }),
      });
      if (!res.ok) {
        const text = await res.text();
        throw new Error(`HTTP ${res.status}: ${text}`);
      }
      const body = (await res.json()) as ResponseBody;

      setSessionId(body.session_id);
      setLastResponse(body);
      setMessages((prev) => [...prev, { role: "assistant", content: body.reply }]);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Request failed");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    el.scrollTop = el.scrollHeight;
  }, [messages.length, loading]);

  return (
    <main className="h-dvh overflow-hidden">
      <div className="mx-auto flex h-full max-w-6xl flex-col px-6 py-8">
        <header className="flex flex-col gap-2">
          <div className="flex items-center justify-between gap-4">
            <div>
              <h1 className="text-2xl font-semibold tracking-tight text-white">
                Wellbeing Agent
              </h1>
              <p className="text-sm text-white/70">
                Empathetic chat + a tiny actionable plan (powered by your FastAPI backend).
              </p>
            </div>
            <div className="flex items-center gap-3">
              <button
                onClick={resetSession}
                className="rounded-xl bg-white/5 px-3 py-2 text-xs text-white/80 ring-1 ring-white/10 hover:bg-white/10"
              >
                New chat
              </button>
              <div className="rounded-xl bg-white/5 px-3 py-2 text-xs text-white/70 ring-1 ring-white/10">
                {sessionId ? (
                  <div className="flex flex-col">
                    <span className="text-white/50">Session</span>
                    <span className="font-mono">{sessionId.slice(0, 12)}…</span>
                  </div>
                ) : (
                  <span>New session</span>
                )}
              </div>
            </div>
          </div>
        </header>

        <div className="mt-6 grid flex-1 gap-6 overflow-hidden lg:grid-cols-[1.3fr_0.7fr]">
          <section className="flex flex-col overflow-hidden rounded-2xl bg-white/5 p-5 ring-1 ring-white/10 shadow-glow">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-medium text-white/80">Conversation</h2>
              {loading ? (
                <span className="text-xs text-white/60">Thinking…</span>
              ) : (
                <span className="text-xs text-white/40">Ready</span>
              )}
            </div>

            <div
              ref={scrollRef}
              className="mt-4 flex-1 overflow-auto rounded-xl bg-black/30 p-4 ring-1 ring-white/5"
            >
              <div className="flex flex-col gap-3">
                {messages.map((m, idx) => (
                  <div
                    key={idx}
                    className={[
                      "max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed",
                      m.role === "user"
                        ? "ml-auto bg-blue-500/15 text-white ring-1 ring-blue-400/20"
                        : "mr-auto bg-white/5 text-white/90 ring-1 ring-white/10",
                    ].join(" ")}
                  >
                    <div className="mb-1 text-[11px] uppercase tracking-wide text-white/40">
                      {m.role}
                    </div>
                    <div className="whitespace-pre-wrap">{m.content}</div>
                  </div>
                ))}
              </div>
            </div>

            <div className="mt-4 rounded-xl bg-[#070A12]/70 p-3 backdrop-blur ring-1 ring-white/10">
              <div className="flex gap-2">
                <input
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) send();
                  }}
                  placeholder="Type how you’re feeling…"
                  className="w-full rounded-xl bg-black/30 px-4 py-3 text-sm text-white placeholder:text-white/40 ring-1 ring-white/10 focus:outline-none focus:ring-2 focus:ring-blue-500/40"
                />
                <button
                  onClick={send}
                  disabled={loading || !input.trim()}
                  className="rounded-xl bg-blue-500 px-4 py-3 text-sm font-medium text-white shadow-sm disabled:opacity-50"
                >
                  Send
                </button>
              </div>
              {error ? (
                <div className="mt-3 rounded-xl bg-red-500/10 px-3 py-2 text-sm text-red-200 ring-1 ring-red-400/20">
                  {error}
                </div>
              ) : null}
            </div>

          </section>

          <aside className="flex flex-col gap-6 overflow-hidden">
            <section className="rounded-2xl bg-white/5 p-5 ring-1 ring-white/10 shadow-glow">
              <h2 className="text-sm font-medium text-white/80">Preferences</h2>
              <div className="mt-4 grid gap-3">
                <label className="grid gap-1">
                  <span className="text-xs text-white/60">Time budget (min)</span>
                  <input
                    type="number"
                    min={1}
                    max={240}
                    value={timeBudget}
                    onChange={(e) => setTimeBudget(Number(e.target.value))}
                    className="rounded-xl bg-black/30 px-3 py-2 text-sm text-white ring-1 ring-white/10 focus:outline-none focus:ring-2 focus:ring-blue-500/40"
                  />
                </label>
                <label className="grid gap-1">
                  <span className="text-xs text-white/60">Focus tags (comma-separated)</span>
                  <input
                    value={focusTags}
                    onChange={(e) => setFocusTags(e.target.value)}
                    className="rounded-xl bg-black/30 px-3 py-2 text-sm text-white ring-1 ring-white/10 focus:outline-none focus:ring-2 focus:ring-blue-500/40"
                  />
                </label>
                <label className="grid gap-1">
                  <span className="text-xs text-white/60">Constraints (comma-separated)</span>
                  <input
                    value={constraints}
                    onChange={(e) => setConstraints(e.target.value)}
                    className="rounded-xl bg-black/30 px-3 py-2 text-sm text-white ring-1 ring-white/10 focus:outline-none focus:ring-2 focus:ring-blue-500/40"
                  />
                </label>
                <div className="rounded-xl bg-black/30 px-3 py-2 text-xs text-white/60 ring-1 ring-white/10">
                  Sent with your next message.
                </div>
              </div>
            </section>

            <section className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-2xl bg-white/5 p-5 ring-1 ring-white/10 shadow-glow">
              <h2 className="text-sm font-medium text-white/80">Latest plan</h2>
              {lastResponse ? (
                <div className="mt-4 grid min-h-0 flex-1 gap-4 overflow-hidden">
                  {lastResponse.safety.is_crisis ? (
                    <div className="rounded-xl bg-amber-500/10 px-3 py-2 text-sm text-amber-100 ring-1 ring-amber-400/20">
                      Crisis mode triggered ({lastResponse.safety.matched_terms.join(", ")}). Plan is disabled.
                    </div>
                  ) : null}

                  {lastResponse.plan ? (
                    <div className="grid gap-3 overflow-hidden">
                      {lastResponse.plan.actions.map((a) => (
                        <div key={a.id} className="rounded-xl bg-black/30 p-4 ring-1 ring-white/10 overflow-hidden">
                          <div className="flex items-start justify-between gap-3">
                            <div>
                              <div className="text-sm font-medium text-white">{a.title}</div>
                              <div className="mt-1 text-xs text-white/60">
                                {a.duration_min} min • {a.when}
                              </div>
                            </div>
                            <div className="flex flex-wrap gap-2">
                              {a.source_content_id ? pill(a.source_content_id) : null}
                            </div>
                          </div>
                          <div className="mt-3 text-xs text-white/70">Steps</div>
                          <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-white/85">
                            {a.steps.map((s, idx) => (
                              <li key={idx}>{s}</li>
                            ))}
                          </ul>
                          <div className="mt-3 text-xs text-white/70">Why this helps</div>
                          <p className="mt-1 max-h-24 overflow-hidden text-sm text-white/85">{a.why_this_helps}</p>
                          {a.safety_notes ? (
                            <p className="mt-2 max-h-10 overflow-hidden text-xs text-white/60">
                              Safety: {a.safety_notes}
                            </p>
                          ) : null}
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="mt-4 text-sm text-white/60">No plan yet.</div>
                  )}

                  <div className="grid gap-2 rounded-xl bg-black/30 p-4 ring-1 ring-white/10">
                    <div className="text-xs text-white/60">Reflection</div>
                    <div className="flex flex-wrap gap-2">
                      {pill(`sentiment: ${lastResponse.reflection.sentiment.label}`)}
                      {pill(`score: ${lastResponse.reflection.sentiment.score.toFixed(2)}`)}
                    </div>
                    {lastResponse.reflection.themes.length ? (
                      <div className="mt-2 flex flex-wrap gap-2">
                        {lastResponse.reflection.themes.map((t) => pill(t))}
                      </div>
                    ) : (
                      <div className="mt-2 text-xs text-white/50">
                        Themes may be empty if Gemini is rate-limited; the app will fall back safely.
                      </div>
                    )}
                  </div>

                  <div className="grid gap-2 rounded-xl bg-black/30 p-4 ring-1 ring-white/10">
                    <div className="text-xs text-white/60">Content refs</div>
                    {lastResponse.content_refs.length ? (
                      <div className="flex flex-wrap gap-2">
                        {lastResponse.content_refs.map((c) => pill(c))}
                      </div>
                    ) : (
                      <div className="text-xs text-white/50">No content refs.</div>
                    )}
                  </div>
                </div>
              ) : (
                <div className="mt-4 text-sm text-white/60">
                  Send a message to generate your plan.
                </div>
              )}
            </section>
          </aside>
        </div>

        <footer className="mt-6 text-xs text-white/40">
          Built with Next.js + Tailwind, backed by FastAPI + LangGraph + Gemini + Supabase logging.
        </footer>
      </div>
    </main>
  );
}
