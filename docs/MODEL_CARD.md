# Model card - YouTube Product Review Intelligence pipeline

## Intended use

Help a person decide whether to watch / trust a product-review video by summarising what the
reviewer and the commenters say, with links to the evidence. Supports English, Hindi (Devanagari),
Hinglish (romanised Hindi + English) and code-mixed text; other languages get partial support.

**Not intended for:** rating or ranking products as ground truth, profiling commenters, deciding
whether an individual comment is fake, or any automated decision about people or products.

## Components

| Component | Model / method | Configurable | Notes |
|---|---|---|---|
| Language identification | Script analysis + romanised-Hindi weighted lexicon + `langdetect` | - | Labels en / hi / hinglish / mixed / ISO codes / und |
| Embeddings | `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (default), `intfloat/multilingual-e5-*`, `BAAI/bge-m3`; hashing fallback | `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL` | Used for semantic relevance, duplicates, clustering, retrieval |
| Aspect extraction | Category ontology (10 categories, ~90 aspects, multilingual synonyms, implicit phrases) + evidence-mined aspect discovery | `configs/config.yaml` (`aspects.*`), `app/ml/resources/aspects.yaml` | Dynamic: new aspects are mined from co-occurrence with opinion words |
| Aspect sentiment | Clause-level lexicon linker (negation pre/post, intensifiers, problem aspects, contextual polarity, but-rule, questions); optional `cardiffnlp/twitter-xlm-roberta-base-sentiment` blend | `SENTIMENT_BACKEND=lexicon\|hybrid` | positive / negative / neutral / mixed per aspect |
| Spam / injection | Regex signals (links, self-promotion, repetition, prolific authors, copy-paste) + instruction-pattern detector (en/hi/hinglish) | `relevance.spam_threshold` | Signals, not verdicts |
| Experience | First-person usage / ownership patterns (en/hinglish/hi), usage duration | - | "Claimed" experience only |
| Comment type | Rule-based, 16 types | `scoring.type_multipliers` | Drives relevance weighting |
| Ranking | Weighted features + MMR novelty | `scoring.weights` | Weights are engineering defaults |
| Clustering | (product, aspect, polarity) grouping + centroid-threshold semantic split | `embedding_profiles.*.cluster` | Thresholds calibrated on one dev video |
| Product identification | Brand/product-line lexicon + model-token patterns + multi-source scoring; optional LLM refinement verified against title/description | `product.confirm_below_confidence` | Asks the user below the threshold |
| Summaries | Extractive templates (en/hi/hinglish) or LLM (OpenAI / Anthropic / Groq / Ollama) with grounding validation | `LLM_PROVIDER`, `LLM_MODEL`, `summary.*` | Anthropic default `claude-opus-5-5` (synthesis), `claude-haiku-4-5` (light tasks) |

## Evaluation

See `docs/EVALUATION.md` for the protocol and the numbers on the synthetic seed set (6 fictional
videos, 232 comments, 4 language varieties). Headline observations there are *indicative* only: the
set is synthetic, single-annotator and small, and one video was used during development.

## Known failure modes

* Sarcasm and irony ("mine doubles as a hand warmer") are read literally by the lexicon.
* Implicit comparisons ("X has a better camera for less") get no sentiment for this product.
* Opinion words absent from the lexicon are missed in lexicon mode (hybrid mode reduces this).
* Generic praise without aspect or product noun ("totally worth it bro") may be typed as off-topic.
* Product names in listicles / vague titles are low confidence (the UI asks for confirmation).
* The transformer sentiment model misses Hinglish post-negation ("heating nahi hota" -> neutral);
  the hybrid mode averages it with the lexicon for that reason.

## Ethical considerations

* Comment authors are not identified: channel ids are salted and hashed; names are never stored or
  displayed. Only public comments retrieved through the official API are processed.
* Counts are framed as "independent comments in this video's comment section", never as consumer
  opinion. Sponsorship and affiliate links are disclosed in the report.
* The system does not label comments as fake/genuine; it shows weak "experience / authenticity
  signals" that a reader can weigh.
