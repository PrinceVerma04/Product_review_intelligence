# Limitations and biases

The system produces *an evidence-grounded summary of the reviewer and community feedback found in
the video and its comments*. It is not a measurement of product quality or of customer opinion.
Every report carries a limitations section generated for that analysis; this document explains them.

## What the data can and cannot tell you

| Bias / limitation | Effect | Mitigation in the system |
|---|---|---|
| Self-selection | Commenters are people motivated to comment (enthusiasts, people with problems, fans of the creator), not a sample of buyers. | Counts are phrased as "N of M independent comments"; the report states that comments are not representative. |
| Popularity bias | Likes reward jokes and creator praise more than information. | Popularity is a small, log-scaled, age-normalised feature; irrelevant types are down-weighted. |
| Creator-audience bias / fan communities | Audiences tend to agree with the creator; hate campaigns do the opposite. | Reviewer and community are reported separately; disagreements are shown, never resolved. |
| Coordinated or bot comments, copy-paste | Inflate apparent consensus. | Exact/near duplicates and repeated authors count once; repeated-text and promotional signals are shown; counts are "independent". Sophisticated coordination is not detectable. |
| Claimed experience | "I've used it for 3 months" cannot be verified. | Labelled "claimed experience"; weak authenticity signals only, no fake/genuine classifier. |
| Sponsorship / review units / affiliate links | May bias the reviewer. | Detected from the description and the YouTube paid-placement flag; shown as badges and limitations; affiliate links never count as evidence. |
| API coverage | Public comments only; YouTube returns comments in relevance order; replies beyond limits and held-for-review/deleted comments are missing; `max_comments` caps very large sections. | Counts of fetched vs reported comments are shown; `max_comments` is configurable. |
| Transcript | Auto-generated captions contain recognition errors; some videos have none (or YouTube blocks caption requests from some networks). | Reported as "Transcript unavailable" / "auto-generated"; transcripts can be uploaded; local ASR adapter. |
| Language coverage | Lexicons cover English, Hindi (Devanagari) and Hinglish. Other languages get language ID, embeddings and transformer sentiment (hybrid mode) but not lexicon aspect matching. | Languages with limited support are listed in the report limitations. |
| Code-mixing, slang, sarcasm | Lexicon sentiment misreads sarcasm ("great, it doubles as a hand warmer") and unseen slang. | Hybrid transformer backend; clause segmentation; measured per language in the evaluation. |
| Implicit comparisons | "Brand X has a better camera for less" is negative for this product but has no explicit opinion word about it. | Not handled; shows up as comparison type without sentiment. |
| Product identification | Listicles and vague titles have no single product. | Confidence score; below the threshold the UI asks the user to confirm. |
| Multi-product videos | Comments that do not name a product cannot be assigned. | They are excluded from per-product profiles and counted. |
| Evaluation data | The bundled annotated set is synthetic, single-annotator and small (6 videos, 232 comments). | Results are labelled indicative; see EVALUATION.md for the protocol to evaluate on real data. |
| LLM output | LLMs can paraphrase inaccurately. | Prose only; structured facts are deterministic; claims without valid citations or with unsupported numbers are dropped; extractive fallback. |
| Time | Comments describe the product at the time they were written (firmware updates change behaviour). | Comment dates are stored; not yet used for temporal analysis. |

## Engineering limits

* Small local LLMs (e.g. `llama3.2:1b` via Ollama on CPU) are slow (~10 min per summary on a laptop CPU)
  and can hit their output limit; salvaged output keeps fewer claims, and sections with no valid claims
  fall back to the extractive generator.

* Thresholds and weights are engineering defaults (cluster thresholds were calibrated on one dev
  video). They need tuning on real annotated data.
* SQLite is for local use; use PostgreSQL for concurrent workers.
* The local ASR provider expects an audio file supplied by the operator; the system does not
  download media from YouTube.
