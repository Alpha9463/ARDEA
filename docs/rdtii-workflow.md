# RDTII 2.1 — End-to-End Workflow & Methodology

**Authoritative engineering reference for the ARDEA team — UN Global Hackathon on AI for Digital Trade Regulatory Analysis (UN ESCAP × KMITL, School of Engineering).**

This document is the single source of truth for what the ARDEA engine must do, how the RDTII 2.1 methodology works, and exactly what every output must contain. It is compiled *only* from the official ESCAP RDTII 2.1 methodology guide, the internal surveyor guide, the non-regulatory-indicators document, and the three orientation decks (Dr. Witada Anukoonwattaka — Hackathon Overview; Juntong Hou — RDTII Framework; Nikita Shahu — Canvas Design / AI Tool Design). Where a detail is not present in those sources, it is explicitly marked **(not specified in provided docs)**.

---

## 0. Executive Summary

RDTII 2.1 = **Regional Digital Trade Integration Index 2.1** (ESCAP-ECA-ECLAC initiative; ESCAP's Asia-Pacific extension of v2.0/2024). It is a proxy for digital-economy integration measured by the **openness and harmonization of the digital-trade regulatory environment**. It is a **living document** (October 2025, Bangkok: ESCAP), continuously updated.

- **Structure:** Index → 3 Clusters → **12 Pillars** → **69 Policy Indicators** (`P{pillar}-I{indicator}` in deck shorthand; `N.N` notation in the guide/database). Each indicator scored **0 to 1**.
- **Scoring polarity:** `0` = low compliance cost / open / absence of restriction; `1` = high compliance cost / most detailed-extensive-restrictive. Score reflects **regulatory APPROACH / presence & characteristics of measures — NOT quality, effectiveness, or desirability**.
- **Aggregation:** Within a pillar, indicators carry **differential weights** (2018 DTRI / Ferracane et al. 2019, expert-opinion). The 12 pillars are **equal-weighted**; composite = simple average of the 12 pillar scores (0–1). The DTRS index (Annex IV) reuses the same two-level weighting: `DTRS_{i,j} = 1 − Σ_P [ Σ_{p∈P} |RDTII_i^p − RDTII_j^p| · weight_p^P ] · weight_P`.
- **Coverage:** 48 Asia-Pacific economies (June 2026); 130+ globally; expanding.

**The hackathon engine automates Step 1 (Desk Research) ONLY** of ESCAP's 5-step process. Step 1 = **Zone 1 (Source Identification)** + **Zone 2 (Structured Extraction)** → Insert into Database. Steps 2–5 (Internal review, Economy verification, Calculate score, Publish) remain human/ESCAP.

**Zone 1 and Zone 2 are REQUIRED in every submission. Zone 3 (Scoring, 0/0.5/1) is OPTIONAL → extra/bonus points.**

### 0.1 Conceptual framework (Chapter 1)
- **Digital trade defined** (IMF/OECD/UNCTAD/WTO 2023): "digitally enabled transactions of trade in goods and services that can either be digitally or physically delivered." **Up to 70% of global trade flows may eventually be affected by digitization** (Ketels & Bhattacharya 2019).
- **Three-pronged goal:** (1) promote **interoperability** of digital-trade regulatory approaches; (2) **reduce regulatory compliance costs**; (3) promote **intraregional trade** in goods/services essential to the digital economy.
- **Conceptual chain (Figure 1):** Regulatory simplification → Competition; Finding common ground → Interoperability; both → Digital economy integration.
- **Compliance costs are often FIXED costs** → disproportionately hurt smaller firms (**MSMEs**), may be passed to consumers, can stifle innovation/competition. But added costs are sometimes NECESSARY (e.g., cybersecurity / fostering digital trust).
- **Limitation:** the framework does NOT capture the full range of social, economic, security and environmental concerns relevant to regulatory reform.

### 0.2 v2.1 vs v2.0 delta
RDTII 2.1 introduces, relative to v2.0 (2024): **refined clarity in data collection and assessment criteria**; **expanded number of policy areas / indicators**; and **enhanced clarity of scoring criteria for more comparable cross-analyst (cross-analyst comparability) analysis**. Indicators marked `*` in Figure 2 are **new in 2.1 OR have revised scoring** — apply 2.1 criteria, not 2.0.

---

## 1. The ESCAP 5-Step Process & Where the Engine Fits

| Step | Name | Owner | In scope for engine? |
|---|---|---|---|
| 1 | **Desk research** = Gain familiarity → Regulatory research → **Zone 1 Source identification** → **Zone 2 Structured extraction** → Insert into Database | AI tool (ARDEA) | **YES — the only automated step** |
| 2 | Internal review (validity checks) | Human / ESCAP | No (feeds the flag-for-review field) |
| 3 | Economy verification | Human / ESCAP | No |
| 4 | Calculate score | Human / ESCAP | No (Zone 3 auto-scoring is optional bonus) |
| 5 | Publish data → tools & knowledge products | Human / ESCAP | No |

**Human review for validity checks arcs over BOTH Zone 1 and Zone 2** — the tool is human-in-the-loop, not fully autonomous.

### 1.1 "Gain familiarity" prerequisites (before Zone 1)
- Understand the economy's **legal system** and regulatory environment.
- Consult the **WTO Trade Policy Reviews (TPR)** report.
- Identify **regional-bloc / economic-union membership** (ASEAN, EAEU, APEC, etc.) — membership commits the economy to specific regional-framework laws, and answers about those laws **should be applied consistently across databases** (a "Known" discovery basis).
- Read & understand the RDTII framework: **Scope, Coverage, and the "unsaid rules — legal knowledge is implicit."** AI agents must be **taught the unwritten/implicit rules** human researchers apply.

---

## 2. End-to-End Pipeline (Step-by-Step)

```
INPUT (country + topic/indicator, edge-case-tolerant)
  → ZONE 1: DISCOVER → RETRIEVE
      → ZONE 2: EXTRACT → MAP → CITE → (optional) SCORE
          → OUTPUT: one ROW per provision (CSV primary + JSON supplementary)
              → Human review (Steps 2–5)
```

### 2.1 INPUT
- Receives **indicator + economy name**, OR **raw provision text**, OR **both**.
- Must handle **unanticipated / edge-case inputs** (e.g., mis-spelt country names).

### 2.2 ZONE 1 — Automated Evidence Discovery (Source Identification) — REQUIRED
**Input:** indicator name + country. **Output:** ranked list of relevant legal provisions / candidate instruments.

Steps and methods:
1. **Crawl** live government legal portals autonomously, navigating site hierarchies with **NO manual step** (e.g., `laws.go.th`, `sso.agc.gov.sg`). An engine that **only processes pre-downloaded PDFs scores ZERO on crawling.**
2. Cope with **non-standard government portals, anti-bot barriers, and JS-rendered pages.**
3. Discover candidate instruments via **web scraping** (title, timeframe, URLs), **word/dense embeddings + keyword matching**, **semantic search**, and **semantic scoring / relevance ranking**. **Semantic relevance must dominate** — avoid keyword-only ranking (a 1–2 keyword title match can wrongly push an irrelevant act to the top; e.g., "Water Supply Fund" ranking high only because its name contains "financial"/"accounting").
4. Prioritize **PRIMARY/official sources only** as the scoring basis; use secondary sources only as pointers/leads to the primary law.
5. Dig down the **legal hierarchy (vertical coverage):** Act → Enforcement Decree → Enforcement Rules (Korea example: Fig 4) — fine-grained obligations usually live in subordinate instruments.
6. Reuse prior official-source URLs already in the RDTII 2.1 Round 1 Database if the country was surveyed before.
7. Emit per-candidate metadata: Title, Type (Act/Primary Legislation/other), Issuing Authority, Section/Article, effective/commencement date, last-amendment, in-force status, official URL(s), relevance score, and a **Known/Unknown discovery tag.**

**Hard because** text is unstructured, multilingual, scattered across databases. **A Zone 1 tool saves researchers hours of manual database searching.**

### 2.3 OCR (within retrieval)
- Process **scanned/image PDFs** with **article structure preserved** and **CER (Character Error Rate) below ~5% (≈0.05)** to pass the OCR test.
- Produce a **clean, searchable text layer.**
- **HTML sources are a HARDER technical challenge than PDFs** — handling BOTH PDF and HTML is a key differentiator.

### 2.4 ZONE 2 — Intelligent Mapping (Structured Extraction) — REQUIRED
**Input:** raw legal provision text + RDTII knowledge base. **Output:** structured record (obligation, exceptions, binding flag, source) → one ROW per provision.

Steps and methods:
1. **Retrieve** the actual document (OCR if scanned).
2. **Extract** each provision via NER, relation extraction, text classification, and (where useful) regex-based rules converting legal questions, plus AI agents — capturing **obligation, exceptions, binding flag, source**.
3. **Translate** non-English text where required; correctly interpret **foreign-calendar dates** (e.g., Thai Buddhist-era **B.E. 2562 = 2019**).
4. **MAP** to the correct **indicator-level** code (not just pillar): e.g., `6.2` not just "Pillar 6"; capture sub-features (6.1 *ban* vs *local-processing*). Pillar/Indicator must **exist in the framework** — never invent/hallucinate indicators or laws.
5. Answer the **indicator's core legal question correctly** — not merely surface keyword-matching text. (A confidentiality duty is NOT a transfer ban; a sectoral cyber-hygiene notice is NOT a general cybersecurity framework.)
6. **CITE** verbatim with exact Article/Section + location reference.
7. **Fan out cross-cutting provisions** into multiple rows — one provision can map to multiple indicators/pillars (e.g., platform-licensing → `9.4` AND `12.3`); a measure mandating BOTH local processing AND local storage → recorded in BOTH `6.1` and `6.2`.
8. (Optional Zone 3) **SCORE** 0/0.5/1 with justification.

**Hard because** legal language is ambiguous and exceptions are buried. **A Zone 2 tool gives the researcher everything needed to score quickly — it does not score itself.**

### 2.5 ZONE 3 — Scoring (OPTIONAL, lower automation priority, bonus points)
- **Input:** structured provision record from Zone 2. **Output:** score **0 / 0.5 / 1** with justification.
- Once Zone 2 output is clean, a human researcher can score in seconds. **Automating scoring without good Zone 2 input just propagates errors.** "Zone 1 & Zone 2 are the hard automation problems; Zone 3 stays with a human researcher."

### 2.6 OUTPUT
- **Primary = CSV** (Excel-openable, filterable, row-by-row reviewable for the Policy judge).
- **Supplementary = JSON** (richer metadata for the Technical judge).
- **Raw JSON is NOT acceptable as the end-user deliverable** — a UI is necessary because JSON is not understandable to non-technical users (UI design is up to the team, but compulsory fields must be present).
- The engine must run end-to-end with **NO manual steps**: crawl → extract → map (→ CSV + JSON).

---

## 3. Complete Pillar Taxonomy (12 Pillars, 69 Indicators, 3 Clusters)

Indicator counts: P1=4, P2=4, P3=5, P4=10, P5=7, P6=5, P7=5, P8=4, P9=4, P10=4, P11=4, P12=13 = **69**. Indicators marked `*` in the guide's Figure 2 are **new in 2.1 or have revised scoring** (apply 2.1 criteria, not 2.0).

### 3.1 Cluster map
| Cluster | Theme | Pillars |
|---|---|---|
| **1 — Traditional (trade) measures** | Cost/ease of moving hardware, software, related services across borders | 1, 10, 11 |
| **2 — Other domestic policies** | Who can operate in a market; level playing field | 2, 3, 4, 5 |
| **3 — Digital governance policies** | Digital services, e-commerce, digital firms | 6, 7, 8, 9, 12 |

Figure 2 colour taxonomy: Traditional = orange/gold; Other domestic = blue; Digital governance = peach/salmon.

### 3.2 Pillar overview (with within-pillar weights where given)
| Pillar | Name | Indicators (count) | Weights within pillar |
|---|---|---|---|
| 1 | Tariffs & trade defence | 4 | 1.1=40%, 1.2=32%, 1.3=8%, 1.4=20% |
| 2 | Public procurement | 4 | 2.1=40%, 2.2=32%, 2.3=20%, 2.4=8% |
| 3 | Foreign direct investment | 5 | 3.1=34%, 3.2=8%, 3.3=7%, 3.4=17%, 3.5=34% |
| 4 | Intellectual property rights | 10 | 14/6/8/6/14/6/6/6/22/14% (trade-secret disclosure 4.9=22% highest) |
| 5 | Telecommunications regulations & competition | 7 | 15/29/15/15/15/6/6% (foreign equity 5.2=29% highest) |
| 6 | **Cross-border data policies** | 5 | 6.1=38%, 6.2=12%, 6.3=31%, 6.4=12%, 6.5=8% |
| 7 | **Domestic data protection & privacy** | 5 | 7.1=31%, 7.2=31%, 7.3=16%, 7.4=6%, 7.5=16% |
| 8 | Internet intermediary liability | 4 | 25% each |
| 9 | Content access | 4 | 9.1=33%, 9.2=33%, 9.3=13%, 9.4=21% |
| 10 | Non-technical NTMs | 4 | 10.1=42%, 10.2=21%, 10.3=21%, 10.4=17% |
| 11 | Standards & procedures | 4 | 11.1=20%, 11.2=20%, 11.3=30%, 11.4=30% |
| 12 | Online sales & transactions | 13 | 22/11/11/7/7/7/7/7/4/4/4/4/4% (as published; sums to ~95% — **store as published, surface caveat, do not silently renormalize**) |

> **Hackathon scope:** Pillar 6 and Pillar 7 are **REQUIRED for all economies**. Other pillars are **optional → extra points**. (Round-1 assignment language refers to "Indicators 6 & 7" = the Pillar 6 and Pillar 7 indicator sets.)

#### 3.2.1 Per-pillar Balance / Tension among policy objectives (Chapter-3 opening figures)
Each pillar opens with a "Balance/Tension among policy objectives" diagram:
| Pillar | Balance / Tension |
|---|---|
| 3 | **Tension** — national security / protecting the domestic market **vs** competition + users' opportunities |
| 4 | **Balance** — protecting developers' IP rights **vs** freedom to use/build on IP |
| 5 | **Balance** — national security, basic/critical infrastructure, government revenue, allocating scarce resources **vs** openness/competition |
| 6 | **Balance** — business cost / data privacy / data protection |
| 7 | **Balance** — business costs / data privacy / data protection / **cybersecurity** (4th parameter) |
| 8 | **Balance** — reducing illegal content + accountability **vs** cost of operating Internet services |
| 9 | **Balance** — reducing illegal content **vs** cost + service interruption |

#### 3.2.2 Pillar 12 weight-spread rationale
The 22% top weight is justified because **foreign-ownership limits discriminate against and block foreign investment**; the 4% bottom weights (legal-framework/participation indicators) are justified because **their absence is less impactful on business compliance costs**.

### 3.3 Pillar 6 — Cross-border data policies (FOCUS)
**Balance:** business cost / data privacy / data protection. **Government data is NOT scored in 6.1–6.4** (index captures commercial transactions).

**"Personal data" (verbatim):** "any information that relates to an identified or directly or indirectly identifiable individual" — (a) sensitive data (name, surname, email, ID card, IP address, cookie ID, health data, data revealing racial/ethnic origin, beliefs, religion); (b) pseudonymous/"de-identified" data identifiable with additional information. **Non-personal data** = anonymous data not relating to an identifiable individual.

| Indicator | Name | Weight | What it asks | Sub-features / scope | Scoring rule (higher = more restrictive) |
|---|---|---|---|---|---|
| **6.1** | Ban & local processing requirements | 38% | Per-se ban on cross-border transfer OR mandate to process certain data domestically (processing = collection, organization, structuring, storage, adaptation, use, disclosure, dissemination) | Two sub-features: *ban on transfers* vs *local processing requirement* | **1** if covers personal data OR horizontal OR ≥2 requirements on non-personal/specific-data/>1 economy; **0.5** if non-personal OR specific data set OR one economy; **0** if data flows freely. Govt data excluded. |
| **6.2** | Local storage requirements | 12% | Mandate that a copy of certain data be stored in-economy (transfer allowed if a copy stays) | Type of data (personal > non-personal); scope (horizontal > sectoral) | **1** if covers personal data OR horizontal OR ≥2 requirements on non-personal/specific data; **0.5** if non-personal or specific data set; **0** if free. **Record in BOTH 6.1 and 6.2 if both processing + storage mandated** (e.g., Australia). |
| **6.3** | Infrastructure requirements | 31% | Mandate to establish/use a **dedicated local data centre / physical infrastructure** as a precondition to provide services (distinct from 6.2 storage location) | Does NOT score operational/technical requirements merely applying to data centres; nor govt data | **1** if ≥1 such requirement exists; else **0**. |
| **6.4** | Conditional flow regimes | 12% | Additional conditions on cross-border transfer (beyond storage/processing) preventing transfer to economies lacking adequate/equivalent protection | Decision-maker spectrum (No-entity → Individuals(consent) → Businesses(evaluate) → Government(determines)), but **scored by data type + scope, NOT decision-maker** | **1** if covers personal data (horizontal OR sectoral) OR horizontal across all sectors; **0.5** if non-personal and/or specific data set; **0** if no condition. Govt data excluded. |
| **6.5** | Not in agreement with binding commitments on data transfer | 8% | Whether economy committed to a binding cross-border-data-transfer agreement (PTAs/treaties/regional/interoperability; bi/pluri/multilateral) | Provision appears as "Cross-Border Transfer of Information by Electronic Means", "Free Flow of Data", etc. **NON-REGULATORY** | **1** if no binding commitment; **0** if signs ≥1 binding agreement; **mixed (binding + non-binding) = 1**. Review exception/SDT clauses. Secondary: TAPED 2.2.1 [data_free-flow_prov]. |

**6.1 vs 6.4 (internal-guide distinction):** law *completely prohibiting* transfer / mandating local processing = **6.1**; law *allowing transfer if conditions met* (e.g., data-subject consent) = **6.4**.

**Address-granularity examples the guide stresses for citation fidelity (6.5 / cross-border-data provisions):** African Union Convention on Cyber Security **Art 8.1** (privacy framework "without prejudice to the principle of free flow of personal data"); CPTPP **Art 14.8**; DEPA **Art 4.2** (legal framework for personal-information protection + non-discriminatory practices). These article-level citations are positive-match templates.

### 3.4 Pillar 7 — Domestic data protection & privacy (FOCUS)
**Balance:** business costs / data privacy / data protection / **cybersecurity** (the 4th parameter). Cybersecurity defined (PECC/Access Partnership 2021): protecting orgs, individuals, networks from digital attacks (unauthorized access/modification/extraction of data, theft of proprietary info, incapacitation of critical infrastructure). **Government data not scored in 7.3 retention.**

> **Cross-slide naming note:** Pillar 7 is labelled "Lack of dedicated legal framework for cybersecurity" (Shahu slide 17) but "Domestic Data protection & Privacy" in the canvas template (slide 19) — a documented cross-slide inconsistency; the guide title is **Domestic data protection and privacy**.

| Indicator | Name | Weight | What it asks | Scoring rule (higher = more restrictive) |
|---|---|---|---|---|
| **7.1** | Lack of comprehensive legal framework for data protection | 31% | Is there a "comprehensive" framework = **broad cross-sectoral (horizontal) applicability + detailed provisions on scope/application of data-subject rights** (access, rectification, erasure, portability) across collection/processing/cross-border transfer? | **1** = lacks framework; **0.5** = sectoral law only; **0** = comprehensive horizontal framework. |
| **7.2** | Lack of dedicated legal framework for cybersecurity | 31% | "Dedicated" = broadly-applicable cybersecurity-specific laws (horizontal) OR cybersecurity-focused laws for specific sectors (sectoral). "Non-dedicated" = relies on other laws. | **1** = lacks framework; **0.5** = non-dedicated AND/OR dedicated-but-sectoral; **0** = dedicated horizontal framework. |
| **7.3** | Minimum period of data retention requirements | 16% | Must firms retain data for **at least** a specified period (days/months/years; permanent = atypical = 1)? | **1** if a minimum-period requirement exists; **0** if no requirement OR no specified minimum ("as long as necessary"). **MAXIMUM-period retention NOT scored.** Distinct from Pillar 6 local storage (retention = duration; storage = location). Govt data not scored. Superseded rules excluded (e.g., India SEBI permanent-preservation no longer in effect). |
| **7.4** | DPIA or DPO requirements | 6% | Presence of a DPIA / DPO requirement | **1** = DPO requirement OR both DPO+DPIA applied **horizontally**; **0.5** = applied to a specific **sector**; **0.25** = only DPIA (theoretical, e.g., outsourced — no case found); **0** = none. Focus on presence of the DPO requirement. |
| **7.5** | Requirements to allow government access to personal data | 16% | Can government access personal data **without** explicit authorization of an independent judicial body (court decision / judicial warrant / equivalent order with due-process safeguards)? | **Binary: 1** if such requirement applies; **0** if none. Secondary: World Map of Encryption. |

### 3.5 Remaining pillars (indicator headers + key scoring notes)

**Pillar 1 — Tariffs & trade defence:** 1.1 Effectively applied tariffs on ICT goods (f(x)=0.1x, capped 1 at >10%; **WITS, non-regulatory**); 1.2 No duty-free tariff lines (f(x)=−0.025x+1.75; truncate 1 if coverage ≤30%, 0 if >70%; **WITS, non-regulatory**); 1.3 Not in WTO ITA (0 both / 0.5 only ITA I / 1 neither; **non-regulatory**); 1.4 Trade defence measures (0.25 per **active** measure, max 1 at ≥4, 0 if none — only ICT product per ITA I/II/III). **Country examples (active only, positive-match templates):** Argentina anti-dumping on electrical connection terminals (China/Germany); Brazil definitive anti-dumping on loudspeakers (China); India anti-dumping on printed circuit boards (China & Hong Kong, 30–76%); Türkiye anti-dumping on welded stainless-steel tubes/pipes (China/Malaysia/Viet Nam/Taiwan Province of China). **Internal-guide ITA-gate example:** Pakistan anti-dumping on **Polyvinyl Chloride Resin Suspension Grade** — only score if it is an ICT product per WTO ITA I/II/III (HS codes in the Guide Annex / ITIF Appendix D).

**Pillar 2 — Public procurement:** 2.1 Foreign exclusions (1 if excludes foreigners or ≥2 specific firms / 0.5 one specific firm / 0 none-or-mere-legal-basis); 2.2 *Specific requirements (source code/encryption/trade secrets) (1 surrender trade secrets / 0.5 specific encryption to win / 0 none); 2.3 Limitations in bidding (1 discriminates-vs-foreign OR no transparency OR multiple non-discriminatory limits / 0.5 limit applied to all bidders / 0 none-or-legal-basis); 2.4 Not in WTO GPA + CPC coverage (1 non-member **OR coverage schedule covers NONE of** telecom services **CPC 752** / telecom-related **CPC 754** / computer & related **CPC 84** / 0.5 member covering at least one but not all / 0 member fully covering these digital-trade-related sectors; **non-regulatory**).

**Pillar 3 — FDI** (excludes telecom→P5 & e-commerce→P12; covers private + SOEs): 3.1 Foreign equity limits (34% — 1 ban in ≥1 **sector** or minority(<50%) in >1 **sector** / 0.8 minority in one **sector** / 0.5 controlling(>50%) allowed but caps exist or limits only in SOEs / 0 none); 3.2 Joint venture requirements (8% — 1/0); 3.3 Nationality/residency for board/managers (7% — 1/0; officers who are not directors/managers don't count); 3.4 Investment screenings (17% — 1 used to block, cap 0.5 if ≥2 mechanisms, 0.25 if a mechanism exists, 0 none; excludes pure antitrust unless discriminatory; **practice/enforcement — non-regulatory**); 3.5 Commercial presence requirements (34% — 1/0, GATS Mode 3; excludes mere business-registration without physical/operational presence). *(Undefined-term flag example: Armenia screening on "national security" — "national defence"/"security" not defined → flag for review.)*

**Pillar 4 — IPR:** 4.1 Patent application issues (14% — **1** requirement to appoint a local representative OR discretionary rejection / **0.5** procedural requirements (e.g., file locally before filing abroad) / **0** no restriction); 4.2 Patent enforcement civil+admin+provisional (6% — **0 if BOTH present, 0.5 either, 1 neither — inverted**; TRIPS Arts 42–49 & 50; Art 31 compulsory-license = allowed exception, not a restriction); 4.3 Patent enforcement: others (8% — **1** high impact (pervasive/all sectors or 2+ measures limited) / **0.5** limited/low impact (e.g., local-agent requirement) / **0** none; TRIPS Arts 30/31/31bis exceptions excluded); 4.4 Not in WIPO PCT (6% — 1/0; **non-regulatory**); 4.5 Lack of copyright framework & exceptions (14% — 1 no framework/exceptions, 0.5 exceptions but no explicit fair-use/dealing (e.g., **three-step test / closed list**), 0 clear fair use/dealing; high piracy despite law = 1.0 per internal guide); 4.6 Online copyright enforcement civil+admin+provisional (6% — 0/0.5/1 inverted); 4.7 Not in WIPO WCT (6%; **non-regulatory**); 4.8 Not in WIPO WPPT (6%; **non-regulatory**); 4.9 Mandatory disclosure of trade secrets (22% — **NOT scored** if disclosure mandated **AND** protected against unfair commercial use; **0.5** if no safeguards but limited scope / specific products / specific circumstances (e.g., national-security-threat provision); **1** if >1 measure or affects an entire sector / horizontal; **0** if none. **Excludes public-procurement disclosure (P2) and encryption disclosure (P11).** Covers source code/algorithms); 4.10 Lack of effective trade secrets legal framework (14% — "effective protection" = confidential/commercially-valuable data protected from unauthorized acquisition/use/disclosure via **clear enforceable provisions OR well-established common-law / breach of confidence** (case law counts); **1** lacks effective framework, **0.5** limited scope / partially enforced / narrow provisions, **0** effective regime in any form). *(Cross-slide ordering of 4.x labels varies between the scope diagram and Cluster-2 slide; both list 10 indicators 4.1–4.10.)*

**Pillar 5 — Telecom** (basic + value-added per GATS; **broadcasting EXCLUDED**): 5.1 Lack of passive infrastructure sharing (15% — **"passive infrastructure"** = physical non-electronic infra: buildings, sites, cabinets, masts/towers, poles, ducts, trays; two-step: no obligation=1, exists=0/0.5; mandatory=0, voluntary/case-by-case=0.5); 5.2 Foreign equity limits in telecom (29% — same structure as 3.1 but telecom-only: **1** ban OR minority(<50%) in **>1 measure** / **0.8** minority in **one** / **0.5** controlling(>50%) allowed OR limits only in SOEs / **0** no limit — note "**measure**", not "sector"); 5.3 Shares owned by Government (15% — **1** ownership >50% in ≥1 company OR 1–50% in >1 company / **0.5** 1–50% in one company / **0** none; **the Guide gives this a regulatory scoring rule while the internal guide treats it as practice/non-regulatory — flagged source tension**; sourced from SOE lists / market reports / Ministry of Finance); 5.4 Lack of functional/accounting separation (15% — for **SMP operators (significant market power)**; "functional separation" = separates units of different activity branches; "accounting separation" = separates accounting records per business; **1** none, **0.5** accounting-only, **0.25** functional-only, **0** both); 5.5 Licensing requirements in telecom (15% — license for private telecom services/facilities with **(a) discriminatory conditions vs foreign firms OR (b) significant barriers to entry**; **1** if such scheme exists, else **0**); 5.6 Not in WTO Telecom Reference Paper (6%; **non-regulatory** — 1 if not appended, 0 if fully or partially appended; verify via WTO schedules of commitments / Art II exemptions; if absent from telecom-specific page, check full schedule); 5.7 Lack of independent telecom authority (6% — independent regulator with **(a) functional independence AND (b) institutional & financial independence**; **1** = lack, else **0**). **Do not rely solely on ITU Datahub — confirm official law name.**

**Pillar 8 — Internet intermediary liability** (intermediaries = ISPs + ICPs/Internet content providers; 25% each): 8.1 Lack of safe harbour for copyright (**safe harbour = protects intermediaries from liability for users' copyright-infringing content**; 1 lack / 0.5 safe harbour under a **sectoral** framework limiting copyright liability / 0 safe harbour under a **horizontal** framework fully protecting them — inverted); 8.2 Lack of safe harbour for other illegal activities (non-copyright; 1 lack / 0.5 sectoral / 0 horizontal); 8.3 User identity requirements (**user-identity requirement = intermediaries must verify and record accurate personal info of users as a condition of access — a gatekeeper role**; 1 Internet/online-access condition / 0.5 SIM-registration only / 0 none); 8.4 Monitoring requirements (**monitoring requirement = intermediaries must actively monitor users' activities OR remove/block illegal content — explicit or indirect, e.g., install detection software/algorithms**; 1 ≥1 requirement / 0.5 active monitoring without remove/block obligation / 0 none).

**Pillar 9 — Content access:** 9.1 Blocking/filtering commercial web content (33% — **1 per blocking** (denying access to a commercial website in its entirety), **0.5 per filtering** (limiting access to certain content on a site), **0 otherwise**; all techniques: IP/Protocol, DPI, URL, DNS, under/over-blocking; **practice — listed non-regulatory in the internal guide, but the methodology guide gives this full rubric — flagged internal contradiction**; **NOT scored:** political, criminal/child-pornography, age-restricted, defamation, non-commercial, IP-infringement blocking); 9.2 Internet shutdowns (33% — **5-level: 1 extremely often / 0.75 often / 0.5 sometimes / 0.25 rarely / 0 never**; **V-Dem `v2smgovshut`, non-regulatory; REMAP — V-Dem 0–4 scale is INVERTED** vs RDTII, where V-Dem 0=extremely often … 4=never); 9.3 Online advertising requirements (13% — 1 per requirement limiting online ads; **consumer-protection ad measures = 0**, where "consumer-protection" = false/misleading-advertising prohibitions and **restrictions on weapons, drugs, tobacco, alcohol, medicine for public health/safety**; silent-scope assumed online unless clearly offline-only); 9.4 Licensing for online service providers (21% — **strict scheme=1**, >1 requirement=1, exactly one=0.5, none=0; **"strict"** = conditions significantly limit market access/competition: **commercial presence, nationality/residency, excessively high paid-up capital, technical/infrastructure mandates (e.g., govt-approved systems), local data storage, proprietary tech**; excludes telecom→P5 and e-commerce platforms→P12; covers ISPs, ICPs, social media, news, VPN, cloud, data centre, broadcasting).

> **Pillar 9 weights conflict (UNFLAGGED in source until now):** the guide's Figure 23 states 9.1=33 / 9.2=33 / 9.3=13 / 9.4=21, but the Chapter-3 (pp.24–70) extraction explicitly notes "**P9 weights not in this range**" — i.e., the early-chapter pages did not show P9 weights, and only the later figure supplies them. Treat the 33/33/13/21 split as the published values but be aware of this provenance gap.

**Pillar 10 — Non-technical NTMs:** 10.1 Import bans (42% — 0.5 single ban on single product/service / 1 multiple measures or one covering multiple products/services / 0 none); 10.2 Other import restrictions (21% — 0.5 each cost-adding procedure (licenses, permits, authorization, registration, labelling, import controls) / 1 quota or ≥2 cost-adding or absence of institutional transparency / 0 none; **procedures classified per UNCTAD "International Classification of Non-Tariff Measures", footnote 45/46**; *institutional transparency* = procurement laws/regulations/guidelines/bidding procedures publicly available, easily accessible (e.g., govt website), and clearly communicating requirements & decision processes); 10.3 Local content requirements (21% — 0.5 product-level HS-6/HS-8 / 1 ≥2 product-level or sectoral/horizontal HS-4/HS-2 / 0 none; **HS levels per WCO Harmonised System**; **excludes procurement LCRs → P2**; examples: **Bhutan OTT ≥60% local content; India single-brand retail ≥30% sourcing (for >51% foreign ownership); Indonesia digital TV receivers/set-top-boxes 20% → 50% over five years**); 10.4 Export restrictions (17% — 1 if ≥1 measure (export bans, export licenses, quantity restrictions) / 0 none). **Raw materials / e-waste / used ICT → 0.00.**

**Pillar 11 — Standards & procedures:** 11.1 Technical standards issues (20% — **binary**: 1 if foreigners barred from standard-setting OR non-transparent (no transparent public-consultation/engagement mechanisms); 0 else); 11.2 Self-certification limitations (20% — **SDoC = Supplier's Declaration of Conformity; CAB = Conformity Assessment Body**; **1** if economy recognizes **neither self- nor third-party certification AND requires local-lab testing**, OR has no regulatory framework/indication for accepting SDoC; **0.5** if SDoC **not** permitted but third-party certification from foreign CABs accepted; **0** if SDoC permitted for foreign businesses; **edge rules:** SDoC-for-some-products / third-party-required-for-others = **0** (not expected to allow SDoC for all); third-party-for-some / local-testing-for-others = **0.5**; **MRA members** (ASEAN EE MRA Jul 2012, APEC TEL MRA Jul 1999, APEC EEMRA) **score 0.5 or less**; certification/marking — keywords "certification"/"license"); 11.3 Product screening & testing requirements (30% — 1 domestic screening/testing required (incl. in-country designated or country-accredited bodies), 0.5 third-party accepted, 0 none; *additional testing*, distinct from 11.2); 11.4 Deviation from international encryption standards (30% — 1 if ≥1 deviation, else 0; assessed against **ISO/IEC 18033** (encryption systems; lists TDEA, MISTY1, CAST-128, HIGHT, AES, Camellia, SEED) & **ISO/IEC 11770** (key management). **Five enumerated deviation cases (the actual detection rules):** (a) algorithm **not listed** in 18033 (e.g., domestic algorithm); (b) **block size below** 18033 minimums (below 64-bit and 128-bit block cyphers); (c) **key length weaker** than recommended (below 128-bit symmetric); (d) **key management not listed** in 11770 (e.g., RSA-based key transport, ECC key exchange); (e) **disclosure of proprietary info** (trade secrets/source code/keys) beyond ISO/IEC validation (ISO 19790, ISO 24759). Mere **registration/licensing** of encryption devices is NOT counted here → routes to P9/P10).

**Pillar 12 — Online sales & transactions** (13 indicators): 12.1 Foreign equity limits in e-commerce (22% — 1 minority-only<50% / 0.5 controlling>50% with caps / 0 no limit; excludes other sectors P3/P5, SOEs); 12.2 Online purchases & delivery limitations (11% — 1 ≥1 limiting requirement / 0; excludes tax/customs/fees, consumer-protection product limits (alcohol/tobacco/pharmaceuticals), FDI-type→P3; **examples: Argentina tax-free e-commerce up to US$50/month (annual US$600); Brazil express-service per-shipment max US$3,000; Indonesia bars foreign postal operators from intercity delivery, requires cooperation with local delivery firms**); 12.3 Licensing requirements in e-commerce / E-commerce License (11% — 1 ≥1 license B2B/B2C / 0; excludes payment/delivery licenses); 12.4 *Online payment limitations (7% — 1 any listed measure / 0; **enumerated measures: local bank account requirement; currency restrictions for international payments; national payment-security standards deviating from international; restrictive licensing; ceilings on maximum electronic payment amount; mandated specific intermediaries**; cumulative weight reflects breakdown, footnote 53; **crypto requirements NOT listed**; recognizes any referenced international standard — ISO/IEC, PCI DSS, footnote 52); 12.5 Low de minimis (7% — **1 no rule / 0.5 below US$200 / 0 ≥US$200**; baseline US$200 per ICC/UNECE; **IMF USD rate as of Aug 31**); 12.6 Customs duties on electronic transmission (7% — **0 no legal mechanism / 0.5 mechanism allows even at 0% lines (e.g., Indonesia HS Heading 99.01) / 1 actively imposed**); 12.7 Domain name requirements (7% — 1 physical presence for local domain or local domain required / 0.5 local administrator required / 0 none; commercial ccTLDs included, .gov/.mil/.edu/.org excluded; **examples: Viet Nam requires licensed online newspapers/websites/portals/social sites to use the ".vn" domain; New Caledonia restricts ".nc" to local residents/entities and requires a local administrative contact**); 12.8 Local presence requirements (7% — **binary 1/0**; only Mode-1 remote-service local-contact-point; if combined with commercial presence under same law → classify as commercial presence → P3; corporate-law registered office/agent NOT counted; **examples: Republic of Korea requires foreign IT service providers without a physical office to designate a local agent for data-privacy compliance; Indonesia ESOs must register and appoint Indonesia-domiciled liaison officers**); 12.9 Lack of legal framework for online consumer protection (4% — **1 lacks / 0 present — inverted**; cross-sector law extending to e-commerce qualifies); 12.10 Not in UN Convention on Electronic Communications (4%; **non-regulatory** — needs signatory AND ratification); 12.11 *Not in UNCITRAL MLEC (4%; non-regulatory — notification & adoption); 12.12 *Not in UNCITRAL MLES (4%; non-regulatory); 12.13 *Not in UNCITRAL MLETR (4%; non-regulatory).

---

## 4. Output ROW Template — EVERY Field

> The output schema is defined across the framework intro, internal guide, and Canvas/Hackathon decks. **The output-field row template, glossary, and QA/flag process do NOT appear in guide pages 101–130** (annexes) — they come from the methodology/example chapters and decks.

### 4.1 Hackathon CSV/JSON fields (Dr. Witada deck — the judge-facing schema)
| Field | Definition | Example | Required |
|---|---|---|---|
| Economy | Country being analysed | Thailand | **Yes (both reviewers)** |
| Law Name | Full official statute name + year | Personal Data Protection Act 2019 (PDPA) | **Yes (Policy)** |
| Law Number/Ref | Official act/law number | BE 2562 (2019) | Optional (Policy) |
| Last Amended | Year of most recent amendment | 2022 | **Yes (Policy)** |
| Indicator ID | RDTII code (e.g. `P6-I1`) | P6-I1 | **Yes (both)** |
| Article / Section | Exact article and paragraph | Section 26(2) | **Yes (Policy)** |
| Discovery Tag | `NEW` = independent find beyond sample kit; `KNOWN` = in sample kit | NEW | **Yes (both)** |
| Location Ref. | PDF: page no. \| HTML: URL anchor/path | p. 14 | Optional (both) |
| Verbatim Snippet | Exact quoted text — **no paraphrasing** | "Personal data controller shall not transfer personal data to a foreign country unless…" | **Yes (Policy)** |
| Mapping Rationale | Why this maps to this indicator (**max 300 chars**) | "S.26 prohibits cross-border transfer absent adequacy or controller-binding rules — direct evidence for Pillar 6 Indicator 1 (default restriction)." | Optional (Policy) |
| Source URL | Direct URL to law on official portal | https://laws.go.th/pdpa-2562 | **Yes (both)** |
| Confidence | Model certainty score (0.00–1.00) | 0.93 | Optional (Technical) |
| Notes | OCR issues, partial doc, bilingual sources | "Original text Thai; English official translation cross-checked." | Optional (both) |

**JSON-only extra fields:**
| Field | Definition | Example |
|---|---|---|
| source_pdf_path | Local path to retrieved PDF | src/pdpa_2019.pdf |
| ocr_quality_cer | CER score on extraction (target <0.05) | 0.014 |
| processing_time | Seconds to process the document | 47 |
| model_version | LLM + OCR version, **pinned, no "latest"** | qwen3-32b@2025-09 + tesseract-5.3 |
| provisions[] | Array of all rows for one law (each: indicator_id, article, verbatim, mapping_rationale, discovery_tag, raw_context) | `[{ indicator_id: P6-I1, article: Section 26(2), verbatim: …, mapping_rationale: …, discovery_tag: NEW, raw_context: … }]` |
| raw_context | Surrounding text for human-in-the-loop hallucination check | "Chapter III Sec 26(1)…(3)…" |

### 4.2 RDTII-database / surveyor schema (framework intro + internal guide + Canvas) — compulsory fields
| Field | Definition | Example | Required |
|---|---|---|---|
| Provision text (verbatim) | Exact operative legal text, copied verbatim from primary source | "An organisation must not transfer any personal data to a country or territory outside Singapore except in accordance with requirements prescribed under this Act" | **Yes (compulsory)** |
| Act/Practice/Law Number(s) | Name(s)/number(s) of Act/regulation/decree/decision/practice — **MAY BE MULTIPLE** (base Act + amendment; Act + Enforcement Decree + Enforcement Rules) | Personal Data Protection Act (2012); Personal Data Protection Regulation (2021) | **Yes** |
| Pillar | RDTII pillar (Pillar_ID + name); must exist; may map to >1 (each = own row) | Pillar 6 — Cross-border Data Policies | **Yes** |
| Indicator | RDTII indicator (Indicator_ID + name); must exist; capture sub-feature | Indicator 6.4 — Conditional flow regime | **Yes** |
| Rationale / Impact | How the act/practice relates to the indicator and why the score (DB column "Complexity/Impact"). **Mandatory when score = 0 / absent** (state reason, cite general rule). **NOTE source tension:** the framework-intro deck marks this **"Yes (required)"**, whereas the Canvas output slide marks it **optional**; the value below leans on the Canvas framing | "The provision prohibits transfer of personal data outside Singapore." | Canvas: optional / **Yes for score 0**; framework-intro deck: **Yes (required)** |
| Coverage | Horizontal/cross-cutting vs Sectoral (+ sector name if sectoral) | Horizontal; or Sectoral — Accounting records / financial / telecom / health records | **Yes** |
| Timeframe & Last amendment | In-force date + most recent amendment; **most-recent in-force version; active measures only** | "Since 2012 last amended on 1 February 2021" | **Yes** |
| Address (Article/Section) | Precise locator: Article/Section/Clause/Part/Schedule/HS heading | Article 26(1); Part 13, Section 69; HS Heading 99.01 | **Yes** |
| URL(s) (References) | Link(s) to primary source — **MAY BE MULTIPLE** (DB has URL1..URL5+) | https://sso.agc.gov.sg/Act/PDPA2012 ; https://sso.agc.gov.sg/SL/PDPA2012-S63-2021 | **Yes** |
| Confidence / Relevance / Discovery tag | Combined: confidence/relevance + Known/Unknown discovery. **The source literally renders this as `0-100% / 0 -1 / Low- High? Known-Unkown`** (the question marks are ESCAP's own format-uncertainty; the cleaner "0.93 / High / Known" below is a normalization) | "0.93 / High / Known" *(normalized from `0-100% / 0 -1 / Low- High? Known-Unkown`)* | **Yes** |
| Flag for review (Yes/No) | Whether a human reviewer must validate the row | Yes | **Yes** |
| (DB) Raw Score | RDTII raw score for the indicator (Zone 3 / bonus) | 0 / 0.5 / 1 | Bonus (Scoring stage) |

**Zone-1 metadata fields (instrument-citation card):** Title, Type (Act/Primary Legislation/other), Issuing Authority, Section/Article/Clause, Effective/commencement date + revised-edition date, In-force status, Official URL; plus ranking columns `final_rank`, `semantic` score, `keyword` score(s), Status, PDF_URL.

**Zone-2 JSON extraction fields:** `obligation` (plain-language), `binding` (boolean), `exceptions` (array), `key_text` (snippet), `source` (citation string), `Coverage`, `Time frame`.

---

## 5. Coverage (Horizontal / Cross-cutting vs Sectoral)

- **Horizontal / cross-cutting** = laws of broad application across sectors (e.g., Public Procurement Act, Foreign Business Act). **Sectoral / vertical** = sector-specific regulations (telecom, computer, e-commerce, financial, health records, accounting data, biometric/genetic, tax records).
- **Vertical coverage** = full legal hierarchy: overarching Acts → supplementary regulations (decrees, decisions, Enforcement Decrees, Enforcement Rules).
- **Coverage is load-bearing — it drives scores.** A horizontal/all-sectors restriction scores **higher (often 1)** than the same restriction applied **sectorally (often 0.5)** — applies to 6.1, 6.2, 6.4, 7.1, 7.2, 7.4, safe-harbour (8.1/8.2), LCRs (10.3), and more.
- **If sectoral, the sector must be named.** Do not mischaracterise a sectoral measure as horizontal or vice versa (the 7.2 MAS Cyber Hygiene example: a financial-sector notice is NOT the general/horizontal cybersecurity framework the indicator targets).
- Three RDTII policy-relevance layers: (1) policies specifically applied to ICT/digital products/online services/digital sectors; (2) horizontal policies affecting digital trade; (3) digital policies on specific/non-digital/horizontal sectors.

---

## 6. Timeframe & Last-Amendment Conventions

- Capture **when the measure entered force AND its most recent amendment**.
- Use the **MOST RECENT official gazette / in-force version**; pulling **old/outdated documents is a named failure mode**.
- Count only **ACTIVE / enforced** measures — exclude investigations in pre-implementation stage and terminated measures (explicit for trade defence 1.4; apply analogously).
- Exclude **superseded/repealed** measures (e.g., India's lapsed SEBI permanent-retention rule is not scored).
- Distinguish **de jure (text) vs de facto (application)**; flag gaps from discretion or lack of institutional transparency.
- Correctly interpret **foreign-calendar dates** (Thai B.E. 2562 = 2019). Worked-example risk: a wrong "2021 Revised Edition" that should be "Amended by Act 5 of 2025 on 9th March 2025" — effective dates can be inaccurate due to crawling difficulty / JS rendering / anti-bot.

---

## 7. Confidence vs Relevance (they are different)

- **Relevance** = whether the measure is **in-scope** for RDTII: affects digital-trade-related products/services; non-preferential; enforced; from an official primary source; matches the indicator's scope/exception. Out-of-scope items (raw materials, offline-only, non-commercial services, government data, non-regulatory indicators) are **low/zero relevance**.
- **Confidence** = **certainty of the extraction + indicator mapping + score**. Lower when the law is ambiguous, conversions conflict, multiple pillars could apply, or statutory terms are undefined/discretionary.
- **Zone-1 relevance scoring** produces a `final_rank` plus separate `semantic` and `keyword` scores (worked example: final_rank ≈0.707, semantic ≈0.95–0.96, keyword ≈0.33). Individual extraction outputs also carry a Relevance Score (e.g., Banking Act 0.70; MAS Cyber Hygiene 0.85).
- **Confidence (model certainty)** is reported 0.00–1.00 in the hackathon JSON (e.g., 0.93).

---

## 8. Discovery Tags (Known / Unknown / NEW / KNOWN)

- **Known / KNOWN** = source/provision already in the sample kit or DB, or tied to regional-framework/international commitments applied for consistency across databases.
- **Unknown / NEW** = independently discovered beyond the sample kit / newly surfaced national instrument.
- **Finding valid NEW evidence is THE #1 scoring differentiator.** Worked example: Team A finds only the 3 provided provisions → Substantive Accuracy 20/40; Team B additionally finds Art. 16 consent-withdrawal rights tagged NEW → "More than 20/40", winning the accuracy block. **Discovered evidence must be VALID and accurate — not merely additional.**
- Non-regulatory-indicator results are inherently **"Known" / externally-verifiable** facts (high confidence, generally no review flag unless the official-source lookup is ambiguous/conflicting).

---

## 9. Flag-for-Review Criteria (set Yes when…)

- De jure vs de facto gap; administrative discretion; lack of institutional transparency.
- Ambiguous or undefined statutory terms ("national security"/"national defence" undefined — Armenia; "legitimate authority" undefined — Cambodia surveillance).
- Ambiguous scope / coverage (horizontal vs sectoral judgment).
- Multi-indicator / multi-pillar overlap; one measure spanning several sub-pillars.
- **Inverted-logic** indicators (where "lack" scores 1).
- Threshold edge cases (de minimis exactly US$200; EQUAL-to vs ABOVE rule → 0).
- Excluded-content judgments; mixed (binding + non-binding) legalization; treaty exception/SDT clauses.
- Government-data overlap; superseded/uncertain-effect instruments.
- Low confidence; missing fine-grained detail; "mark in the database" ambiguity cases (e.g., unspecified retention period → mark + score 0.00).

---

## 10. Multi-Law / Multi-URL Provisions & Cross-Cutting Fan-Out

- **Act/Law Number and URL fields may each hold MULTIPLE values** (base Act + amendment Act; Act → Enforcement Decree → Enforcement Rules; multiple official URLs; the DB has URL1..URL5+).
- A **single provision can map to MULTIPLE indicators/pillars** → emit **one row per provision-to-indicator mapping**. Examples: platform-licensing law → `9.4` AND `12.3`; a law mandating both local processing and local storage → `6.1` AND `6.2`; a government TikTok ban → possibly `10.1` (import ban) OR `2` (public procurement) — disambiguate which applies.
- Reuse a **single weighted-average engine** for both per-pillar RDTII scores and the DTRS similarity metric.

---

## 11. Source-Selection Rules — What Qualifies / Disqualifies

### 11.1 Qualifying (PRIMARY/official) sources
Official laws, regulations, guidelines, government decisions/decrees, official government reports, case law, official gazette. **Only primary sources are the scoring basis.**

### 11.2 Secondary sources — pointers ONLY (never the evidentiary basis)
OECD (Digital) STRI, WTO Trade Policy Reviews, World Bank–WTO STRI, DataGuidance, DLA Piper, Linklaters, Lexology, ICLG, Baker McKenzie, UNCTAD Cyberlaw/Cyber Tracker, TAPED, V-Dem, World Map of Encryption, Global Network Initiative, World Intermediary Liability Map, Freedom House on the Net, WTO I-TIP, Global Trade Alert, OECD Export-Restrictions Inventory, TIA, ITU, Global Express Association, DSTRI. **"The secondary sources should only serve to guide researchers to the primary sources"** (repeated per pillar).

### 11.3 Coverage filters (must be in-scope)
**INCLUDE:** digitally-ordered trade (international e-commerce) + digitally-delivered trade (GATS Mode 1); **ICT products** (= **final goods** whose main purpose is to capture/transmit/process/render information **PLUS intermediate goods/inputs crucial to manufacturing them** — e.g., smartphones, computers, semiconductors; WTO **ITA I + ITA II + proposed ITA III / ITIF** lists — next-gen: 3D printing, drones, robots); digital products/goods (intangible, created & delivered digitally); digital/online services; enablers (telecom, computer services) AND digital-trade activities (online publishing, online financial services, online advertising).

**EXCLUDE / score treatment (two distinct treatments — do NOT collapse):**
- **NOT covered in the framework at all:** non-commercial services (public education, heritage); regulations applying ONLY to offline versions; **raw materials used to make ICT (rare earth, lithium, cobalt, silicon)** — these are simply out-of-scope/not covered.
- **WILL NOT assign a score (covered category but explicitly unscored):** **e-waste and used ICT products** — no score assigned.
- Other exclusions: preferential trade-agreement provisions (only **non-preferential** measures count); pending/draft and **repealed** measures (only **enforced** count); government data in 6.1–6.4 and 7.3.

---

## 12. Non-Regulatory Indicators (DO NOT extract from law text)

**"The following indicators are derived from external databases and internet research; therefore, an automated data retrieval method is not required."** They yield a **status/value** (signatory yes/no; tariff %; shutdown count), NOT verbatim provision rows. They were **removed from the sample database.**

| Indicator | Statement | Data source / method |
|---|---|---|
| 1.1 | Effectively applied tariffs on ICT goods (weighted avg %) | **WITS** (Annex I) |
| 1.2 | No duty-free tariff lines on ICT goods (%) | **WITS** (Annex I) |
| 1.3 | Not in WTO ITA I (1996) & ITA II (2015) | Participation status (search → verify gov site + wto.org "ITA participants") |
| 2.4 | Not in WTO GPA + not fully covering CPC 752/754/84 | Signatory + coverage status (compound check) |
| 3.4 | Investment screenings (enforcement/practice) | Practice (non-regulatory) |
| 4.4 | Not in WIPO PCT | wipo.int/.../pct_contracting_states |
| 4.7 | Not in WIPO WCT | wipo.int WIPOLex treaty_id=16 |
| 4.8 | Not in WIPO WPPT | wipo.int WIPOLex treaty_id=20 |
| 5.3 | Government-owned shares in telecom (practice) | SOE lists / market reports (non-regulatory) — *but see §3.5 P5 source tension: the Guide gives 5.3 a regulatory scoring rule* |
| 5.6 | Not in WTO Telecom Reference Paper | Append status (WTO schedules) |
| 6.5 | Not in agreement with binding data-transfer commitments | **Compound: signatory AND treaty contains data-transfer provisions** (e.g., COE Treaty 108 + Protocol 223 signatures chart) |
| 9.1 | Blocking/filtering commercial web content (practice) | Practice (non-regulatory) — *but the methodology guide gives 9.1 a full 1-per-blocking/0.5-per-filtering rubric (§3.5); flagged contradiction* |
| 9.2 | Internet shutdowns | **V-Dem** `6.2.4 / v2smgovshut` (Annex II; first-line value, original scale, rounded; **inverted scale, remap**) |
| 12.10 | Not in UN Convention on Electronic Communications | **Signatory AND ratification** (UN Treaty Collection X-18) |
| 12.11 | Not in UNCITRAL MLEC | Notification & adoption (uncitral.un.org status) |
| 12.12 | Not in UNCITRAL MLES | Notification & adoption |
| 12.13 | Not in UNCITRAL MLETR | Notification & adoption |

*(The "18 indicators" framing in the source counts overlapping entries; the enumerated codes are: 1.1, 1.2, 1.3, 2.4, 3.4, 4.4, 4.7, 4.8, 5.3, 5.6, 6.5, 9.1, 9.2, 12.10, 12.11, 12.12, 12.13.)*

**Two-step research pattern:** (1) search-engine candidate answer → (2) confirm against authoritative registry (government site, WTO, WIPO, COE, UN Treaty Collection, UNCITRAL) → record in DB. The engine should treat these as **high-confidence "Known" facts**, produce a structured row (country, indicator number, status/value, evidence URL, confidence), and route them AROUND the verbatim-citation/provision-row pipeline (Provision-text / Address / Pillar-mapping rationale are largely N/A here).

**UNCITRAL/UN legal-instrument scoring (codified, inverted — 0 = best):**
- UN Convention on Electronic Communications: **1** if not signed; **1** if signed but not ratified; **0** if signed AND ratified.
- Each UNCITRAL Model Law (MLEC/MLES/MLETR): **1** if neither adopted nor notified; **0.5** if adopted (full/part) but NOT notified UNCITRAL; **0** if adopted (full/part) AND notified.
- "Adoption in whole" = closely follows full text/core provisions; "partial" = some provisions OR broadly influenced by principles (status-page notes (a)–(h) MLEC, (a)–(c) MLES, single note MLETR drive classification).

**Substantive definitions of the legal instruments:**
- **MLEC (1996)** — first model legislative text adopting the three Box-6 principles below.
- **MLES (2001)** — establishes **criteria of technical reliability for equivalence between electronic and handwritten signatures** and **rules of conduct for the signatory, the relying party, and trusted third parties**.
- **MLETR (2017)** — provides **functional equivalence for transferable documents/instruments** (bills of lading, bills of exchange, promissory notes, warehouse receipts) — paper documents entitling the holder to claim and transfer an obligation by handing over the document.
- **UN Convention on Electronic Communications (2005, New York)** — builds on MLEC and MLES, incorporates the same three principles, and **amended certain MLEC provisions**. As of 2025, **20 States were parties** to the Convention.

**Box 6 — three foundational UNCITRAL principles** (MLES and MLETR apply these MLEC principles): (1) **non-discrimination** (a document must not be denied legal validity/enforceability solely because it is electronic); (2) **technological neutrality** (neutral legislative provisions regardless of technology used); (3) **functional equivalence** (paper and electronic communications given the same legal effect).

---

## 13. ALL Implicit / Surveyor Rules (Internal Guide)

- The 0–1 scale is **compliance cost**: 0 = low cost / absence; 1 = high cost / full restriction; **0.5 = partial or sector-only coverage**.
- **A score >0 requires exactly one of three triggers:** (1) **differential treatment** between domestic and foreign providers of ICT goods/online services/digital products in same/similar circumstances; (2) a **non-economic-objective** measure that nonetheless **blocks or discourages** foreign AND local businesses from digital trade; (3) the economy **fails to adopt** an internationally significant agreement/legislation/legal mechanism for digital-trade development.
- Score **0 on absence**: still **cite the relevant general governing law** (e.g., Public Procurement Act) and **state the reason in the "Impact" column** — do not leave blank.
- A **mere legal basis** granting the power to exclude/limit is **NOT** an exclusion/limitation → scored 0 unless an actual measure/instance exists.
- **Indicator-specific FAQ decisions:** 2.1 = **1.0** (not 0.5) when a law applies to ALL foreign companies when nationals can't meet demand; 2.3 target-price scored only if it discriminates (e.g., lower price for domestic applicants); 4.2 TRIPS Art. 31 compulsory license = allowed exception, not a restriction; 4.5 high piracy despite a copyright law = **1.0**; 7.1 sector-only data-protection law = **0.5**; 6.3 / 7.3 unspecified requirement/period → **mark in DB + 0.00**; raw materials / e-waste / government data / out-of-scope → **0.00**; MRA-member self-certification → **0.5 or less**.
- **6.3:** captures whether transferring data abroad requires infrastructure/local data centre/server; if no such mandate but other data-centre requirements exist → add info, score 0.00.
- **De Minimis (12.5):** methodology changed to **USD 200** (UNECE); use **IMF USD rate as of August 31** for consistent conversion (resolves conflicting PhP→SDR conversions).
- **Pillar 5:** do NOT base answers solely on ITU Datahub; confirm the official law name. 5.6 verify via WTO schedules of commitments / Art II exemptions; if absent from telecom-specific page, check full schedule.
- **License disambiguation:** telecom license = 5.5; ISP/ICP/broadcasting/cloud/data-centre licenses = 9.4.
- **9.3 advertising:** count only if it applies to online (or online+offline); offline-only and consumer-protection/non-misleading rules excluded.
- **11.2 vs 11.3:** 11.2 = certification/marking (keywords "certification"/"license"); 11.3 = additional testing/screening — keep distinct.
- **3.1:** max foreign equity covers all digital-trade sectors **except telecom (→5.1/5.2) and e-commerce (→12.1)**; covers private firms AND SOEs.
- **8.4:** monitoring requirement = (a) monitor content or (b) block/remove content.
- A single measure may be listed under **several sub-pillars** — disambiguate and record under all applicable.
- **Misinterpretation guard (teaching example):** a general confidentiality duty (Banking Act s.47) is NOT a cross-border ban / local-processing requirement (6.1) — answer the indicator's core legal question, not keyword overlap.
- Treat methodology **version (2.1)** and source-page snapshots as **versioned/dated** (living document).
- The internal-guide deck does NOT verbatim-define Known/Unknown, Confidence vs Relevance, or Flag-for-review — pull exact definitions from the companion RDTII 2.1 methodology/codebook and sample database rather than inventing them.

---

## 14. Round 1 — Scope, Economies, Rubric, Deliverables

### 14.0 Stage-1 application baseline (now superseded)
The Stage-1 (application) stage required only: a **team profile** (Tech Lead + Substantive Lead), a **plausible architecture plan** (OCR, RAG, modular design), and a **realistic cost estimate for processing one document**. Round 1 raises the bar: **"Plans were enough. Not anymore." / "A plan becomes a product."**

### 14.1 Three scope axes
1. **Automation Zones:** Zone 1 + Zone 2 required; Zone 3 optional → extra points.
2. **RDTII Pillars:** Pillar 6 + Pillar 7 required for all economies; other pillars optional → extra points.
3. **Economies.**

### 14.2 Economies
| Round | Economy | Points | Notes |
|---|---|---|---|
| **Round 1 (ALL MANDATORY)** | Singapore | 10 | English |
| | Australia | 10 | English |
| | Malaysia | 20 | English; **BONUS/hard** — requires BOTH error-checking AND new data collection |
| **Final (≥3 of 8 mandatory)** | Thailand | 10 | Not English, unorganized sites, complex legal architecture, no single repository |
| | China | 10 | |
| | India | 10 | |
| | Indonesia | 10 | |
| | Russian Federation | 10 | |
| | Lao PDR | 10 | |
| | Mongolia | 10 | |
| | Timor-Leste | 20 | **BONUS/hard** |

Round-1 assignment per economy: **"Find & capture amendments and new regulations for Indicators 6 & 7."** Finalists cover the 3 Round-1 economies + at least 3 of the 8; beyond 3+3 → extra points.

### 14.3 Round 1 rubric (100%)
| Block | Weight | Sub-criteria |
|---|---|---|
| **Substantive Accuracy** | **40%** | (a) Framework alignment (provisions correctly mapped to RDTII indicators); (b) Discovery of New Evidence (valid provisions beyond the sample kit); (c) Citation fidelity (exact article & paragraph; location reference where available) |
| **Technical Resilience** | **30%** | (a) Crawling (autonomously navigate live government portals); (b) OCR quality (scanned/image PDFs, clean/structured); (c) End-to-end workflow (crawl→extract→map, no manual steps) |
| **Architecture** | **30%** | (a) Modular backend (swap LLM/OCR by config); (b) Audit trail (verbatim snippet per row); (c) Cost-efficiency (actual operational cost) |

### 14.4 Detailed point tests (PASS / FAIL)
| Test | Points | PASS | FAIL |
|---|---|---|---|
| Live Portal Crawling | 10 | Engine navigates `laws.go.th` hierarchy autonomously, retrieves relevant evidence, no manual step | Only processes pre-downloaded PDFs → **zero** |
| OCR on Scanned PDFs | 10 | Scanned gazette extracted cleanly, article structure preserved, error <5% | Tool fails/distorts text on image PDFs |
| Modular Backend | 15 | Swap OpenAI API for self-hosted Llama 3 by changing a **config value** | LLM hardcoded; replacing needs ~60% rebuild |
| Audit Trail | 15 | Every row has a verbatim snippet; legal expert clicks → exact source text highlighted | Conclusions only; no way to verify (hallucination risk) |

### 14.5 Citation fidelity — strong vs weak
| Field | Strong (full credit, auditable) | Weak (point deduction, not verifiable) |
|---|---|---|
| Indicator ID | `P6-I1` | "Cross-border data" (not mapped to framework) |
| Article/§ | "Section 26(2), p. 14, correct URL" | "Section 26" (low traceability) |
| Discovery Tag | NEW | missing |
| Verbatim Snippet | exact quote | paraphrase "The law restricts transfers of personal data abroad" |
| Mapping Rationale | "S.26(2) prohibits cross-border transfer as the default. Maps to P6-I1 because restriction is the baseline — controller must justify any transfer." | "This provision is about data transfers." (vague) |

**Wrong/unclear/paraphrased citation = point deduction (cannot be audited).** Every row's verbatim snippet must let a legal expert click and see exact highlighted source text (anti-hallucination).

### 14.6 Two reviewer paths — design for both
- **Policy Judge (Excel):** open CSV → filter Discovery Tag = NEW → read Mapping Rationale (≤300 chars) → click Source URL & verify Verbatim Snippet → score the row.
- **Technical Judge (terminal):** clone repo, run Quick Start README → inspect JSON (model_version pinned?) → inspect `ocr_quality_cer` values → re-run on a **hold-out economy** → check `raw_context` for hallucination. "If both loops close in seconds, you score."

### 14.7 Five required deliverables (due 20 July 2026, no exceptions)
1. **Functional Prototype** — Task 1 (Zone 1) + Task 2 (Zone 2) end-to-end + **Quick Start README** (mandatory). Format: API/Script. Works on text PDFs AND scanned/image PDFs; handles unanticipated inputs (mis-spelt country); switchable open-source fallback if a commercial API is used; reviewer hands country + topic → structured CSV+JSON with verifiable citations, no manual steps.
2. **Structured Output File** — JSON/CSV (judges include non-technical reviewers).
3. **Technical Pitch Deck** — problem-solution fit; extraction & mapping logic for Task 1 and Task 2. Slides.
4. **Screen-recording Walkthrough** — engine processing a **scanned/image PDF** → correct citations. Video, **MAX 10 minutes**.
5. **Live Demo + Interview (3 Aug)** — hybrid; engine must run and produce output **in real time** — NOT a slide presentation.

### 14.8 Quick Start README — mandatory sections
- Project name + one-line description.
- **Setup** (3–5 lines: `git clone <repo> && cd repo; pip install -r requirements.txt`).
- **Run** (one command, e.g. `python run.py --country SG --pillar 6`).
- **Outputs** (`output.csv`, `output.json`, `logs/`).
- **Pinned versions** (LLM, OCR, libs — **no "latest"**).
- **Open-source fallback** (if a commercial API is used).

### 14.9 Architecture rules
- **Modular backend** — swapping LLM or OCR engine is a config change, not a pipeline rewrite (e.g., OpenAI → Llama 3 via config).
- If a commercial API is used, a **switchable open-source fallback** is mandatory.
- All model/library versions **PINNED** in README.
- **Cost-efficiency** = actual operational cost (Stage-1 application required a realistic cost estimate for processing one document).

### 14.10 Timeline & funnel
1–5 Jun Substantive Workshops → 11–15 Jun Technical Workshops (RAG, OCR, responsible AI, architecture) → **20 Jul Submission Deadline** (40+ teams, all 5 deliverables) → **31 Jul 20 Teams Shortlisted (rubric gate)** → **3 Aug Live Pitch** (20 teams, online, ~3 hr, hybrid demo + interview) → **5 Aug 5 Finalists** (travel grants) → **Oct 2026 Grand Finale (Bangkok)**. (build window 1 Jun–20 Jul = "7 weeks.")
The four dates that matter: 20 Jul (build), 31 Jul (rubric gate), 3 Aug (engine must run live), 5 Aug (decides Bangkok).

> **Source contradiction — cohort funnel:** the headline funnel is **40+ submit → 20 shortlisted → 20 pitch → 5 finalists**, but an **earlier slide references "44 shortlisted teams."** These two numbers conflict in the source; do not assume one is authoritative.

#### 14.10.1 Workshop schedule granularity
| Date | Session | Audience |
|---|---|---|
| 1–5 Jun | Substantive Workshops (RDTII framework, legal text decoding) | — |
| **4 Jun** | Legal structure + end-user perspective | **Open** |
| **4 Jun, 7:00 PM Bangkok** | Knowledge Workshop | — |
| **5 Jun** | Hands-on RDTII extraction practice | **Participants only** |
| **11–15 Jun** | Technical seminars (RAG, OCR stack, responsible AI, architecture) | **Open + participants** |

### 14.11 Support / Knowledge Portal
- **Sample Kit** (5–10 legal documents from 1–2 countries; includes machine-unreadable scanned/image PDFs; sample dataset as accuracy testing ground).
- **Resource Library** (RDTII 2.1 framework documentation, indicator definitions, sample government portals, submission templates) including `Sample governemnt portals_Pillar 6_7.csv`.
- **Q&A Portal** (verified answers from ESCAP & KMITL; guaranteed response before deadline).
- Knowledge-Portal docs: `ESCAP-2025-RDTII-2.1-internal-guide.pdf` (implicit rules), `ESCAP-2025-RDTII-2.1-guide.pdf` (structure, methodological notes, indicator descriptions), `RDTII 2.1 Round 1 Database.xlsx` (Australia, Singapore, Malaysia sample data — training + cross-check ground truth), `tool_design_canvas_template.docx` (Due 4 June), `Take home assignment 1.docx` (Due 4 June), `Output_Template.xlsx`, `PITCHDECK_RegTech.pptx`, `README.md`.

### 14.12 Tool Design Canvas (learning tool, not a submission form)
Columns: **Zone** (Zone 1 / Zone 2 / Both) | **Input\*** | **Output\*** | **Evaluation\*** | **Key Risk**. Star sections (Inputs, Outputs, Evaluation) are **non-negotiable**. Evaluation = F1 / field accuracy / inter-annotator agreement / human spot-check. Risks = hallucination, resource/version drift, scope creep, data quality, legal ambiguity, missed provisions. Max 3 alternate concepts (one row per tool concept).

### 14.13 Closing prep advice (Dr. Witada deck)
- **Divide labour** — the tool must prove BOTH **Technical Excellence AND Substantive Accuracy**.
- **Map your tech stack to Task 1 and Task 2** (portal crawling, OCR, LLM, citation extraction) and **identify gaps before the technical workshops** (11–15 June).
- **Both leads should read the brief** (familiarize with the assignment & RDTII framework).

---

## 15. Database Schema (insert-ready) & Worked Examples

### 15.1 RDTII 2.1 Regulatory Database columns (portal + Round-1 DB)
`Economy | Policy Pillar (Pillar_ID) | Policy Indicator (Indicator_ID) | Coverage (Sectoral/Horizontal) | Act and/or practice | Complexity/Impact of Act or Practice (based on RDTII framework) | Timeframe | Raw Score | References (URL1..URL5+)`

### 15.2 Strong CSV row (Thailand PDPA cross-border)
`Economy=Thailand; Law Name=Personal Data Protection Act 2019 (PDPA); Law Number/Ref=BE 2562 (2019); Last Amended=2022; Indicator ID=P6-I1; Article/§=Section 26(2); Discovery Tag=NEW; Location Ref=p. 14; Verbatim Snippet="Personal data controller shall not transfer personal data to a foreign country unless…"; Mapping Rationale="S.26 prohibits cross-border transfer absent adequacy or controller-binding rules — direct evidence for Pillar 6 Indicator 1 (default restriction)"; Source URL=https://laws.go.th/pdpa-2562; Confidence=0.93; Notes="Original text Thai; English official translation cross-checked."`

### 15.3 Matching JSON envelope
```json
{ "economy": "Thailand", "law_name": "PDPA 2019", "source_pdf_path": "src/pdpa_2019.pdf",
  "ocr_quality_cer": 0.014, "processing_time": 47,
  "model_version": "qwen3-32b@2025-09 + tesseract-5.3",
  "provisions": [ { "indicator_id": "P6-I1", "article": "Section 26(2)",
    "verbatim": "Personal data controller shall not...", "mapping_rationale": "S.26 prohibits cross-border...",
    "discovery_tag": "NEW", "raw_context": "Chapter III Sec 26(1)...(3)..." } ], "confidence": 0.93 }
```

### 15.4 Zone-2 JSON extraction record (Thailand PDPA s.28, Conditional Flow)
```json
{ "Pillar_tag": "Pillar 6", "indicator_tag": "Indicator 6.4: Conditional Flow Regimes",
  "obligation": "no cross-border transfer without have adequate data protection standard", "binding": true,
  "exceptions": ["contract performance", "explicit consent"], "key_text": "shall not send or transfer...",
  "source": "Thailand PDPA B.E. 2562, Section.28",
  "URL": "https://pdpathailand.com/pdpa/index_eng.html?srsltid=...", "Coverage": "Horizontal", "Time frame": "Since 2019" }
```
Risk: misinterpretation of law; B.E. 2562 must resolve to 2019; coverage may be wrong; **raw JSON is not consumable by non-technical users — a UI is necessary.**

### 15.5 Existing Round-1 DB rows (Singapore, Pillar 6)
- `6.1` Raw Score **0** — PDPA 2012; PDPA (Amendment) Act 2020; Horizontal; "Singapore does not implement ban on data transfer and local processing requirement"; Since 2012, last amended 1 Feb 2021.
- `6.2` Raw Score **0.5** — Companies Act 1987; Coverage "Accounting records"; cites Section 199 (5-year retention) and Section 4; Since July 2014, last amended 1 Feb 2021.
- `6.3` Raw Score **0** — PDPA 2012 / Amendment 2020; Horizontal; "Singapore does not implement infrastructure requirement."

### 15.6 Negative/teaching examples
- **Misinterpretation (6.1):** tool returned Banking Act (Cap. 19) s.47 (Relevance 0.70) on bank-customer confidentiality — WRONG: a general confidentiality duty is not a cross-border ban / local-processing requirement.
- **Sectoral-vs-horizontal (7.2):** tool returned MAS Notice on Cyber Hygiene (2019) (Type "other", Relevance 0.85) — WRONG: a financial-sector regulator notice is not the general/horizontal cybersecurity legal framework the indicator measures.
- **Keyword-only ranking (Zone 1, Malaysia P2):** "State Water Supply Fund (Financial and Accounting Procedure) Act 1980" ranked high purely on "financial"/"accounting" overlap — irrelevant.
- **Stale/effective-date (Zone 1, Singapore P4 4.2):** Patents Act 1994 card showed "2021 Revised Edition" — should be "Amended by Act 5 of 2025 on 9th March 2025."

### 15.7 Zone-1 worked-example data (positive-match / failure templates)
**Malaysia P2 candidate table (Zone 1 ranking, keyword-overlap pitfall):**
| Title | Status | final_rank | semantic | keyword |
|---|---|---|---|---|
| FEDERAL TERRITORY (FINANCIAL ARRANGEMENT) ACT 1982 | Acts | 0.70831 | 0.9583 | 0.3333 |
| STATE WATER SUPPLY FUND (FINANCIAL AND ACCOUNTING PROCEDURE) ACT 1980 | Acts | 0.70757 | — | — |
| FINANCIAL PROCEDURE ACT 1957 | Acts | 0.707318 | 0.9566 | 0.3333 |
| FINANCIAL REPORTING (AMENDMENT) ACT 2012 | Acts | 0.707056 | — | — |
| NETTING OF FINANCIAL AGREEMENTS ACT 2015 | Acts | 0.70703 | — | — |

The Water Supply Fund act is **irrelevant** but ranks high purely on "financial"/"accounting" keyword overlap — semantic relevance must dominate.

**Singapore P4 4.2 instrument-citation card (Zone 1, stale-date pitfall):** Patents Act 1994 — **Section 69 (Restrictions on Relief for Infringement)**; Type = Act (Primary Legislation); Issuing Authority = Parliament of Singapore; **Part 13, Section 69**; Effective Date = **26 February 1995** (original commencement), consolidated **31 December 2021** (2021 Revised Edition); In-force = confirmed in force as of 2026, last updated 6 March 2026; URL = `https://sso.agc.gov.sg/Act/PA1994`. **Flagged risk:** the "2021 Revised Edition" is wrong — should read "Amended by Act 5 of 2025 on 9th March 2025."

---

## 16. Scale of the Manual Effort (why this matters)

ESCAP data collection today: >10 researchers per update; each country takes **1–4 weeks** for an initial update depending on complexity; **>2,600 regulations** identified across the region. A working Zone 1 + Zone 2 engine compresses Step 1 of this pipeline.

---

## 17. Annex Operational References (Guide Annexes I–IV)

- **Annex I — WITS (indicators 1.1/1.2):** WITS → Tariff & Trade Analysis; source **TRAINS**; importers = economy or all-ESCAP group ("Include economy/country group breakdown"); nomenclature **"HS – Combined"**; tariff **"Include effectively applied rates"**; **latest available year**; add column **"Nbr of Free Lines"**; download Excel (cap 1,048,576 rows); wait for status "completed" before saving.
- **Annex II — V-Dem (indicator 9.2):** V-Dem → Government → **"6.2.4 Government Internet shutdown in practice"** → select economy → "original scale", show confidence rating + mouseover, latest year; use **only the first-line number** under the economy-name column, **rounded to nearest whole number**; downloadable as CSV. (V-Dem Codebook V.15, March 2025; scale inverted vs RDTII.)
- **Annex III — ITA product universe:** Attachment A items 001–191 (HS 2007 subheadings + "ex" partial-coverage marker); Attachment B items 192–201 (MCOs, LED backlight modules, ink cartridges, **item 196** "printed matter which grants the right to access/install/reproduce or otherwise use software/data/Internet content/services" = the digital-goods/content classification anchor); ITA III = HS 2017 grid (ITIF Appendix D). "ex" = subheading only partially covered.
- **Annex IV — DTRS:** Policy Similarity = 1 − Policy Distance (distance = |RDTII_i − RDTII_j| for a policy); `DTRS_{i,j} = 1 − Σ_P [ Σ_{p∈P} |RDTII_i^p − RDTII_j^p| · weight_p^P ] · weight_P`, P ∈ [1,12]; same two-level weighting as RDTII. **Provenance:** based on **Nordås 2016** ("regulatory heterogeneity as a trade barrier"). **Worked intuition:** if two countries have **identical rules** for a policy, policy distance = 0 and similarity = 1 (perfect similarity); large differences push similarity toward 0.

---

## 18. Key Engineering Implications (consolidated build checklist)

1. **Crawl, don't ingest:** autonomous portal navigation (anti-bot, JS rendering, non-standard portals) — pre-downloaded-only = zero on crawling.
2. **Handle PDF AND HTML** (HTML is harder, a differentiator); OCR scanned PDFs with CER <0.05, structure preserved.
3. **Map at indicator level** (`6.2`, not "Pillar 6"); capture sub-features; never invent indicators/laws.
4. **Store the three scoring axes** as structured attributes: data type (personal/non-personal), coverage (horizontal/sectoral + sector), number of economies.
5. **Avoid double-counting / route correctly:** local storage (6.2) vs local processing (6.1) vs infrastructure (6.3) vs retention duration (7.3); telecom FDI → P5, e-commerce FDI → P12, general FDI/commercial presence → P3, procurement LCR → P2.
6. **Exclude government-data-only** from scoring in 6.1–6.4 and 7.3 (but still surface, with a scored/not-scored flag).
7. **Multiplicity:** allow multiple Act/Law numbers and URLs; emit multiple rows for cross-cutting provisions.
8. **Implement exact per-indicator rubrics**, including inverted ones (P4 enforcement full-mechanism = 0; treaty membership = 0 when a member; UNCITRAL ladder 0/0.5/1; P9 shutdown V-Dem remap; de minimis US$200 with IMF FX; customs-duty mechanism-vs-practice). Encode the **5 encryption-deviation detection rules (11.4)** and the **6 online-payment measure types (12.4)** as explicit checks.
9. **Verbatim, pinpoint citations** + Address (Article/Section/Clause/Schedule/HS heading) + Location Ref (page or URL anchor).
10. **Primary-vs-secondary doctrine** drives Known/Unknown + confidence; secondary databases are discovery seeds only.
11. **Flag-for-review pattern-matching** on undefined terms, ambiguous scope, mixed legalization, thresholds, excluded content, superseded instruments.
12. **Track effective dates/amendments**; exclude lapsed rules; interpret foreign-calendar dates.
13. **Modular config-swappable backend** + open-source fallback + pinned versions + one-command README.
14. **Serve both judges:** CSV (Policy, Excel) + JSON (Technical, terminal) + a UI; re-runnable on hold-out economies.
15. **Maximize valid NEW evidence** beyond the sample kit — the top accuracy differentiator.

---

### Contacts (from decks)
- juntong.hou@un.org ; nikita.shahu@un.org
- Hackathon: escap-digitaltrade-hackathon@un.org
- RDTII project: https://www.unescap.org/projects/rcdtra
- RDTII Guide 2.1: https://www.unescap.org/kp/2025/regional-digital-trade-integration-index-rdtii-21-guide

*(Note: the RDTII 2.1 Guide does not, in the covered ranges, supply individual verbatim names/definitions for every Pillar-6/7 indicator beyond what is enumerated above; the deck states full indicator definitions live in `ESCAP-2025-RDTII-2.1-guide.pdf`. Any value left blank in the source tables here is marked or omitted as **(not specified in provided docs)**.)*
