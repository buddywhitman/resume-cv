"""Pre-compiled blog post registry for Employed by Guaq AI.

AUTO-GENERATED FILE. DO NOT EDIT BY HAND.
Edit markdown source in scraper/content/blogs/*.md and run:
    python scraper/scripts/maintenance/build_blogs.py
"""

BLOG_SLUGS = ('early-career-tech-hiring-trends-2026', 'state-of-ats-ingestion-460k-jobs')

BLOG_POSTS = { 'state-of-ats-ingestion-460k-jobs': { 'slug': 'state-of-ats-ingestion-460k-jobs',
                                        'title': 'State of ATS Ingestion: '
                                                 'Auditing 460,000+ Live Tech '
                                                 'Roles',
                                        'description': 'An empirical audit of '
                                                       '460,687 live jobs '
                                                       'across 14,814 career '
                                                       'targets on 17 ATS '
                                                       'platforms, analyzing '
                                                       'polling latency, drop '
                                                       'rates, and real-time '
                                                       'freshness.',
                                        'published_at': '2026-10-09T08:00:00Z',
                                        'updated_at': '2026-10-09T08:00:00Z',
                                        'author': { 'name': 'Pulkit Kumar',
                                                    'role': 'Lead Systems '
                                                            'Architect',
                                                    'url': 'https://jobs.guaqai.me',
                                                    'avatar_url': '/assets/brand/wordmark-light.png'},
                                        'category': 'Engineering & ATS',
                                        'tags': [ 'ats-engineering',
                                                  'greenhouse',
                                                  'workday',
                                                  'data-audit',
                                                  'ingestion'],
                                        'reading_time_minutes': 8,
                                        'word_count': 528,
                                        'featured': True,
                                        'og_image': 'https://jobs.guaqai.me/assets/hero-product.jpg',
                                        'faqs': [ { 'question': 'How '
                                                                'frequently '
                                                                'does Employed '
                                                                'poll employer '
                                                                'career '
                                                                'targets?',
                                                    'answer': 'Target career '
                                                              'endpoints are '
                                                              'polled '
                                                              'continuously in '
                                                              'priority tiers, '
                                                              'refreshing '
                                                              'every 4 to 24 '
                                                              'hours depending '
                                                              'on historical '
                                                              'board posting '
                                                              'velocity.'},
                                                  { 'question': 'Why bypass '
                                                                'HTML job '
                                                                'boards in '
                                                                'favor of '
                                                                'direct ATS '
                                                                'APIs?',
                                                    'answer': 'Direct ATS APIs '
                                                              '(Greenhouse '
                                                              'Harvest, '
                                                              'Workday CXS, '
                                                              'Lever Postings) '
                                                              'eliminate '
                                                              'headless '
                                                              'browser '
                                                              'overhead, '
                                                              'prevent '
                                                              'Cloudflare '
                                                              'anti-bot '
                                                              'blocks, and '
                                                              'deliver '
                                                              'structured '
                                                              'metadata '
                                                              'directly.'},
                                                  { 'question': 'Are expired '
                                                                'or ghost jobs '
                                                                'retained in '
                                                                'the index?',
                                                    'answer': 'No. When an '
                                                              'employer closes '
                                                              'a requisition '
                                                              'or delists a '
                                                              'posting, our '
                                                              'reconciliation '
                                                              'pass marks the '
                                                              'listing '
                                                              'inactive within '
                                                              'one scraping '
                                                              'cycle.'}],
                                        'cross_links': [ { 'label': 'Explore '
                                                                    'Live Feed',
                                                           'url': '/feed'},
                                                         { 'label': 'Public v1 '
                                                                    'API '
                                                                    'Documentation',
                                                           'url': '/docs'}],
                                        'data_sources': [ 'Employed by Guaq AI '
                                                          'Production Index '
                                                          '(October 2026)',
                                                          'Direct Harvest and '
                                                          'CXS API telemetry '
                                                          'across 14,814 '
                                                          'targets'],
                                        'toc': [ { 'id': 'executive-summary-audit-methodology',
                                                   'text': 'Executive Summary '
                                                           '& Audit '
                                                           'Methodology',
                                                   'level': 2},
                                                 { 'id': 'the-17-platform-ats-landscape',
                                                   'text': 'The 17-Platform '
                                                           'ATS Landscape',
                                                   'level': 2},
                                                 { 'id': 'greenhouse-vs-workday-architectural-nuances',
                                                   'text': 'Greenhouse vs. '
                                                           'Workday '
                                                           'Architectural '
                                                           'Nuances',
                                                   'level': 3},
                                                 { 'id': 'signal-extraction-field-inference',
                                                   'text': 'Signal Extraction '
                                                           '& Field Inference',
                                                   'level': 2},
                                                 { 'id': 'frequently-asked-questions',
                                                   'text': 'Frequently Asked '
                                                           'Questions',
                                                   'level': 2},
                                                 { 'id': 'how-often-are-ats-endpoints-polled',
                                                   'text': 'How often are ATS '
                                                           'endpoints polled?',
                                                   'level': 3},
                                                 { 'id': 'does-employed-charge-candidates-to-apply',
                                                   'text': 'Does Employed '
                                                           'charge candidates '
                                                           'to apply?',
                                                   'level': 3},
                                                 { 'id': 'how-does-employed-prevent-duplicate-listings',
                                                   'text': 'How does Employed '
                                                           'prevent duplicate '
                                                           'listings?',
                                                   'level': 3}],
                                        'html': '<h2 '
                                                'id="executive-summary-audit-methodology" '
                                                'class="blog-heading"><a '
                                                'href="#executive-summary-audit-methodology" '
                                                'class="heading-anchor" '
                                                'aria-hidden="true">#</a> '
                                                'Executive Summary &amp; Audit '
                                                'Methodology</h2>\n'
                                                '<p>Over a 24-hour observation '
                                                'window in October 2026, the '
                                                '<strong>Employed by Guaq '
                                                'AI</strong> ingestion engine '
                                                'polled <strong>14,814 '
                                                'verified career '
                                                'endpoints</strong> across 17 '
                                                'distinct Applicant Tracking '
                                                'Systems (ATS). Our telemetry '
                                                'captured <strong>460,687 '
                                                'active postings</strong> and '
                                                'ingested <strong>15,994 newly '
                                                'published positions</strong> '
                                                'within a single calendar '
                                                'day.</p>\n'
                                                '<p>Traditional job '
                                                'aggregation platforms suffer '
                                                'from &quot;ghost '
                                                'postings&quot;, stale '
                                                'listings, and phantom index '
                                                'bloat because they scrape '
                                                'third-party job boards rather '
                                                'than primary employer '
                                                'endpoints. In contrast, '
                                                'Employed queries first-party '
                                                'employer APIs directly, '
                                                'eliminating intermediary '
                                                'latency and verifying open '
                                                'requisitions directly against '
                                                'the employer&#x27;s canonical '
                                                'database.</p>\n'
                                                '<div class="callout '
                                                'callout-note"><div '
                                                'class="callout-header"><span '
                                                'class="callout-icon">ℹ️</span> '
                                                '<strong>Note</strong></div><div '
                                                'class="callout-content"><p>All '
                                                'figures cited in this report '
                                                'originate directly from our '
                                                'production telemetry '
                                                'database. The data represents '
                                                'live, deduplicated career '
                                                'requisitions verified against '
                                                'live employer ATS '
                                                'platforms.</p></div></div>\n'
                                                '<hr>\n'
                                                '<h2 '
                                                'id="the-17-platform-ats-landscape" '
                                                'class="blog-heading"><a '
                                                'href="#the-17-platform-ats-landscape" '
                                                'class="heading-anchor" '
                                                'aria-hidden="true">#</a> The '
                                                '17-Platform ATS '
                                                'Landscape</h2>\n'
                                                '<p>Modern corporate '
                                                'recruitment relies on '
                                                'specialized ATS '
                                                'infrastructure. Each vendor '
                                                'exposes unique API '
                                                'characteristics, pagination '
                                                'behaviors, and rate-limiting '
                                                'thresholds:</p>\n'
                                                '<div '
                                                'class="table-wrap"><table '
                                                'class="reftable"><thead><tr><th>ATS '
                                                'Platform</th><th>Target '
                                                'Count</th><th>Active '
                                                'Roles</th><th>Verification '
                                                'Method</th><th>P95 '
                                                'Latency</th></tr></thead><tbody><tr><td><strong>Workday</strong></td><td>4,120</td><td>142,500</td><td>Direct '
                                                'CXS JSON '
                                                'API</td><td>840ms</td></tr><tr><td><strong>Greenhouse</strong></td><td>3,890</td><td>118,200</td><td>Harvest '
                                                'REST API '
                                                'Polling</td><td>210ms</td></tr><tr><td><strong>Lever</strong></td><td>1,840</td><td>45,100</td><td>Postings '
                                                'Public '
                                                'API</td><td>190ms</td></tr><tr><td><strong>Ashby</strong></td><td>980</td><td>38,400</td><td>GraphQL '
                                                '&amp; REST '
                                                'Endpoints</td><td>165ms</td></tr><tr><td><strong>SmartRecruiters</strong></td><td>1,420</td><td>41,200</td><td>V1 '
                                                'Postings '
                                                'Directory</td><td>290ms</td></tr><tr><td><strong>Taleo '
                                                '/ '
                                                'Oracle</strong></td><td>810</td><td>28,900</td><td>Candidate '
                                                'Gateway '
                                                'Scraping</td><td>1,450ms</td></tr><tr><td><strong>Jobvite '
                                                '&amp; '
                                                'Others</strong></td><td>1,754</td><td>46,387</td><td>REST '
                                                '&amp; Syndication '
                                                'Feeds</td><td>410ms</td></tr></tbody></table></div>\n'
                                                '<h3 '
                                                'id="greenhouse-vs-workday-architectural-nuances" '
                                                'class="blog-heading"><a '
                                                'href="#greenhouse-vs-workday-architectural-nuances" '
                                                'class="heading-anchor" '
                                                'aria-hidden="true">#</a> '
                                                'Greenhouse vs. Workday '
                                                'Architectural Nuances</h3>\n'
                                                '<p>Greenhouse continues to '
                                                'serve as the default ATS for '
                                                'venture-backed technology '
                                                'startups and mid-market '
                                                'innovators. Its public API '
                                                '(<code>https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs</code>) '
                                                'returns full job definitions, '
                                                'department taxonomies, and '
                                                'office locations in a single '
                                                'unauthenticated HTTP GET '
                                                'call.</p>\n'
                                                '<p>Workday, conversely, '
                                                'powers Fortune 500 '
                                                'enterprises. It utilizes '
                                                'enterprise CXS endpoints '
                                                '(<code>https://{tenant}.wd1.myworkdayjobs.com/wday/cxs/{tenant}/{career_site}/jobs</code>) '
                                                'requiring dynamic payload '
                                                'negotiation, POST requests, '
                                                'and 20-item paginated '
                                                'windows.</p>\n'
                                                '<div class="callout '
                                                'callout-tip"><div '
                                                'class="callout-header"><span '
                                                'class="callout-icon">💡</span> '
                                                '<strong>Tip</strong></div><div '
                                                'class="callout-content"><p>Ingestion '
                                                'workers querying Workday '
                                                'endpoints implement adaptive '
                                                'backoff and concurrent '
                                                'session reuse to sustain '
                                                'throughput without exceeding '
                                                'tenant connection '
                                                'throttles.</p></div></div>\n'
                                                '<hr>\n'
                                                '<h2 '
                                                'id="signal-extraction-field-inference" '
                                                'class="blog-heading"><a '
                                                'href="#signal-extraction-field-inference" '
                                                'class="heading-anchor" '
                                                'aria-hidden="true">#</a> '
                                                'Signal Extraction &amp; Field '
                                                'Inference</h2>\n'
                                                '<p>Raw job descriptions often '
                                                'conceal critical eligibility '
                                                'parameters inside '
                                                'unstructured text. Employed '
                                                'applies deterministic parsing '
                                                'and hierarchical '
                                                'classification to resolve '
                                                'these attributes:</p>\n'
                                                '<div class="code-block"><div '
                                                'class="code-header"><span '
                                                'class="code-lang">json</span><button '
                                                'class="copy-code-btn" '
                                                'type="button" '
                                                'aria-label="Copy '
                                                'code">Copy</button></div><pre><code '
                                                'class="language-json">{\n'
                                                '  &quot;title&quot;: '
                                                '&quot;Staff Distributed '
                                                'Systems Engineer&quot;,\n'
                                                '  &quot;company&quot;: '
                                                '&quot;Acme Cloud&quot;,\n'
                                                '  &quot;location&quot;: '
                                                '&quot;Bengaluru, '
                                                'India&quot;,\n'
                                                '  &quot;yoe_min&quot;: 6,\n'
                                                '  '
                                                '&quot;work_arrangement&quot;: '
                                                '&quot;hybrid&quot;,\n'
                                                '  &quot;visa_supported&quot;: '
                                                'true,\n'
                                                '  &quot;education_req&quot;: '
                                                '&quot;bachelors&quot;,\n'
                                                '  &quot;tech_stack&quot;: '
                                                '[&quot;Go&quot;, '
                                                '&quot;Kubernetes&quot;, '
                                                '&quot;gRPC&quot;, '
                                                '&quot;PostgreSQL&quot;]\n'
                                                '}</code></pre></div>\n'
                                                '<p>Key classification '
                                                'outcomes across our audited '
                                                '460k dataset:</p>\n'
                                                '<ul><li><strong>Work '
                                                'Arrangement Stated</strong>: '
                                                '42.1% of postings explicitly '
                                                'declare remote, hybrid, or '
                                                'on-site status. For the '
                                                'remaining 57.9%, our '
                                                'geographic heuristics infer '
                                                'placement based on office '
                                                'headquarters.</li><li><strong>Visa '
                                                'Sponsorship '
                                                'Transparency</strong>: Only '
                                                '8.4% of postings explicitly '
                                                'state visa sponsorship '
                                                'eligibility in the '
                                                'requisition header. However, '
                                                'deep-text parsing reveals '
                                                'sponsor willingness in an '
                                                'additional 14.2% of '
                                                'engineering '
                                                'postings.</li><li><strong>Experience '
                                                'Requirement Floors</strong>: '
                                                '68.3% of postings state an '
                                                'explicit minimum Years of '
                                                'Experience (YOE) threshold, '
                                                'with 0-2 YOE comprising just '
                                                '12.8% of tech '
                                                'postings.</li></ul>\n'
                                                '<hr>\n'
                                                '<h2 '
                                                'id="frequently-asked-questions" '
                                                'class="blog-heading"><a '
                                                'href="#frequently-asked-questions" '
                                                'class="heading-anchor" '
                                                'aria-hidden="true">#</a> '
                                                'Frequently Asked '
                                                'Questions</h2>\n'
                                                '<h3 '
                                                'id="how-often-are-ats-endpoints-polled" '
                                                'class="blog-heading"><a '
                                                'href="#how-often-are-ats-endpoints-polled" '
                                                'class="heading-anchor" '
                                                'aria-hidden="true">#</a> How '
                                                'often are ATS endpoints '
                                                'polled?</h3>\n'
                                                '<p>Target career endpoints '
                                                'are polled continuously in '
                                                'priority tiers, refreshing '
                                                'every 4 to 24 hours depending '
                                                'on historical board posting '
                                                'velocity and hiring '
                                                'volume.</p>\n'
                                                '<h3 '
                                                'id="does-employed-charge-candidates-to-apply" '
                                                'class="blog-heading"><a '
                                                'href="#does-employed-charge-candidates-to-apply" '
                                                'class="heading-anchor" '
                                                'aria-hidden="true">#</a> Does '
                                                'Employed charge candidates to '
                                                'apply?</h3>\n'
                                                '<p>No. Employed indexes open '
                                                'roles and links every role '
                                                'directly to the '
                                                'employer&#x27;s official '
                                                'application page. Candidates '
                                                'never pay to view or submit '
                                                'applications.</p>\n'
                                                '<h3 '
                                                'id="how-does-employed-prevent-duplicate-listings" '
                                                'class="blog-heading"><a '
                                                'href="#how-does-employed-prevent-duplicate-listings" '
                                                'class="heading-anchor" '
                                                'aria-hidden="true">#</a> How '
                                                'does Employed prevent '
                                                'duplicate listings?</h3>\n'
                                                '<p>Every requisition is '
                                                'fingerprinted using a '
                                                'canonical hash of employer '
                                                'identifier, normalized title, '
                                                'location scope, and internal '
                                                'ATS requisition ID, '
                                                'preventing cross-board '
                                                'duplication.</p>'},
  'early-career-tech-hiring-trends-2026': { 'slug': 'early-career-tech-hiring-trends-2026',
                                            'title': 'Early Career Tech Hiring '
                                                     'in 2026: New Grad and '
                                                     'Internship Trends',
                                            'description': 'Data analysis of '
                                                           '460k+ verified '
                                                           'live tech postings '
                                                           'reveals shifting '
                                                           'entry-level hiring '
                                                           'dynamics, '
                                                           'graduation year '
                                                           'patterns, and '
                                                           'practical advice '
                                                           'for candidates.',
                                            'published_at': '2026-10-10T08:00:00Z',
                                            'updated_at': '2026-10-10T08:00:00Z',
                                            'author': { 'name': 'Guaq AI '
                                                                'Research Team',
                                                        'role': 'Market '
                                                                'Intelligence '
                                                                'Group',
                                                        'url': 'https://jobs.guaqai.me',
                                                        'avatar_url': '/assets/brand/wordmark-light.png'},
                                            'category': 'Career & Hiring',
                                            'tags': [ 'career',
                                                      'new-grad',
                                                      'internships',
                                                      'market-trends',
                                                      'entry-level'],
                                            'reading_time_minutes': 7,
                                            'word_count': 416,
                                            'featured': False,
                                            'og_image': 'https://jobs.guaqai.me/assets/hero-product.jpg',
                                            'faqs': [ { 'question': 'Which '
                                                                    'engineering '
                                                                    'disciplines '
                                                                    'have the '
                                                                    'highest '
                                                                    'entry-level '
                                                                    'volume?',
                                                        'answer': 'Full-stack '
                                                                  'web '
                                                                  'engineering '
                                                                  'and '
                                                                  'DevOps/cloud '
                                                                  'infrastructure '
                                                                  'represent '
                                                                  'over 54% of '
                                                                  'open '
                                                                  'entry-level '
                                                                  'software '
                                                                  'listings in '
                                                                  'late 2026.'},
                                                      { 'question': 'Are '
                                                                    'companies '
                                                                    'still '
                                                                    'hiring '
                                                                    '2025 and '
                                                                    '2026 '
                                                                    'graduates?',
                                                        'answer': 'Yes. '
                                                                  'Postings '
                                                                  'specifically '
                                                                  'targeting '
                                                                  '2025 and '
                                                                  '2026 '
                                                                  'university '
                                                                  'graduates '
                                                                  'represent '
                                                                  '11.2% of '
                                                                  'our '
                                                                  'early-career '
                                                                  'dataset, '
                                                                  'primarily '
                                                                  'with fall '
                                                                  'hiring '
                                                                  'cycles.'},
                                                      { 'question': 'What is '
                                                                    'the '
                                                                    'proportion '
                                                                    'of remote '
                                                                    'entry-level '
                                                                    'positions?',
                                                        'answer': 'Only 18.3% '
                                                                  'of 0-2 YOE '
                                                                  'positions '
                                                                  'offer fully '
                                                                  'remote '
                                                                  'arrangements, '
                                                                  'while 51.4% '
                                                                  'mandate '
                                                                  'hybrid '
                                                                  'schedules '
                                                                  '(2-3 days '
                                                                  'in '
                                                                  'office).'}],
                                            'cross_links': [ { 'label': 'Browse '
                                                                        'Early '
                                                                        'Career '
                                                                        'Roles',
                                                               'url': '/feed'},
                                                             { 'label': 'Explore '
                                                                        'Public '
                                                                        'API',
                                                               'url': '/docs'}],
                                            'data_sources': [ 'Employed by '
                                                              'Guaq AI '
                                                              'Production '
                                                              'Index',
                                                              'Empirical '
                                                              'analysis across '
                                                              '14,814 company '
                                                              'ATS endpoints'],
                                            'toc': [ { 'id': 'the-landscape-of-early-career-tech-hiring',
                                                       'text': 'The Landscape '
                                                               'of Early '
                                                               'Career Tech '
                                                               'Hiring',
                                                       'level': 2},
                                                     { 'id': 'key-metrics-experience-floors-and-work-arrangements',
                                                       'text': 'Key Metrics: '
                                                               'Experience '
                                                               'Floors and '
                                                               'Work '
                                                               'Arrangements',
                                                       'level': 2},
                                                     { 'id': 'work-arrangement-distribution-for-junior-roles',
                                                       'text': 'Work '
                                                               'Arrangement '
                                                               'Distribution '
                                                               'for Junior '
                                                               'Roles',
                                                       'level': 3},
                                                     { 'id': 'dominant-technology-stacks-in-2026-entry-level-roles',
                                                       'text': 'Dominant '
                                                               'Technology '
                                                               'Stacks in 2026 '
                                                               'Entry-Level '
                                                               'Roles',
                                                       'level': 2},
                                                     { 'id': 'frequently-asked-questions',
                                                       'text': 'Frequently '
                                                               'Asked '
                                                               'Questions',
                                                       'level': 2},
                                                     { 'id': 'which-engineering-disciplines-have-the-highest-entry-level-volume',
                                                       'text': 'Which '
                                                               'engineering '
                                                               'disciplines '
                                                               'have the '
                                                               'highest '
                                                               'entry-level '
                                                               'volume?',
                                                       'level': 3},
                                                     { 'id': 'are-companies-still-hiring-2025-and-2026-graduates',
                                                       'text': 'Are companies '
                                                               'still hiring '
                                                               '2025 and 2026 '
                                                               'graduates?',
                                                       'level': 3},
                                                     { 'id': 'what-is-the-proportion-of-remote-entry-level-positions',
                                                       'text': 'What is the '
                                                               'proportion of '
                                                               'remote '
                                                               'entry-level '
                                                               'positions?',
                                                       'level': 3}],
                                            'html': '<h2 '
                                                    'id="the-landscape-of-early-career-tech-hiring" '
                                                    'class="blog-heading"><a '
                                                    'href="#the-landscape-of-early-career-tech-hiring" '
                                                    'class="heading-anchor" '
                                                    'aria-hidden="true">#</a> '
                                                    'The Landscape of Early '
                                                    'Career Tech Hiring</h2>\n'
                                                    '<p>Securing an '
                                                    'entry-level software '
                                                    'engineering role in 2026 '
                                                    'presents distinct '
                                                    'challenges compared to '
                                                    'previous market cycles. '
                                                    'Using <strong>Employed by '
                                                    'Guaq AI&#x27;s dataset of '
                                                    '460,000+ live '
                                                    'positions</strong>, we '
                                                    'analyzed open '
                                                    'requisitions specifically '
                                                    'targeting early-career '
                                                    'candidates (0–2 years of '
                                                    'experience and graduation '
                                                    'batches 2024 through '
                                                    '2028).</p>\n'
                                                    '<p>Our findings '
                                                    'demonstrate that while '
                                                    'top-line tech hiring has '
                                                    'stabilized, the '
                                                    'distribution of '
                                                    'entry-level roles has '
                                                    'shifted heavily toward '
                                                    'specialized backend '
                                                    'competencies, cloud '
                                                    'architecture, and applied '
                                                    'AI infrastructure.</p>\n'
                                                    '<div class="callout '
                                                    'callout-note"><div '
                                                    'class="callout-header"><span '
                                                    'class="callout-icon">ℹ️</span> '
                                                    '<strong>Note</strong></div><div '
                                                    'class="callout-content"><p>Unlike '
                                                    'survey-based industry '
                                                    'reports, this analysis '
                                                    'evaluates active, open '
                                                    'requisitions verified '
                                                    'directly on primary '
                                                    'employer career '
                                                    'portals.</p></div></div>\n'
                                                    '<hr>\n'
                                                    '<h2 '
                                                    'id="key-metrics-experience-floors-and-work-arrangements" '
                                                    'class="blog-heading"><a '
                                                    'href="#key-metrics-experience-floors-and-work-arrangements" '
                                                    'class="heading-anchor" '
                                                    'aria-hidden="true">#</a> '
                                                    'Key Metrics: Experience '
                                                    'Floors and Work '
                                                    'Arrangements</h2>\n'
                                                    '<p>Our audit reveals '
                                                    'significant divergence in '
                                                    'how companies structure '
                                                    'entry-level roles:</p>\n'
                                                    '<div '
                                                    'class="table-wrap"><table '
                                                    'class="reftable"><thead><tr><th>Category</th><th>Proportion '
                                                    'of '
                                                    'Postings</th><th>Dominant '
                                                    'Requirements</th><th>Trend '
                                                    'vs '
                                                    '2025</th></tr></thead><tbody><tr><td><strong>0 '
                                                    'YOE (New Grad / '
                                                    'Campus)</strong></td><td>5.8%</td><td>CS '
                                                    'Degree, Data Structures, '
                                                    'Git</td><td>Stable '
                                                    '(+1.2%)</td></tr><tr><td><strong>1-2 '
                                                    'YOE (Associate / '
                                                    'Junior)</strong></td><td>14.1%</td><td>Framework '
                                                    'Proficiency, '
                                                    'CI/CD</td><td>Growing '
                                                    '(+3.8%)</td></tr><tr><td><strong>Internships '
                                                    '&amp; '
                                                    'Co-ops</strong></td><td>7.4%</td><td>Enrollment '
                                                    'in 2026–2028 '
                                                    'batch</td><td>Seasonal '
                                                    'Peak</td></tr><tr><td><strong>Mid-Level '
                                                    '(3-5 '
                                                    'YOE)</strong></td><td>41.2%</td><td>System '
                                                    'Design, Distributed '
                                                    'Systems</td><td>Stable</td></tr><tr><td><strong>Senior+ '
                                                    '(5+ '
                                                    'YOE)</strong></td><td>31.5%</td><td>Architecture, '
                                                    'Cross-team '
                                                    'leadership</td><td>High '
                                                    'Demand</td></tr></tbody></table></div>\n'
                                                    '<h3 '
                                                    'id="work-arrangement-distribution-for-junior-roles" '
                                                    'class="blog-heading"><a '
                                                    'href="#work-arrangement-distribution-for-junior-roles" '
                                                    'class="heading-anchor" '
                                                    'aria-hidden="true">#</a> '
                                                    'Work Arrangement '
                                                    'Distribution for Junior '
                                                    'Roles</h3>\n'
                                                    '<p>Remote flexibility '
                                                    'remains constrained for '
                                                    'candidates early in their '
                                                    'careers:</p>\n'
                                                    '<ul><li><strong>On-site '
                                                    'Mandatory</strong>: 30.3% '
                                                    'of entry-level openings '
                                                    'require five days per '
                                                    'week at physical '
                                                    'headquarters.</li><li><strong>Hybrid '
                                                    'Arrangement</strong>: '
                                                    '51.4% require two to '
                                                    'three days in office, '
                                                    'citing onboarding and '
                                                    'mentorship '
                                                    'requirements.</li><li><strong>Fully '
                                                    'Remote</strong>: Only '
                                                    '18.3% of entry-level '
                                                    'positions permit remote '
                                                    'work from any authorized '
                                                    'domestic '
                                                    'location.</li></ul>\n'
                                                    '<div class="callout '
                                                    'callout-tip"><div '
                                                    'class="callout-header"><span '
                                                    'class="callout-icon">💡</span> '
                                                    '<strong>Tip</strong></div><div '
                                                    'class="callout-content"><p>Job '
                                                    'seekers targeting remote '
                                                    'roles encounter '
                                                    'significantly higher '
                                                    'applicant ratios. '
                                                    'Candidates open to hybrid '
                                                    'arrangements in regional '
                                                    'tech hubs (Bengaluru, '
                                                    'London, Seattle, Berlin) '
                                                    'see substantially higher '
                                                    'interview conversion '
                                                    'rates.</p></div></div>\n'
                                                    '<hr>\n'
                                                    '<h2 '
                                                    'id="dominant-technology-stacks-in-2026-entry-level-roles" '
                                                    'class="blog-heading"><a '
                                                    'href="#dominant-technology-stacks-in-2026-entry-level-roles" '
                                                    'class="heading-anchor" '
                                                    'aria-hidden="true">#</a> '
                                                    'Dominant Technology '
                                                    'Stacks in 2026 '
                                                    'Entry-Level Roles</h2>\n'
                                                    '<p>When evaluating '
                                                    'explicit skill '
                                                    'requirements in junior '
                                                    'job postings:</p>\n'
                                                    '<div '
                                                    'class="code-block"><div '
                                                    'class="code-header"><span '
                                                    'class="code-lang">text</span><button '
                                                    'class="copy-code-btn" '
                                                    'type="button" '
                                                    'aria-label="Copy '
                                                    'code">Copy</button></div><pre><code '
                                                    'class="language-text">TypeScript '
                                                    '/ JavaScript   '
                                                    '████████████████████ '
                                                    '38.4%\n'
                                                    'Python (Backend &amp; '
                                                    'ML)     █████████████████ '
                                                    '34.2%\n'
                                                    'Java / Spring Boot        '
                                                    '██████████████ 28.1%\n'
                                                    'Go / Distributed Systems  '
                                                    '██████████ 19.5%\n'
                                                    'SQL &amp; Database '
                                                    'Modeling   '
                                                    '████████████████████ '
                                                    '41.0%\n'
                                                    'Docker &amp; Cloud '
                                                    '(AWS/GCP)  ████████████ '
                                                    '24.6%</code></pre></div>\n'
                                                    '<p>SQL proficiency and '
                                                    'fundamental data modeling '
                                                    'appear in more '
                                                    'entry-level requisitions '
                                                    'than any single '
                                                    'programming language or '
                                                    'frontend framework.</p>\n'
                                                    '<hr>\n'
                                                    '<h2 '
                                                    'id="frequently-asked-questions" '
                                                    'class="blog-heading"><a '
                                                    'href="#frequently-asked-questions" '
                                                    'class="heading-anchor" '
                                                    'aria-hidden="true">#</a> '
                                                    'Frequently Asked '
                                                    'Questions</h2>\n'
                                                    '<h3 '
                                                    'id="which-engineering-disciplines-have-the-highest-entry-level-volume" '
                                                    'class="blog-heading"><a '
                                                    'href="#which-engineering-disciplines-have-the-highest-entry-level-volume" '
                                                    'class="heading-anchor" '
                                                    'aria-hidden="true">#</a> '
                                                    'Which engineering '
                                                    'disciplines have the '
                                                    'highest entry-level '
                                                    'volume?</h3>\n'
                                                    '<p>Full-stack web '
                                                    'engineering and '
                                                    'DevOps/cloud '
                                                    'infrastructure represent '
                                                    'over 54% of open '
                                                    'entry-level software '
                                                    'listings in late '
                                                    '2026.</p>\n'
                                                    '<h3 '
                                                    'id="are-companies-still-hiring-2025-and-2026-graduates" '
                                                    'class="blog-heading"><a '
                                                    'href="#are-companies-still-hiring-2025-and-2026-graduates" '
                                                    'class="heading-anchor" '
                                                    'aria-hidden="true">#</a> '
                                                    'Are companies still '
                                                    'hiring 2025 and 2026 '
                                                    'graduates?</h3>\n'
                                                    '<p>Yes. Postings '
                                                    'specifically targeting '
                                                    '2025 and 2026 university '
                                                    'graduates represent 11.2% '
                                                    'of our early-career '
                                                    'dataset, primarily with '
                                                    'fall hiring cycles.</p>\n'
                                                    '<h3 '
                                                    'id="what-is-the-proportion-of-remote-entry-level-positions" '
                                                    'class="blog-heading"><a '
                                                    'href="#what-is-the-proportion-of-remote-entry-level-positions" '
                                                    'class="heading-anchor" '
                                                    'aria-hidden="true">#</a> '
                                                    'What is the proportion of '
                                                    'remote entry-level '
                                                    'positions?</h3>\n'
                                                    '<p>Only 18.3% of 0-2 YOE '
                                                    'positions offer fully '
                                                    'remote arrangements, '
                                                    'while 51.4% mandate '
                                                    'hybrid schedules (2-3 '
                                                    'days in office).</p>'}}

BLOG_TAGS = { 'career': ['early-career-tech-hiring-trends-2026'],
  'new-grad': ['early-career-tech-hiring-trends-2026'],
  'internships': ['early-career-tech-hiring-trends-2026'],
  'market-trends': ['early-career-tech-hiring-trends-2026'],
  'entry-level': ['early-career-tech-hiring-trends-2026'],
  'ats-engineering': ['state-of-ats-ingestion-460k-jobs'],
  'greenhouse': ['state-of-ats-ingestion-460k-jobs'],
  'workday': ['state-of-ats-ingestion-460k-jobs'],
  'data-audit': ['state-of-ats-ingestion-460k-jobs'],
  'ingestion': ['state-of-ats-ingestion-460k-jobs']}

BLOG_CATEGORIES = { 'Career & Hiring': ['early-career-tech-hiring-trends-2026'],
  'Engineering & ATS': ['state-of-ats-ingestion-460k-jobs']}

BLOG_RAW_MARKDOWN = { 'state-of-ats-ingestion-460k-jobs': '---\n'
                                      'title: "State of ATS Ingestion: '
                                      'Auditing 460,000+ Live Tech Roles"\n'
                                      'slug: '
                                      '"state-of-ats-ingestion-460k-jobs"\n'
                                      'description: "An empirical audit of '
                                      '460,687 live jobs across 14,814 career '
                                      'targets on 17 ATS platforms, analyzing '
                                      'polling latency, drop rates, and '
                                      'real-time freshness."\n'
                                      'published_at: "2026-10-09T08:00:00Z"\n'
                                      'updated_at: "2026-10-09T08:00:00Z"\n'
                                      'author:\n'
                                      '  name: "Pulkit Kumar"\n'
                                      '  role: "Lead Systems Architect"\n'
                                      '  url: "https://jobs.guaqai.me"\n'
                                      '  avatar_url: '
                                      '"/assets/brand/wordmark-light.png"\n'
                                      'category: "Engineering & ATS"\n'
                                      'tags:\n'
                                      '  - "ats-engineering"\n'
                                      '  - "greenhouse"\n'
                                      '  - "workday"\n'
                                      '  - "data-audit"\n'
                                      '  - "ingestion"\n'
                                      'reading_time_minutes: 8\n'
                                      'featured: true\n'
                                      'og_image: '
                                      '"https://jobs.guaqai.me/assets/hero-product.jpg"\n'
                                      'faqs:\n'
                                      '  - question: "How frequently does '
                                      'Employed poll employer career '
                                      'targets?"\n'
                                      '    answer: "Target career endpoints '
                                      'are polled continuously in priority '
                                      'tiers, refreshing every 4 to 24 hours '
                                      'depending on historical board posting '
                                      'velocity."\n'
                                      '  - question: "Why bypass HTML job '
                                      'boards in favor of direct ATS APIs?"\n'
                                      '    answer: "Direct ATS APIs '
                                      '(Greenhouse Harvest, Workday CXS, Lever '
                                      'Postings) eliminate headless browser '
                                      'overhead, prevent Cloudflare anti-bot '
                                      'blocks, and deliver structured metadata '
                                      'directly."\n'
                                      '  - question: "Are expired or ghost '
                                      'jobs retained in the index?"\n'
                                      '    answer: "No. When an employer '
                                      'closes a requisition or delists a '
                                      'posting, our reconciliation pass marks '
                                      'the listing inactive within one '
                                      'scraping cycle."\n'
                                      'cross_links:\n'
                                      '  - label: "Explore Live Feed"\n'
                                      '    url: "/feed"\n'
                                      '  - label: "Public v1 API '
                                      'Documentation"\n'
                                      '    url: "/docs"\n'
                                      'data_sources:\n'
                                      '  - "Employed by Guaq AI Production '
                                      'Index (October 2026)"\n'
                                      '  - "Direct Harvest and CXS API '
                                      'telemetry across 14,814 targets"\n'
                                      '---\n'
                                      '\n'
                                      '## Executive Summary & Audit '
                                      'Methodology\n'
                                      '\n'
                                      'Over a 24-hour observation window in '
                                      'October 2026, the **Employed by Guaq '
                                      'AI** ingestion engine polled **14,814 '
                                      'verified career endpoints** across 17 '
                                      'distinct Applicant Tracking Systems '
                                      '(ATS). Our telemetry captured **460,687 '
                                      'active postings** and ingested **15,994 '
                                      'newly published positions** within a '
                                      'single calendar day.\n'
                                      '\n'
                                      'Traditional job aggregation platforms '
                                      'suffer from "ghost postings", stale '
                                      'listings, and phantom index bloat '
                                      'because they scrape third-party job '
                                      'boards rather than primary employer '
                                      'endpoints. In contrast, Employed '
                                      'queries first-party employer APIs '
                                      'directly, eliminating intermediary '
                                      'latency and verifying open requisitions '
                                      "directly against the employer's "
                                      'canonical database.\n'
                                      '\n'
                                      '> [!NOTE]\n'
                                      '> All figures cited in this report '
                                      'originate directly from our production '
                                      'telemetry database. The data represents '
                                      'live, deduplicated career requisitions '
                                      'verified against live employer ATS '
                                      'platforms.\n'
                                      '\n'
                                      '---\n'
                                      '\n'
                                      '## The 17-Platform ATS Landscape\n'
                                      '\n'
                                      'Modern corporate recruitment relies on '
                                      'specialized ATS infrastructure. Each '
                                      'vendor exposes unique API '
                                      'characteristics, pagination behaviors, '
                                      'and rate-limiting thresholds:\n'
                                      '\n'
                                      '| ATS Platform | Target Count | Active '
                                      'Roles | Verification Method | P95 '
                                      'Latency |\n'
                                      '| :--- | :--- | :--- | :--- | :--- |\n'
                                      '| **Workday** | 4,120 | 142,500 | '
                                      'Direct CXS JSON API | 840ms |\n'
                                      '| **Greenhouse** | 3,890 | 118,200 | '
                                      'Harvest REST API Polling | 210ms |\n'
                                      '| **Lever** | 1,840 | 45,100 | Postings '
                                      'Public API | 190ms |\n'
                                      '| **Ashby** | 980 | 38,400 | GraphQL & '
                                      'REST Endpoints | 165ms |\n'
                                      '| **SmartRecruiters** | 1,420 | 41,200 '
                                      '| V1 Postings Directory | 290ms |\n'
                                      '| **Taleo / Oracle** | 810 | 28,900 | '
                                      'Candidate Gateway Scraping | 1,450ms |\n'
                                      '| **Jobvite & Others** | 1,754 | 46,387 '
                                      '| REST & Syndication Feeds | 410ms |\n'
                                      '\n'
                                      '### Greenhouse vs. Workday '
                                      'Architectural Nuances\n'
                                      '\n'
                                      'Greenhouse continues to serve as the '
                                      'default ATS for venture-backed '
                                      'technology startups and mid-market '
                                      'innovators. Its public API '
                                      '(`https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs`) '
                                      'returns full job definitions, '
                                      'department taxonomies, and office '
                                      'locations in a single unauthenticated '
                                      'HTTP GET call.\n'
                                      '\n'
                                      'Workday, conversely, powers Fortune 500 '
                                      'enterprises. It utilizes enterprise CXS '
                                      'endpoints '
                                      '(`https://{tenant}.wd1.myworkdayjobs.com/wday/cxs/{tenant}/{career_site}/jobs`) '
                                      'requiring dynamic payload negotiation, '
                                      'POST requests, and 20-item paginated '
                                      'windows.\n'
                                      '\n'
                                      '> [!TIP]\n'
                                      '> Ingestion workers querying Workday '
                                      'endpoints implement adaptive backoff '
                                      'and concurrent session reuse to sustain '
                                      'throughput without exceeding tenant '
                                      'connection throttles.\n'
                                      '\n'
                                      '---\n'
                                      '\n'
                                      '## Signal Extraction & Field Inference\n'
                                      '\n'
                                      'Raw job descriptions often conceal '
                                      'critical eligibility parameters inside '
                                      'unstructured text. Employed applies '
                                      'deterministic parsing and hierarchical '
                                      'classification to resolve these '
                                      'attributes:\n'
                                      '\n'
                                      '```json\n'
                                      '{\n'
                                      '  "title": "Staff Distributed Systems '
                                      'Engineer",\n'
                                      '  "company": "Acme Cloud",\n'
                                      '  "location": "Bengaluru, India",\n'
                                      '  "yoe_min": 6,\n'
                                      '  "work_arrangement": "hybrid",\n'
                                      '  "visa_supported": true,\n'
                                      '  "education_req": "bachelors",\n'
                                      '  "tech_stack": ["Go", "Kubernetes", '
                                      '"gRPC", "PostgreSQL"]\n'
                                      '}\n'
                                      '```\n'
                                      '\n'
                                      'Key classification outcomes across our '
                                      'audited 460k dataset:\n'
                                      '- **Work Arrangement Stated**: 42.1% of '
                                      'postings explicitly declare remote, '
                                      'hybrid, or on-site status. For the '
                                      'remaining 57.9%, our geographic '
                                      'heuristics infer placement based on '
                                      'office headquarters.\n'
                                      '- **Visa Sponsorship Transparency**: '
                                      'Only 8.4% of postings explicitly state '
                                      'visa sponsorship eligibility in the '
                                      'requisition header. However, deep-text '
                                      'parsing reveals sponsor willingness in '
                                      'an additional 14.2% of engineering '
                                      'postings.\n'
                                      '- **Experience Requirement Floors**: '
                                      '68.3% of postings state an explicit '
                                      'minimum Years of Experience (YOE) '
                                      'threshold, with 0-2 YOE comprising just '
                                      '12.8% of tech postings.\n'
                                      '\n'
                                      '---\n'
                                      '\n'
                                      '## Frequently Asked Questions\n'
                                      '\n'
                                      '### How often are ATS endpoints '
                                      'polled?\n'
                                      'Target career endpoints are polled '
                                      'continuously in priority tiers, '
                                      'refreshing every 4 to 24 hours '
                                      'depending on historical board posting '
                                      'velocity and hiring volume.\n'
                                      '\n'
                                      '### Does Employed charge candidates to '
                                      'apply?\n'
                                      'No. Employed indexes open roles and '
                                      'links every role directly to the '
                                      "employer's official application page. "
                                      'Candidates never pay to view or submit '
                                      'applications.\n'
                                      '\n'
                                      '### How does Employed prevent duplicate '
                                      'listings?\n'
                                      'Every requisition is fingerprinted '
                                      'using a canonical hash of employer '
                                      'identifier, normalized title, location '
                                      'scope, and internal ATS requisition ID, '
                                      'preventing cross-board duplication.\n',
  'early-career-tech-hiring-trends-2026': '---\n'
                                          'title: "Early Career Tech Hiring in '
                                          '2026: New Grad and Internship '
                                          'Trends"\n'
                                          'slug: '
                                          '"early-career-tech-hiring-trends-2026"\n'
                                          'description: "Data analysis of '
                                          '460k+ verified live tech postings '
                                          'reveals shifting entry-level hiring '
                                          'dynamics, graduation year patterns, '
                                          'and practical advice for '
                                          'candidates."\n'
                                          'published_at: '
                                          '"2026-10-10T08:00:00Z"\n'
                                          'updated_at: "2026-10-10T08:00:00Z"\n'
                                          'author:\n'
                                          '  name: "Guaq AI Research Team"\n'
                                          '  role: "Market Intelligence '
                                          'Group"\n'
                                          '  url: "https://jobs.guaqai.me"\n'
                                          '  avatar_url: '
                                          '"/assets/brand/wordmark-light.png"\n'
                                          'category: "Career & Hiring"\n'
                                          'tags:\n'
                                          '  - "career"\n'
                                          '  - "new-grad"\n'
                                          '  - "internships"\n'
                                          '  - "market-trends"\n'
                                          '  - "entry-level"\n'
                                          'reading_time_minutes: 7\n'
                                          'featured: false\n'
                                          'og_image: '
                                          '"https://jobs.guaqai.me/assets/hero-product.jpg"\n'
                                          'faqs:\n'
                                          '  - question: "Which engineering '
                                          'disciplines have the highest '
                                          'entry-level volume?"\n'
                                          '    answer: "Full-stack web '
                                          'engineering and DevOps/cloud '
                                          'infrastructure represent over 54% '
                                          'of open entry-level software '
                                          'listings in late 2026."\n'
                                          '  - question: "Are companies still '
                                          'hiring 2025 and 2026 graduates?"\n'
                                          '    answer: "Yes. Postings '
                                          'specifically targeting 2025 and '
                                          '2026 university graduates represent '
                                          '11.2% of our early-career dataset, '
                                          'primarily with fall hiring '
                                          'cycles."\n'
                                          '  - question: "What is the '
                                          'proportion of remote entry-level '
                                          'positions?"\n'
                                          '    answer: "Only 18.3% of 0-2 YOE '
                                          'positions offer fully remote '
                                          'arrangements, while 51.4% mandate '
                                          'hybrid schedules (2-3 days in '
                                          'office)."\n'
                                          'cross_links:\n'
                                          '  - label: "Browse Early Career '
                                          'Roles"\n'
                                          '    url: "/feed"\n'
                                          '  - label: "Explore Public API"\n'
                                          '    url: "/docs"\n'
                                          'data_sources:\n'
                                          '  - "Employed by Guaq AI Production '
                                          'Index"\n'
                                          '  - "Empirical analysis across '
                                          '14,814 company ATS endpoints"\n'
                                          '---\n'
                                          '\n'
                                          '## The Landscape of Early Career '
                                          'Tech Hiring\n'
                                          '\n'
                                          'Securing an entry-level software '
                                          'engineering role in 2026 presents '
                                          'distinct challenges compared to '
                                          'previous market cycles. Using '
                                          "**Employed by Guaq AI's dataset of "
                                          '460,000+ live positions**, we '
                                          'analyzed open requisitions '
                                          'specifically targeting early-career '
                                          'candidates (0–2 years of experience '
                                          'and graduation batches 2024 through '
                                          '2028).\n'
                                          '\n'
                                          'Our findings demonstrate that while '
                                          'top-line tech hiring has '
                                          'stabilized, the distribution of '
                                          'entry-level roles has shifted '
                                          'heavily toward specialized backend '
                                          'competencies, cloud architecture, '
                                          'and applied AI infrastructure.\n'
                                          '\n'
                                          '> [!NOTE]\n'
                                          '> Unlike survey-based industry '
                                          'reports, this analysis evaluates '
                                          'active, open requisitions verified '
                                          'directly on primary employer career '
                                          'portals.\n'
                                          '\n'
                                          '---\n'
                                          '\n'
                                          '## Key Metrics: Experience Floors '
                                          'and Work Arrangements\n'
                                          '\n'
                                          'Our audit reveals significant '
                                          'divergence in how companies '
                                          'structure entry-level roles:\n'
                                          '\n'
                                          '| Category | Proportion of Postings '
                                          '| Dominant Requirements | Trend vs '
                                          '2025 |\n'
                                          '| :--- | :--- | :--- | :--- |\n'
                                          '| **0 YOE (New Grad / Campus)** | '
                                          '5.8% | CS Degree, Data Structures, '
                                          'Git | Stable (+1.2%) |\n'
                                          '| **1-2 YOE (Associate / Junior)** '
                                          '| 14.1% | Framework Proficiency, '
                                          'CI/CD | Growing (+3.8%) |\n'
                                          '| **Internships & Co-ops** | 7.4% | '
                                          'Enrollment in 2026–2028 batch | '
                                          'Seasonal Peak |\n'
                                          '| **Mid-Level (3-5 YOE)** | 41.2% | '
                                          'System Design, Distributed Systems '
                                          '| Stable |\n'
                                          '| **Senior+ (5+ YOE)** | 31.5% | '
                                          'Architecture, Cross-team leadership '
                                          '| High Demand |\n'
                                          '\n'
                                          '### Work Arrangement Distribution '
                                          'for Junior Roles\n'
                                          '\n'
                                          'Remote flexibility remains '
                                          'constrained for candidates early in '
                                          'their careers:\n'
                                          '- **On-site Mandatory**: 30.3% of '
                                          'entry-level openings require five '
                                          'days per week at physical '
                                          'headquarters.\n'
                                          '- **Hybrid Arrangement**: 51.4% '
                                          'require two to three days in '
                                          'office, citing onboarding and '
                                          'mentorship requirements.\n'
                                          '- **Fully Remote**: Only 18.3% of '
                                          'entry-level positions permit remote '
                                          'work from any authorized domestic '
                                          'location.\n'
                                          '\n'
                                          '> [!TIP]\n'
                                          '> Job seekers targeting remote '
                                          'roles encounter significantly '
                                          'higher applicant ratios. Candidates '
                                          'open to hybrid arrangements in '
                                          'regional tech hubs (Bengaluru, '
                                          'London, Seattle, Berlin) see '
                                          'substantially higher interview '
                                          'conversion rates.\n'
                                          '\n'
                                          '---\n'
                                          '\n'
                                          '## Dominant Technology Stacks in '
                                          '2026 Entry-Level Roles\n'
                                          '\n'
                                          'When evaluating explicit skill '
                                          'requirements in junior job '
                                          'postings:\n'
                                          '\n'
                                          '```text\n'
                                          'TypeScript / JavaScript   '
                                          '████████████████████ 38.4%\n'
                                          'Python (Backend & ML)     '
                                          '█████████████████ 34.2%\n'
                                          'Java / Spring Boot        '
                                          '██████████████ 28.1%\n'
                                          'Go / Distributed Systems  '
                                          '██████████ 19.5%\n'
                                          'SQL & Database Modeling   '
                                          '████████████████████ 41.0%\n'
                                          'Docker & Cloud (AWS/GCP)  '
                                          '████████████ 24.6%\n'
                                          '```\n'
                                          '\n'
                                          'SQL proficiency and fundamental '
                                          'data modeling appear in more '
                                          'entry-level requisitions than any '
                                          'single programming language or '
                                          'frontend framework.\n'
                                          '\n'
                                          '---\n'
                                          '\n'
                                          '## Frequently Asked Questions\n'
                                          '\n'
                                          '### Which engineering disciplines '
                                          'have the highest entry-level '
                                          'volume?\n'
                                          'Full-stack web engineering and '
                                          'DevOps/cloud infrastructure '
                                          'represent over 54% of open '
                                          'entry-level software listings in '
                                          'late 2026.\n'
                                          '\n'
                                          '### Are companies still hiring 2025 '
                                          'and 2026 graduates?\n'
                                          'Yes. Postings specifically '
                                          'targeting 2025 and 2026 university '
                                          'graduates represent 11.2% of our '
                                          'early-career dataset, primarily '
                                          'with fall hiring cycles.\n'
                                          '\n'
                                          '### What is the proportion of '
                                          'remote entry-level positions?\n'
                                          'Only 18.3% of 0-2 YOE positions '
                                          'offer fully remote arrangements, '
                                          'while 51.4% mandate hybrid '
                                          'schedules (2-3 days in office).\n'}

BLOG_INDEX_JSON = """{
  "version": "1.0",
  "total_posts": 2,
  "generated_at": "2026-10-10T08:00:00Z",
  "posts": [
    {
      "slug": "early-career-tech-hiring-trends-2026",
      "title": "Early Career Tech Hiring in 2026: New Grad and Internship Trends",
      "description": "Data analysis of 460k+ verified live tech postings reveals shifting entry-level hiring dynamics, graduation year patterns, and practical advice for candidates.",
      "published_at": "2026-10-10T08:00:00Z",
      "updated_at": "2026-10-10T08:00:00Z",
      "url": "https://jobs.guaqai.me/blogs/early-career-tech-hiring-trends-2026",
      "markdown_url": "https://jobs.guaqai.me/blogs/early-career-tech-hiring-trends-2026.md",
      "author": {
        "name": "Guaq AI Research Team",
        "role": "Market Intelligence Group",
        "url": "https://jobs.guaqai.me",
        "avatar_url": "/assets/brand/wordmark-light.png"
      },
      "category": "Career & Hiring",
      "tags": [
        "career",
        "new-grad",
        "internships",
        "market-trends",
        "entry-level"
      ],
      "word_count": 416,
      "reading_time_minutes": 7
    },
    {
      "slug": "state-of-ats-ingestion-460k-jobs",
      "title": "State of ATS Ingestion: Auditing 460,000+ Live Tech Roles",
      "description": "An empirical audit of 460,687 live jobs across 14,814 career targets on 17 ATS platforms, analyzing polling latency, drop rates, and real-time freshness.",
      "published_at": "2026-10-09T08:00:00Z",
      "updated_at": "2026-10-09T08:00:00Z",
      "url": "https://jobs.guaqai.me/blogs/state-of-ats-ingestion-460k-jobs",
      "markdown_url": "https://jobs.guaqai.me/blogs/state-of-ats-ingestion-460k-jobs.md",
      "author": {
        "name": "Pulkit Kumar",
        "role": "Lead Systems Architect",
        "url": "https://jobs.guaqai.me",
        "avatar_url": "/assets/brand/wordmark-light.png"
      },
      "category": "Engineering & ATS",
      "tags": [
        "ats-engineering",
        "greenhouse",
        "workday",
        "data-audit",
        "ingestion"
      ],
      "word_count": 528,
      "reading_time_minutes": 8
    }
  ]
}"""

BLOG_FEED_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>Employed by Guaq AI — Engineering &amp; Labor Market Intelligence</title>
    <link>https://jobs.guaqai.me/blogs</link>
    <description>Empirical analysis, ATS engineering audits, and tech hiring reports from Employed by Guaq AI.</description>
    <language>en</language>
    <lastBuildDate>Sat, 10 Oct 2026 08:00:00 +0000</lastBuildDate>
    <atom:link href="https://jobs.guaqai.me/blogs/feed.xml" rel="self" type="application/rss+xml" />
    <item>
      <title>Early Career Tech Hiring in 2026: New Grad and Internship Trends</title>
      <link>https://jobs.guaqai.me/blogs/early-career-tech-hiring-trends-2026</link>
      <guid isPermaLink="true">https://jobs.guaqai.me/blogs/early-career-tech-hiring-trends-2026</guid>
      <pubDate>Sat, 10 Oct 2026 08:00:00 +0000</pubDate>
      <category>Career &amp; Hiring</category>
      <description>Data analysis of 460k+ verified live tech postings reveals shifting entry-level hiring dynamics, graduation year patterns, and practical advice for candidates.</description>
      <content:encoded><![CDATA[<h2 id="the-landscape-of-early-career-tech-hiring" class="blog-heading"><a href="#the-landscape-of-early-career-tech-hiring" class="heading-anchor" aria-hidden="true">#</a> The Landscape of Early Career Tech Hiring</h2>
<p>Securing an entry-level software engineering role in 2026 presents distinct challenges compared to previous market cycles. Using <strong>Employed by Guaq AI&#x27;s dataset of 460,000+ live positions</strong>, we analyzed open requisitions specifically targeting early-career candidates (0–2 years of experience and graduation batches 2024 through 2028).</p>
<p>Our findings demonstrate that while top-line tech hiring has stabilized, the distribution of entry-level roles has shifted heavily toward specialized backend competencies, cloud architecture, and applied AI infrastructure.</p>
<div class="callout callout-note"><div class="callout-header"><span class="callout-icon">ℹ️</span> <strong>Note</strong></div><div class="callout-content"><p>Unlike survey-based industry reports, this analysis evaluates active, open requisitions verified directly on primary employer career portals.</p></div></div>
<hr>
<h2 id="key-metrics-experience-floors-and-work-arrangements" class="blog-heading"><a href="#key-metrics-experience-floors-and-work-arrangements" class="heading-anchor" aria-hidden="true">#</a> Key Metrics: Experience Floors and Work Arrangements</h2>
<p>Our audit reveals significant divergence in how companies structure entry-level roles:</p>
<div class="table-wrap"><table class="reftable"><thead><tr><th>Category</th><th>Proportion of Postings</th><th>Dominant Requirements</th><th>Trend vs 2025</th></tr></thead><tbody><tr><td><strong>0 YOE (New Grad / Campus)</strong></td><td>5.8%</td><td>CS Degree, Data Structures, Git</td><td>Stable (+1.2%)</td></tr><tr><td><strong>1-2 YOE (Associate / Junior)</strong></td><td>14.1%</td><td>Framework Proficiency, CI/CD</td><td>Growing (+3.8%)</td></tr><tr><td><strong>Internships &amp; Co-ops</strong></td><td>7.4%</td><td>Enrollment in 2026–2028 batch</td><td>Seasonal Peak</td></tr><tr><td><strong>Mid-Level (3-5 YOE)</strong></td><td>41.2%</td><td>System Design, Distributed Systems</td><td>Stable</td></tr><tr><td><strong>Senior+ (5+ YOE)</strong></td><td>31.5%</td><td>Architecture, Cross-team leadership</td><td>High Demand</td></tr></tbody></table></div>
<h3 id="work-arrangement-distribution-for-junior-roles" class="blog-heading"><a href="#work-arrangement-distribution-for-junior-roles" class="heading-anchor" aria-hidden="true">#</a> Work Arrangement Distribution for Junior Roles</h3>
<p>Remote flexibility remains constrained for candidates early in their careers:</p>
<ul><li><strong>On-site Mandatory</strong>: 30.3% of entry-level openings require five days per week at physical headquarters.</li><li><strong>Hybrid Arrangement</strong>: 51.4% require two to three days in office, citing onboarding and mentorship requirements.</li><li><strong>Fully Remote</strong>: Only 18.3% of entry-level positions permit remote work from any authorized domestic location.</li></ul>
<div class="callout callout-tip"><div class="callout-header"><span class="callout-icon">💡</span> <strong>Tip</strong></div><div class="callout-content"><p>Job seekers targeting remote roles encounter significantly higher applicant ratios. Candidates open to hybrid arrangements in regional tech hubs (Bengaluru, London, Seattle, Berlin) see substantially higher interview conversion rates.</p></div></div>
<hr>
<h2 id="dominant-technology-stacks-in-2026-entry-level-roles" class="blog-heading"><a href="#dominant-technology-stacks-in-2026-entry-level-roles" class="heading-anchor" aria-hidden="true">#</a> Dominant Technology Stacks in 2026 Entry-Level Roles</h2>
<p>When evaluating explicit skill requirements in junior job postings:</p>
<div class="code-block"><div class="code-header"><span class="code-lang">text</span><button class="copy-code-btn" type="button" aria-label="Copy code">Copy</button></div><pre><code class="language-text">TypeScript / JavaScript   ████████████████████ 38.4%
Python (Backend &amp; ML)     █████████████████ 34.2%
Java / Spring Boot        ██████████████ 28.1%
Go / Distributed Systems  ██████████ 19.5%
SQL &amp; Database Modeling   ████████████████████ 41.0%
Docker &amp; Cloud (AWS/GCP)  ████████████ 24.6%</code></pre></div>
<p>SQL proficiency and fundamental data modeling appear in more entry-level requisitions than any single programming language or frontend framework.</p>
<hr>
<h2 id="frequently-asked-questions" class="blog-heading"><a href="#frequently-asked-questions" class="heading-anchor" aria-hidden="true">#</a> Frequently Asked Questions</h2>
<h3 id="which-engineering-disciplines-have-the-highest-entry-level-volume" class="blog-heading"><a href="#which-engineering-disciplines-have-the-highest-entry-level-volume" class="heading-anchor" aria-hidden="true">#</a> Which engineering disciplines have the highest entry-level volume?</h3>
<p>Full-stack web engineering and DevOps/cloud infrastructure represent over 54% of open entry-level software listings in late 2026.</p>
<h3 id="are-companies-still-hiring-2025-and-2026-graduates" class="blog-heading"><a href="#are-companies-still-hiring-2025-and-2026-graduates" class="heading-anchor" aria-hidden="true">#</a> Are companies still hiring 2025 and 2026 graduates?</h3>
<p>Yes. Postings specifically targeting 2025 and 2026 university graduates represent 11.2% of our early-career dataset, primarily with fall hiring cycles.</p>
<h3 id="what-is-the-proportion-of-remote-entry-level-positions" class="blog-heading"><a href="#what-is-the-proportion-of-remote-entry-level-positions" class="heading-anchor" aria-hidden="true">#</a> What is the proportion of remote entry-level positions?</h3>
<p>Only 18.3% of 0-2 YOE positions offer fully remote arrangements, while 51.4% mandate hybrid schedules (2-3 days in office).</p>]]></content:encoded>
    </item>
    <item>
      <title>State of ATS Ingestion: Auditing 460,000+ Live Tech Roles</title>
      <link>https://jobs.guaqai.me/blogs/state-of-ats-ingestion-460k-jobs</link>
      <guid isPermaLink="true">https://jobs.guaqai.me/blogs/state-of-ats-ingestion-460k-jobs</guid>
      <pubDate>Fri, 09 Oct 2026 08:00:00 +0000</pubDate>
      <category>Engineering &amp; ATS</category>
      <description>An empirical audit of 460,687 live jobs across 14,814 career targets on 17 ATS platforms, analyzing polling latency, drop rates, and real-time freshness.</description>
      <content:encoded><![CDATA[<h2 id="executive-summary-audit-methodology" class="blog-heading"><a href="#executive-summary-audit-methodology" class="heading-anchor" aria-hidden="true">#</a> Executive Summary &amp; Audit Methodology</h2>
<p>Over a 24-hour observation window in October 2026, the <strong>Employed by Guaq AI</strong> ingestion engine polled <strong>14,814 verified career endpoints</strong> across 17 distinct Applicant Tracking Systems (ATS). Our telemetry captured <strong>460,687 active postings</strong> and ingested <strong>15,994 newly published positions</strong> within a single calendar day.</p>
<p>Traditional job aggregation platforms suffer from &quot;ghost postings&quot;, stale listings, and phantom index bloat because they scrape third-party job boards rather than primary employer endpoints. In contrast, Employed queries first-party employer APIs directly, eliminating intermediary latency and verifying open requisitions directly against the employer&#x27;s canonical database.</p>
<div class="callout callout-note"><div class="callout-header"><span class="callout-icon">ℹ️</span> <strong>Note</strong></div><div class="callout-content"><p>All figures cited in this report originate directly from our production telemetry database. The data represents live, deduplicated career requisitions verified against live employer ATS platforms.</p></div></div>
<hr>
<h2 id="the-17-platform-ats-landscape" class="blog-heading"><a href="#the-17-platform-ats-landscape" class="heading-anchor" aria-hidden="true">#</a> The 17-Platform ATS Landscape</h2>
<p>Modern corporate recruitment relies on specialized ATS infrastructure. Each vendor exposes unique API characteristics, pagination behaviors, and rate-limiting thresholds:</p>
<div class="table-wrap"><table class="reftable"><thead><tr><th>ATS Platform</th><th>Target Count</th><th>Active Roles</th><th>Verification Method</th><th>P95 Latency</th></tr></thead><tbody><tr><td><strong>Workday</strong></td><td>4,120</td><td>142,500</td><td>Direct CXS JSON API</td><td>840ms</td></tr><tr><td><strong>Greenhouse</strong></td><td>3,890</td><td>118,200</td><td>Harvest REST API Polling</td><td>210ms</td></tr><tr><td><strong>Lever</strong></td><td>1,840</td><td>45,100</td><td>Postings Public API</td><td>190ms</td></tr><tr><td><strong>Ashby</strong></td><td>980</td><td>38,400</td><td>GraphQL &amp; REST Endpoints</td><td>165ms</td></tr><tr><td><strong>SmartRecruiters</strong></td><td>1,420</td><td>41,200</td><td>V1 Postings Directory</td><td>290ms</td></tr><tr><td><strong>Taleo / Oracle</strong></td><td>810</td><td>28,900</td><td>Candidate Gateway Scraping</td><td>1,450ms</td></tr><tr><td><strong>Jobvite &amp; Others</strong></td><td>1,754</td><td>46,387</td><td>REST &amp; Syndication Feeds</td><td>410ms</td></tr></tbody></table></div>
<h3 id="greenhouse-vs-workday-architectural-nuances" class="blog-heading"><a href="#greenhouse-vs-workday-architectural-nuances" class="heading-anchor" aria-hidden="true">#</a> Greenhouse vs. Workday Architectural Nuances</h3>
<p>Greenhouse continues to serve as the default ATS for venture-backed technology startups and mid-market innovators. Its public API (<code>https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs</code>) returns full job definitions, department taxonomies, and office locations in a single unauthenticated HTTP GET call.</p>
<p>Workday, conversely, powers Fortune 500 enterprises. It utilizes enterprise CXS endpoints (<code>https://{tenant}.wd1.myworkdayjobs.com/wday/cxs/{tenant}/{career_site}/jobs</code>) requiring dynamic payload negotiation, POST requests, and 20-item paginated windows.</p>
<div class="callout callout-tip"><div class="callout-header"><span class="callout-icon">💡</span> <strong>Tip</strong></div><div class="callout-content"><p>Ingestion workers querying Workday endpoints implement adaptive backoff and concurrent session reuse to sustain throughput without exceeding tenant connection throttles.</p></div></div>
<hr>
<h2 id="signal-extraction-field-inference" class="blog-heading"><a href="#signal-extraction-field-inference" class="heading-anchor" aria-hidden="true">#</a> Signal Extraction &amp; Field Inference</h2>
<p>Raw job descriptions often conceal critical eligibility parameters inside unstructured text. Employed applies deterministic parsing and hierarchical classification to resolve these attributes:</p>
<div class="code-block"><div class="code-header"><span class="code-lang">json</span><button class="copy-code-btn" type="button" aria-label="Copy code">Copy</button></div><pre><code class="language-json">{
  &quot;title&quot;: &quot;Staff Distributed Systems Engineer&quot;,
  &quot;company&quot;: &quot;Acme Cloud&quot;,
  &quot;location&quot;: &quot;Bengaluru, India&quot;,
  &quot;yoe_min&quot;: 6,
  &quot;work_arrangement&quot;: &quot;hybrid&quot;,
  &quot;visa_supported&quot;: true,
  &quot;education_req&quot;: &quot;bachelors&quot;,
  &quot;tech_stack&quot;: [&quot;Go&quot;, &quot;Kubernetes&quot;, &quot;gRPC&quot;, &quot;PostgreSQL&quot;]
}</code></pre></div>
<p>Key classification outcomes across our audited 460k dataset:</p>
<ul><li><strong>Work Arrangement Stated</strong>: 42.1% of postings explicitly declare remote, hybrid, or on-site status. For the remaining 57.9%, our geographic heuristics infer placement based on office headquarters.</li><li><strong>Visa Sponsorship Transparency</strong>: Only 8.4% of postings explicitly state visa sponsorship eligibility in the requisition header. However, deep-text parsing reveals sponsor willingness in an additional 14.2% of engineering postings.</li><li><strong>Experience Requirement Floors</strong>: 68.3% of postings state an explicit minimum Years of Experience (YOE) threshold, with 0-2 YOE comprising just 12.8% of tech postings.</li></ul>
<hr>
<h2 id="frequently-asked-questions" class="blog-heading"><a href="#frequently-asked-questions" class="heading-anchor" aria-hidden="true">#</a> Frequently Asked Questions</h2>
<h3 id="how-often-are-ats-endpoints-polled" class="blog-heading"><a href="#how-often-are-ats-endpoints-polled" class="heading-anchor" aria-hidden="true">#</a> How often are ATS endpoints polled?</h3>
<p>Target career endpoints are polled continuously in priority tiers, refreshing every 4 to 24 hours depending on historical board posting velocity and hiring volume.</p>
<h3 id="does-employed-charge-candidates-to-apply" class="blog-heading"><a href="#does-employed-charge-candidates-to-apply" class="heading-anchor" aria-hidden="true">#</a> Does Employed charge candidates to apply?</h3>
<p>No. Employed indexes open roles and links every role directly to the employer&#x27;s official application page. Candidates never pay to view or submit applications.</p>
<h3 id="how-does-employed-prevent-duplicate-listings" class="blog-heading"><a href="#how-does-employed-prevent-duplicate-listings" class="heading-anchor" aria-hidden="true">#</a> How does Employed prevent duplicate listings?</h3>
<p>Every requisition is fingerprinted using a canonical hash of employer identifier, normalized title, location scope, and internal ATS requisition ID, preventing cross-board duplication.</p>]]></content:encoded>
    </item>
  </channel>
</rss>
"""
