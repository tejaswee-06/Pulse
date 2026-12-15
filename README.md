# ⚡ PULSE

## Turning Every Merchant's Smartphone into an Offline, Guardrailed Growth & Promo Copilot

<p align="center">
  <b>iQOO BUILDERS CUP — INDIA EDITION</b>
  <br/>
  <b>Track: FinTech and Commerce • Built for Flagship Mobile Hardware (iQOO 16)</b>
  <br/><br/>
  <sub>On-Device AI • Deterministic Margin Guardrails • Multimodal Retail Intelligence • Offline-First Architecture</sub>
  <br/><br/>
  <a href="https://pulse-one-pied-40.vercel.app/"><b>🌐 Live Prototype: pulse-one-pied-40.vercel.app</b></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Mobile--First-iQOO%2016%20Ready-FF6F00?style=for-the-badge&logo=android&logoColor=white" alt="Mobile First"/>
  <img src="https://img.shields.io/badge/On--Device%20AI-Quantised%20SLM-111111?style=for-the-badge" alt="On-Device AI"/>
  <img src="https://img.shields.io/badge/Next.js-15-000000?style=for-the-badge&logo=next.js&logoColor=white" alt="Next.js"/>
  <img src="https://img.shields.io/badge/TypeScript-5-3178C6?style=for-the-badge&logo=typescript&logoColor=white" alt="TypeScript"/>
  <img src="https://img.shields.io/badge/Python-FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white" alt="FastAPI"/>
  <img src="https://img.shields.io/badge/Vision-OCR%20%26%20Voice-6A1B9A?style=for-the-badge" alt="Vision and Voice"/>
  <img src="https://img.shields.io/badge/Engine-Deterministic%20Guardrails-2E7D32?style=for-the-badge" alt="Deterministic Engine"/>
</p>

---

# 🏆 Competition

## iQOO BUILDERS CUP — INDIA EDITION

**Event:** iQOO Builders Cup (Grand Finale: Bengaluru)

**Track:** FinTech and Commerce

**Target Hardware:** Flagship Mobile NPU/GPU Architecture (iQOO 16)

**Live Demo:** [https://pulse-one-pied-40.vercel.app/](https://pulse-one-pied-40.vercel.app/)

**Team:** TWOPOINTERS

### Team Members

- **Tejaswee Rajput** — Team Lead
- **Rahul Sharma** — Team Member
- **Sohana Pilli** — Team Member

---

# 🚨 The Problem

Over **60 million Indian local merchants**—neighbourhood cafes, sweet shops, bakeries, pharmacies, and kiranas—run daily promotions and discounts purely on guesswork.

When a shop faces slow afternoon hours or festive competition:

- Owners panic-launch flat discounts (e.g., *"25% OFF on Iced Lattes"*) without knowing unit margins.
- Discounts cannibalize regular full-price customers instead of bringing net-new footfall.
- Sales data is fragmented across paper bills, handwritten registers, and real-time UPI alerts.
- Busy counter owners do not have laptops or time to interpret complex BI dashboards.
- Patchy in-store Wi-Fi disrupts cloud-heavy analytics tools during peak rush hours.
- Merchants hesitate to upload sensitive daily revenue ledgers to external cloud servers.
- Unconstrained LLMs can fabricate financial math, creating dangerous pricing errors.

The fundamental question is:

> **How do we give every Indian counter merchant real-time, margin-safe growth intelligence on their smartphone—without dashboards, cloud dependency, or AI math errors?**

---

# 💡 Our Solution

**Pulse** is a mobile-first, offline-capable AI growth and promotion copilot designed around one core principle:

> **Deterministic code protects every rupee. On-device AI turns those numbers into 5-second counter advice.**

Pulse combines:

- 📱 Phone-native counter copilot
- 📸 Camera OCR for paper bills & invoices
- 🔔 Real-time UPI payment velocity listener
- 🎙️ Hands-free Hindi, Hinglish & English voice mode
- 🧠 On-device quantised Small Language Model (SLM)
- ⚖️ Deterministic margin & discount guardrail engine
- 🧪 Controlled A/B slow-hour offer experiments
- 📊 Counterfactual profit & lift measurement
- 🔒 Local-first SQLite vault (on-device data residency)
- ⚡ Offline resilience with low-latency local inference
- 🔎 Auditable deterministic calculation ledger

The system is deliberately split into two cooperating layers:

```text
                       PULSE
                         │
           ┌─────────────┴─────────────┐
           │                           │
           ▼                           ▼
   COUNTER COPILOT             DETERMINISTIC CORE
  (On-Device AI + UX)         (Math, Policy & Audit)
```

---

# 🎯 Core Principle

Pulse does not let an LLM invent financial figures or approve unverified discounts.

Instead:

```text
CAPTURE
   ↓
COMPUTE
   ↓
VALIDATE
   ↓
NARRATE
   ↓
TRIGGER
   ↓
EXPERIMENT
   ↓
MEASURE
   ↓
VERIFY
```

The **on-device perception layer** captures bills, voice, and UPI pings.

The **deterministic engine** computes metrics, enforces margin floors, and governs experiments.

The **quantised local LLM** acts strictly as an advisory narrator in the merchant's preferred language.

---

# 📱 Merchant Experience

Pulse behaves like a conversational pocket partner rather than exposing spreadsheets or complex analytics to busy shop owners.

## Merchant Journey

```text
OPEN PULSE ON PHONE
         ↓
SNAP PAPER BILL / INVOICE
         ↓
AUTO-INGEST UPI ALERTS
         ↓
DETECT SLOW-HOUR DIP
         ↓
DETERMINISTIC OFFER SIZING
         ↓
MARGIN GUARDRAIL CHECK
         ↓
ON-DEVICE HINGLISH NARRATION
         ↓
1-TAP OFFER LAUNCH
         ↓
TRACK REAL-TIME REDEMPTIONS
         ↓
VERIFY NET PROFIT LIFT
```

### Counter Copilot Capabilities

- 1-tap paper bill and supplier invoice scanning
- Live hourly UPI transaction velocity tracking
- Automated slow-window detection (e.g., 3:00 PM – 5:00 PM)
- Margin-protected combo and offer recommendations
- Conversational Hindi, Hinglish, and English voice Q&A
- Evening spoken profit-and-loss summary
- Offline operation during shop Wi-Fi drops

Supported merchant verticals include:

- Neighbourhood Cafes & QSRs
- Sweet Shops & Bakeries
- Kirana & General Stores
- Pharmacies & Wellness Counters
- Local Apparel & Lifestyle Retail
- Salons & Service Counters

---

# 📸 Multimodal Phone-Native Capture

Pulse turns standard smartphone hardware into a complete retail telemetry pipeline without extra POS hardware:

```text
┌───────────────────┐   ┌───────────────────┐   ┌───────────────────┐
│   PHONE CAMERA    │   │ UPI NOTIFICATIONS │   │  MICROPHONE / TTS │
│  Paper Bill OCR   │   │  Velocity Pings   │   │  Hinglish Voice   │
└─────────┬─────────┘   └─────────┬─────────┘   └─────────┬─────────┘
          │                       │                       │
          └───────────────────────┼───────────────────────┘
                                  ▼
                    LOCAL STRUCTURED LEDGER
```

- **Camera Vision & OCR:** Captures handwritten bills, thermal receipts, and supplier rate cards to extract item SKUs, unit costs, and timestamps locally.
- **UPI Notification Listener:** Parses incoming payment alerts (with explicit user consent) to build live hourly footfall and ticket-size curves.
- **Voice-First Counter Mode:** Lets owners ask *"Aaj sham ko kaunsa offer chalau?"* hands-free while serving customers.

---

# 🧠 On-Device Intelligence Layer

Pulse runs a quantised Small Language Model (1B–3B parameter class, 4-bit quantised) directly on flagship mobile silicon (such as the **iQOO 16** NPU/GPU) alongside lightweight on-device OCR and speech models.

The intelligence layer produces:

- Natural-language Hinglish/Hindi/English offer pitches
- Spoken evening revenue & margin summaries
- Conversational answers grounded strictly in local ledger facts
- Promo copy ready to share on WhatsApp or Instagram Stories

The intelligence layer is **strictly advisory**. It cannot alter prices, bypass margin floors, or fabricate KPIs.

```text
VERIFIED LEDGER METRICS
          │
          ▼
  GROUNDED CONTEXT PACK
          │
          ▼
 ON-DEVICE QUANTISED LLM
          │
          ▼
5-SECOND HINGLISH ADVICE
```

---

# 🛡️ Deterministic Policy & Margin Guardrails

AI must not gamble with a small merchant's working capital.

Pulse separates intelligence from enforcement:

```text
                 DETERMINISTIC ENGINE
                          │
            ┌─────────────┴─────────────┐
            │                           │
      Unit COGS & Margin         Hourly Velocity
            │                           │
            └─────────────┬─────────────┘
                          ▼
                  GUARDRAIL ENGINE
                          │
        ┌─────────────────┼─────────────────┐
        ↓                 ↓                 ↓
    APPROVED           CAPPED            BLOCKED
  (Safe Combo)     (Adjusted % Off)   (Margin Loss)
        │                 │                 │
        └─────────────────┼─────────────────┘
                          ▼
               ON-DEVICE LLM NARRATOR
```

This ensures every suggested promotion—such as switching from a margin-losing *25% flat discount* to a high-margin *₹299 Coffee + Croissant combo*—is mathematically vetted before the merchant ever sees it.

---

# 🧪 Controlled Offer Experiment Lab

Instead of blind discounting, Pulse structures promotions as short, measurable micro-experiments:

- **Time-Window Isolation:** Targets specific slow windows (e.g., Tuesday–Thursday, 3:00 PM – 5:00 PM).
- **Combo vs. Flat Discount Testing:** Compares bundled high-margin items against percentage price cuts.
- **Minimum Basket Guardrails:** Enforces minimum order value thresholds to protect gross margin per transaction.
- **Auto-Stop Protection:** Halts an active promo immediately if redemption volume threatens unit margin targets.

```text
SLOW WINDOW DETECTED
         │
         ▼
GENERATE SAFE HYPOTHESIS
         │
         ▼
RUN MICRO-EXPERIMENT
         │
         ▼
MEASURE CONVERSION & MARGIN
```

---

# ⚖️ Counterfactual Margin & Lift Measurement

Pulse does not stop at showing gross revenue spikes—it measures **net profit impact**.

Two baselines are compared:

```text
BASELINE (WORLD A)
Historical Slow-Hour Traffic
            │
            ▼
Baseline Margin & Ticket Size


INTERVENTION (WORLD B)
Pulse-Guided Targeted Combo
            │
            ▼
Actual Margin & Incremental Orders
```

The comparison tracks:

- Incremental footfall lift
- Average order value (AOV) change
- Gross margin preserved (%)
- Discount cannibalization rate
- Net rupee profit delta

---

# 🔎 Deterministic Audit & Verification

Every metric and recommendation generated by Pulse is backed by an auditable deterministic trace:

```text
RAW RECEIPT / UPI EVENT
          │
          ▼
DETERMINISTIC RULE ENGINE
          │
          ▼
STRUCTURED EVIDENCE PAYLOAD
          │
          ▼
HASHED AUDIT RECORD + LLM NARRATION
```

Merchants and evaluators can inspect the exact input numbers behind any AI statement, preventing fabricated financial claims.

---

# 🖥️ Owner & Operations Control Views

Pulse keeps the counter interface simple while providing full drill-down visibility when needed:

## Application Navigation

```text
COUNTER COPILOT (PRIMARY)
   ├── Voice & Quick Advice
   ├── 1-Tap Bill Scanner
   └── Active Promo Card
   │
VELOCITY & SALES
   ├── Hourly UPI Curve
   └── Peak vs. Slow Windows
   │
EXPERIMENT LAB
   ├── Active Micro-Promos
   ├── Combo Builder
   └── Margin Simulator
   │
GUARDRAILS & AUDIT
   ├── Unit Cost & Margin Rules
   ├── Blocked Loss-Making Offers
   └── Deterministic Calculation Log
```

---

# 📊 Merchant Overview Metrics

The operational summary surfaces clear, jargon-free numbers:

- Today's Gross Sales (₹)
- Net Protected Margin (%)
- Hourly Transaction Velocity
- Active Slow-Hour Alert Status
- Running Promo Conversion Rate
- Incremental Profit Saved (₹)
- Offline Sync & Local Model Status

---

# 🏗️ Overall System Architecture

```mermaid
flowchart TB
    M["👤 Local Merchant"] --> UI["📱 Pulse Mobile-First Copilot"]

    UI --> CAM["📸 Camera Bill OCR"]
    UI --> UPI["🔔 UPI Alert Listener"]
    UI --> MIC["🎙️ Voice Counter Interface"]

    CAM --> ING["⚡ Local Ingestion & Parser"]
    UPI --> ING
    MIC --> STT["🗣️ On-Device Speech-to-Text"]

    ING --> DB["🗄️ Local SQLite / Encrypted State"]
    STT --> DET["⚖️ Deterministic Metrics & Guardrail Engine"]
    DB --> DET

    DET --> EXP["🧪 Micro-Experiment & Margin Calculator"]
    EXP --> PROOF["🔎 Structured Evidence Payload"]

    PROOF --> SLM["🧠 On-Device Quantised LLM (1B–3B)"]
    SLM --> TTS["🔊 Hinglish / Hindi / English Voice & Card Output"]
    TTS --> UI

    DB -.->|"Optional Encrypted Backup"| SYNC["☁️ Cloud Sync Layer"]
```

---

# 🔄 End-to-End Pulse Execution Flow

```mermaid
sequenceDiagram
    participant M as Merchant
    participant Phone as Phone Hardware (Cam/UPI/Mic)
    participant DB as Local SQLite Store
    participant Det as Deterministic Engine
    participant Guard as Margin Guardrail
    participant LLM as On-Device Quantised LLM

    M->>Phone: Snaps Paper Bill & Receives UPI Pings
    Phone->>DB: Store Structured Items & Timestamps
    DB->>Det: Compute Hourly Velocity & Unit Margins
    Det->>Det: Detect 3:00 PM Slow-Hour Dip
    Det->>Guard: Evaluate Candidate Offers (25% Off vs ₹299 Combo)
    Guard-->>Det: Reject 25% Off (Margin Breach) / Approve ₹299 Combo
    Det->>LLM: Pass Verified Evidence JSON
    LLM-->>M: Speak Hinglish Advice ("3–5 PM slow hai, ₹299 combo chalao")
    M->>Phone: 1-Tap Activate Experiment
    Phone->>DB: Track Redemptions & Net Profit Lift
```

---

# 🧪 Counterfactual Margin Evaluation Flow

```mermaid
flowchart LR
    A["Historical Slow-Hour Baseline"] --> B["Baseline Margin & Revenue"]

    X["Pulse Slow-Hour Alert"] --> Y["Margin-Capped Combo Offer"]
    Y --> Z["Live Redemption Tracking"]
    Z --> D["Deterministic Profit Calculation"]

    B --> F["Counterfactual Comparison"]
    D --> F

    F --> G["Net Profit Lift (₹)"]
    F --> H["Margin Preserved (%)"]
    F --> I["Cannibalization Check"]
    F --> J["Auditable Summary"]
```

---

# 🔐 Privacy, Offline Resilience & Local Configuration

Pulse is architected so merchant financial data stays on the smartphone for core intelligence:

```env
# ---- Pulse Local & Prototype Configuration ----
APP_MODE=offline_first
DETERMINISTIC_ENGINE_STRICT=true
MIN_GROSS_MARGIN_FLOOR_PCT=22.0
MAX_DISCOUNT_CAP_PCT=15.0

# ---- On-Device Inference Profile (iQOO 16 Target) ----
LOCAL_SLM_MODEL=qwen2.5-1.5b-instruct-q4_k_m
LOCAL_SLM_CONTEXT_TOKENS=2048
LOCAL_OCR_ENGINE=mlkit_paddleocr_hybrid
ENABLE_UPI_NOTIFICATION_LISTENER=true
```

> **Privacy Architecture:** Daily sales ledgers, supplier unit costs, and customer UPI velocity stay inside local device storage. Inference runs offline on-device without mandatory cloud round-trips.

---

# 🧱 Project Architecture

```text
pulse/
│
├── app/
│   ├── page.tsx                  # Mobile-first Counter Copilot entry
│   ├── scanner/                  # Camera bill & invoice OCR capture
│   ├── experiments/              # Slow-hour A/B offer & combo lab
│   ├── velocity/                 # Hourly UPI & footfall tracker
│   ├── guardrails/               # Deterministic margin & policy rules
│   └── audit/                    # Calculation logs & verification
│
├── components/
│   ├── copilot/                  # Voice wave, Hinglish advice cards
│   ├── scanner/                  # Receipt preview & SKU extractor
│   ├── charts/                   # Mobile-optimized velocity & margin visuals
│   └── ui/                       # Reusable mobile touch components
│
├── lib/
│   ├── deterministic/            # Margin math, discount caps, A/B stats
│   ├── guardrails/               # Policy enforcement & safety checks
│   ├── narration/                # Grounded prompt builder & SLM adapter
│   ├── ingestion/                # OCR & UPI alert normalization
│   └── storage/                # Local-first persistence & state
│
├── mobile-android/               # iQOO 16 target native wrapper & NPU bridge
│   ├── llama-cpp-jni/            # Quantised 4-bit GGUF inference runner
│   ├── notification-listener/    # Consent-based UPI velocity parser
│   └── camera-ocr/               # On-device receipt recognition pipeline
│
├── public/
├── package.json
└── README.md
```

---

# 🛠️ Technology Stack

## Mobile & Frontend

- Next.js 15 (Progressive Web & Mobile-First UI)
- React & TypeScript
- Tailwind CSS
- Lucide Icons & Recharts
- Android Native Bridge (Kotlin / WebView + Hardware Hooks for iQOO 16)

## On-Device AI & Perception

- Quantised Small Language Models (1.5B–3B GGUF / 4-bit via `llama.cpp` / ExecuTorch)
- On-Device OCR (Google ML Kit / PaddleOCR)
- On-Device Speech-to-Text & Multilingual TTS (Hindi, Hinglish, English)

## Deterministic Core & State

- Deterministic Rule & Margin Guardrail Engine (TypeScript / Python)
- SQLite (Local-First Encrypted Merchant Ledger)
- FastAPI (Optional Sync & Simulation Backend)

## Hardware & Performance Profiling (iQOO 16)

- Android Debug Bridge (`adb`) deployment & profiling
- Quantised model memory & token/sec latency tuning
- Battery & thermal efficiency optimization for continuous counter operation

---

# 🚀 Getting Started

## Prerequisites

- Node.js 18+
- npm or pnpm
- Python 3.11+ (for optional simulation/backend services)
- Android Studio / `adb` (for on-device iQOO Android packaging)

---

## 1. Clone the Repository

```bash
git clone <YOUR_REPOSITORY_URL>
cd pulse
```

---

## 2. Install Dependencies

```bash
npm install
```

---

## 3. Configure Environment Variables

Create a `.env.local` file in the root directory:

```env
APP_MODE=offline_first
DETERMINISTIC_ENGINE_STRICT=true
MIN_GROSS_MARGIN_FLOOR_PCT=22.0
MAX_DISCOUNT_CAP_PCT=15.0
```

---

## 4. Run the Development Server

```bash
npm run dev
```

Open on mobile viewport or local network:

```text
http://localhost:3000
```

Or test the deployed prototype directly on your smartphone:

```text
[https://pulse-one-pied-40.vercel.app/](https://pulse-one-pied-40.vercel.app/)
```

---

# ▶️ Demo Workflow

```text
1. Open Pulse on Smartphone (pulse-one-pied-40.vercel.app)
                  ↓
2. Snap a Paper Bill or Load Sample Cafe / Shop Ledger
                  ↓
3. Ingest Real-Time UPI Payment Alerts
                  ↓
4. Detect Slow Afternoon Window (3:00 PM – 5:00 PM)
                  ↓
5. Test Naive "25% Off" Promo → Blocked by Margin Guardrail
                  ↓
6. Auto-Generate Margin-Safe "₹299 Coffee + Croissant Combo"
                  ↓
7. Listen to 5-Second On-Device Hinglish Voice Recommendation
                  ↓
8. Activate Micro-Experiment in 1 Tap
                  ↓
9. Toggle Airplane / Offline Mode → Verify Low-Latency Local Execution
                  ↓
10. Inspect Counterfactual Profit Lift & Deterministic Audit Log
```

---

# 🏆 What Makes Pulse Different?

Most AI tools for small businesses stop at:

```text
CHATBOT + GENERIC DASHBOARD
```

Pulse is built for the reality of an Indian shop counter:

```text
PHONE SENSORS (CAMERA + UPI + VOICE)
                  ↓
     DETERMINISTIC MARGIN MATH
                  ↓
      HARD POLICY GUARDRAILS
                  ↓
     OFFLINE ON-DEVICE SLM NARRATION
                  ↓
     MEASURABLE NET PROFIT LIFT
```

The core differentiator is **trustworthy, offline mobile intelligence**: deterministic code prevents fabricated financial numbers, while flagship smartphone AI makes structured growth experimentation effortless for any shopkeeper.

---

# 🎯 Final Vision

Pulse transforms local Indian retail from:

> **"Put up a random discount and hope we don't lose money"**

into:

> **"Every counter merchant carrying an offline, voice-first, margin-protected growth partner in their pocket."**

```text
CAPTURE
   ↓
PROTECT
   ↓
ADVISE
   ↓
PROFIT
```

## **PULSE**

### **No dashboards.**
### **No cloud lag.**
### **Deterministic math guardrails—putting real profit in every merchant's pocket.**

---

<p align="center">
  <b>Built by Team TWOPOINTERS</b>
  <br/>
  Tejaswee Rajput (Team Lead) • Rahul Sharma • Sohana Pilli
  <br/><br/>
  <b>iQOO BUILDERS CUP — INDIA EDITION</b>
  <br/>
  FinTech and Commerce Track • Built for iQOO 16
</p>
