"use client";
import {
  MessageSquare,
  Heart,
  Repeat2,
  Eye,
  ShieldCheck,
  AlertTriangle,
  CheckCircle2,
  Info,
  Bot,
  Sparkles,
  ExternalLink,
  Layers,
  Download,
} from "lucide-react";

const API = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

const SENTIMENT_STYLE = {
  positive: { color: "#16A36A", bg: "bg-[#16A36A]/15", text: "text-[#16A36A]", border: "border-[#16A36A]/35" },
  negative: { color: "#D65353", bg: "bg-[#D65353]/15", text: "text-[#D65353]", border: "border-[#D65353]/35" },
  neutral: { color: "#71767B", bg: "bg-[#71767B]/15", text: "text-[#8899A6]", border: "border-[#71767B]/35" },
  uncertain: { color: "#8899A6", bg: "bg-[#8899A6]/15", text: "text-[#8899A6]", border: "border-[#8899A6]/35" },
};

export default function ThreadIntelligenceView({ threadData, onSelectForCopilot }) {
  if (!threadData) return null;

  const { root_post, public_opinion, topic_intelligence, executive_recommendations, replies, provenance } = threadData;
  const dist = public_opinion?.distribution || {};
  const weightedScore = public_opinion?.engagement_weighted_sentiment_score ?? 0;

  return (
    <div id="results-section" tabIndex={-1} className="space-y-6 animate-in fade-in duration-300 outline-none">
      {/* 1. Data Provenance & Access Limitations Banner */}
      {provenance && (
        <section aria-labelledby="provenance-heading" className="glass-card p-4 border-l-4 border-l-[#1D9BF0] space-y-2">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <h2 id="provenance-heading" className="text-xs font-bold uppercase tracking-wider text-[#1D9BF0] flex items-center gap-1.5">
              <Info size={14} aria-hidden="true" />
              Data Collection Provenance & Coverage Disclosure
            </h2>
            <div className="flex items-center gap-2 text-[11px] font-mono flex-wrap">
              <span className="px-2 py-0.5 rounded bg-[#090D12] border border-[#202A36] text-[#F7F9F9]">
                Provider: {provenance.provider_name}
              </span>
              <span className="px-2 py-0.5 rounded bg-[#090D12] border border-[#202A36] text-[#1D9BF0]">
                {provenance.replies_collected} / {provenance.total_replies_on_x} replies ({provenance.coverage_percentage}%)
              </span>
              {threadData.analysis_id && (
                <>
                  <a
                    href={`${API}/api/v1/workspace/history/${threadData.analysis_id}/export?format=csv`}
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-[#090D12] border border-[#202A36] text-[#F7F9F9] hover:border-[#1D9BF0]"
                  >
                    <Download size={11} aria-hidden="true" />
                    <span>CSV</span>
                  </a>
                  <a
                    href={`${API}/api/v1/workspace/history/${threadData.analysis_id}/export?format=json`}
                    className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-[#090D12] border border-[#202A36] text-[#F7F9F9] hover:border-[#1D9BF0]"
                  >
                    <Download size={11} aria-hidden="true" />
                    <span>JSON</span>
                  </a>
                </>
              )}
            </div>
          </div>
          <p className="text-xs text-[#8899A6]">
            Collection method: <span className="font-mono text-[#F7F9F9]">{provenance.collection_method}</span>
            {" · "}Status:{" "}
            <span className={provenance.is_complete ? "text-[#16A36A] font-semibold" : "text-[#fb923c] font-semibold"}>
              {provenance.is_complete ? "Complete Thread Retrieved" : "Partial / Sampled Collection"}
            </span>
            {provenance.access_limitations ? ` — ${provenance.access_limitations}` : ""}
          </p>
        </section>
      )}

      {/* 2. Original Root X Post */}
      {root_post && (
        <section aria-labelledby="root-post-heading" className="glass-card p-5 space-y-4">
          <div className="flex items-center justify-between flex-wrap gap-3">
            <div>
              <h2 id="root-post-heading" className="text-sm font-bold text-white flex items-center gap-2">
                <span>Original Post (@{root_post.author})</span>
                {root_post.verified && (
                  <span className="px-2 py-0.5 rounded-full text-[10px] bg-[#1D9BF0]/20 text-[#1D9BF0] border border-[#1D9BF0]/40 font-semibold">
                    Verified
                  </span>
                )}
              </h2>
              <p className="text-[11px] text-[#71767B]">Post ID: {root_post.post_id}</p>
            </div>
            <div className="flex items-center gap-2">
              <span
                className={`px-3 py-1 rounded-full text-xs font-bold uppercase border ${
                  (SENTIMENT_STYLE[root_post.sentiment] || SENTIMENT_STYLE.neutral).bg
                } ${(SENTIMENT_STYLE[root_post.sentiment] || SENTIMENT_STYLE.neutral).text} ${
                  (SENTIMENT_STYLE[root_post.sentiment] || SENTIMENT_STYLE.neutral).border
                }`}
              >
                {root_post.sentiment} ({((root_post.confidence || 0) * 100).toFixed(1)}%)
              </span>
              {root_post.url && (
                <a
                  href={root_post.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-xs text-[#1D9BF0] hover:underline flex items-center gap-1"
                >
                  <span>Source</span>
                  <ExternalLink size={12} aria-hidden="true" />
                </a>
              )}
            </div>
          </div>

          <blockquote className="p-3.5 rounded-xl bg-[#090D12] border border-[#202A36] text-sm text-[#F7F9F9] leading-relaxed">
            {root_post.text}
          </blockquote>

          <div className="flex flex-wrap gap-4 text-xs text-[#8899A6] font-mono">
            <span className="flex items-center gap-1"><Heart size={13} aria-hidden="true" /> {root_post.metrics?.likes ?? 0} Likes</span>
            <span className="flex items-center gap-1"><Repeat2 size={13} aria-hidden="true" /> {root_post.metrics?.retweets ?? 0} Reposts</span>
            <span className="flex items-center gap-1"><MessageSquare size={13} aria-hidden="true" /> {root_post.metrics?.replies ?? 0} Replies</span>
            <span className="flex items-center gap-1"><Eye size={13} aria-hidden="true" /> {root_post.metrics?.views ?? 0} Views</span>
          </div>
        </section>
      )}

      {/* 3. Public Opinion Distribution & Weighted Score */}
      {public_opinion && (
        <section aria-labelledby="opinion-heading" className="glass-card p-5 space-y-4">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <h2 id="opinion-heading" className="text-base font-bold text-white flex items-center gap-2">
              <Sparkles size={16} className="text-[#1D9BF0]" aria-hidden="true" />
              Public Opinion Synthesis ({public_opinion.total_analyzed_comments} Replies Analyzed)
            </h2>
            <span className="px-3 py-1 rounded-full text-xs font-semibold bg-[#1D9BF0]/15 text-[#1D9BF0] border border-[#1D9BF0]/30">
              {public_opinion.overall_stance}
            </span>
          </div>

          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <div className="p-3.5 rounded-xl bg-[#090D12] border border-[#202A36] border-b-2 border-b-[#16A36A] text-center">
              <span className="text-[10px] uppercase font-bold text-[#71767B] block">Positive</span>
              <span className="text-lg font-mono font-bold text-[#16A36A]">{dist.positive_percentage ?? 0}%</span>
              <span className="text-[11px] text-[#71767B] block">({dist.positive_count ?? 0} replies)</span>
            </div>
            <div className="p-3.5 rounded-xl bg-[#090D12] border border-[#202A36] border-b-2 border-b-[#D65353] text-center">
              <span className="text-[10px] uppercase font-bold text-[#71767B] block">Negative</span>
              <span className="text-lg font-mono font-bold text-[#D65353]">{dist.negative_percentage ?? 0}%</span>
              <span className="text-[11px] text-[#71767B] block">({dist.negative_count ?? 0} replies)</span>
            </div>
            <div className="p-3.5 rounded-xl bg-[#090D12] border border-[#202A36] border-b-2 border-b-[#71767B] text-center">
              <span className="text-[10px] uppercase font-bold text-[#71767B] block">Neutral</span>
              <span className="text-lg font-mono font-bold text-[#8899A6]">{dist.neutral_percentage ?? 0}%</span>
              <span className="text-[11px] text-[#71767B] block">({dist.neutral_count ?? 0} replies)</span>
            </div>
            <div className="p-3.5 rounded-xl bg-[#090D12] border border-[#202A36] border-b-2 border-b-[#1D9BF0] text-center">
              <span className="text-[10px] uppercase font-bold text-[#71767B] block">Weighted Index</span>
              <span className="text-lg font-mono font-bold text-[#1D9BF0]">
                {weightedScore > 0 ? `+${weightedScore}` : weightedScore}
              </span>
              <span className="text-[10px] text-[#71767B] block">{public_opinion.weighted_interpretation}</span>
            </div>
          </div>
        </section>
      )}

      {/* 4. Evidence-Grounded Executive Recommendations */}
      {executive_recommendations && executive_recommendations.length > 0 && (
        <section aria-labelledby="recs-heading" className="glass-card p-5 space-y-3">
          <h2 id="recs-heading" className="text-sm font-bold text-white flex items-center gap-2">
            <ShieldCheck size={16} className="text-[#16A36A]" aria-hidden="true" />
            Evidence-Grounded Executive Recommendations
          </h2>
          <div className="space-y-3">
            {executive_recommendations.map((rec, idx) => (
              <div key={idx} className="p-4 rounded-xl bg-[#090D12] border border-[#202A36] space-y-2">
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <span className="text-xs font-bold text-white">{rec.focus_area}</span>
                  <span
                    className={`px-2 py-0.5 rounded-full text-[10px] font-bold uppercase ${
                      rec.priority === "Critical"
                        ? "bg-[#D65353]/20 text-[#D65353]"
                        : rec.priority === "High"
                        ? "bg-orange-500/20 text-orange-300"
                        : "bg-[#1D9BF0]/20 text-[#1D9BF0]"
                    }`}
                  >
                    Priority: {rec.priority} · {rec.supporting_comments_count} citation(s)
                  </span>
                </div>
                <p className="text-xs text-[#8899A6]">{rec.finding}</p>
                <p className="text-xs text-[#F7F9F9] font-medium">Action: {rec.recommended_action}</p>
                {rec.evidence_quote && (
                  <p className="text-[11px] text-[#71767B] italic border-l-2 border-[#1D9BF0]/50 pl-2.5">
                    Evidence quote: &ldquo;{rec.evidence_quote}&rdquo;
                  </p>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      {/* 5. Topic Clusters & Reply-Level Sentiment Breakdown */}
      {replies && replies.length > 0 && (
        <section aria-labelledby="replies-heading" className="glass-card p-5 space-y-4">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <h2 id="replies-heading" className="text-sm font-bold text-white flex items-center gap-2">
              <Layers size={15} className="text-[#1D9BF0]" aria-hidden="true" />
              Analyzed Conversation Replies
            </h2>
            {topic_intelligence?.topics?.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {topic_intelligence.topics.map((t, idx) => (
                  <span key={idx} className="px-2 py-0.5 rounded-full text-[10px] bg-[#090D12] border border-[#202A36] text-[#8899A6] font-mono">
                    {t.name} ({t.volume}
                    {t.sentiment_split ? ` · -${t.sentiment_split.negative}%/+${t.sentiment_split.positive}%` : ""})
                  </span>
                ))}
              </div>
            )}
          </div>

          <div className="overflow-x-auto rounded-xl border border-[#202A36]">
            <table className="w-full text-left text-xs">
              <caption className="sr-only">Per-comment sentiment analysis and triage breakdown for X post replies</caption>
              <thead className="bg-[#090D12] text-[#71767B] uppercase text-[10px] font-mono border-b border-[#202A36]">
                <tr>
                  <th scope="col" className="py-2.5 px-3">Author</th>
                  <th scope="col" className="py-2.5 px-3">Reply Text</th>
                  <th scope="col" className="py-2.5 px-3">Sentiment</th>
                  <th scope="col" className="py-2.5 px-3">Confidence</th>
                  <th scope="col" className="py-2.5 px-3">Urgency</th>
                  <th scope="col" className="py-2.5 px-3 text-right">Copilot</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#202A36]">
                {replies.map((rep) => {
                  const st = SENTIMENT_STYLE[rep.sentiment] || SENTIMENT_STYLE.neutral;
                  return (
                    <tr key={rep.reply_id} className="hover:bg-white/[0.02]">
                      <td className="py-3 px-3 whitespace-nowrap font-mono text-[#1D9BF0]">
                        @{rep.author}
                        {rep.is_nested && (
                          <span className="ml-1.5 text-[9px] px-1.5 py-0.2 rounded bg-[#202A36] text-[#8899A6]">
                            nested
                          </span>
                        )}
                      </td>
                      <td className="py-3 px-3 text-[#F7F9F9] max-w-md">{rep.text}</td>
                      <td className="py-3 px-3 whitespace-nowrap">
                        <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold capitalize ${st.bg} ${st.text}`}>
                          {rep.sentiment}
                        </span>
                        {rep.is_mixed && (
                          <span className="ml-1 px-1.5 py-0.5 rounded text-[10px] bg-amber-500/15 text-amber-300 font-semibold">
                            Mixed
                          </span>
                        )}
                        {rep.emotion && (
                          <span className="text-[10px] text-[#71767B] block mt-0.5">
                            {rep.emotion}
                          </span>
                        )}
                      </td>
                      <td className="py-3 px-3 whitespace-nowrap font-mono text-white">
                        {((rep.confidence || 0) * 100).toFixed(1)}%
                      </td>
                      <td className="py-3 px-3 whitespace-nowrap text-[#8899A6]">
                        {rep.triage?.urgency || "Standard"}
                      </td>
                      <td className="py-3 px-3 whitespace-nowrap text-right">
                        {onSelectForCopilot && (
                          <button
                            type="button"
                            onClick={() => onSelectForCopilot({
                              text: rep.text,
                              original_text: rep.text,
                              sentiment: rep.sentiment,
                              confidence: rep.confidence,
                              triage: rep.triage,
                              aspects: rep.aspects,
                            })}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-[#1D9BF0]/15 hover:bg-[#1D9BF0]/25 text-[#1D9BF0] font-semibold text-[11px]"
                          >
                            <Bot size={12} aria-hidden="true" />
                            <span>Draft</span>
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
