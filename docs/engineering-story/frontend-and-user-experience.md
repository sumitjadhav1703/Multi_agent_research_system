# Frontend and user experience

## Changing progress and evidence views

Follow [the SSE client](../../frontend/src/api/sse.ts) through [the channel hook](../../frontend/src/hooks/useRunChannel.ts) to [the run view](../../frontend/src/domain/runView.ts). Verify persisted progress after reconnect, the review pause and a missing or incomplete assessment. Show safe warning text even when there are no claims. Check the numbered source links against the displayed evidence.

The [fixture browser check](../review-followup.md) used 390 px and 1280 px widths. Repeat both with synthetic data after layout changes. Record overflow, navigation and focus issues separately from hosted results.

**V1 UI:** Streamlit `v1/app.py` (baseline only — **not** the ResearchMind 2.0 frontend)  
**V2 UI:** React + TypeScript + Vite under `frontend/` — [verified offline](../TEST_INVENTORY.md) with lint, types, Vitest and a production build\
**Previous deployment:** https://researchmind-console.vercel.app (`sin1`)

---

## Why leave Streamlit

| Streamlit V1 | Need for V2 |
|---|---|
| Single script + session state | Durable runs across refresh |
| `st.status` progress | Replayable SSE timeline |
| Tabs Report/Critic/Source | Evidence explorer + evaluation + usage |
| Secrets in Streamlit Cloud | Zero provider keys in browser |
| Hard to style as a multi-route workspace | Explicit routes and components |

Streamlit remains in `v1/` for regression comparison, not as the public V2 surface.

---

## Stack

| Layer | Choice | Status |
|---|---|---|
| React 19 + TS + Vite | SPA | IMPLEMENTED |
| Utility-style CSS in `index.css` + local primitives (Tailwind removed 2026-11-10) | Lightweight design system | IMPLEMENTED |
| shadcn/ui | Recommended in brief; console uses local `components/ui.tsx` rather than a full shadcn tree | PARTIAL / pragmatic |
| Charts | Recharts, only in the lazy-loaded `EvaluationPage`; it renders `docs/evals/published-summary.json` (fixture-only judge run) and shows nulls as not measured | IMPLEMENTED (no fake scores) |
| Landing | Static portfolio page at `/` (`frontend/landing/`); console under `/app` | IMPLEMENTED |
| SSE | `@microsoft/fetch-event-source` (Bearer headers) | IMPLEMENTED · VERIFIED |

---

## Information architecture

```mermaid
flowchart TD
  Gate[IdentityGate Turnstile / token] --> Shell[Shell nav]
  Shell --> New[New research]
  Shell --> Live[Live run]
  Shell --> Report[Report]
  Shell --> Evidence[Evidence]
  Shell --> Eval[Evaluation]
  Shell --> Usage[Usage]
  New -->|202 + run id| Live
  Live --> Report
  Live --> Evidence
```

Routes owned in `frontend/src/App.tsx`.

### Screens

#### 1. Research dashboard / New research — `NewResearchPage.tsx`
- Topic input, quick examples  
- Server budgets shown read-only (guest cannot raise caps)  
- Remaining allowance via usage API  
- Cold-start banner for Render Free  

#### 2. Research configuration
- Depth/source/model knobs that would burn quota are **not** exposed as free-form expensive controls  
- Approved models are server-side; UI does not ship provider keys  

#### 3. Live execution workspace — `LiveRunPage.tsx`
- Run status, event timeline, review form, cancel  
- SSE channel via `hooks/useRunChannel.ts` + `api/sse.ts`  
- Reconciles with REST GET after refresh / visibility / drop  

#### 4. Evidence explorer — `EvidencePage.tsx`
- Sources, passages, claims, verification status  
- No invented “reliability score”  

#### 5. Research report — `ReportPage.tsx`
- Markdown via `MarkdownView` (no raw HTML; neutralize `<`)  
- Citation links to evidence  
- Export: browser print/save; dedicated PDF export **NOT IMPLEMENTED** as a first-class feature  

#### 6. Evaluation dashboard — `EvaluationPage.tsx`
- Renders the published offline snapshot (fixture-only judge run, 2026-11-09); null or missing metrics show as **not measured**  
- Lazy-loaded route; summary bundled from `docs/evals/published-summary.json`  
- No guest “run DeepEval” button  

#### 7. Usage — `UsagePage.tsx`
- Entitlement / caps snapshot  

---

## ASCII wireframe (live run)

```text
┌──────────────────────────────────────────────────────────┐
│ ResearchMind                         Usage · New · …    │
├──────────────────────────────────────────────────────────┤
│ Topic: …                                                 │
│ Status: running | awaiting_review | completed | failed   │
│ ┌─ Timeline ─────────────────────┐ ┌─ Events ─────────┐ │
│ │ planner ✓  workers ■■          │ │ snapshot          │ │
│ │ sources …  claims …            │ │ worker.started    │ │
│ │ report …                       │ │ source.found …    │ │
│ └────────────────────────────────┘ └───────────────────┘ │
│ [Cancel]     Review: [Approve] [Revise] [Reject]         │
└──────────────────────────────────────────────────────────┘
```

---

## API integration

| Concern | Approach |
|---|---|
| Auth | Guest bearer in `sessionStorage` (`auth/token.tsx`); never in URL |
| REST | `api/client.ts` |
| SSE | Header `Authorization` + `Last-Event-ID`; query token ignored by API |
| CORS | Exact origins on API (`CORS_ORIGINS`) |
| Turnstile | Public site key only (`VITE_TURNSTILE_SITE_KEY`) |

---

## UX states

| State | Behavior |
|---|---|
| Loading | Skeleton/status copy; do not invent partial scores |
| Error | Surface API error text; dead SSE ≠ failed job until REST says so |
| Empty | Prompt to start research / pass Turnstile |
| Responsive | Shell mobile menu; M4 browser check at 390px without live API |
| Accessibility | Semantic structure; improve focus labels as follow-up — not claimed WCAG-certified |

---

## Design tokens (console)

Defined in `frontend/src/index.css` (dark research workspace aesthetic already shipped). Do not regress to generic purple-gradient marketing tropes when extending UI. Prefer the existing console language.

---

## Component ownership

| Area | Files |
|---|---|
| Shell / nav | `components/Shell.tsx` |
| Identity | `components/IdentityGate.tsx` |
| Review | `components/ReviewForm.tsx` |
| Markdown | `components/MarkdownView.tsx` |
| Pages | `pages/*` |
| Domain tests | `pages/screens.test.tsx`, Markdown tests |

---

## Known frontend limits

- Main JS bundle ~485 KB; the lazy evaluation chunk (Recharts) is ~365 KB  
- No Playwright E2E against a live research run recorded  
- Publication date / worker provider fields often “unknown” unless events contain them  

V1 Streamlit must not be presented as the final V2 UX in portfolio materials.
