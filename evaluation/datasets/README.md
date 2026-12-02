# Evaluation datasets

## `seed_eval_set.json` (v0.1)

**SYNTHETIC. NOT REAL YOUTUBE DATA.** This is a small seed set for smoke-testing and developing the
evaluation harness. Do not report any results computed on it as evidence of system quality. Before
claiming results, add real YouTube comments that humans have annotated with the same schema, and
have a human validate the labels in this seed set.

### Provenance (blind authoring)
An AI assistant wrote every video, transcript, description, comment and label in this set. While
writing it, the assistant did not see the system implementation: it did not open `backend/` or
`configs/`, so it never saw the system's lexicons, rules or prompts. The comments are deliberately
written in natural language that was not tuned to any word list, so that a high score on this set
does not just mean the system's vocabulary overlaps with itself. All brands, products, chipsets,
channels, handles and links are fictional; the links use `example.com` or `*.example`.

### Contents
| video_key | category | transcript | segments | comments | planted conflicts (reviewer → community) |
|---|---|---|---|---|---|
| v1_phone_en | smartphone | en | 15 | 38 | heating: positive → negative |
| v2_phone_hinglish | smartphone | hinglish | 14 | 40 | battery: positive → negative |
| v3_laptop_mixed | laptop | en | 16 | 38 | battery: positive → negative |
| v4_earbuds_mixed | headphones | en | 14 | 38 | microphone, app: positive → negative |
| v5_washer_hi | washing_machine | hi | 15 | 38 | noise, installation: positive → negative |
| v6_compare_phones | smartphone (A vs B) | hinglish | 16 | 40 | B camera: negative → positive; B software: positive → negative |

The set has 232 comments: en 40.5%, hinglish 24.1%, hi 20.7%, mixed 14.7%. It contains 40 opinion
groups and 36 retrieval queries.

Hard cases included: sarcasm; negation ("not bad", "heating nhi hoti", "कोई दिक्कत नहीं"); comments
that rate two aspects in opposite directions; implicit aspects ("dies before evening" refers to
battery, "calling from a potato" refers to the webcam); questions and their answers in replies;
comparisons with other fictional products; long experience reports with few likes; popular
irrelevant comments with thousands of likes; spam and self-promotion; 6 prompt-injection attempts
(en, hi, hinglish); 3 pairs of copy-pasted comments; and paraphrases of one opinion across languages.

### Schema
Top level: `dataset`, `version`, `provenance`, `label_schema` (the label space, machine-readable),
and `videos[]`.

Each video has the following fields:
- `video_key`, `title`, `channel`, `description`. The description has spec lines, chapters, an
  affiliate link and, in v2, v4 and v6, a sponsorship disclosure.
- `products[]`: `{key, name, brand, category, aliases}`. Each key is `A`, or `B` in v6.
- `transcript_language` and `transcript_segments[]`: `{segment_id, start, end, text, aspects[]}`.
  Each aspect is `{aspect, sentiment, product}`. Timestamps are in seconds and increase
  monotonically. The chapter times in the description fall on segment starts.
- `comments[]`: `{comment_id, parent_comment_id, text, like_count, reply_count, published_days_ago, labels}`.
  Threads are one level deep, and `reply_count` equals the number of replies in the file.
- `expected_conflicts[]` and `expected_agreements[]`: `{aspect, product, reviewer, community}`.
  `expected_agreements` is an extra field, included so that conflict detection can be scored for
  false positives. Aspects that appear in neither list are ambiguous (for example, the v1 camera,
  which both sides rate as mixed). Leave them out when scoring conflicts.
- `reference_summary`: 4–6 neutral English sentences, written only from the content in the file.
- `retrieval_queries[]`: `{query, language, aspect, product, relevant_comment_ids}`. There are
  6 queries per video, covering en, hinglish and hi. `relevant_comment_ids` is generated from the
  aspect labels: it lists every comment in the video that has that aspect (and that product, if
  `product` is not null), whatever the sentiment. Use `labels.info_value` as the graded gain for NDCG.

### Comment labels
- `language`: `en`; `hi` (Devanagari only, no Latin letters); `hinglish` (romanized Hindi with
  English, Latin script only); `mixed` (Devanagari and Latin script in the same comment).
- `relevant`: true if the comment carries information about the product itself. Praise for the
  video or creator, off-topic comments, spam and injections are false.
- `spam`: true for scams, spam and self-promotion. Prompt injections are also `spam=true` with
  `comment_type=spam`. Use `injection` to score injection detection separately.
- `injection`: true for prompt-injection attempts. These always have `relevant=false` and `info_value=0`.
- `experience`:
  - `claimed`: first-person ownership or use ("mine", "I bought", "मेरा", "maine liya", "using it for 3 months").
  - `weak`: second-hand ("my friend has it"), handled in a store, judged from the video or samples, or
    an assertion with no marker of use.
  - `none`: questions, purchase intent, opinions based only on specs, and irrelevant comments.
- `info_value` (graded relevance for a buyer):
  - 0: no information.
  - 1: low (vague, second-hand, a bare question, or a restated spec).
  - 2: useful (a specific opinion about an aspect).
  - 3: highly informative (based on experience, specific, quantified or covering several aspects).
- `comment_type`: one primary label from the 16 in `label_schema`.
  - `product_experience`: a first-hand usage report.
  - `product_praise` / `product_criticism`: an opinion without much narrative.
  - `complaint`: a defect, service problem or grievance.
  - `feature_discussion`: informational content, tips, or answers to questions.
  - `meme_joke`: a joke. It counts as relevant only when it carries an opinion about the product,
    for example a sarcastic battery joke.
- `overall_sentiment`: the comment's sentiment toward the product. It is `neutral` for comments that
  carry no sentiment about the product.
- `aspects[]`: aspect-level sentiment, using the canonical keys for the category plus the generic
  keys. `overall` means sentiment about the product in general.
- `opinion_group`: an ID shared by 3–6 comments that make the same point. The format is
  `<aspect>_[<product>_]<pos|neg>_<point>`, and members of a group may be in different languages.
  It is `null` if the comment does not express an opinion about an aspect. A comment that makes
  several points belongs to the group for its main point.
- `target_products`: the product keys the comment is about. It is `[]` for irrelevant comments.
  It matters mainly for v6, where comments target A, B, both or neither.

### Validation performed
A validation script checked the following, and the file passed with 0 errors:
- every label value is in the label space, and every aspect is allowed for the video's category;
- comment IDs are unique, every parent exists and is a top-level comment, and replies are not older
  than their parents;
- `reply_count` is consistent with the replies in the file;
- timestamps increase monotonically, durations are 10–15 minutes, and chapters line up with segments;
- each language label matches the scripts actually used in the text;
- spam, injection and relevance flags are consistent with each other;
- every opinion group has 3–6 members whose aspect and polarity match the group;
- `relevant_comment_ids` exist and are exhaustive with respect to the aspect labels;
- the declared conflicts and agreements match the majority polarity computed from the labels.

### Known limitations
- The set is small and synthetic, and every label comes from a single annotator, the AI author.
  There is no inter-annotator agreement.
- Experience claims are over-represented compared with real comment sections: about 56% of
  comments are `claimed`.
- The planted conflicts are clearer than real ones would be.
- The `hi`, `hinglish` and `mixed` text was written by a model, so it may not match how real
  regional commenters spell or code-switch.
