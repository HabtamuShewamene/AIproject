"""Prepare a clean, leak-free, class-balanced Stage-C domain adaptation corpus.

Combines:
  1) Stratified 1:1:1 replay sample from TweetEval train.csv (to prevent catastrophic
     forgetting while removing TweetEval's 3:1 neutral class imbalance)
  2) Distinct, hand-authored enterprise SaaS & X social media examples covering:
       - Matter-of-fact API/latency bugs & outages vs resolved hotfixes & neutral specs
       - Billing disputes & churn threats vs fair billing praise & neutral terms
       - Conversational sarcasm & irony vs genuine intensifier praise controls
       - Product launches & PR backlash vs factual release announcements

Enforces a strict contamination firewall rejecting any normalized text matching
or nearly matching held-out TweetEval test/val or enterprise test suites.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Dict, Iterable, List, Set, Tuple

import pandas as pd

from src.download_tweet_eval import BASE_DIR, LABEL_NAMES

DATA_DIR = BASE_DIR / "data" / "processed"
RESULTS_DIR = BASE_DIR / "results"
OUT_TRAIN_PATH = DATA_DIR / "stage_c_train.csv"
OUT_VAL_PATH = DATA_DIR / "stage_c_val.csv"
MANIFEST_PATH = RESULTS_DIR / "stage_c_manifest.json"
SEED = 42


def normalize_text(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text).lower()).strip()


def _token_set(text: str) -> Set[str]:
    return set(normalize_text(text).split())


def collect_held_out_texts() -> Tuple[Set[str], Dict[str, List[Set[str]]]]:
    """Collect normalized strings and token-indexed sets from all held-out evaluation corpora."""
    held_out: List[str] = []

    # 1. Held-out 1,533 enterprise benchmark categories
    from tests.enterprise_cases.churn_billing import CHURN_BILLING_CASES
    from tests.enterprise_cases.glowing_praise import GLOWING_PRAISE_CASES
    from tests.enterprise_cases.bug_latency import BUG_LATENCY_CASES
    from tests.enterprise_cases.sarcastic_review import SARCASTIC_CASES
    from tests.enterprise_cases.viral_x import VIRAL_X_CASES

    for pool in (
        CHURN_BILLING_CASES,
        GLOWING_PRAISE_CASES,
        BUG_LATENCY_CASES,
        SARCASTIC_CASES,
        VIRAL_X_CASES,
    ):
        held_out.extend(t for t, _ in pool)

    # 2. TweetEval val & test splits
    for split_name in ("val.csv", "test.csv"):
        p = DATA_DIR / split_name
        if p.is_file():
            df = pd.read_csv(p)
            if "text" in df.columns:
                held_out.extend(df["text"].astype(str).tolist())

    # 3. Other regression/E2E test suites
    try:
        from tests.test_production_metrics import PRODUCTION_CASES
        held_out.extend(t for t, _, _ in PRODUCTION_CASES)
    except Exception:
        pass
    try:
        from tests.multilingual_test_cases import TEST_CASES
        held_out.extend(item["text"] for item in TEST_CASES)
    except Exception:
        pass

    norm_set = {normalize_text(t) for t in held_out if normalize_text(t)}

    # Build fast inverted index over non-stopword tokens for near-duplicate checks
    stop = {"the", "and", "for", "with", "that", "this", "from", "are", "was", "have", "not", "but", "our", "you", "your"}
    token_index: Dict[str, List[Set[str]]] = {}
    for t in held_out:
        ts = _token_set(t)
        if len(ts) < 6:
            continue
        rarest = sorted((tok for tok in ts if tok not in stop and len(tok) >= 4), key=len, reverse=True)
        for key_tok in rarest[:2]:
            token_index.setdefault(key_tok, []).append(ts)

    return norm_set, token_index


def has_leakage(text: str, forbidden_norms: Set[str], token_index: Dict[str, List[Set[str]]], jaccard_limit: float = 0.85) -> bool:
    norm = normalize_text(text)
    if not norm or norm in forbidden_norms:
        return True
    toks = _token_set(text)
    if len(toks) >= 6:
        candidates: List[Set[str]] = []
        for tok in toks:
            if tok in token_index:
                candidates.extend(token_index[tok])
        for ft in candidates:
            inter = len(toks & ft)
            if inter / max(len(toks | ft), 1) >= jaccard_limit:
                return True
    return False


# ---------------------------------------------------------------------------
# Hand-Authored Diverse Enterprise SaaS & X Domain Training Corpus
# Labels: 0 = negative, 1 = neutral, 2 = positive
# Completely independent of held-out tests/enterprise_cases/*.py
# ---------------------------------------------------------------------------

ENTERPRISE_DOMAIN_EXAMPLES: List[Tuple[str, int]] = [
    # ═══════════════════════════════════════════════════════════════════════
    # LABEL 0 — NEGATIVE (Incidents, Billing Disputes, Churn, Subtle Sarcasm)
    # ═══════════════════════════════════════════════════════════════════════
    # Technical outages, HTTP failures, timeouts, regressions (often matter-of-fact)
    ("Gateway returned HTTP 504 errors on every analytics query after midnight UTC.", 0),
    ("Session cookies expire unexpectedly every five minutes forcing analysts to log back in.", 0),
    ("Export jobs silently drop Unicode rows whenever CSV spreadsheets exceed ten megabytes.", 0),
    ("Background ingestion workers crashed repeatedly while parsing nested webhook payloads.", 0),
    ("API p99 latency degraded from 120ms to over four seconds following Friday's deploy.", 0),
    ("Database read replicas fell thirty minutes behind, serving stale metrics to clients.", 0),
    ("Single sign-on redirects fail with an invalid state error inside Safari browsers.", 0),
    ("Memory consumption on worker nodes climbed steadily until Kubernetes evicted the pods.", 0),
    ("Webhook signatures fail verification intermittently on retried JSON deliveries.", 0),
    ("Full-text search misses exact invoice IDs created within the past two hours.", 0),
    ("Scheduled PDF digest emails arrived blank with zero charts attached this morning.", 0),
    ("Rate limiter rejects valid requests at half the documented per-minute quota.", 0),
    ("Uploading CSV files saved from Excel throws a UTF-8 decode crash on row one.", 0),
    ("Streaming progress endpoints stall at zero percent even after workers terminate.", 0),
    ("Pagination cursor loops indefinitely back to page one once records cross five hundred.", 0),
    ("Production workspace returned HTTP 502 Bad Gateway across all European regions.", 0),
    ("Mobile viewport hides the submit action button beneath a sticky footer bar.", 0),
    ("Auth middleware strips trailing slashes improperly, causing 404 errors on valid URLs.", 0),
    ("Token refresh flow revokes active credentials whenever two browser tabs sync together.", 0),
    ("Timezone conversion shifts scheduled reports by one hour after daylight saving change.", 0),
    ("Thread scraper missed half the nested replies on threads with high repost volume.", 0),
    ("Chart legends collide cleanly on small laptops, hiding the negative trend percentage.", 0),
    ("Batch runner stalls forever if a single row contains unescaped control characters.", 0),
    ("CORS preflight blocks PATCH requests from registered enterprise custom domains.", 0),
    ("Dashboard filters reset back to defaults after opening any detail drawer.", 0),
    ("Cache invalidation bug surfaces another tenant's expired preview label briefly.", 0),
    ("Model inference threw CUDA/CPU fallback warnings and timed out client sockets.", 0),
    ("Importing contacts hangs indefinitely past two thousand entries with no progress hint.", 0),
    ("Audit export ZIP archives fail checksum validation when downloaded on Windows.", 0),
    ("Password reset tokens expire inside two minutes before corporate spam filters deliver mail.", 0),
    ("Deleting an obsolete API token unexpectedly invalidated our primary integration key.", 0),
    ("Live post preview breaks completely when an X post links external shortened domains.", 0),
    ("Concurrent writes to shared project settings triggered a database lock timeout.", 0),
    ("Analytics aggregations double-counted duplicate retweets returned across two API pages.", 0),
    ("Downgrade confirmation screen throws an unhandled JavaScript TypeError on submit.", 0),
    ("Keyboard focus traps inside the filter popover and prevents pressing Escape to exit.", 0),
    ("Dark mode table borders disappear completely on low-brightness monitors.", 0),
    ("Notification badge increments on read alerts and refuses to clear after inspection.", 0),
    ("Long thread URLs overflow container margins cleanly breaking card alignment on iOS.", 0),
    ("Regression in v2 parser swapped negative and neutral probabilities on short phrases.", 0),

    # Churn, Billing Disputes & Pricing Complaints
    ("Charged twice within ten minutes and phone support hung up after twenty minutes on hold.", 0),
    ("Auto-renewal drafted $1,800 from our treasury card without a single advance notice.", 0),
    ("Ending our contract next month after surprise seat overages tripled our invoice.", 0),
    ("Support refused a prorated refund despite canceling within twelve hours of billing.", 0),
    ("Deactivated team members stayed billable for four months because sync quietly broke.", 0),
    ("Disputing this unauthorized enterprise tier upgrade directly with our card issuer.", 0),
    ("Hidden API ingestion fees added forty percent above the signed sales quote.", 0),
    ("Locked out of historical audit exports simply because we downgraded one tier.", 0),
    ("Billing team sent an automated collections warning despite ACH payment clearing days ago.", 0),
    ("Switching off annual auto-renewal requires booking a retention call during business hours.", 0),
    ("We are migrating our five workspaces over to an alternative vendor next quarter.", 0),
    ("Sales promised unlimited exports on Pro, yet billing cut access at ten thousand rows.", 0),
    ("Invoice line items never match our seat ledger, making quarterly audits miserable.", 0),
    ("Charged VAT despite submitting verified non-profit tax exemption forms three weeks ago.", 0),
    ("Canceling my trial two days early still triggered the full yearly subscription charge.", 0),
    ("Double billing wiped our monthly SaaS budget and finance refuses to accept vendor credit.", 0),
    ("Raised per-seat pricing sixty percent overnight with zero legacy grandfather protection.", 0),
    ("Refund request submitted three weeks ago has received nothing beyond bot replies.", 0),
    ("Removing unused users triggers an error, forcing us to pay for departed staff.", 0),
    ("Terminating our account today — cost climbed while core reliability went backwards.", 0),
    ("Never agreed to add-on archival storage, yet $250 appears on every monthly bill.", 0),
    ("Account paused cleanly in the UI, then billed full rate again three days later.", 0),
    ("Closing our subscription because paying enterprise prices for frequent outages makes no sense.", 0),
    ("Customer success ghosted our renewal dispute until the automated charge settled.", 0),
    ("Pricing calculator omitted mandatory compliance seat surcharges until final invoice.", 0),
    ("Forced migration off Starter pricing doubles costs for small bootstrapped teams.", 0),
    ("Billed in Euros with an eight percent hidden FX markup never disclosed during signup.", 0),
    ("Third month chasing a promised SLA outage credit with zero action from accounts receivable.", 0),
    ("Unable to retrieve tax invoices after canceling — portal immediately locks PDF history.", 0),
    ("Unacceptable billing dark pattern hiding the unsubscribe button inside nested tabs.", 0),

    # Conversational Sarcasm & Subtle Irony (teaching structure, not canned keywords)
    ("Spectacular upgrade: shipping dark theme successfully broke CSV exports across Chrome.", 0),
    ("Truly inspiring uptime watching the dashboard spin continuously during our board pitch.", 0),
    ("Gotta appreciate an AI platform that turns simple 500 error complaints into glowing scores.", 0),
    ("Such thoughtful engineering putting the cancel link behind three broken redirect pages.", 0),
    ("Remarkable precision: classifying 'server caught fire' as completely neutral commentary.", 0),
    ("Really feeling valued after waiting nine business days for a copy-pasted FAQ link.", 0),
    ("Peak enterprise maturity shipping database schema changes straight to Friday traffic.", 0),
    ("What an incredible bargain paying double monthly for half the previous API throughput.", 0),
    ("Brilliant product thinking: hiding export limits until after users upload ten gigabytes.", 0),
    ("Inspiring reliability — crashed twice before lunch and erased unsaved audit labels.", 0),
    ("So comforting seeing 'operational green' on the status banner while logins return 503.", 0),
    ("Love paying priority SLA fees just to hear engineers ask me to clear browser cookies.", 0),
    ("Delightful billing discipline invoicing deleted accounts three consecutive quarters.", 0),
    ("Clearly tested with real users, judging by modals opening directly underneath fixed navbars.", 0),
    ("Nothing builds customer loyalty faster than sunsetting essential webhooks overnight.", 0),
    ("Awesome improvement cutting mobile page speed down to a brisk eighteen seconds.", 0),
    ("Impressive attention to detail when every PDF invoice outputs corrupted currency symbols.", 0),
    ("Feels wonderful realizing automated backups silently stopped running back in August.", 0),
    ("Refreshing transparency burying mandatory price hikes inside paragraph forty of terms.", 0),
    ("Masterclass in communications announcing breaking API removals two hours before rollout.", 0),
    ("Always heartwarming watching support close unresolved P1 outages as 'cannot reproduce'.", 0),
    ("Who even needs deterministic outputs when scores flip randomly between refreshes?", 0),
    ("Genius UX requiring six modal confirmations to opt out after one-click billing signup.", 0),
    ("Supposedly production hardened, yet choking completely on standard emoji characters.", 0),
    ("Glad we spent three weeks building integrations around endpoints deprecated this morning.", 0),
    ("Top-tier enterprise governance emailing unencrypted credential dumps across team aliases.", 0),
    ("Super reassuring discovering our deleted workspace logs stayed publicly cached online.", 0),
    ("Always exciting opening a morning demo only to greet executives with maintenance banners.", 0),
    ("What a time saver manually fixing two thousand malformed UTF-8 spreadsheet characters.", 0),
    ("Stunning AI breakthrough wrapping basic regex rules inside a triple-priced subscription.", 0),

    # Viral Backlash, Security Flaws & Feature Regressions
    ("Disappointed watching leadership celebrate vanity metrics while basic CSV export stays broken.", 0),
    ("Dropping free educational access mid-semester leaves hundreds of student researchers stranded.", 0),
    ("Major backlash under today's release thread as users report wiped project histories.", 0),
    ("Forcing mandatory telemetry with no enterprise opt-out crosses a serious privacy line.", 0),
    ("Hyped live thread analysis all quarter, yet public launch stalls after twenty replies.", 0),
    ("Public incident update blamed user volume instead of missing database query limits.", 0),
    ("Removing keyboard shortcuts in the redesign cut analyst throughput dramatically.", 0),
    ("Claiming zero regressions when latency doubled across every EU endpoint is dishonest.", 0),
    ("Locking data exports behind sales negotiations effectively holds customer records hostage.", 0),
    ("Rolled back v2 launch three hours after debut following widespread SSO lockouts.", 0),
    ("Marketing hyped breakthrough multilingual quality that collapses completely on non-English posts.", 0),
    ("Customers rightly furious after legacy endpoints vanished ahead of the promised notice date.", 0),
    ("Publishing flawed competitor comparisons without reproducible datasets hurts credibility badly.", 0),
    ("Another keynote promising autonomous workflows while core accuracy lags behind expectations.", 0),
    ("Silence on social media for forty-eight hours during a credential leak shattered trust.", 0),
    ("Stripping bulk filtering out of Starter plans makes small-team triage painful and slow.", 0),
    ("Users abandoning the platform in droves following unannounced seat minimums.", 0),
    ("Misleading status dashboards destroyed confidence among enterprise engineering teams.", 0),
    ("Botched database migration corrupted timestamps across twelve months of archived threads.", 0),
    ("Community trust eroded rapidly once users noticed critical bug reports being hidden.", 0),

    # More matter-of-fact technical/billing negatives to solidify recall
    ("Webhook retries stopped dispatching after SSL certificate rotation failed overnight.", 0),
    ("Analytics dashboard fails to load any series data when date filters span over ninety days.", 0),
    ("SSO login rejects valid SAML assertions containing uppercase email characters.", 0),
    ("Duplicate invoice IDs generated during retry caused accounting reconciliation failure.", 0),
    ("CSV parser misaligns columns whenever customer tweets contain embedded line breaks.", 0),
    ("Background queue stalled with four thousand pending jobs and no dead-letter alert.", 0),
    ("API throttles our authenticated key at five requests per minute despite Pro subscription.", 0),
    ("Copilot reply draft injected wrong product pricing figures into customer email.", 0),
    ("PDF report export truncates long thread quotes and omits confidence intervals.", 0),
    ("Mobile browser throws blank screen whenever dark theme activates on low-RAM phones.", 0),
    ("Overage alert arrived six hours after billing crossed the spending limit.", 0),
    ("Account verification emails bounce silently across Microsoft Exchange domains.", 0),
    ("Batch endpoint accepted malformed JSON and charged credits for failed rows.", 0),
    ("Search indexing delayed six hours, preventing live crisis monitoring during launch.", 0),
    ("Thread analyzer skipped nested replies and produced inaccurate public opinion totals.", 0),
    ("Payment gateway rejected three valid corporate cards without showing a reason.", 0),
    ("Downgrade action failed silently and kept billing the higher seat rate.", 0),
    ("Latency spikes above three seconds broke downstream SLA alerts all morning.", 0),
    ("Amharic script posts returned gibberish translations and skewed campaign reports.", 0),
    ("Team invites expire within ten minutes, blocking remote onboarding across timezones.", 0),
    ("Model misclassified blatant refund anger as neutral on twenty consecutive tickets.", 0),
    ("Audit trail omits role changes made through the administrative API.", 0),
    ("Browser extension conflict causes the text input box to freeze during typing.", 0),
    ("Chart tooltips stick permanently onscreen after scrolling away from the graph.", 0),
    ("Subscription cancellation link throws a 403 permission error even for account owners.", 0),
    ("Unexpected server maintenance interrupted our live customer webinar without warning.", 0),
    ("Repeatedly receiving duplicate Slack alerts for identical resolved support items.", 0),
    ("Enterprise sandbox workspace resets all saved test presets every midnight unexpectedly.", 0),
    ("Billing contact transfer wiped historical payment receipts needed for year-end tax.", 0),
    ("Confidence scores dropped unpredictably whenever inputs included hashtag symbols.", 0),

    # ═══════════════════════════════════════════════════════════════════════
    # LABEL 1 — NEUTRAL (Specs, Architecture, Policies, Documentation Facts)
    # ═══════════════════════════════════════════════════════════════════════
    ("API responses return UTF-8 JSON encoded payloads with ISO 8601 UTC timestamps.", 1),
    ("Authentication tokens remain valid for twenty-four hours before requiring renewal.", 1),
    ("Enterprise subscriptions invoice annually on net-thirty commercial payment terms.", 1),
    ("The classification head outputs three logit values normalized via softmax.", 1),
    ("Requests exceeding two thousand characters are truncated prior to model tokenization.", 1),
    ("Database read replicas sync asynchronously from the primary cluster every five seconds.", 1),
    ("Workspace administrators manage member roles across Viewer, Analyst, and Owner levels.", 1),
    ("Standard technical support covers Monday through Friday from nine to five Eastern.", 1),
    ("Scheduled maintenance window begins Sunday at 02:00 UTC for thirty minutes.", 1),
    ("CSV imports expect a header row named text formatted in UTF-8 encoding.", 1),
    ("Webhook payloads include an HMAC-SHA256 signature header for payload verification.", 1),
    ("The platform supports single-post URL inspection and batch CSV spreadsheet uploads.", 1),
    ("Billing currency follows the country selected when initializing workspace settlement.", 1),
    ("Minimum password length requires twelve characters combining letters and digits.", 1),
    ("Health endpoints expose separate /health/live and /health/ready diagnostic routes.", 1),
    ("Rate limits reset on a sliding sixty-second window tracked per API credential.", 1),
    ("Topic clustering aggregates recurring n-grams using an in-memory cache with five-minute TTL.", 1),
    ("Unused monthly API call credits do not carry past the end of the contract year.", 1),
    ("SAML 2.0 single sign-on supports Okta, Azure AD, and Google Workspace providers.", 1),
    ("The sarcasm heuristic checks both phrase patterns and complaint context markers.", 1),
    ("Thread analysis settings permit requesting between one and five hundred replies.", 1),
    ("Abstention triggers automatically when maximum class probability sits below 0.45.", 1),
    ("Model checkpoint weights load once during ASGI lifespan initialization on worker boot.", 1),
    ("Audit logs store correlation IDs, HTTP verbs, route paths, and millisecond timings.", 1),
    ("Downgrades take effect upon completion of the current active billing interval.", 1),
    ("PDF digest exports summarize aggregate counts alongside top repeated complaint quotes.", 1),
    ("Language detection inspects Unicode blocks prior to running statistical n-gram scoring.", 1),
    ("Container images expose HTTP port 8000 for FastAPI and port 3005 for Next.js.", 1),
    ("The batch endpoint limits synchronous request arrays to fifty text items per call.", 1),
    ("Documentation pages list migration steps from legacy endpoints to v1 routes.", 1),
    ("Quarterly release notes publish on the first Tuesday following sprint completion.", 1),
    ("Invoice PDFs itemize base workspace fee, active seat count, and applicable tax.", 1),
    ("Account owners may designate a separate finance email address for billing receipts.", 1),
    ("Input sanitization strips extraneous whitespace while preserving sentence punctuation.", 1),
    ("Synthetic conversation providers generate deterministic test replies without external calls.", 1),
    ("API version headers follow semantic numbering synchronized with OpenAPI specs.", 1),
    ("Non-profit applicants submit registration documents through the billing portal form.", 1),
    ("Confidence reasoning categorizes scores into high, moderate, low, and abstained tiers.", 1),
    ("The aspect extractor maps keywords across product, support, billing, UX, and delivery.", 1),
    ("TLS 1.2 and higher protocols are enforced across all public API endpoints.", 1),
    ("Refund settlements appear on original payment cards within five to ten business days.", 1),
    ("The benchmark module evaluates two input strings sequentially and reports score delta.", 1),
    ("ARIA live regions announce classification state updates asynchronously to screen readers.", 1),
    ("User session tokens are stored in memory or client storage per workspace policy.", 1),
    ("Company office hours for X direct messages operate during standard US business hours.", 1),
    ("Model vocabulary covers 30,522 subword tokens capped at sequence length 128.", 1),
    ("The urgency classifier outputs numerical severity codes from zero through four.", 1),
    ("Compliance certifications including SOC 2 Type II are hosted in the Trust Portal.", 1),
    ("Regional data residency options include US-East and EU-Central server clusters.", 1),
    ("Plan tiers consist of Starter, Professional, and custom Enterprise agreements.", 1),
    ("The copilot draft builder offers empathetic, solution-oriented, and executive styles.", 1),
    ("Engagement weighting sums likes plus double retweet counts plus a unit base weight.", 1),
    ("Payment gateways support Visa, Mastercard, American Express, and ACH bank transfers.", 1),
    ("Webhook delivery retries run with exponential backoff up to five total attempts.", 1),
    ("Text inputs shorter than three characters return a too_short processing status.", 1),
    ("Default pagination returns twenty ledger entries sorted descending by creation timestamp.", 1),
    ("Sarcasm rules run strictly locally on CPU without making external API requests.", 1),
    ("Annual plan discounts reflect a twenty percent reduction compared to monthly billing.", 1),
    ("Data retention windows span ninety days on Starter and twenty-four months on Enterprise.", 1),
    ("The explain endpoint wraps prediction probabilities with keyword polarity counts.", 1),
    ("Free sandbox accounts reset monthly API quotas on the first UTC day.", 1),
    ("Error responses include error classification, human message, HTTP code, and request ID.", 1),
    ("Frontend environment variables point API fetches via NEXT_PUBLIC_API_URL.", 1),
    ("Batch export CSV quotes fields containing commas in accordance with RFC 4180.", 1),
    ("Meta-documentation describes how irony detection patterns interact with model labels.", 1),
    ("Trial periods last fourteen calendar days prior to initial billing authorization.", 1),
    ("Model inference executes under torch.no_grad without modifying weight tensors.", 1),
    ("The system parses tweet status IDs from x.com and twitter.com canonical URLs.", 1),
    ("Customer notifications dispatch seven days and twenty-four hours ahead of renewal.", 1),
    ("Contrast markers evaluated by explainability include but, however, although, and yet.", 1),
    ("Static frontend assets bundle via Next.js App Router with Tailwind CSS utilities.", 1),
    ("Seat additions made mid-cycle compute prorated fees across remaining calendar days.", 1),
    ("Archive snapshots freeze API specification schemas at each tagged release version.", 1),
    ("Keyboard focus outlines use visible two-pixel rings styled via :focus-visible.", 1),
    ("Developer SDK guides provide code examples in Python, JavaScript, and cURL.", 1),
    ("The provider factory selects Apify when credentials exist and falls back otherwise.", 1),
    ("Probability dictionaries list numeric floats for negative, neutral, and positive keys.", 1),
    ("Billing reconciliation exports map workspace identifiers to transaction reference numbers.", 1),
    ("Skip navigation anchors jump directly to the main classification results container.", 1),
    ("Token attribution tallies positive, negative, and directly negated positive matches.", 1),
    ("Webhook event payloads serialize JSON objects describing job completion states.", 1),
    ("Service availability metrics publish monthly on the public status archive page.", 1),
    ("API validation rejects request arrays containing zero elements with HTTP 422.", 1),
    ("Enterprise contracts allow onboarding multiple child departments under one parent account.", 1),
    ("The dark theme configuration defines hex color variables inside globals.css.", 1),
    ("Public changelog posts list resolved bug tickets, dependency updates, and deprecations.", 1),
    ("Verification emails contain single-use links directed to the registered workspace domain.", 1),
    ("Thread provenance cards report retrieved comment counts and collection method names.", 1),
    ("Request tracing middleware injects X-Request-ID and X-Response-Time-Ms headers.", 1),
    ("Copilot chat accepts user prompt text together with analyzed sentiment context.", 1),
    ("Support ticket routing rules read detected intent labels from triage metadata.", 1),
    ("The configuration loader parses environment overrides using python-dotenv at boot.", 1),
    ("Subword tokenizers convert uppercase characters to lowercase for uncased models.", 1),
    ("Quarterly transparency summaries document aggregate volume and system availability figures.", 1),
    ("Export downloads trigger client-side Blob creation encoded as UTF-8 CSV.", 1),
    ("Annual enterprise minimums start at twenty-five assigned analyst user licenses.", 1),
    ("Cross-origin policies permit local development hosts matching localhost patterns.", 1),
    ("Deprecation notices announce retirement timelines at least six months ahead of cutoff.", 1),
    ("Feature flags toggle experimental analytics widgets per workspace subscription tier.", 1),
    ("API usage dashboards break down call counts by endpoint path and calendar day.", 1),
    ("Account deletion workflows schedule data purge after a thirty-day grace interval.", 1),
    ("Batch status indicators track upload progress from queuing through completion.", 1),
    ("Entity extractors inspect capitalized spans for companies, locations, and products.", 1),
    ("Release tags increment minor numbers whenever new API response attributes appear.", 1),
    ("Customer feedback exports retain original submission text alongside normalized timestamps.", 1),
    ("UI navigation links switch active panels across live, batch, copilot, and benchmark.", 1),
    ("Privacy compliance documents list approved sub-processors for regional data hosting.", 1),
    ("Hardware sizing recommends at least two gigabytes of RAM per inference worker.", 1),
    ("The status badge reads model readiness strings exposed by the /health/ready endpoint.", 1),
    ("Conference schedule posts share session times and booth locations for upcoming events.", 1),
    ("Policy updates clarify standard arbitration clauses effective next calendar quarter.", 1),
    ("The language normalization step passes pure ASCII English inputs straight to BERT.", 1),
    ("Sarcasm rules check sentence-level word boundaries before modifying polarity labels.", 1),
    ("System benchmarks report mean, median, 95th percentile, and 99th percentile latencies.", 1),
    ("Test datasets stratify examples evenly across positive, negative, and neutral classes.", 1),
    ("Onboarding checklists list SSO metadata upload, domain confirmation, and API keys.", 1),
    ("Workspace settings allow toggling email digests between daily and weekly cadences.", 1),
    ("API schema validation models inherit from Pydantic BaseModel classes.", 1),
    ("Monthly expenditure caps pause overage metering once accounts reach user limits.", 1),
    ("Product roadmap columns group initiatives into Planned, In Progress, and Released.", 1),

    # ═══════════════════════════════════════════════════════════════════════
    # LABEL 2 — POSITIVE (Praises, Resolved Fixes, Fair Billing, Launches, Relief)
    # ═══════════════════════════════════════════════════════════════════════
    # Engineering fixes, latency wins & reliable infrastructure
    ("Patched the worker memory leak overnight — container RAM stayed flat across 48 hours of burst traffic!", 2),
    ("API p95 latency dropped from 500ms down to 32ms right after deploying query indexing. Huge improvement!", 2),
    ("Exporting fifty-thousand-row CSV files with Arabic and Amharic text now works seamlessly in Excel!", 2),
    ("So grateful the SRE team published an honest post-mortem and automated permanent regression checks.", 2),
    ("Zero timeouts since switching to connection pooling — our batch pipeline runs three times faster now!", 2),
    ("Thank you for resolving the Safari SSO redirect bug within three hours of my ticket submission!", 2),
    ("Deterministic seeded language detection made every automated CI pipeline rock solid with zero flakes.", 2),
    ("Smooth zero-downtime migration completed cleanly while serving live production dashboards!", 2),
    ("Adding word-boundary regexes wiped out false negative flips completely — crisp engineering work!", 2),
    ("Hotfix restored webhook deliveries in twenty minutes flat and replayed every queued event cleanly.", 2),
    ("Love how the /health/ready endpoint checks actual model weights so autoscaling never drops requests.", 2),
    ("No bugs, no crashes, no lag — six months running continuous monitoring with 100% reliability!", 2),
    ("Pagination cursor fix worked first try; all 25,000 historical analyses load smoothly now.", 2),
    ("Clean dark mode styling and crystal-clear confidence bars make daily triage a pleasure.", 2),
    ("Structured request IDs cut our support debugging cycles in half — developer UX is top-notch!", 2),
    ("Upgrading our SDK took ten minutes thanks to crisp examples and strict backward compatibility.", 2),
    ("The dashboard handled 20 concurrent CSV batch uploads effortlessly with zero errors!", 2),
    ("Relieved to see strict XSS sanitization pass our external AppSec audit cleanly with zero findings.", 2),
    ("Fixed the CORS preflight issue fast — staging and production apps synced right away!", 2),
    ("Consistent 40ms inference speeds make real-time customer ticket routing completely practical!", 2),

    # Fair billing, smooth refunds, transparent pricing
    ("No hidden fees, honest monthly pricing, and an invoice layout our finance lead genuinely loves!", 2),
    ("Billing resolved my duplicate charge in under an hour and checked back to confirm bank settlement!", 2),
    ("Love how easy self-serve downgrading is — adjusted seat counts in two clicks with instant credit.", 2),
    ("Honored our original startup pricing tier unconditionally during annual contract renewal. Rare integrity!", 2),
    ("Proactive outage credit landed on our account automatically before we even opened a support ticket!", 2),
    ("Switching to annual billing cut our SaaS spend by twenty percent and freed up budget for expansion.", 2),
    ("Non-profit verification cleared same day, unlocking enterprise NLP features within our university budget!", 2),
    ("Transparent spend limits guarantee we never wake up to surprise overage charges!", 2),
    ("Smooth cancellation pause option kept our historical projects safe while our campaign rested.", 2),
    ("Account manager noticed idle seats and actually recommended a cheaper plan — earned our trust for life!", 2),
    ("Itemized PDF receipts export with exact tax IDs and PO numbers ready for ERP ingestion.", 2),
    ("Full no-questions refund arrived within 24 hours after we picked the wrong subscription tier by mistake.", 2),
    ("Zero lock-in contracts and honest tier limits make recommending this tool easy to fellow founders.", 2),
    ("Multi-currency EUR billing eliminated surprise conversion markups on every monthly statement.", 2),
    ("Worth every dollar — replaced three clunky legacy tools while slashing monthly software costs!", 2),
    ("Partner coupon applied cleanly at checkout and customer chat verified our receipt immediately.", 2),
    ("Fair daily proration every time we add seasonal contractors — never had a single billing headache.", 2),
    ("Clear SLA guarantees backed by a billing team that genuinely owns and honors every promise.", 2),
    ("Zero surprise surcharges in three consecutive years as a growing enterprise subscriber!", 2),
    ("Purchasing approved net-60 wire terms in one day so our procurement onboarding finished ahead of schedule.", 2),

    # Product Praise, Sarcasm Handling & Genuine Enthusiasm Controls
    ("Great support as always — solved a tricky webhook verification issue in under four minutes!", 2),
    ("Oh wow, genuinely blown away by how accurately it detected public sentiment across 400 replies! 😍", 2),
    ("Just wonderful seeing critical churn tickets escalated automatically before accounts slipped away!", 2),
    ("Works perfectly out of the box and saved our CX analysts fifteen hours during launch week!", 2),
    ("I love how smooth and responsive the Copilot reply drafter feels across every customer review.", 2),
    ("Zero downtime, zero hidden errors, and crisp explainability cues — easily our favorite analytics tool!", 2),
    ("Not bad at all — honestly blew away the legacy SaaS classifier we spent months trying to tune!", 2),
    ("Totally happy paying for Pro tier because the automated executive briefs pay back 10x every quarter.", 2),
    ("Always dependable when big PR moments hit — fast insights, clear charts, zero stress!", 2),
    ("Fantastic onboarding experience! Connected Okta SSO and trained twenty analysts in one afternoon.", 2),
    ("Incredible accuracy on sarcastic complaints that completely fooled our previous keyword rules!", 2),
    ("This is going so well — customer response times dropped thirty-eight percent since adopting Copilot!", 2),
    ("Perfect timing shipping the A/B brand comparison view right ahead of our Q4 competitive audit!", 2),
    ("Absolutely love how transparent the confidence reasoning card is — leadership trusts the scores immediately.", 2),
    ("Oh great news! Passed security review and received full executive sign-off in record time! 🎉", 2),
    ("So helpful having Aspect Radar break down billing vs performance sentiments automatically on every ticket!", 2),
    ("Clean typography, snappy dark palette, and intuitive filtering make working long shifts effortless.", 2),
    ("Really impressed how gracefully low-confidence abstention routes uncertain reviews straight to humans.", 2),
    ("Best decision our support leadership made all year — caught a silent billing bug within minutes!", 2),
    ("Five stars across accuracy, speed, documentation, and human empathy from their engineering crew!", 2),

    # Viral X Announcements & Launch Excitement
    ("THRILLED to announce v2.1 is officially live worldwide with 2x faster thread harvesting! 🚀🔥", 2),
    ("We just crossed five million analyzed X conversations with 99.98% annual uptime! Thank you community! 🎉", 2),
    ("Big milestone today: releasing open evaluation benchmarks so every team can verify AI quality firsthand! ✨", 2),
    ("Honored to be voted Top Enterprise AI Analytics Leader for the fourth straight quarter! 🏆❤️", 2),
    ("Just shipped: real-time X conversation thread intelligence with grounded evidence quotes! Try it live! 💪", 2),
    ("Proud to launch free Pro licenses for accredited journalism and academic research labs worldwide! 📚💙", 2),
    ("Series A closed! Excited to double down on multilingual African and global NLP accuracy! 🌍🚀", 2),
    ("Shoutout to our incredible beta partners whose candid feedback shaped every polish in this launch! 🙌", 2),
    ("New today: sub-50ms inference globally plus full WCAG 2.1 AA screen-reader support across every view! ⚡", 2),
    ("Zero net churn this quarter and record enterprise adoption — grateful beyond words for our customers! 🙏", 2),
    ("Announcing native Slack and PagerDuty alert routing for Critical churn threats starting today! 🔔✨", 2),
    ("Super proud of our engineering team completing independent SOC 2 Type II certification with zero findings! 🛡️", 2),
    ("Launching instant A/B competitor benchmarking — measure public launch sentiment side by side in seconds! 📊", 2),
    ("Happy 3rd anniversary X Intelligence! From three early users to powering global customer teams! 🥳", 2),
    ("Just dropped: upgraded sarcasm engine that catches subtle irony without flagging genuine praise! 🎯", 2),
    ("Grateful to @TechWeekly for naming our explainability framework a benchmark for transparent AI! 🌟", 2),
    ("Excited to expand EU and APAC edge inference nodes — enjoy crisp low latency everywhere! 🌐⚡", 2),
    ("Another huge step forward: batch exports now enrich fifty customer tickets in under two seconds! 🚀", 2),
    ("Thank you everyone who joined our live demo — recording and full sample datasets are now free! 💡❤️", 2),
    ("Shipping stronger confidence calibration today so teams know immediately when human review adds value! ✅", 2),

    # Additional positive reinforcement across technical/billing/X scenarios
    ("Resolved our invoice tax question inside ten minutes — courteous, accurate, and genuinely helpful team!", 2),
    ("The dark slate UI looks remarkably sharp and reduces eye fatigue during incident war-rooms.", 2),
    ("Amharic and code-switched social feeds finally classify reliably thanks to this pipeline!", 2),
    ("Clear developer docs with realistic payload examples saved two days of API integration testing.", 2),
    ("No unexpected price hikes in four years — refreshing stability from a SaaS partner.", 2),
    ("Thread provenance disclosure is awesome; our PR VP loves knowing exact reply sample coverage.", 2),
    ("Every sprint ships meaningful reliability gains instead of noisy gimmicks. Huge fan!", 2),
    ("Copied Copilot's empathetic apology draft straight into Zendesk and retained a frustrated VIP account!", 2),
    ("Batch search and polarity filters make auditing 50 customer complaints take under two minutes.", 2),
    ("Confidence calibration scores match reality closely — high-confidence outputs are practically spotless!", 2),
    ("Never thought automated sentiment reports would look polished enough for board slides without editing!", 2),
    ("Fast, deterministic, and transparent — easily beats larger black-box LLM wrappers on latency and cost.", 2),
    ("Support proactively reached out after seeing an elevated error rate on our key — unreal service!", 2),
    ("Smooth SAML rollout across 300 employees with zero login hiccups on launch morning.", 2),
    ("Exporting enriched JSON straight into our data warehouse worked cleanly on the first run.", 2),
    ("Really appreciate the zero-spam approach — helpful threshold alerts without waking up on-call needlessly.", 2),
    ("Best cost-performance balance we tested across six commercial sentiment vendors this year.", 2),
    ("Our marketing team spots viral campaign wins within minutes using the engagement-weighted index!", 2),
    ("Solid engineering discipline from clean error messages down to deterministic synthetic test mocks.", 2),
    ("Delighted to renew our multi-year agreement — product quality keeps climbing every quarter!", 2),

    # --- Phase 10 Contrastive Set A: Negative objective bug / billing breach / scare-quote irony ---
    ("Session cookie expires after fifteen minutes and the token renewal endpoint responds with HTTP 401.", 0),
    ("CSV export job reports finished in the UI while writing a completely empty zero-byte archive.", 0),
    ("Chart tooltips collide with axis legends whenever workspaces select six or more product tags.", 0),
    ("Timestamp formatter prints UTC offsets labeled misleadingly as browser local time inside audit tables.", 0),
    ("Invite dialog lets administrators enter malformed addresses lacking a domain without validation.", 0),
    ("Loading spinner in the workspace drawer hangs indefinitely on network drop with zero alert shown.", 0),
    ("Status meter renders 100% confidence when raw model probabilities sit at fifty-four percent.", 0),
    ("Endpoint returned full Python traceback strings in HTTP 500 JSON payloads on edge malformed strings.", 0),
    ("Account auto-converted from monthly starter to expensive yearly billing without checkbox confirmation.", 0),
    ("Promised a fourteen-day free trial at registration, then billed our corporate card on day four.", 0),
    ("Pricing calculator on the landing site quoted forty dollars while checkout charged eighty-five.", 0),
    ("Submitted two refund inquiries this month and both were closed as resolved without sending a cent.", 0),
    ("Advertised lifetime fixed pricing for early adopters, then hiked fees forty percent six months later.", 0),
    ("After I filed an account termination request they dangled a half-off coupon that never existed earlier.", 0),
    ("Promised zero-downtime schema migration on Saturday and knocked EU tenants offline for three hours.", 0),
    ("Guaranteed zero promotional popups inside enterprise seats, yet banners cover half the workspace.", 0),
    ("Right, 'world-class latency' if your benchmark defines real-time as twelve seconds per call.", 0),
    ("Love how the single-click setup guide leaves out fourteen mandatory environment keys and two IAM roles.", 0),
    ("Oh totally, shipping unreviewed database migrations right before a holiday weekend is textbook reliability.", 0),
    ("If 'self-service cancellation' means mailing a signed PDF form thirty days ahead, what a dark pattern.", 0),
    ("Yeah our mobile build works flawlessly, provided nobody opens Push Notifications or Offline Mode.", 0),
    ("Sure, '24-hour priority response' — sitting on day nine in the support queue right now. Watches clock.", 0),
    ("How thoughtful to drop keyboard shortcuts in the redesign because nobody asked users first.", 0),
    ("Great, their 'unlimited sandbox tier' throttles requests after ten calls an hour unless you upgrade.", 0),

    # --- Phase 10 Contrastive Set B: Neutral system specs, error-handling docs & billing rules ---
    ("The billing gateway schedules automatic card retry attempts two and four days past invoice failure.", 1),
    ("Outbound webhook payloads emit charge.succeeded and charge.failed JSON types with HMAC headers.", 1),
    ("Gateway workers impose a twenty-five second socket deadline on upstream social scraper requests.", 1),
    ("Schema validators return JSON arrays listing exact field path, error string, and constraint code.", 1),
    ("Account deactivation after unpaid invoices occurs automatically fourteen days past the billing due date.", 1),
    ("Developer API tokens are disabled on Basic accounts and require Team tier provisioning.", 1),
    ("Central log collectors mask bearer credentials and raw request payloads prior to disk ingestion.", 1),
    ("Fallback scraper adapter instantiates a passive stub client whenever third-party keys are unset.", 1),
    ("Batch scheduler retries transient upstream timeouts up to three times before logging final status.", 1),
    ("Downgrades take effect upon completion of the current thirty-day billing cycle under standard terms.", 1),
    ("Subword tokenizers cap prompt context windows at ninety-six sequence units during neural scoring.", 1),
    ("Legacy v0 analysis routes enter deprecation on June 30; client integrations should point to v1.", 1),
    ("Non-English inputs invoke external translation adapters unless localized script rules bypass calls.", 1),
    ("Sandbox credentials remain permanently free for CI integration suites at restricted rate limits.", 1),
    ("Confidence logic assigns uncertain when top softmax probability sits below forty-five percent.", 1),
    ("Regional edge nodes terminate TLS 1.3 handshakes before forwarding JSON payloads to API containers.", 1),
    ("When no irony triggers match, sarcasm classifiers leave boolean detection flags set to False.", 1),
    ("Case-folding passes normalize capital letters before regular-expression contrast evaluation runs.", 1),

    # --- Phase 10 Contrastive Set C: Positive problem-solved wins, fair billing & launch hype ---
    ("New query caching cut our analytics turnaround time by 75% across heavy multi-thread exports!", 2),
    ("Anomaly alerts spotted a payment gateway timeout before our enterprise buyers noticed any friction!", 2),
    ("Upgraded connection pooling dropped P99 API latency from 410ms down to 52ms across US clusters.", 2),
    ("AI response drafts trimmed support ticket handling time in half while boosting CSAT scores!", 2),
    ("The incident timeline fix resolved UTC timezone mismatch bugs so regional teams read exact logs.", 2),
    ("Automated churn signals caught an unnoticed billing regression twenty minutes after release — huge save!", 2),
    ("Sales rep audited our active seats and proactively moved us to a cheaper tier. Refreshing honesty!", 2),
    ("Paused our workspace cleanly during seasonal downtime and paid zero dollars while frozen. Zero tricks!", 2),
    ("Instant pro-rated credit applied automatically the moment we adjusted our annual seat count.", 2),
    ("Launching our real-time thread intelligence engine globally today — paste any post URL to start! 🚀", 2),
    ("Just shipped: native webhook alerts and sub-40ms edge classification across three cloud regions! 🔥", 2),
    ("Dropping a major platform milestone at noon PT tomorrow — native A/B brand comparisons for everyone! ⚡", 2),
    ("Just released: transparent confidence tiers and explainable keyword drivers live in every workspace! ✨", 2),
    ("Announcing live CSV batch enrichment in 15 new languages — automated customer insight anywhere! 🌍", 2),
    ("Clean post-mortem writeup with verified latency graphs and permanent regression guards — gold standard engineering!", 2),
    ("After flagging the memory bug, an engineer hopped on our Slack call within thirty minutes with a patch!", 2),
    ("Honest status dashboard updates every fifteen minutes kept our leadership calm until full recovery.", 2),
    ("Indispensable workflow upgrade — saved our product ops crew at least twelve hours every single week!", 2),
    ("Sarcasm detector accurately flagged deadpan complaints that our manual keyword filters kept missing!", 2),
    ("Confidence explanations convinced our compliance auditors in one meeting — completely transparent AI!", 2),
]


def prepare_stage_c_datasets(
    tweeteval_per_class_train: int = 700,
    tweeteval_per_class_val: int = 80,
    domain_repeat: int = 2,
    val_ratio: float = 0.2,
    seed: int = SEED,
    out_train_path: Path = OUT_TRAIN_PATH,
    out_val_path: Path = OUT_VAL_PATH,
    manifest_path: Path = MANIFEST_PATH,
) -> dict:
    """Build balanced Stage-C train and validation CSVs with strict leak prevention."""
    forbidden_norms, forbidden_tokens = collect_held_out_texts()

    # 1. Split independent domain corpus deterministically per class (val_ratio for val)
    domain_by_cls: Dict[int, List[Tuple[str, int]]] = {0: [], 1: [], 2: []}
    leaked_domain = []
    seen_domain: Set[str] = set()
    for text, label in ENTERPRISE_DOMAIN_EXAMPLES:
        norm = normalize_text(text)
        if norm in seen_domain:
            continue
        if has_leakage(text, forbidden_norms, forbidden_tokens):
            leaked_domain.append(text[:80])
            continue
        seen_domain.add(norm)
        domain_by_cls[label].append((text, label))

    if leaked_domain:
        raise RuntimeError(f"Contamination detected in domain examples: {leaked_domain[:5]}")

    domain_train_rows: List[Tuple[str, int]] = []
    domain_val_rows: List[Tuple[str, int]] = []
    for lbl in (0, 1, 2):
        df_cls = pd.DataFrame(domain_by_cls[lbl], columns=["text", "label"]).sample(
            frac=1.0, random_state=seed + lbl
        ).reset_index(drop=True)
        n_val = max(15, int(round(len(df_cls) * val_ratio)))
        val_slice = df_cls.iloc[:n_val]
        train_slice = df_cls.iloc[n_val:]
        domain_val_rows.extend(list(val_slice.itertuples(index=False, name=None)))
        for _ in range(max(1, domain_repeat)):
            domain_train_rows.extend(list(train_slice.itertuples(index=False, name=None)))

    # 2. Sample balanced TweetEval replay rows from data/processed/train.csv
    tweeteval_train_path = DATA_DIR / "train.csv"
    if not tweeteval_train_path.is_file():
        raise FileNotFoundError(f"Missing {tweeteval_train_path}. Prepare TweetEval first.")
    te_df = pd.read_csv(tweeteval_train_path)
    te_df["label"] = te_df["label"].astype(int)

    te_train_rows: List[Tuple[str, int]] = []
    te_val_rows: List[Tuple[str, int]] = []
    for lbl in (0, 1, 2):
        subset = te_df[te_df["label"] == lbl].sample(frac=1.0, random_state=seed + 100 + lbl)
        clean_rows: List[Tuple[str, int]] = []
        needed = tweeteval_per_class_train + tweeteval_per_class_val
        for text, label in subset[["text", "label"]].itertuples(index=False, name=None):
            t_str = str(text).strip()
            if not t_str or normalize_text(t_str) in seen_domain:
                continue
            if has_leakage(t_str, forbidden_norms, forbidden_tokens, jaccard_limit=0.90):
                continue
            seen_domain.add(normalize_text(t_str))
            clean_rows.append((t_str, int(label)))
            if len(clean_rows) >= needed:
                break
        te_val_rows.extend(clean_rows[:tweeteval_per_class_val])
        te_train_rows.extend(clean_rows[tweeteval_per_class_val : tweeteval_per_class_val + tweeteval_per_class_train])

    train_df = (
        pd.DataFrame(domain_train_rows + te_train_rows, columns=["text", "label"])
        .sample(frac=1.0, random_state=seed)
        .reset_index(drop=True)
    )
    val_df = (
        pd.DataFrame(domain_val_rows + te_val_rows, columns=["text", "label"])
        .sample(frac=1.0, random_state=seed + 1)
        .reset_index(drop=True)
    )

    # Final strict cross-split & held-out firewall assertion
    train_norms = {normalize_text(t) for t in train_df["text"]}
    val_norms = {normalize_text(t) for t in val_df["text"]}
    assert not (train_norms & val_norms), "Leakage between Stage-C train and val!"
    assert not (train_norms & forbidden_norms), "Leakage between Stage-C train and held-out sets!"
    assert not (val_norms & forbidden_norms), "Leakage between Stage-C val and held-out sets!"

    out_train_path.parent.mkdir(parents=True, exist_ok=True)
    out_val_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    train_df.to_csv(out_train_path, index=False, encoding="utf-8")
    val_df.to_csv(out_val_path, index=False, encoding="utf-8")

    manifest = {
        "seed": seed,
        "label_map": {str(k): v for k, v in LABEL_NAMES.items()},
        "domain_examples_unique": {str(k): len(v) for k, v in domain_by_cls.items()},
        "train_rows": len(train_df),
        "train_label_counts": {str(k): int(v) for k, v in train_df["label"].value_counts().sort_index().items()},
        "val_rows": len(val_df),
        "val_label_counts": {str(k): int(v) for k, v in val_df["label"].value_counts().sort_index().items()},
        "held_out_firewall_size": len(forbidden_norms),
        "zero_overlap_verified": True,
        "sha256": {
            "stage_c_train.csv": hashlib.sha256(out_train_path.read_bytes()).hexdigest(),
            "stage_c_val.csv": hashlib.sha256(out_val_path.read_bytes()).hexdigest(),
        },
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare clean Stage-C enterprise domain dataset.")
    parser.add_argument("--te-train", type=int, default=700, help="TweetEval rows per class in Stage-C train")
    parser.add_argument("--te-val", type=int, default=80, help="TweetEval rows per class in Stage-C val")
    parser.add_argument("--domain-repeat", type=int, default=2, help="Upweight factor for enterprise domain train rows")
    args = parser.parse_args()
    manifest = prepare_stage_c_datasets(
        tweeteval_per_class_train=args.te_train,
        tweeteval_per_class_val=args.te_val,
        domain_repeat=args.domain_repeat,
    )
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
