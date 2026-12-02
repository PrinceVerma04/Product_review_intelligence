/**
 * English UI strings. Every other dictionary must provide exactly these keys (enforced by the
 * `Dictionary` type). AI-generated report prose is NOT translated here; only interface text and
 * the codes the API returns (sentiment, confidence, agreement, stage keys, sources, languages).
 *
 * Placeholders use `{name}`. Plural forms use the `_one` / `_other` suffixes.
 */
export const en = {
  'app.title': 'YouTube Product Review Intelligence',
  'app.tagline':
    'An evidence-grounded summary of the reviewer and community feedback found in the video and its comments.',
  'app.skip': 'Skip to main content',
  'app.uiLanguage': 'Interface language',
  'app.footer':
    'Summaries are built only from the video transcript, its description and public comments. They are not a verdict on any product.',

  /* analyse form */
  'form.heading': 'Analyse a review video',
  'form.url.label': 'YouTube video URL or ID',
  'form.url.placeholder': 'https://www.youtube.com/watch?v=…',
  'form.url.help': 'Paste a youtube.com or youtu.be link, or an 11-character video ID.',
  'form.url.required': 'Enter a YouTube URL or video ID.',
  'form.url.invalid':
    'That is not a YouTube video link. Use a youtube.com or youtu.be URL, or an 11-character video ID.',
  'form.language.label': 'Output language',
  'form.advanced': 'Advanced',
  'form.productHint.label': 'Product name (optional)',
  'form.productHint.help': 'Helps when the product is not detected correctly. Use “A vs B” for comparison videos.',
  'form.refresh': 'Refresh analysis (ignore cache)',
  'form.submit': 'Analyse',
  'form.submitting': 'Analysing…',
  'form.samples.heading': 'Or try a sample video',
  'form.samples.badge': 'Synthetic sample',
  'form.noYoutubeKey':
    'Only the sample videos work until the server is configured with a YOUTUBE_API_KEY.',

  /* output languages */
  'outputLang.auto': 'Auto (match the video)',
  'outputLang.en': 'English',
  'outputLang.hi': 'Hindi',
  'outputLang.hinglish': 'Hinglish',

  /* progress */
  'progress.analyze': 'Analysing the video',
  'progress.summary': 'Generating the summary',
  'progress.loading': 'Loading the report…',
  'progress.submitting': 'Sending the request…',
  'progress.percent': '{n}% complete',
  'progress.failed': 'The analysis could not be completed',
  'progress.retry': 'Try again',
  'progress.warnings': 'Notes from the analysis',
  'progress.ready': 'The report is ready.',

  'stageState.done': 'done',
  'stageState.active': 'in progress',
  'stageState.pending': 'waiting',
  'stageState.failed': 'failed',

  'stage.queued': 'Queued',
  'stage.extract_video_info': 'Extracting video information',
  'stage.fetch_transcript': 'Fetching transcript',
  'stage.fetch_comments': 'Fetching comments',
  'stage.detect_language': 'Detecting languages',
  'stage.identify_product': 'Identifying the product',
  'stage.find_relevant_comments': 'Finding relevant comments',
  'stage.extract_aspects': 'Extracting aspects and sentiment',
  'stage.cluster_opinions': 'Clustering opinions',
  'stage.detect_conflicts': 'Detecting conflicts and building evidence',
  'stage.generate_summary': 'Generating summary',
  'stage.complete': 'Complete',

  /* errors and notices */
  'error.network': 'Could not reach the server. Check your connection and try again.',
  'error.generic': 'Something went wrong. Please try again.',
  'error.rateLimited': 'Too many requests right now. Please wait a minute and try again.',
  'error.jobFailed': 'The analysis could not be completed.',
  'notice.notAnalysed': 'This video has not been analysed yet. Use the form above to analyse it.',

  /* report toolbar */
  'report.label': 'Report',
  'report.language': 'Report language',
  'report.switching': 'Preparing the {lang} report…',
  'report.switchFailed': 'Could not load the {lang} report.',
  'report.idLegend': 'Evidence ids: T = reviewer transcript · C = comment · D = video description.',

  /* sections */
  'section.product': 'Product',
  'section.stats': 'Analysis statistics',
  'section.quickSummary': 'Quick summary',
  'section.pros': 'Pros',
  'section.cons': 'Cons',
  'section.aspects': 'Aspect-wise feedback',
  'section.comparison': 'Comparison',
  'section.reviewer': 'Reviewer perspective',
  'section.community': 'Community perspective',
  'section.common': 'Common user experiences',
  'section.conflicts': 'Conflicting feedback',
  'section.useful': 'Most useful comments',
  'section.moments': 'Important transcript moments',
  'section.productInfo': 'Product information',
  'section.limitations': 'Limitations',
  'section.generation': 'About this report',
  'section.chat': 'Ask about this video',

  'empty.quickSummary': 'No summary points were generated.',
  'empty.pros': 'No clear strengths were found in the evidence.',
  'empty.cons': 'No clear weaknesses were found in the evidence.',
  'empty.aspects': 'No product aspects were found.',
  'empty.reviewer': 'No reviewer perspective is available (the transcript may be unavailable).',
  'empty.community': 'No community perspective is available.',
  'empty.common': 'No experience was reported by several independent commenters.',
  'empty.conflicts': 'No conflicting feedback was detected.',
  'empty.useful': 'No comments were selected.',
  'empty.moments': 'No transcript moments are available.',
  'empty.productInfo': 'The video description has no product information.',
  'empty.limitations': 'No limitations were reported.',

  /* product card */
  'product.brand': 'Brand',
  'product.category': 'Category',
  'product.model': 'Model',
  'product.confidence': 'Identification confidence',
  'product.userConfirmed': 'Confirmed by you',
  'product.unknown': 'The product could not be identified.',
  'product.vs': 'vs',
  'product.video': 'Video',
  'product.channel': 'Channel',
  'product.published': 'Published {date}',
  'product.duration': 'Duration {time}',
  'product.comments': '{n} comments on YouTube',
  'product.thumbnailAlt': 'Video thumbnail',
  'product.confirm.title': 'Please confirm the product',
  'product.confirm.body':
    'We are not sure which product this video reviews. Confirm or correct the name and the video will be analysed again.',
  'product.confirm.label': 'Product name',
  'product.confirm.help': 'Use “A vs B” for comparison videos.',
  'product.confirm.submit': 'Re-analyse with this product',

  'badge.sponsored': 'Sponsored',
  'badge.paidPlacement': 'Paid product placement',
  'badge.affiliate': 'Affiliate links',
  'badge.reviewUnit': 'Review unit provided',
  'badge.synthetic': 'Synthetic sample',

  'category.smartphone': 'Smartphone',
  'category.laptop': 'Laptop',
  'category.headphones': 'Headphones / earbuds',
  'category.washing_machine': 'Washing machine',
  'category.tv': 'TV',
  'category.smartwatch': 'Smartwatch',
  'category.camera': 'Camera',
  'category.vehicle': 'Vehicle',
  'category.home_appliance': 'Home appliance',
  'category.generic': 'General product',

  /* statistics */
  'stats.analysed': 'Comments analysed',
  'stats.relevant': 'Relevant',
  'stats.spam': 'Spam filtered',
  'stats.duplicates': 'Duplicates',
  'stats.injection': 'Instruction-like comments excluded',
  'stats.transcript': 'Transcript',
  'stats.transcriptAvailable': 'Available',
  'stats.transcriptUnavailable': 'Transcript unavailable',
  'stats.autoCaptions': 'auto-generated captions',
  'stats.languages': 'Comment languages',
  'stats.languagesNone': 'No language data.',
  'stats.share': '{n} ({pct})',

  /* claims and evidence chips */
  'claim.showEvidence': 'show evidence',
  'claim.noEvidence': 'no evidence cited',
  'chip.open': 'Open evidence {id}',
  'chip.more': '+{n} more',
  'chip.moreLabel': 'Show all {n} evidence items',

  'sourceType.combined': 'Reviewer + community',
  'sourceType.reviewer': 'Reviewer',
  'sourceType.community': 'Community',
  'sourceType.product_info': 'Description',

  /* aspect table */
  'aspects.caption': 'Feedback per product aspect. Select an aspect to see its evidence.',
  'aspects.col.aspect': 'Aspect',
  'aspects.col.community': 'Community comments',
  'aspects.col.reviewer': 'Reviewer',
  'aspects.col.agreement': 'Agreement',
  'aspects.col.confidence': 'Evidence',
  'aspects.col.sources': 'Sources',
  'aspects.independent_one': '{n} independent comment',
  'aspects.independent_other': '{n} independent comments',
  'aspects.noComments': 'No community comments',
  'aspects.notDiscussed': 'Not discussed',
  'aspects.counts': '{pos} positive, {mixed} mixed, {neu} neutral, {neg} negative',
  'aspects.legend': 'Bar segments',
  'aspects.drawerSubtitle': 'Evidence grouped by source.',

  'group.reviewer': 'Reviewer (transcript)',
  'group.positive': 'Positive comments',
  'group.negative': 'Negative comments',
  'group.mixed': 'Mixed comments',
  'group.description': 'Video description',
  'group.cited': 'Cited evidence',

  /* comparison */
  'comparison.caption': 'Each aspect compared across the products in this video.',
  'comparison.community': 'Community',
  'comparison.reviewer': 'Reviewer',
  'comparison.counts': '+{pos} / −{neg} of {n}',
  'comparison.notCovered': 'Not covered',

  /* conflicts */
  'conflict.type.reviewer_vs_community': 'Reviewer vs community',
  'conflict.type.community_split': 'Community split',
  'conflict.type.claim_vs_experience': 'Description claim vs user experience',
  'conflict.vs': 'vs',
  'conflict.neutralNote': 'Both sides are shown as reported. The evidence does not settle which experience is typical.',
  'conflict.viewSide': 'View this side’s evidence',
  'conflict.count.reviewer_one': '{n} transcript segment',
  'conflict.count.reviewer_other': '{n} transcript segments',
  'conflict.count.community_one': '{n} independent comment',
  'conflict.count.community_other': '{n} independent comments',
  'conflict.count.description_one': '{n} mention in the description',
  'conflict.count.description_other': '{n} mentions in the description',

  'side.reviewer': 'Reviewer',
  'side.community': 'Community',
  'side.description': 'Video description',

  /* common experiences */
  'common.independent_one': '{n} independent comment',
  'common.independent_other': '{n} independent comments',

  /* comments */
  'comment.likes_one': '{n} like',
  'comment.likes_other': '{n} likes',
  'comment.replies_one': '{n} reply',
  'comment.replies_other': '{n} replies',
  'comment.claimed': 'Claimed experience',
  'comment.claimedDays_one': 'Claimed experience · {n} day',
  'comment.claimedDays_other': 'Claimed experience · {n} days',
  'comment.claimedNote': 'Claimed by the commenter; not verified.',
  'comment.viewOnYouTube': 'View on YouTube',
  'comment.showOriginal': 'Show original',
  'comment.showTranslation': 'Show translation',
  'comment.translation': 'Translation',
  'comment.original': 'Original',
  'comment.reply': 'Reply',
  'comment.duplicate': 'Near-duplicate',

  /* comments explorer */
  'explorer.toggle': 'Browse all relevant comments',
  'explorer.aspect': 'Aspect',
  'explorer.anyAspect': 'All aspects',
  'explorer.sentiment': 'Sentiment',
  'explorer.anySentiment': 'Any sentiment',
  'explorer.sentimentNeedsAspect': 'Overall comment sentiment unless an aspect is chosen.',
  'explorer.sort': 'Sort by',
  'explorer.sort.score': 'Most useful',
  'explorer.sort.likes': 'Most liked',
  'explorer.sort.recent': 'Most recent',
  'explorer.total_one': '{n} matching comment',
  'explorer.total_other': '{n} matching comments',
  'explorer.loadMore': 'Load more',
  'explorer.none': 'No comments match these filters.',

  /* transcript moments */
  'moments.watch': 'Watch this section',

  /* product information */
  'productInfo.note':
    'Items from the video description are published by the creator. They are product claims, not user experience.',
  'productInfo.facts': 'From the description',
  'productInfo.disclosures': 'Disclosures and links',
  'productInfo.sponsoredYes': 'The video discloses sponsorship or paid promotion.',
  'productInfo.sponsoredNo': 'No sponsorship disclosure was found.',
  'productInfo.affiliateYes': 'The description contains affiliate links.',
  'productInfo.reviewUnit': 'The reviewer says a review unit was provided.',
  'productInfo.links_one': '{n} link ({a} affiliate, {s} store)',
  'productInfo.links_other': '{n} links ({a} affiliate, {s} store)',
  'productInfo.prices': 'Prices mentioned',
  'productInfo.chapters': 'Chapters',
  'productInfo.hashtags': 'Hashtags',

  /* footer */
  'gen.method': 'Generation method',
  'gen.method.extractive': 'Extractive (no LLM)',
  'gen.method.llm': 'LLM',
  'gen.method.llm+extractive': 'LLM with extractive fallback',
  'gen.model': 'Provider / model',
  'gen.none': 'None',
  'gen.dropped': 'Unsupported claims removed',
  'gen.generated': 'Generated',
  'gen.note': 'Note',
  'gen.download': 'Download Markdown',
  'gen.refresh': 'Refresh analysis',

  /* evidence drawer */
  'drawer.kicker': 'Evidence',
  'drawer.close': 'Close evidence panel',
  'drawer.loading': 'Loading evidence…',
  'drawer.missing': 'Evidence {id} is not available.',
  'drawer.empty': 'No evidence in this group.',
  'drawer.count_one': '{n} item',
  'drawer.count_other': '{n} items',

  'evidence.watchAt': 'Watch at {time}',
  'evidence.viewComment': 'View comment on YouTube',
  'evidence.aspects': 'Aspects',
  'evidence.autoCaptions': 'Auto-generated captions',
  'evidence.creatorPublished': 'Creator-published',
  'evidence.productInferred': 'Product inferred',

  /* chat */
  'chat.intro': 'Answers use only the evidence found in this video’s transcript, description and comments.',
  'chat.suggestions': 'Suggested questions',
  'chat.s1': 'How is the battery?',
  'chat.s2': 'Does it heat?',
  'chat.s3': 'What are the camera complaints?',
  'chat.s4': 'Is it good for gaming?',
  'chat.s5': 'Summarize negative feedback',
  'chat.s6': 'Show me comments about battery',
  'chat.s7': 'Battery kaisi hai?',
  'chat.label': 'Your question',
  'chat.placeholder': 'Ask about battery, heating, camera…',
  'chat.send': 'Ask',
  'chat.sending': 'Searching the evidence…',
  'chat.counter': '{n}/{max}',
  'chat.you': 'You',
  'chat.answer': 'Answer',
  'chat.insufficient': 'Not enough evidence',
  'chat.evidence': 'View evidence ({n})',
  'chat.evidenceTitle': 'Evidence for: {q}',
  'chat.rateLimited':
    'You are asking questions faster than the server allows. Please wait a minute, then try again.',
  'chat.empty': 'Ask a question or pick a suggestion.',
  'chat.tooLong': 'Questions are limited to {max} characters.',
  'chat.messages': 'Conversation',

  /* codes */
  'sentiment.positive': 'Positive',
  'sentiment.negative': 'Negative',
  'sentiment.mixed': 'Mixed',
  'sentiment.neutral': 'Neutral',
  'sentiment.insufficient': 'Insufficient evidence',
  'sentiment.claim': 'Claim',

  'confidence.high': 'High evidence',
  'confidence.moderate': 'Moderate evidence',
  'confidence.limited': 'Limited evidence',

  'agreement.agree': 'Agree',
  'agreement.conflict': 'Conflict',
  'agreement.partial': 'Partly agree',
  'agreement.reviewer_only': 'Reviewer only',
  'agreement.community_only': 'Community only',
  'agreement.none': 'Not enough data',

  'source.transcript': 'Reviewer · transcript',
  'source.comment': 'Comment',
  'source.description': 'Description',

  'lang.en': 'English',
  'lang.hi': 'Hindi',
  'lang.hinglish': 'Hinglish',
  'lang.mixed': 'Mixed / code-mixed',
  'lang.und': 'Unknown',

  'common.opensNewTab': '(opens in a new tab)',
  'common.loading': 'Loading…',
} satisfies Record<string, string>;

export type MessageKey = keyof typeof en;
export type Dictionary = Record<MessageKey, string>;
