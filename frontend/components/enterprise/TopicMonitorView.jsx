"use client";
import { useState } from "react";
import {
  Globe2,
  Search,
  AlertTriangle,
  TrendingUp,
  Sparkles,
  Download,
  Bot,
  Info,
  Heart,
  Repeat2,
} from "lucide-react";

const API = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

const TOPIC_PRESETS = ["X Intelligence", "Billing & Pricing", "API Latency", "AI Copilot"];

export default function TopicMonitorView({ authToken, onSelectForCopilot }) {
  const [query, setQuery] = useState("");
  const [limit, setLimit] = useState(12);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [data, setData] = useState(null);

  const runMonitor = async (targetQuery) => {
    const q = (targetQuery ?? query).trim();
    if (q.length < 2) {
      setError("Enter a keyword, hashtag, or brand query of at least 2 characters.");
      return;
    }
    setQuery(q);
    setLoading(true);
    setError(null);

    try {
      const headers = { "Content-Type": "application/json" };
      if (authToken) headers.Authorization = `Bearer ${authToken}`;
      const res = await fetch(`${API}/api/v1/social/topic`, {
        method: "POST",
        headers,
        body: JSON.stringify({ query: q, limit }),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail || "Topic sweep failed");
      setData(json);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const summary = data?.summary || {};
  const intel = data?.intelligence || {};
  const clusters = intel.clusters?.clusters || [];
  const trends = intel.trends?.trending || [];
  const alerts = intel.alerts || [];
  const exec = intel.executive_summary || {};
  const provenance = data?.provenance;

  return (
    <div className="space-y-6">
      {/* Search & Controls */}
      <section aria-labelledby="topic-search-heading" className="glass-card p-6 space-y-4">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <div>
            <h2 id="topic-search-heading" className="text-base font-bold text-white flex items-center gap-2">
              <Globe2 size={18} className="text-[#1D9BF0]" aria-hidden="true" />
              Keyword &amp; Topic Listening Monitor
            </h2>
            <p className="text-xs text-[#71767B]">
              Track brand mentions, hashtags, emerging complaints, and sentiment velocity across X conversations.
            </p>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {TOPIC_PRESETS.map((preset) => (
              <button
                key={preset}
                type="button"
                onClick={() => runMonitor(preset)}
                className="text-[11px] px-2.5 py-1 rounded-lg bg-[#090D12] border border-[#202A36] text-[#8899A6] hover:text-[#1D9BF0] hover:border-[#1D9BF0]/40 transition-all"
              >
                #{preset}
              </button>
            ))}
          </div>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            runMonitor();
          }}
          className="flex flex-col sm:flex-row gap-3"
        >
          <div className="flex-1">
            <label htmlFor="topic-query-input" className="sr-only">
              Topic, keyword, or hashtag
            </label>
            <input
              id="topic-query-input"
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Enter brand, product, or #hashtag (e.g. X Intelligence, #CustomerSupport)..."
              minLength={2}
              maxLength={100}
              className="w-full bg-[#090D12] border border-[#202A36] rounded-xl px-4 py-2.5 text-sm text-white placeholder-[#71767B]/60 focus:border-[#1D9BF0] outline-none"
            />
          </div>

          <div>
            <label htmlFor="topic-limit-select" className="sr-only">
              Sample size limit
            </label>
            <select
              id="topic-limit-select"
              value={limit}
              onChange={(e) => setLimit(Number(e.target.value))}
              className="bg-[#090D12] border border-[#202A36] rounded-xl px-3 py-2.5 text-xs text-white focus:border-[#1D9BF0] outline-none h-full"
            >
              <option value={8}>8 Posts</option>
              <option value={12}>12 Posts</option>
              <option value={20}>20 Posts</option>
              <option value={30}>30 Posts</option>
            </select>
          </div>

          <button
            type="submit"
            disabled={loading}
            className="px-5 py-2.5 rounded-xl bg-[#1D9BF0] hover:bg-[#1A8CD8] text-white text-xs font-bold flex items-center justify-center gap-2 disabled:opacity-50 transition-all"
          >
            <Search size={14} aria-hidden="true" />
            <span>{loading ? "Scanning..." : "Monitor Topic"}</span>
          </button>
        </form>

        {error && (
          <div role="alert" className="text-xs text-[#D65353] flex items-center gap-1.5 font-medium">
            <AlertTriangle size={13} aria-hidden="true" />
            <span>{error}</span>
          </div>
        )}
      </section>

      {data && (
        <div className="space-y-6 animate-in fade-in duration-300">
          {/* Provenance Disclosure */}
          {provenance && (
            <div className="glass-card p-3.5 border-l-4 border-l-[#1D9BF0] flex items-center justify-between flex-wrap gap-2 text-xs">
              <div className="flex items-center gap-2 text-[#8899A6]">
                <Info size={14} className="text-[#1D9BF0]" aria-hidden="true" />
                <span>
                  Source: <span className="font-mono text-white">{provenance.provider_name}</span> ({provenance.collection_method})
                  {provenance.access_limitations ? ` — ${provenance.access_limitations}` : ""}
                </span>
              </div>
              {data.analysis_id && (
                <div className="flex items-center gap-2">
                  <a
                    href={`${API}/api/v1/workspace/history/${data.analysis_id}/export?format=csv`}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[#090D12] border border-[#202A36] text-[11px] text-[#F7F9F9] hover:border-[#1D9BF0]"
                  >
                    <Download size={12} aria-hidden="true" />
                    <span>Export CSV</span>
                  </a>
                  <a
                    href={`${API}/api/v1/workspace/history/${data.analysis_id}/export?format=json`}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[#090D12] border border-[#202A36] text-[11px] text-[#F7F9F9] hover:border-[#1D9BF0]"
                  >
                    <Download size={12} aria-hidden="true" />
                    <span>Export JSON</span>
                  </a>
                </div>
              )}
            </div>
          )}

          {/* Executive Brief & KPIs */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <div className="glass-card p-4 text-center">
              <span className="text-[10px] uppercase font-bold text-[#71767B] block">Analyzed Posts</span>
              <span className="text-xl font-mono font-bold text-white">{data.total_tweets}</span>
            </div>
            <div className="glass-card p-4 text-center border-b-2 border-b-[#16A36A]">
              <span className="text-[10px] uppercase font-bold text-[#71767B] block">Positive</span>
              <span className="text-xl font-mono font-bold text-[#16A36A]">{summary.positive ?? 0}%</span>
            </div>
            <div className="glass-card p-4 text-center border-b-2 border-b-[#D65353]">
              <span className="text-[10px] uppercase font-bold text-[#71767B] block">Negative</span>
              <span className="text-xl font-mono font-bold text-[#D65353]">{summary.negative ?? 0}%</span>
            </div>
            <div className="glass-card p-4 text-center border-b-2 border-b-[#71767B]">
              <span className="text-[10px] uppercase font-bold text-[#71767B] block">Neutral</span>
              <span className="text-xl font-mono font-bold text-[#8899A6]">{summary.neutral ?? 0}%</span>
            </div>
          </div>

          {exec.summary_text && (
            <section className="glass-card p-5 space-y-2">
              <h3 className="text-sm font-bold text-white flex items-center gap-2">
                <Sparkles size={15} className="text-[#1D9BF0]" aria-hidden="true" />
                Executive Intelligence Brief
              </h3>
              <p className="text-xs text-[#F7F9F9] leading-relaxed">{exec.summary_text}</p>
            </section>
          )}

          {/* Topic Clusters & Alerts */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <section className="glass-card p-5 space-y-3">
              <h3 className="text-sm font-bold text-white flex items-center gap-2">
                <TrendingUp size={15} className="text-[#1D9BF0]" aria-hidden="true" />
                Thematic Clusters &amp; Polarity Split
              </h3>
              {clusters.length === 0 ? (
                <p className="text-xs text-[#71767B]">No clusters identified.</p>
              ) : (
                <div className="space-y-2.5">
                  {clusters.map((c, idx) => {
                    const split = c.sentiment_split || {};
                    return (
                      <div key={idx} className="p-3 rounded-xl bg-[#090D12] border border-[#202A36] space-y-1.5">
                        <div className="flex items-center justify-between text-xs">
                          <span className="font-semibold text-white">{c.name}</span>
                          <span className="font-mono text-[11px] text-[#8899A6]">
                            {c.post_count ?? c.volume} mention(s)
                          </span>
                        </div>
                        {c.sentiment_split && (
                          <div className="flex gap-3 text-[10px] font-mono">
                            <span className="text-[#16A36A]">+{split.positive ?? 0}% pos</span>
                            <span className="text-[#D65353]">-{split.negative ?? 0}% neg</span>
                            <span className="text-[#71767B]">{split.neutral ?? 0}% neu</span>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </section>

            <section className="glass-card p-5 space-y-3">
              <h3 className="text-sm font-bold text-white flex items-center gap-2">
                <AlertTriangle size={15} className="text-[#fb923c]" aria-hidden="true" />
                Triggered Alerts &amp; Emerging Terms
              </h3>
              {alerts.map((al, idx) => (
                <div key={idx} className="p-3 rounded-xl bg-[#090D12] border border-[#202A36] text-xs space-y-0.5">
                  <div className="font-bold text-white uppercase text-[10px] tracking-wider">
                    [{al.severity}] {al.title}
                  </div>
                  <p className="text-[#8899A6]">{al.message}</p>
                </div>
              ))}
              {trends.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {trends.slice(0, 8).map((t, idx) => (
                    <span
                      key={idx}
                      className="px-2 py-0.5 rounded-full text-[10px] font-mono bg-[#090D12] border border-[#202A36] text-[#1D9BF0]"
                    >
                      {t.topic} ({t.share_percent}%)
                    </span>
                  ))}
                </div>
              )}
            </section>
          </div>

          {/* Monitored Posts Table */}
          <section className="glass-card p-5 space-y-3">
            <h3 className="text-sm font-bold text-white">Analyzed Social Stream</h3>
            <div className="overflow-x-auto rounded-xl border border-[#202A36]">
              <table className="w-full text-left text-xs">
                <thead className="bg-[#090D12] text-[#71767B] uppercase text-[10px] font-mono border-b border-[#202A36]">
                  <tr>
                    <th scope="col" className="py-2.5 px-3">Author</th>
                    <th scope="col" className="py-2.5 px-3">Post Text</th>
                    <th scope="col" className="py-2.5 px-3">Polarity &amp; Emotion</th>
                    <th scope="col" className="py-2.5 px-3">Engagement</th>
                    <th scope="col" className="py-2.5 px-3 text-right">Copilot</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#202A36]">
                  {(data.results || []).map((item, idx) => (
                    <tr key={idx} className="hover:bg-white/[0.02]">
                      <td className="py-3 px-3 whitespace-nowrap font-mono text-[#1D9BF0]">@{item.author}</td>
                      <td className="py-3 px-3 text-[#F7F9F9] max-w-md">{item.text}</td>
                      <td className="py-3 px-3 whitespace-nowrap space-x-1">
                        <span
                          className={`px-2 py-0.5 rounded-full text-[11px] font-semibold capitalize ${
                            item.sentiment === "positive"
                              ? "bg-[#16A36A]/15 text-[#16A36A]"
                              : item.sentiment === "negative"
                              ? "bg-[#D65353]/15 text-[#D65353]"
                              : "bg-[#71767B]/15 text-[#8899A6]"
                          }`}
                        >
                          {item.sentiment}
                        </span>
                        {item.is_mixed && (
                          <span className="px-1.5 py-0.5 rounded text-[10px] bg-amber-500/15 text-amber-300 font-semibold">
                            Mixed
                          </span>
                        )}
                        {item.intelligence?.emotion?.primary && (
                          <span className="text-[10px] text-[#71767B] block mt-0.5">
                            Emotion: {item.intelligence.emotion.primary}
                          </span>
                        )}
                      </td>
                      <td className="py-3 px-3 whitespace-nowrap font-mono text-[#8899A6]">
                        <span className="inline-flex items-center gap-1 mr-2">
                          <Heart size={11} aria-hidden="true" /> {item.likes}
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <Repeat2 size={11} aria-hidden="true" /> {item.retweets}
                        </span>
                      </td>
                      <td className="py-3 px-3 whitespace-nowrap text-right">
                        {onSelectForCopilot && (
                          <button
                            type="button"
                            onClick={() =>
                              onSelectForCopilot({
                                text: item.text,
                                original_text: item.text,
                                sentiment: item.sentiment,
                                confidence: item.confidence,
                                triage: item.triage,
                                aspects: item.aspects,
                              })
                            }
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[#1D9BF0]/15 hover:bg-[#1D9BF0]/25 text-[#1D9BF0] font-semibold text-[11px]"
                          >
                            <Bot size={12} aria-hidden="true" />
                            <span>Draft</span>
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}
    </div>
  );
}
