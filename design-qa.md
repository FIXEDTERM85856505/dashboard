# Talent Card Design QA

## Evidence

- Source visual truth: `review/2.png`.
- Browser-rendered implementation: `/tmp/talent-card-final-loaded.png`.
- Viewport: desktop `1672 × 941`.
- State: local development administrator, 2027 incumbent Talent Card open above Position Dashboard, editable draft with no unsaved changes.
- Full-view comparison: `/tmp/talent-card-comparison-final.png`.
- Focused comparison: `/tmp/talent-card-drawer-comparison-final.png`; this is required because the reference has dense editable profile, checks, and calibration controls that are not legible in the full-view pair.
- Rendered DOM evidence: `/tmp/talent-card-dom.html` confirms the live `role="dialog"` Talent Card and its labelled close control.

## Findings

- No actionable P0, P1, or P2 mismatch remains for the requested desktop Talent Card.
- Fonts and typography: the Bosch-style heading hierarchy, dark section bars, compact labels, and editable field text preserve the reference structure while keeping the user-requested readable type size. The added `Editable draft` label clearly distinguishes the required write mode.
- Spacing and layout rhythm: the fixed Dashboard background, approximately 46vw right drawer, three-column card top grid, and drawer-only content scroll preserve the reference composition. The only intentional behaviour change is editable controls and scrollable card content, both explicitly requested by the user.
- Colors and visual tokens: existing Bosch red/blue stripe, navy panels, cyan action styling, white canvas, and semantic warning/meet states are preserved.
- Image quality and asset fidelity: the generic avatar is a crop from the supplied `review/2.png` reference, stored as `frontend/src/assets/talent-card-reference-avatar.png`; it replaces the earlier code-drawn initials and does not represent a real employee.
- Copy and content: Talent Calibration Record, Talent profile, SPL comments, Talent checks, Career Elements, and Calibration Meeting Result remain aligned to the reference. Fields unavailable or inappropriate for online display stay protected instead of exposing identifiers.
- Icons, affordances, and accessibility: the close control is labelled, the drawer is a semantic modal dialog, editable controls have labels, save feedback is announced, and read-only users or submitted records are disabled. The live Chrome DOM snapshot verified the dialog and close control.

## Primary interactions tested

- Dashboard Incumbent link opens the Talent Card above the fixed Dashboard background.
- The card fields are editable for an editor; Viewer and submitted states remain read-only.
- The aggregate save action atomically updates talent, position, assessment, and calibration-result fields, then invalidates Dashboard queries so the incumbent/position changes refresh.
- Frontend: `npm run lint`, `npm run typecheck`, `npm test -- --run`, and `npm run build` passed in the frontend container: 30 tests in 6 files.
- Backend: isolated PostgreSQL regression suite passed: 37 tests, including aggregate save permissions, audit redaction, optimistic-lock conflicts, migration lifecycle, and Excel-import version protection.
- Console errors checked: the Chrome browser-render log was inspected after the rendered DOM capture. It contained no application JavaScript console error; two Chrome networking SSL-handshake diagnostics were browser-level noise and were not page-console events.

## Comparison history

### Pass 1 — layout density

- [P1] The initial drawer was too broad and its header carried an extra record band, changing the reference’s visible proportions and density.
- Fix: reduced the drawer to the reference-aligned width, compacted the header, and removed the extra band.
- Post-fix evidence: `/tmp/talent-card-comparison-final.png`.

### Pass 2 — avatar fidelity

- [P2] The initial implementation used code-drawn initials where the reference contains an illustration.
- Fix: replaced the placeholder with the supplied reference’s generic avatar asset; rebuilt the frontend and re-captured in Chrome.
- Post-fix evidence: `/tmp/talent-card-final-loaded.png` and `/tmp/talent-card-drawer-comparison-final.png`.

## Open questions

- No product decision is blocked. A real, privacy-approved employee portrait can later replace the generic template avatar only if the data model and HR policy explicitly permit it.

## Implementation checklist

- [x] Incumbent link opens an editable Talent Card.
- [x] Talent, position, assessment, and meeting-result edits save together with optimistic version checks and audit records.
- [x] Dashboard refreshes after a successful save.
- [x] Sensitive employee reference values remain absent from the browser route and card.
- [x] Fixed Dashboard background and drawer-only scroll are implemented.
- [x] Browser-rendered desktop comparison and focused comparison completed.
- [x] Frontend and backend automated validation completed.

## Follow-up polish

- No blocking follow-up item.

final result: passed
