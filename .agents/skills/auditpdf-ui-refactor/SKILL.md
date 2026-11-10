---
name: auditpdf-ui-refactor
description: Use when inspecting, planning, redesigning, refactoring, styling, or validating the AuditPDF desktop interface built with PyQt6 and QSS. Preserve all existing product behavior, the CGM visual identity, offline operation, and the current Python/Qt architecture. Do not use for backend feature development or framework migration.
compatibility: Python desktop application using PyQt6 / Qt Widgets and QSS. Requires access to the AuditPDF repository and its normal development/test environment.
metadata:
  project: AuditPDF
  focus: UI-refinement
  version: "1.0.0"
---

# AuditPDF UI Refactor

## Mission

Improve the AuditPDF interface so it feels current, coherent, professional, fluid, and easy to use, while preserving the product's existing capabilities and implementation architecture.

The task is a **UI refinement**, not a product rewrite.

## Mandatory design references

Before proposing or implementing UI changes, read:

1. references/visual-identity.md
2. references/design-system-guidance.md
3. references/ui-refinement-spec.md
4. references/acceptance-checklist.md

The ui-refinement-spec.md is the primary product
design specification.

Do not replace its visual direction with generic
design preferences or another design system.

## Non-negotiable constraints

1. Keep **PyQt6 + Qt Widgets + QSS**. Do not migrate the application to QML, Qt Quick, another GUI toolkit, or a web frontend as part of a UI-refinement task.
2. Do not change, remove, simulate, or replace existing product functionality. Preserve existing user flows, file formats, processing semantics, persistence, error handling, and keyboard shortcuts.
3. Do not modify OCR, AI inference, PDF processing, extraction, transcription, storage, indexing, or other business logic merely to achieve a visual result.
4. Preserve the exact product name **AuditPDF** and reuse the existing logo asset unchanged. Do not redraw, recolor, crop, replace, or approximate the logo.
5. Preserve fully offline operation. Do not add remote fonts, CDN assets, telemetry, cloud services, or network requirements.
6. Follow the supplied CGM visual identity reference. Do not introduce Hanken Grotesk, Inter, or a new palette in place of the official fonts and colors.
7. Do not add dependencies, change the Python/Qt version, alter packaging, or restructure unrelated modules without a demonstrated need and explicit authorization.
8. Do not use fixed coordinates as the primary layout strategy. Prefer Qt layouts, size policies, splitters, model/view patterns, and sensible minimum sizes.
9. Do not silently delete existing styles, widgets, signals, slots, workers, or tests. Trace their use before changing them.
10. Make small, reviewable changes. Keep unrelated formatting and refactors out of the patch.

## Known product context

The supplied AuditPDF screenshot and prior product description show or identify these capabilities. Treat them as a **discovery checklist**, not as a complete specification; verify each one in the source code before making changes:

- PDF/document library.
- Search within or filter PDFs and tools.
- Grid/list viewing option.
- Processes currently under analysis, including add and remove actions.
- Import/select a PDF or supported file.
- Process a folder.
- OCR with Tesseract and NuExtract3.
- AI-assisted transcription, described in the UI as local/offline.
- Offline-ready status and RAM-usage indicator.
- New PDF action.

Do not infer hidden behavior from labels or screenshots. Discover the actual implementation and preserve it.

## Required workflow

### Phase 1 — Repository reconnaissance (read-only)

Before editing:

1. Read the repository instructions (`AGENTS.md`, `README`, contributor notes, existing skills/rules) and inspect `git status`. Never overwrite or discard the user's uncommitted work.
2. Identify the Python version, PyQt6/Qt version, application entry point, launch command, packaging method, supported operating systems, and installed dependencies.
3. Map the UI source files: main window, views, dialogs, widgets, models/delegates, QSS files, icons, fonts, images, and resource files.
4. Trace the signals/slots and data flow behind every visible control. Identify worker threads, `QThread`, `QRunnable`, thread pools, timers, progress signals, cancellation, and error paths.
5. Identify the services that must remain untouched: OCR, AI/model loading and inference, PDF engine, file system operations, persistence, and offline checks.
6. Locate existing tests, fixtures, screenshots, and build/run/test commands. Run the existing baseline tests when feasible.
7. Capture baseline screenshots of the current main window and relevant screens at the supported window sizes/DPI settings when the environment permits.
8. Create or update a factual UI inventory using `references/project-inventory-template.md`. Mark unknowns as `A VERIFICAR`; never invent file names or architecture.

Do not begin broad visual edits until the baseline and dependency map are understood. If something cannot be inspected, record the limitation and proceed only within the verified boundary.

### Phase 2 — Visual-system setup

1. Read `references/visual-identity.md` and `references/design-system-guidance.md`.
2. Locate the genuine Barlow Semi Condensed and Hepta Slab font files or verify that the required fonts are available in the target runtime. Do not silently substitute another family. If font files are missing, report the blocker and use a clearly documented temporary fallback only if needed to keep the application runnable.
3. Centralize palette, typography, spacing, radii, borders, focus, and state values in the project's existing theme/style mechanism. If none exists, introduce the smallest maintainable token layer appropriate to the current structure.
4. Keep color assignments semantic and consistent. Do not scatter unexplained literal color values through individual widgets.
5. Build and validate the theme on a small representative set of controls before applying it globally.

### Phase 3 — Component and layout refinement

1. Reuse existing widgets where practical; extract a reusable component only when it removes real duplication or standardizes a repeated pattern.
2. Preserve object names, public methods, signal/slot contracts, model roles, and test hooks unless a change is essential and fully traced.
3. Use Qt layouts and size policies. Use `QSplitter` only where user-adjustable panel widths improve the existing workflow.
4. Keep navigation, process list, document workspace, and tool panel visually distinct but coherent. Do not hide existing functions to simplify the design.
5. Give each interactive control consistent normal, hover, pressed, focused, disabled, and (where relevant) selected/loading/error/success states.
6. Preserve keyboard navigation, shortcuts, tab order, focus visibility, drag-and-drop, and accessibility-relevant labels/tooltips.
7. Keep long-running operations off the UI thread. Never move OCR, AI inference, PDF processing, or file traversal into the GUI thread as part of UI work.
8. Ensure progress, completion, cancellation, and errors still reflect the real worker/service state; do not fake success states for visual effect.

### Phase 4 — Progressive implementation

Work in small steps, in this order unless repository evidence suggests a safer sequence:

1. Design tokens and global typography.
2. Main window shell, spacing, and panel proportions.
3. Sidebar/navigation and process panel.
4. Header, global search, and library controls.
5. Main import/drop area and document workspace.
6. OCR and AI tool cards/panels.
7. Dialogs, menus, notifications, empty/loading/error states.
8. Responsive behavior, keyboard/focus states, and polish.

After each step, launch the application, inspect the affected screen, and run focused tests. Do not perform a wholesale rewrite in one pass.

### Phase 5 — Validation and handoff

1. Run the existing automated tests and relevant lint/type checks, if configured.
2. Run the application using the documented command and verify the primary workflows from the inventory.
3. Test resizing, minimum window size, high-DPI scaling, long filenames, empty states, large process lists, and narrow panel widths where supported.
4. Verify offline operation. UI resources must be local; no network fetch should be introduced.
5. Compare before/after screenshots at equivalent sizes. Check clipping, overflow, alignment, contrast, and font fallback.
6. Report precisely what changed, what did not change, which tests passed/failed/not run, any manual checks performed, and any remaining risks.
7. Never claim a test or manual verification was performed unless it actually was.

## Stop conditions

Stop and ask for authorization before proceeding if the requested visual change would require any of the following:

- Changing a business rule, data model, persistence format, processing pipeline, AI/OCR behavior, or file compatibility.
- Removing or changing a feature, control action, keyboard shortcut, or established workflow.
- Changing GUI framework, Python/Qt version, core dependency, packaging, or offline architecture.
- Replacing the logo or deviating from the supplied visual identity.
- Introducing a new external service, remote asset, or dependency.

When possible, propose a UI-only alternative that stays within the constraints.

## Required final report

Use this structure at the end of each task:

1. **Resumo visual:** screens and components refined.
2. **Arquivos alterados:** exact paths and purpose.
3. **Funcionalidades preservadas:** flows checked against the inventory.
4. **Validação:** exact commands and results; distinguish automated and manual checks.
5. **Limitações/riscos:** anything not verified or blocked.
6. **Próximo passo recomendado:** only if a concrete remaining task exists.

## Supporting references

Read only the relevant files as needed:

- `references/visual-identity.md` — official colors, font families, and usage constraints.
- `references/design-system-guidance.md` — practical UI token and component guidance derived from the visual identity and product goals.
- `references/project-inventory-template.md` — repository-specific facts the agent must discover and maintain.
- `references/acceptance-checklist.md` — functional and visual regression checklist.
