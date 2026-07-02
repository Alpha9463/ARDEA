# ARDEA UI — Vision-Agent Test Plan

A test script for an AI agent that can **see** the rendered website (take
screenshots, read the pixels) and **drive** it (click, type, scroll). Every
element below is referenced by its **on-screen text / role** so it can be located
visually. Each test states the **action**, what to **look at**, and the exact
**pass criteria** (visual + data). Report each as PASS / FAIL / BLOCKED with a
screenshot and a one-line note.

---

## 0. Setup & preconditions

- **Open** `http://localhost:5173`
- The app is a single page titled **ARDEA** (top-left wordmark). If the page is
  blank or shows a connection error, STOP and report BLOCKED — the dev server or
  backend isn't up.
- Top-right shows a **theme toggle** and an **offline/live badge** (should read
  offline by default).
- Default state: economy **SG** chip highlighted, **Pillar 6** selected, a big
  **Run analysis** button, and a "How it works" panel with KPI tiles reading
  **—** (em-dash) before any run.

**Reference — exact on-screen labels you will match against:**
- Economy chips (row): `SG  AU  MY  TH  IN  ID  CN  LA  MN  RU`
- Mode buttons: **Discover a country** · **Paste a clause**
- Pillar dropdown: *Pillar 6: Cross-border data* · *Pillar 7: Domestic data protection*
- Run button: **Run analysis** (→ **Running…** while busy)
- Result tabs: **Pipeline** · **Provisions** *(n)* · **Sources** *(n)* · **RDTII Score**
- Pipeline stage names: **Discover → Extract → Map → Verify → Export**
- KPI tiles: **provisions**, **NEW evidence** (sub "beyond the sample kit"),
  **sources**, **quarantined**, **gold recall** (sub "%"), **RDTII P6/P7** (sub
  "0 open · 1 restrictive")
- Provisions table columns: **Indicator · Coverage · Article · Tag · Verbatim
  snippet · Conf. · Rel. · Score · Audit**
- Download buttons: **↓ CSV** · **↓ CSV (extended)** · **↓ JSON**
- Score table columns: **Indicator · Score · Weight · Coverage · Evidence · Why**

> Note: the default **Engine** is the deterministic offline **stub**, so the
> numeric values below are reproducible. Do not switch Engine to "live" unless a
> test says so.

---

## 1. First run — TH · Pillar 6 (the streaming happy path)

**This is the primary demo. Watch it render live, not just the end state.**

**Action:** Click the **TH** chip → confirm Pillar dropdown is **Pillar 6** →
click **Run analysis**.

**Look at (during the run):**
1. The button changes to **Running…** and is disabled.
2. The view is on the **Pipeline** tab; stages light up **in sequence**
   (Discover → Extract → Map → Verify → Export) — NOT all at once. Watch for a
   progressing animation / the newest step scrolling into view.
3. **Source cards stream in one by one**, each with a status pill:
   **Authoritative** (positive color) or **Quarantined** (warning color).
   Authoritative ones also carry a **binding** or **guidance** pill.
4. Mapping cards appear with small chips (coverage, `relevance 0.xx`), and a
   green **✓ verbatim verified in source** chip on at least some.

**Look at (end state) — the view auto-switches to Provisions:**
- **PASS criteria (visual):** the Provisions tab is now active and shows a table
  with **6 rows**. KPI tiles are now populated (no em-dashes).
- **PASS criteria (data) — the table must contain:**

  | Indicator | Tag | Article | Score | Verbatim snippet | Conf. |
  |---|---|---|---|---|---|
  | P6-I4 | **NEW** | Section 28 | 1.0 | starts "In the case where the Data Controller sends…" | ~0.67 |
  | P6-I4 | **NEW** | Section 29 | 1.0 | starts "A Data Controller or Data Processor may transfer…" | ~0.67 |
  | P6-I1 | KNOWN | *(empty)* | 0.0 | *(empty)* | *(—)* |
  | P6-I2 | KNOWN | *(empty)* | 0.0 | *(empty)* | *(—)* |
  | P6-I3 | KNOWN | *(empty)* | 0.0 | *(empty)* | *(—)* |
  | P6-I5 | KNOWN | Article 12.15 | 1.0 | starts "A Party shall not prevent cross-border transfer…" | *(—)* |

- **KPI tiles:** `provisions = 6`, `NEW evidence = 2`, `quarantined` a small
  number (0–2), `gold recall = 1/4` with sub **25%**, `RDTII P6 = 0.20`.

**FAIL flags:** all stages appear at once with no animation; source pills all
missing/one color; table row count ≠ 6; NEW rows have empty Article; recall shows
100% (should be 25%); any tile still shows em-dash after completion.

---

## 2. Audit deep-link — HTML source viewer (REGRESSION: was blank)

**This feature shipped broken and was just fixed. Verify it renders.**

**Action:** On the TH·P6 Provisions table, find the **P6-I4 / Section 28** row →
click its **verify ↗** link in the Audit column (or expand the row and click the
location link).

**Look at:**
- A drawer/panel opens on the side titled **Audit** with the quoted clause shown
  as a blockquote, and a line "…jumped to the cited clause and highlighted it".
- **PASS (visual):** the document pane below is **NOT blank** — it renders the
  actual statute text (a heading like "Personal Data Protection Act B.E. 2562"
  and paragraphs), and **Section 28's text is visibly highlighted** (yellow mark)
  and/or scrolled into view with a focus outline.
- **FAIL:** the pane is empty/white with no text (this was the bug). If the header
  claims it highlighted but you see no document, that is a FAIL.

**Also test the PDF audit path (different component):**

**Action:** Run **SG · Pillar 6**. In its Provisions table, find a row whose
source is the **scanned** Transfer Regulations (its detail shows an OCR / CER
badge) → click **verify ↗**.
- **PASS:** a **side-by-side** viewer opens — the scanned page image on one side,
  the OCR'd text on the other, with the citation highlighted. Both panes have
  content.

---

## 3. Non-RCEP economy — P6-I5 row present (REGRESSION: was missing)

**Action:** Click the **IN** chip → **Pillar 6** → **Run analysis**. When it
finishes, look at both the **Provisions** table and the **RDTII Score** tab.

**Look at:**
- **PASS (data):** the Provisions table contains a **P6-I5** row (score **1.0**,
  Tag **KNOWN**, empty Article/snippet, Law Name blank — a "no binding agreement
  on record" absence). It must be there even though India has **no treaty**.
- Cross-check the **RDTII Score** tab: P6-I5 appears there too, scored **1.0**,
  with a "Why" rationale mentioning *no binding … agreement on record*.
- **PASS (consistency):** every indicator shown on the Score tab (P6-I1…P6-I5)
  has a corresponding row in the Provisions table — no indicator is scored but
  missing from the table.
- **FAIL:** Score tab lists P6-I5 but the Provisions table stops at P6-I4.

**Repeat for MN · Pillar 6** (also non-RCEP): same expectation — a P6-I5 row
present. Confirm the layout doesn't break with **zero mined rows** (all absence).

**Contrast check (TH·P6 from Test 1):** TH *is* RCEP, so its P6-I5 row cites a
real treaty (Law Name **Regional Comprehensive Economic Partnership**, Article
12.15). Confirm the two look different: TH has a treaty name + snippet, IN/MN have
an empty "no agreement" row.

---

## 4. Mid-stream country-switch — race condition (REGRESSION: was cross-contaminating)

**This needs precise timing. Do it deliberately.**

**Action:**
1. Click **AU** → **Run analysis**.
2. **Immediately** (while sources are still streaming on the Pipeline tab, before
   it auto-switches to Provisions) click the **MY** chip → **Run analysis** again.

**Look at (after everything settles):**
- **PASS:** the final display is **entirely MY** — the economy field shows MY, and
  every Provisions row / Law Name is Malaysian (e.g. "Personal Data Protection Act
  2010", Section 129/130). No Australian content ("Privacy Act 1988", APP 8, s16C)
  appears anywhere.
- **FAIL (the old bug):** economy shows MY but Provisions rows or law names are
  still from the AU run — mixed/stale content.

**Also:** while the second run is in flight, the first run's sources should stop
appearing (the old stream was aborted). No duplicate/interleaved source cards.

---

## 5. CSV / JSON downloads (browser-only behavior)

**Action:** After a **TH·P6** run, on the Provisions tab click **↓ CSV**, then
**↓ CSV (extended)**, then **↓ JSON**.

**Look at (in the browser download tray + by opening the files):**
- Filenames exactly: **`TH_P6.csv`**, **`TH_P6_extended.csv`**, **`TH_P6.json`**.
- Open `TH_P6.csv`: **13 columns** starting `Economy, Law Name, Law Number / Ref,
  Last Amended, Indicator ID, …`; **6 data rows**; no Flag/Needs-Verification
  columns.
- Open `TH_P6_extended.csv`: **20 columns**, ending `…, RDTII Score, Flag for
  Review, Needs Verification, Notes`; Flag/NV values are **Yes/No** (not
  true/false).
- The verbatim snippets contain commas and em-dashes but are **properly quoted**
  (each row still parses to the right number of columns — no spillover).
- `TH_P6.json` is valid JSON with a `rows` array of length 6 and a `pillar_score`.

---

## 6. Row detail panel & absence-row honesty

**Action:** On TH·P6, click the **P6-I4 / Section 28** row body (not the audit
link) to expand its detail.

**Look at — the detail should show these labelled fields:**
- **Flag for review:** No · **Needs verification:** **Yes — below auto-accept
  confidence** (because conf 0.67 < 0.75). A **NEW evidence** badge.
- **RDTII score:** 1.00, plus semantic/keyword scores, a mapping rationale, and
  collapsible **▸ model input / output** and raw-context sections.

**Now expand a P6-I1 absence row (empty Article):**
- **PASS:** detail shows **Needs verification: Yes**, an **empty** verbatim
  snippet (no fabricated quote), and a rationale explaining the absence citing the
  general framework law. This "honest absence" is a deliberate feature, not a bug.

---

## 7. Paste-a-clause mode

**Action:** Click **Paste a clause**. In the text box paste:
> An organisation must not transfer any personal data to a country outside Singapore unless the recipient provides a comparable standard of protection.

Set Economy **SG**, Pillar **6**, click **Run analysis** (button may read
"Map clause").

**Look at:**
- **PASS:** it skips discovery and maps the pasted text directly; a Provisions row
  appears whose **verbatim snippet is a substring of what you pasted** (mapped to
  P6-I1 and/or P6-I4 given "must not transfer" + "comparable standard").
- The Sources tab is empty/minimal (no crawl happened).

**Empty-input guard:**
**Action:** Clear the text box completely → **Run analysis**.
- **PASS:** a friendly inline error appears — *"Paste a legal clause to map, or
  switch to 'Discover a country'."* — and the app does **not** crash or spin.

**Stale-banner check (REGRESSION):**
**Action:** With that error showing, click **Discover a country**.
- **PASS:** the error banner **disappears** immediately on switching modes.

---

## 8. Tabs, empty states & the Score breakdown

**Action:** After a TH·P6 run, click through **Pipeline**, **Sources**, **RDTII
Score**.

**Look at:**
- **Sources tab:** a list of every discovered URL with Authoritative/Quarantined
  pills; quarantined ones show a reason. Count in the tab label matches the list.
- **RDTII Score tab:** a table (Indicator · Score · Weight · Coverage · Evidence ·
  Why) with a headline **"RDTII Pillar 6 score 0.20"**. Score chips are
  **color-coded** by value (0.0 / 0.5 / 1.0 visually distinct). P6-I4 = 1.0,
  P6-I5 = 1.0, others 0.0.
- **Before any run** (reload the page): each tab's body shows a muted empty note
  ("The provisions table appears once the run completes." etc.), not a blank or a
  crash.

---

## 9. Visual polish — theme, layout, responsiveness (eyes-only)

These have **no automated coverage** — they need a viewer's judgment.

1. **Dark / light theme:** click the theme toggle (top-right). Both themes should
   be fully legible — check the Score chips, status pills, table borders, and the
   audit highlight (yellow mark) all have adequate contrast in **both** themes. No
   invisible white-on-white or black-on-black text.
2. **Narrow / mobile width:** resize the window to ~600px wide (or emulate a
   phone). The Provisions table and Score table should remain usable — horizontal
   scroll is acceptable, but content must not overlap, clip KPI tiles, or push the
   Run button off-screen.
3. **Long content:** the verbatim snippets and rationales are long — confirm they
   wrap/truncate gracefully in table cells and don't blow out the column widths.
4. **Animation:** the bird/heron badge and stage stepper animate during a run —
   confirm they animate and then settle (no flicker loop, no stuck spinner after
   completion).

---

## 10. Resilience / abuse (most likely to surface new bugs)

1. **Double-click Run:** click **Run analysis** twice fast. → No duplicated rows
   or double streams; button disables after the first click.
2. **Re-run the same economy twice** (e.g. MY·P6 → MY·P6). → Identical results;
   Provisions row count does **not** grow on the second run (no accumulation).
3. **Every economy smoke:** quickly run each chip (SG AU MY TH IN ID CN LA MN RU)
   on Pillar 6, then a couple on Pillar 7. → None throw a visible error or render a
   broken/empty table. Non-fixture economies (CN/LA/MN/RU) should still show
   absence rows + a P6-I5 row, never a blank screen.
4. **Switch pillar mid-view:** after a P6 run, change to Pillar 7 and run. → Table
   and score refresh entirely to Pillar 7 indicators (P7-I1…P7-I5); no P6 rows
   linger.

---

## Reporting template

For each test, return:

```
Test N — <name>
Result: PASS | FAIL | BLOCKED
Screenshot: <attach>
Notes: <one line — what you saw vs. expected; for FAIL, the exact deviation>
```

**Priority order if time-limited** (these are the highest-value, least-covered):
**Test 2** (HTML audit renders), **Test 3** (P6-I5 row), **Test 4** (run race),
**Test 9** (theme/responsive), **Test 10** (abuse). Tests 1/5/6/7/8 confirm the
core flow and are lower-risk but still worth a pass.

**Known non-issues — do NOT report these as bugs:**
- Coverage column often reads **unknown** offline (the stub doesn't classify
  horizontal/sectoral scope; the live Gemini engine does).
- TH §28 confidence is **0.67** on the stub (a live-Gemini run shows ~0.87).
- No distinct dwell on the **Map** stage — the stub maps instantly.
- The pasted-SG clause may map to **P6-I1 only** if its wording lacks a P6-I4
  keyword; that's correct, not a miss.
