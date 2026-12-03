# KLIMA Fieldnotes — conversational design system

Implementation: `crawler/web/static/conversation.css`, shared main/workspace/human-review markup, small `design_controls.js`. Local system fonts, existing Markdown/Cytoscape; zero new dependencies, fonts or bitmap assets. The intended quality is an interaction/design target, not independent “Excellence” certification.

## Hierarchy and journeys

Desktop: persistent 236 px conversation/sidebar, max 1400 px central workspace, 900 px reading measure for dialogue. Primary task is question → answer → inline evidence → original. Source inspection opens a right-hand modal drawer and returns focus on close. Tool journeys are explicit: compare the same question, inspect graph and its evidence, or enter evaluation. Four-area navigation is reused outside chat; the secondary menu retains coverage, settings, local validation and advanced research. Mobile uses a compact history strip, wrapped navigation and bottom evidence sheet; tables scroll within their region, never the page.

Empty chat gives one purpose, source-bound examples from the already configured corpus, composer and a default automatic strategy. No fabricated answer, quality score or dashboard card is shown. Method selection remains optional; detailed comparison/generator budgets live in disclosure. Source uncertainty remains visible when an answer exists, not buried in a settings page.

## Tokens

| Category | Contract |
|---|---|
| Light | ink `#182c3a`, muted `#536675`, canvas `#f3f5f8`, surface white, accent `#125746`, accent wash `#e3f1eb` |
| Status | neutral blue, partial/missing amber, controlled error rose; every state has a text label, never color alone |
| Focus | `#a8470c`; 3 px outline and 4 px offset |
| Input boundaries | `#8297a6` on white; disabled controls have separate text/state |
| Typography | local system sans, base 16 px / 1.6; reading 16–16.4 px / 1.8; heading 18–44 px responsive; supporting 12–14 px; small metadata 11–12 px; no large blocks of all-caps |
| Spacing | recurring 4/8/12/16/24/32/48 px rhythm; cards/form sections 16–24 px; prose capped by character measure |
| Surfaces | control radius 8–9 px, cards 16 px, modal 18–20 px; thin cool-neutral borders, restrained low-opacity shadows |
| Responsive | 760 px mobile boundary, 1024 px compact desktop, 1600 px wider comparison; tested 320/375/768/1024/1440/1920 plus inherited 360 and native 200% zoom |

The current product is light-only, independent of OS preferences. Theme controls, dark variants and theme persistence were removed in the later assistant intervention. Earlier screenshots/receipts describe their historical revisions and are not relabeled.

## Components and states

- Buttons: primary question/new chat, secondary actions, quiet message actions, disabled unavailable method with reason. Minimum ordinary control height 42 px, compact secondary 32–36 px; no icon-only essential action.
- Conversation: separate right-aligned user bubble, assistant prose, textual status, inline source buttons, message actions, optional reproducibility trace. Error/insufficient evidence cannot look like a validated success.
- Composer: bounded multiline field, Enter/Shift+Enter and existing command shortcut, visible submit, explicit local busy message and cancel semantics. No token animation or synthetic progress percentage.
- Evidence: actual graph document label when present, verified passage, prominent archived-original action, technical provenance under disclosure, graph/table context. Missing titles remain generic; hashes are not invented titles. No source HTML rendered in the chat.
- Comparison: two-to-six chosen available native arms, same stored configuration/question; real latency/status/citations first, expandable configuration/resources. No winner, confidence percentage or pseudoaccuracy. Known information/budget confounders remain visible.
- Graph: typed shapes/colors, restrained static layout, spaced labels, pan/zoom/fit, bounded expansion and exact source links; accessible table carries the same relations. Node-to-question handoff is text prefill only, never automatic execution or a new factual claim.
- Human review: question and expected response, original access, independent reference stage, immutable submission, then blinded outputs/claim/citation/aspect controls; unknown stays unknown. Local proposals never become gold by appearance or import.
- Tables/charts: neutral header, readable numeric/text columns, scoped overflow; only existing validated typed specs may draw data. No invented numeric series or decorative scientific chart.

## Accessibility and acceptance limits

Native buttons/selects/details/dialogs retain keyboard behavior, labels and landmarks. Skip links, status live regions, visible focus, HTML-disabled Markdown and reduced-motion preferences remain. Source dialogs trap focus while open and close with Escape. Contrast is measured for the prescribed text/control token pairs; that is a bounded engineering check, not full WCAG 2.2 AA certification. Actual screenreader speech, independent low-vision/color perception and formative UX acceptance still need people. Light-only screenshots and native browser zoom are separately recorded. Human acceptance must judge task success and clarity; attractive styling alone does not close it.
