# DL-08 Screen-Recording Guide — scanned PDF → citation

The Round 1 deliverables require a **screen-recording walkthrough (≤ 10 minutes)** of
the engine "processing a scanned/image PDF → correct citations" (`docs/rdtii-workflow.md`
§14.7 item 4). It is also the only place the **OCR-on-scanned-PDFs 10-point test** is
demonstrated. This guide unblocks and scripts it.

Everything is ready **except two system binaries** — the scanned fixtures, the OCR
adapter, and the character-error-rate ground truth are all in place. The two installers
need administrator elevation, so **you** must run them (an agent can't accept the UAC
prompt).

---

## 1. Install the two OCR binaries (you run these — accept the UAC prompt)

```powershell
# Tesseract 5 (OCR engine). winget id verified present on this machine.
winget install --id tesseract-ocr.tesseract --accept-package-agreements --accept-source-agreements

# Poppler (pdf2image needs it to rasterise PDF pages). Either:
choco install poppler          # choco is installed on this machine (needs admin)
#   — or download the portable zip and add its \bin to PATH:
#     https://github.com/oschwartz10612/poppler-windows/releases
```

**Both binaries must be on `PATH`** (the pipeline calls `pytesseract` / `pdf2image` with
no explicit path). The Tesseract installer offers an "add to PATH" checkbox — tick it.
After installing, open a **new** terminal and confirm:

```powershell
tesseract --version      # -> tesseract 5.x
pdftoppm -h              # -> poppler usage (proves poppler is on PATH)
```

The Python libraries (`pytesseract`, `pdf2image`, `Pillow`) are already installed in the
verification venv.

---

## 2. Verify the scanned path runs (before you hit record)

The pipeline bundles an **image-only scanned twin** of the SG PDPA Transfer Regulations
(`data/fixtures/sg_pdpa_transfer_scanned.pdf`) and serves it for the `scanned_demo` URL,
so a normal run exercises OCR end-to-end. With the binaries installed:

```bash
# offline, no keys — the scanned Transfer Regs go through Tesseract
ARDEA_OCR=tesseract python run.py --country SG --pillar 6
```

Then confirm the OCR path actually fired (the previously-skipped tests now run):

```bash
pytest tests/integration/test_slice_sg_ocr.py tests/integration/test_scanned_demo_all_countries.py -q
```

The JSON output carries a **measured character-error-rate** per scanned document
(`ocr_quality_cer`) — worth showing on camera, since the rubric asks for "error < 5%".

---

## 3. Shot list (target ~6–8 min, hard cap 10)

Keep it to the engine doing the work — the rubric says the video is about the engine
processing a scan, not slides.

| # | Beat | Command / action | Why it scores |
|---|---|---|---|
| 1 | **One command, zero setup** | `python run.py --country SG --pillar 6` | Establishes the "country in → citations out" loop, offline, no keys |
| 2 | **The scan → OCR → citation** | Open `data/fixtures/sg_pdpa_transfer_scanned.pdf` (show it's an image, no text layer), then run with `ARDEA_OCR=tesseract`; open the output CSV/JSON and show the Transfer-Regs row with its verbatim snippet + `ocr_quality_cer` | **The core DL-08 requirement.** A scanned gazette → a correct, cited provision |
| 3 | **The anti-hallucination catch** (the money shot) | In a REPL, the OCR-distortion beat from `docs/demo-script.md`: `verify_excerpt("shall transfer …", src).ok` → **False** vs `verify_excerpt("shall not transfer …", src).ok` → **True** | Shows the deterministic verbatim gate catching the exact `"shall not transfer"→"shall transfer"` OCR inversion — your central claim, on tape |
| 4 | **Audit trail** (optional, strong) | `make api && make ui`, open the audit UI, click the OCR'd row → PDF.js highlights the cited words in the scan | Demonstrates the 15-pt Audit-Trail test: a reviewer clicks and sees the source |
| 5 | **Modularity** (optional, 15-pt bonus) | `ARDEA_LLM=ollama python run.py …` — same pipeline, different model id in the output; or `ARDEA_OCR=paddle` | The rubric actively tests swapping the LLM/OCR by config |

Beats 1–3 satisfy the requirement; 4–5 are bonus points if you have time inside 10 min.

---

## 4. If you'd rather not install locally

The offline OCR-distortion REPL (beat 3) needs **no** Tesseract — it runs on any machine
and is the reproducible proof of the citation-gate catch. But beat 2 (a real scan through
real OCR) is the specific thing DL-08 asks for, so the binaries are worth the five-minute
install.
