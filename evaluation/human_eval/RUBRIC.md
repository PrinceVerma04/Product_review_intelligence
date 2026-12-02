# Human evaluation rubric

`python evaluation/run_eval.py` writes `human_eval_sheet.csv` (one row per generated claim with its
cited evidence). Two or more annotators fluent in the report language rate each row independently;
report mean scores and inter-annotator agreement (Krippendorff's alpha, ordinal).

| Dimension | 1 | 3 | 5 |
|---|---|---|---|
| **Factuality** | States something false about the video/comments | Mostly correct, minor inaccuracy | Entirely correct |
| **Evidence grounding** | Cited evidence does not support the claim | Partially supports it | Cited evidence clearly supports every part of the claim |
| **Completeness** (rate per report, not per claim) | Misses most important points a careful reader of the comments would mention | Misses some | Covers the important reviewer and community points, including disagreements |
| **Usefulness** | Not helpful for a purchase decision | Somewhat helpful | Directly helpful, specific |
| **Faithfulness** | Distorts the source (exaggerates consensus, presents claims as facts, picks a winner in a conflict) | Slight overstatement | Faithful: reviewer vs community kept distinct, uncertainty expressed, claimed experience not presented as verified |
| **Language quality** | Wrong language / unnatural / mistranslated | Understandable with errors | Natural English / Hindi / Hinglish as requested |

Protocol:

1. Sample videos across categories and languages (at least 20 real product-review videos; include
   comparison videos and videos without transcripts).
2. Generate reports in English and in the dominant comment language, with and without an LLM.
3. Shuffle rows and hide the generation method from annotators.
4. Annotators may open the evidence links; they should not watch the full video unless needed to
   judge factuality of a reviewer claim.
5. Report per-dimension means with 95% bootstrap CIs, per method and per language.
