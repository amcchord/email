# Current Status

Last updated: 2026-12-28

## Active Objective

Pause feature development at the goal-period release boundary and collect
user-testing feedback on the shipped modern mail-client workflows. Do not
reopen broad CI or production release work for isolated P2 polish. Reproduce
and rank observed issues first, then batch a coherent P0/P1 follow-up with
proportional focused checks and one post-freeze gate. Keep real mail and
Calendar QA read-only except for generated `.example.test` fixtures, and keep
every terminal enrollment, artifact, hardware, and rollout gate closed during
the pause.

## Baseline

- Production runtime is `ee9a2d37c60b4720604e56507be500eb76db7773` as of 2026-12-29
  00:03 UTC. It corrects wrong e-ink readings: windows, laundry, Day Ahead events, and
  snow. All three Home panels have fetched it. The laundry card has not been seen after a
  real wash, nor Day Ahead on a physical panel; both Day Ahead panels need charging.
- The front page, a third Home design, is live as `76b1934` on the three Home panels that
  check in. The offline 7.3-inch colour panel is still on Editorial. Its drawings are
  installed at `/opt/mail/data/eink-drawings` (runbook, "E-ink Front Page"; D-061). Before
  rolling back past `76b1934`, set those panels to another design.
- Its grey-day pages are live as `6a9c0c3` (D-062). They need no panel setting. To turn them off,
  delete `grey/` from the drawings folder on the server. The drawings from before are kept there
  as `/opt/mail/data/eink-drawings-before-grey-days`. The grey-day
  pictures have changed twice since: `/opt/mail/data/eink-grey-before-likeness`, then
  `/opt/mail/data/eink-grey-before-many`, which needs the code from before `6a9c0c3`.
- Its sunny pages are live as `8d2bddd` (D-063). To turn them off, delete `sunny/` from the drawings
  folder on the server; no release is needed. They have not been judged on a physical panel.
- When two or three appliances run at once, Editorial now gives each a
  card with its icon, headline, and a gauge (two split the column, three take a row
  each, past three two rows plus briefs). Rendered and audited clean on production;
  not yet seen with real simultaneous appliances or on a physical panel.
- The sauna forecast comes from Home Assistant's `sensor.sauna_heat_forecast`, and
  the screens keep no model (D-058). The sensor is live and reads correctly; the
  heating path has not yet run on a real session.
- Editorial's single-activity card has a phase-aware icon, a meter from real readings,
  and rotating copy (see D-057), and its sauna icon is now the house's SaunaLife Cube.
  No card has been seen on a physical panel or with a real running appliance,
  including the real cycle-history response.
- The API restart fix went live at `0e8ff23738363093c804e5b1ddfd13e5b35f02c2`.
  API restarts now take a few seconds and hold requests instead of returning 502, so
  they should not fail a terminal check-in (see D-056). Verified with a real stream
  open: a 1.06-second restart, all health probes 200, and no terminal gap.
- Home Editorial runtime `a998fc9dc1cfc7b7199a85d0a14442751aeab4b2` is
  deployed as of 2026-11-01. The House rail shows Primary Suite and Nursery
  temperatures plus today's coffee cups, and the time appears only in the
  masthead. A Home Assistant failure now renders "No news from the house" with
  dashes instead of the calm edition and false zeros. The sauna card shows the
  heat-up forecast (now read from Home Assistant; see above). Hourly
  quotes/observations use Claude Opus 5.5 at extra-high effort. Only `mailapp`,
  `mailworker`, and `mailworker-cron` restarted; health and services passed.
  The forecast has not yet been seen on a real heating session on the panel.
- The rebuilt Swiss design is deployed at `5c6e6af33aae6e66c1b3ed864faf94a10655b7bb`
  (one big number; 1x Atkinson for gradients and Bayer for flat tones; see D-055). No terminal has selected it yet,
  and it has not been judged on a physical panel.
- Validation limitation: six unchanged Swiss/Day Ahead image goldens fail in
  the current rasterizer, also reproduced with the original mainline code.
  All other 885 backend tests, all 555 frontend tests, the build, and all 20
  layout audits passed. The release journal contains the baseline comparison.
  Next safe action: observe the next normal physical panel refresh; no further
  production change is required for this request.
- The deployed Gmail tombstone sync recovery application/runtime is
  `e579e5c324bd79d3e07b6679ce9b9ef3907057a2`. A provider-confirmed per-message
  404 now resolves as an exact-account local tombstone inside the existing
  sync transaction; rate limits, 5xx responses, malformed results, and true
  omissions still pin the checkpoint without mutation. All four connected
  accounts completed normal incremental sync with cleared errors by 21:18 UTC
  on 2026-09-01. The API and both workers are active with zero automatic
  restarts, public health is `ok`, and Alembic remains `c1d2e3f4a5b6 (head)`.
- The complete goal-period product summary, milestone index, verification
  record, intentional limits, and user-testing guide are in
  `GOAL_PERIOD_RELEASE_NOTES_2026-08-30_TO_2026-08-31.md`. The running
  application/runtime remains
  `c7b9960653f48c0a7ab47f79a295d6fedd19695a`; this release-note closeout is
  documentation-only and must not rebuild, migrate, or restart production.
- The deployed touch-first Inbox triage application/runtime is
  `c7b9960653f48c0a7ab47f79a295d6fedd19695a`. Ordinary authoritative Inbox
  conversation rows now support strict preference-driven primary-touch
  Archive/Snooze/read/star/no-action gestures, visible mobile alternatives,
  and one session-local dataset-scoped selection model across list/table
  rendering, refreshes, keyboard commands, and an accessible bulk bar. Swipe
  actions reuse existing durable action/Undo paths; Snooze remains zero-write
  until an explicit time. No real-mail QA mutation or migration was added.
- The deployed user-trainable Focused/Other application/runtime is
  `060d4bca9db4b18ac4926679d2bbafe3f7b16736`. Split Inbox now supports explicit
  exact-account conversation, sender, and exact-domain corrections with visible
  provenance, an editable private rule ledger, revisioned mutations, and
  immediate Undo. Rules participate before authoritative totals, ranking,
  windowing, and paging; they never change Gmail labels, mail state, Calendar,
  AI analysis, or worker queues. Production began with zero rules.
- The deployed Share Availability application/runtime is
  `cf812a451c43b1a63730eaa4989d67ba0af68ba5`. Compose, reader reply, and Flow
  share one explicit picker and `Cmd/Ctrl+Shift+A` action over exact active
  owned primary-calendar snapshots. Incomplete, stale, reauthorization,
  sync-error, syncing, or changed coverage fails closed; recipient copy contains
  only the selected timezone, duration, dates, and times. The release added no
  provider request, Calendar permission/write, hold, event, policy row, job, or
  migration.
- The deployed first-class Attachments application/runtime is
  `fcbea4afccfa2226b5519c6c2f278960bee8b29c`. More → Attachments provides an
  exact-account metadata library with literal search, type/direction filters,
  signed keyset pagination, responsive keyboard navigation, explicit safe
  Preview/Download, and exact parent-message handoff. Ordinary browsing is
  PostgreSQL-only and performs no provider read, cache write, mail/calendar
  mutation, or AI call.
- The deployed Saved Views / Custom Splits application/runtime is
  `a3f02a3a0ba07226f653c8d0986874ac12404bd4`. A user can save up to twelve
  validated structured searches with an optional exact owned-account scope,
  open them from first-class Email navigation or the command palette, and
  manage order, edits, conflicts, and deletion without placing private terms
  in URLs. The projection is view-only: it caches no results, calls no AI or
  provider, and performs no mail/calendar mutation. Production began with zero
  Saved Views.
- The deployed first-class Contacts application/runtime is
  `f84678ce0536c15560ccc9ddc4db857c1b8578ff`. Contacts is the first More item
  and a responsive exact-account list/profile workspace over the newest 4,000
  eligible synchronized metadata rows. POST-only private/no-store APIs expose
  only observed relationship metadata and opaque identities; exact Compose and
  Inbox handoffs remain session-authoritative. No Contacts permission,
  provider call, schema, worker, or mail/calendar mutation was added.
- The deployed per-account Signatures application/runtime is
  `22320744f037bbdf18ed9893cb188ffe36f9b981`. Settings → Writing owns one
  default-off revisioned rich/plain policy per exact account. Compose, reader,
  and Flow freeze one sanitized content-hashed sidecar per durable intent,
  support per-message Remove/Restore, preserve authored body and structured
  quote boundaries, and fail closed when policy loading is unavailable.
  Production began with zero signature rows.
- The deployed Automatic Follow-up Reminders application/runtime is
  `bf5f7bb67440f294873c0e18cdd982554343859c`. Per-account defaults remain off
  until explicitly saved; Compose, reader, and Flow share exact durable
  overrides; and one content-free companion intent creates an Inbox-safe,
  reply-aware automatic Snooze only after provider-confirmed delivery maps to
  one synchronized Sent row. Production began with zero saved policies,
  intents, or automatic Snoozes.
- The deployed Inline Snippet Expansion application/runtime is
  `e7292f0ee9eb5ba469a898faa63f7f8fbab000dc`. Typing a boundary-safe
  `;shortcut` in Compose, reader reply, or Flow opens one accessible,
  session-scoped menu at the live caret. Explicit Enter, Tab, or pointer
  selection replaces only the verified literal trigger with a sanitized
  materialized snapshot; Escape leaves the typed text unchanged. Rich and
  plain replacements each preserve one-step Undo, while unsupported editor
  compatibility paths retain the existing picker instead of silently losing
  Undo. The release is frontend-only and migration-free.
- The deployed Recipient Autocomplete application/runtime is
  `b955c6766203661f0efa6db916447adfb67f0cc6`. Compose To/Cc/Bcc use one
  account-scoped metadata suggestion endpoint, quoted-comma-safe canonical
  chips, cross-field duplicate protection, and local-only pending text that
  blocks every durable/save/send boundary until resolved. The release is
  migration-free and adds no Contacts scope or provider request.
- The deployed Personal Snippets application/runtime is
  `1397160c2318d4d48997e800dbda20c536d8b0d5`. Settings → Writing owns private
  revisioned CRUD, while Compose, reader, and Flow share one `Cmd/Ctrl+;`
  picker with search, caret-preserving sanitized rich/plain insertion, one-step
  Undo, narrow-screen support, and keyboard containment. Production started
  with zero snippet rows.
- The deployed Universal Send & Archive application/runtime is
  `c7171466d075fc74f12ccb47fb2ee2d27ec830a6`. Full Compose and inline replies
  expose the same Send options and `Cmd/Ctrl+Shift+Enter` contract, while new
  messages fail closed to ordinary Send. The server archives the exact owned
  conversation only after provider-confirmed delivery; Undo, cancellation,
  delivery failure, and a later-deleted source remain safe.
- The deployed Focused/Split Inbox application/runtime is
  `dea8117f5b5348d8c4d3f78e0e6af08273a6367d`. One coherent endpoint ranks,
  counts, and pages both visible sections over the authoritative owned-account
  conversation row, with exact totals, stable reasons, keyboard traversal, and
  no Gmail move, AI call, or migration.
- The deployed conversation-first Inbox application/runtime code boundary is
  `f5be5851ae7c5e628e490223c50deb0be1c9c9b2`; following closeout commits are
  documentation only. Inbox, ordinary mailboxes, labels, and search now use one
  authoritative owned-account conversation row with a chronological reader and
  durable conversation-scoped actions.
- The deployed terminal OTA control-plane application/runtime is
  `9253eb42d884868a18f280bbf4ab1aae6b474b5e`. It adds owner-idempotent exact
  offers, active-credential scoped artifacts, coherent source/target runtime
  checks, conservative power and deterministic cohort gates, and an append-only
  attempt/event ledger. Production remains disabled with an empty HIL map,
  zero-percent rollout, no eligible descriptor, and zero attempt/event rows.
- The deployed At a Glance terminal integration runtime is
  `739fe555d90dc9dd49ffdea28fc165ed2b0f7089`. One explicit user action can hold
  a selected Web Serial port and origin-wide Web Lock through exact
  preserve-config flash/readback, reset, RET1 configuration/result, and scoped
  activation polling. Safe pre-write cancellation, same-generation retry after
  fresh physical proof, and lost-result generation recovery avoid automatic
  encrypted-write replay. Production remains unreachable because it has no
  trusted release key, approved catalog/generation, online enrollment identity,
  qualified release/model HIL tuple, or enablement; no Wi-Fi inputs render and
  Connect is disabled.
- The deployed Pillow renderer now uses exact immutable design and palette
  registries with import-time catalog/device/web completeness checks. Native
  E1002 Day Ahead output is live at application/runtime
  `73396b3699763c33adf0dc2d2753a9b6c3e5eae6`: the 800x480 landscape
  composition prioritizes the next event, later events, priorities, weather,
  mail, house state, and tomorrow without resizing the portrait design. The
  production Linux stress fixture is exactly 800x480, six colors, and 192,118
  bytes. Existing Home Editorial/Swiss and portrait Day Ahead behavior remain
  available; a missing future design implementation fails closed instead of
  silently rendering as Editorial.
- The deployed Gmail Labels & Move application/runtime commit is
  `a440801c18c8377b50a225af71f3937caa78c7af`. Existing synchronized user labels
  are account-safe, conversation-scoped durable actions across list, table,
  bulk, reader, `L`, and literal-Inbox-only `V`, with exact Undo/retry/replay
  behavior and responsive accessible UI.
- Universal Snooze application/runtime is
  `231173b2d18966b603ed2f824f68380f8087de2c`; production deployed it with the
  migration-free terminal candidate.5 integration as combined runtime
  `35e3700e8a22eabf49e701fb873d4662d5b7abdc`. One durable reminder owns the
  exact account/conversation across Inbox, reader, Flow, search, first-class
  Snoozed, `H`, reload, provider retry, and cron recovery.
- The deployed combined application/runtime commit is
  `35e3700e8a22eabf49e701fb873d4662d5b7abdc`. Its migration-free terminal slice
  excludes candidate.5 battery bursts marked invalid and understands exact
  RET1 status v2 runtime/build identity while retaining fail-closed candidate.4
  status-v1 compatibility. Browser firmware writes, device OTA transport, and
  the read-only OTA capability endpoint remain independently locked.
- The deployed Scheduled Send application/runtime commit is
  `8b0f1c974ecc3c52a0a5e48a0cbe3e61c5eb2ae6`; the following closeout is docs
  only. Compose, reader, and Flow share one durable future-delivery workflow,
  including reload-safe management and server-owned Flow archive follow-up.
- The deployed first-class At a Glance application/runtime commit is
  `945b71860e08d79e6ddeb5e3faccffe372418ff1`. The authenticated primary route,
  canonical 16:9/9:16 previews, terminal battery/charge overview, and
  credential-free experience API are live. The following closeout is docs only.
- The deployed Calendar scope-preservation runtime is
  `a9295b8fae1dee97f1f85be3530396bc5390dd80`. Gmail and Calendar now refresh
  their shared token with the same recorded data-scope set, so Gmail cannot
  strip Calendar access after a successful reauthorization. The three affected
  accounts require one final reconnect.
- The deployed Durable Replies application/documentation commit is
  `9aa93f61fe7031ce267b833930a84c5d0a2121c3`; the following closeout is docs
  only. Reader, Flow, Compose, and Drafts now share one exact-source durable
  reply identity, and production built 524 frontend modules.
- The deployed secure-enrollment application/runtime commit is
  `8ff01848a2be2818dfd9eb88b84be9aab4befb0a`; the following closeout is docs
  only. Production and GitHub were exact and clean at the runtime boundary.
- Production Alembic is `c1d2e3f4a5b6 (head)`, the additive private Inbox-rule
  table child of Attachments revision `b1c2d3e4f5a6`. It performed no email
  backfill or provider mutation. Existing Saved View, signature, follow-up,
  attachment, and OTA state is unchanged.
- All seven checked production services are active, public health is `ok`, and
  replacement API PID 2188272 has zero automatic restarts and no warning-or-
  higher entries after becoming active at 20:41:38 UTC. Production has no
  secure-enrollment or generic A/B OTA-control-plane enablement, online key,
  approved catalog, qualified release/model pair, or nonzero rollout. The
  separately bounded legacy per-device signed OTA path was exercised only for
  the two explicitly attached devices described below.
- Private firmware `main` is exact at candidate.9
  `52ba6c58ca7f17741d0d74c225f8d942b6119241`. Exact-SHA run `33412815120`
  passed release tooling, keyed RET1 and OTA1 coordinator builds, every model,
  reproducibility, signed-manifest verification, and immutable candidate
  upload. Candidate.9 pins DIO and rejects invalid/non-DIO bootloader headers
  during packaging after candidate.8's inherited QIO header watchdog-looped on
  one physical E1002. That terminal then booted the exact DIO build, retained
  configuration, fetched/rendered over trusted HTTPS, checked in as Terminal
  0a80, and deep-slept at 90% battery.
- Deployed Email runtime `91c903c` adds a fail-closed signed OTA offer to the
  legacy `/config.json` path. The explicitly attached E1001 and E1002 each
  moved from candidate.15 to exact feature-branch candidate.16
  `3e75d1048e4388ae0e81e78e3c028e20111fd019`, wrote inactive `ota_1`, retained
  configuration, rebooted on candidate.16, and resumed schedule/render
  operation. That branch's superseded CI run was cancelled and candidate.16 is
  not private firmware `main`; server lifecycle history conservatively reports
  recovery-required because the legacy bootloader exposed the new slot as
  stable rather than pending-verify. Uninstalled follow-up `e45f3d9` addresses
  only that classification and remains unreleased.
- The offline promotion/signing workflow is integrated on that same private
  firmware `main`. It requires complete schema-2, revision-bound E1001 and E1002
  HIL records across 31 cases, preserves candidate bytes, emits the application
  gateway's exact signed catalog tree, and keeps E1004 plus all OTA eligibility
  false. It has not used a real key, qualified a device, or changed any
  production enablement.

This is a point-in-time snapshot. Run `make remote-status` before relying on
live state.

## Recent Touch-first Inbox Triage Release

- Cross-device swipe settings default to left Archive and right Snooze and
  allow only Archive, Snooze, Toggle read, Toggle star, or No action. The
  controller accepts only primary touch/coarse-pointer horizontal intent on an
  authoritative ordinary Inbox dataset; protected mailboxes and every stale,
  cancelled, short, vertical, multi-touch, or interactive-target path are
  zero-write.
- List and table views share one parent-owned session-local selection model,
  Shift ranges, Select loaded, Clear, `X`, long press, visible 44-pixel row
  actions, and a sticky responsive bulk surface. Account/mailbox/session
  changes clear selection and authoritative refreshes prune vanished rows.
- The single consolidated gate passed 841 backend tests with 75 expected skips,
  554 frontend tests, and the 634-module build. Generated-only browser QA at
  desktop and 390×844 recorded one preference write, zero mail/Snooze writes,
  zero external capabilities, and no browser errors. Signed-in production QA
  remained read-only.
- GitHub and production runtime are exact at
  `c7b9960653f48c0a7ab47f79a295d6fedd19695a`; Alembic remains
  `c1d2e3f4a5b6 (head)`. Full evidence is in
  `TOUCH_FIRST_TRIAGE_RELEASE_2026-08-31.md`.

## Paused Follow-ons

### P1 — Physical E1001/E1002 browser-install qualification

- State: paused for the user-testing freeze. Candidate.9, the schema-2 HIL
  evidence harness, exact browser package
  preflight, real pinned Web Serial/RET1 same-port transport, recovery workflow,
  offline HIL-bound signing tool, and both OTA1 parsers are complete; production
  remains locked. One physical E1002 completed a bounded command-line DIO
  installation, trusted-HTTPS render/check-in, and sleep cycle; one E1001 and
  that E1002 later completed bounded signed legacy candidate.15→candidate.16
  updates. The 31-case secure enrollment/browser/A/B record is still
  incomplete, and no browser chooser, enrollment key, qualified catalog, or
  generic rollout was enabled.
- Scope: physical RET1 enrollment, interrupted serial/config write, three-slot
  selection, same-owner pending continuity, rollback grace, revocation,
  preserve-config, trusted-time/CA failure, A/B partition migration, inactive
  slot write, pending-image validation, power loss, automatic rollback, and ROM
  recovery on both models.
- Acceptance: repeatable recovery evidence proves a failed or interrupted
  enrollment, flash, or update cannot silently strand a terminal, disclose
  credentials, or replace the known-good slot. Only qualified exact
  release/model/hardware-revision tuples may enter either allowlist.
- Next: retain the candidate.9 E1002 record, attach a dedicated E1001, and run
  the remaining interruption, enrollment, rollback, and recovery cases on both
  models before enabling either browser or OTA transport.

### P2 — Durable device OTA control plane

- State: paused for the user-testing freeze. Application runtime `9253eb4` and
  Alembic `c6d7e8f9a0b1` are deployed;
  all production gates remain closed and both new tables are empty. Firmware
  candidate.9 is on private `main` after its exact CI gate and one bounded E1002
  DIO installation/render/sleep cycle passed. The later two-device candidate.16
  proof used the separate legacy signed path and does not qualify the A/B
  control-plane ledger or rollout.
- Scope: one additive event-ledger migration descending from b5, authenticated
  device offer/artifact/event endpoints,
  idempotent attempt state, power gates, rollout cohorts, and rescue controls.
- Acceptance: a restart or repeated request cannot duplicate or lose update
  truth, only exact HIL-qualified evidence is offerable, and no single flag can
  enable a write.
- Next: attach dedicated hardware and complete physical A/B migration,
  interrupted-write, rollback, recovery, and USB-rescue evidence before
  installing any eligible descriptor or changing rollout from zero.

## Recent Share Availability Release

- Compose, reader reply, and Flow now share one explicit availability picker,
  visible action, and `Cmd/Ctrl+Shift+A`. The user chooses exact account
  coverage, dates, duration, working hours, timezone, weekends, and up to eight
  proposed times; recipient copy never contains connected identities or sync
  timestamps.
- The private/no-store endpoint reads synchronized local primary-calendar
  metadata only and fails closed on missing scope, reauthorization, incomplete,
  stale, error, syncing, or changed coverage. It performs no Google request,
  provider/calendar write, hold, event, persistence, job, or migration.
- Generated desktop and 390x844 QA recorded zero provider operations, sends,
  mail/calendar mutations, event creates/holds, unexpected writes, or external
  requests. The bounded review fixed three P1 issues before the single final
  gate passed 817 backend, 532 frontend, and the 622-module build.
- GitHub and production application/runtime are exact at
  `cf812a451c43b1a63730eaa4989d67ba0af68ba5`; all seven services and stable
  public health are healthy, replacement API/workers have zero restarts, and
  Alembic remains `b1c2d3e4f5a6`. Full evidence is in
  `SHARE_AVAILABILITY_RELEASE_2026-08-31.md`.

## Recent First-class Attachments Release

- Attachments is the second More destination, command-palette target, and `G X`
  route. It exposes exact account, literal filename/sender/subject search,
  type/direction filters, keyset pagination, `J`/`K`, Enter, `D`, `O`, `/`, and
  responsive explicit Preview/Download without placing private terms in URLs.
- The private/no-store POST API returns one allowlisted metadata projection,
  excludes Draft/Spam/Trash/inline parts, sanitizes hostile metadata, and binds
  every signed cursor to the exact user/account/query/filter tuple. Listing is
  PostgreSQL-only; bytes remain behind existing explicit transfer routes.
- Independent data, safety, and UX review plus generated desktop/390x844
  browser acceptance found and fixed five P1 issues, including stale-account
  publication and real mobile min-content overflow. Final generated counters
  showed zero provider reads/writes, mail/calendar mutations, unexpected
  writes, or external calls.
- Exact migration `a0b1c2d3e4f5 -> b1c2d3e4f5a6 -> a0b1c2d3e4f5 ->
  b1c2d3e4f5a6`, the one consolidated 794-backend/522-frontend/619-module gate,
  protected backup, production migration, API replacement, frontend build, and
  signed-in metadata-only postflight all passed. Full evidence is in
  `ATTACHMENTS_WORKSPACE_RELEASE_2026-08-31.md`.

## Recent Physical E1002 Candidate.9 Milestone

- The attached 32 MB ESP32-S3 E1002 exposed a real boot-mode regression:
  candidate.8's inherited QIO image watchdog-looped immediately, while the same
  preserve-config segment set booted under DIO. Candidate.9 now pins DIO in the
  build and signed manifest and makes the release packager reject non-DIO or
  malformed bootloader headers.
- Exact candidate.9 reported stable `ota_0`, valid `ab-v1`, its exact build ID,
  retained file configuration, strong Wi-Fi, trusted UTC/HTTPS, a 192,118-byte
  E1002 image fetch, a bounded partial refresh, 90% battery, and timed deep
  sleep. At a Glance showed the matching fresh firmware/battery/boot telemetry.
- Private firmware `main` and the feature branch are exact at
  `52ba6c58ca7f17741d0d74c225f8d942b6119241`; Actions run `33412815120` passed
  all-model builds, reproducibility, manifest verification, and immutable
  upload. Credential-bearing local artifacts and the temporary partition-table
  capture were removed.
- This replaces the stock application and restoring it later requires Seeed's
  factory image. It does not complete E1001 qualification, interrupted-write,
  enrollment, rollback, or OTA HIL; every production write gate stays closed.
  Full evidence is in
  `AT_A_GLANCE_E1002_CANDIDATE9_HIL_MILESTONE_2026-08-31.md`.

## Recent Saved Views / Custom Splits Release

- Saved Views is a first-class Email Sidebar section, command-palette category,
  and `G V` destination. A valid structured search can be saved, reopened with
  its exact optional account, renamed, edited, reordered, or explicitly deleted.
- The private/no-store API persists only a bounded name, validated query,
  optional owned account, order, revision, and idempotency identity. Owner-row
  locking, exact revisions, authoritative reorder snapshots, and fail-closed
  missing-account behavior prevent cross-user or silent concurrent changes.
- Opening a view updates account, mailbox, and query as one session-only Inbox
  snapshot; queries never enter navigation URLs or browser storage. Auth changes
  purge the collection and late responses cannot publish into a new identity.
- Generated desktop and 390x844 acceptance passed create/open/modified/edit,
  reorder/delete, retry/conflict recovery, `G V`, command-palette navigation,
  session isolation, and zero external/provider/mail/calendar mutations. One
  independent P0/P1 review found and fixed stale survivor revisions after
  delete; the mobile run found and fixed the off-canvas editor containing block.
- Exact migration `f9a0b1c2d3e4 -> a0b1c2d3e4f5 -> f9a0b1c2d3e4 ->
  a0b1c2d3e4f5`, the one consolidated 782-backend/516-frontend/616-module gate,
  protected backup, production migration, API replacement, frontend build, and
  signed-in read-only postflight all passed. Production started with zero rows.

## Recent First-class Contacts Release

- Contacts is the first More item, command-palette target, and `G P`
  destination. Desktop list/detail and mobile list→profile/Back flows expose
  exact account, search, relationship filters, observed dates/counts, corpus
  coverage, loading, empty, failure, Retry, Compose, and recent-thread actions.
- The server projects one account's newest 4,000 eligible synchronized metadata
  rows, excluding Draft, Spam, Trash, Bcc-only, malformed, and every owned
  address. It uses opaque account/user keys and never returns message content.
- Browser acceptance passed anchored More, desktop, 390×844, delayed account
  isolation, empty/error/retry, and exact chronological thread opening with
  zero diagnostics or generated mutations. Independent review fixed one
  sender-metadata poison path and returned SHIP.
- The consolidated gate passed 770 backend tests with 75 expected skips, all
  509 frontend tests, and a 612-module build. Production is exact/clean at the
  runtime, all seven services/health are healthy, anonymous Contacts access is
  401, and signed-in route QA opened no profile or mail. Full evidence is in
  `CONTACT_PROFILES_RELEASE_2026-08-31.md`.

## Recent First-class Per-account Signatures Release

- Settings → Writing now shows one explicit default-off signature card per
  connected account, with a rich editor, New/Replies/Forwards policy, revision
  conflict handling, loading/error/empty states, focus containment, and
  narrow-screen controls.
- Compose, reader reply, and Flow resolve the exact sender policy, freeze one
  immutable sanitized snapshot in durable draft authority, and keep authored
  content, signature, and quoted forward history separate. Remove/Restore
  changes the frozen applied state without re-reading live settings.
- Server rendering is body → signature → quote exactly once, bounded before any
  Gmail call. Legacy drafts stay unsigned, policy failure blocks Send until
  Retry or explicit Continue unsigned, and recent-draft lists omit signature
  content.
- Generated `.example.test` browser QA proved saved policy, Compose preview,
  working Remove/Restore, sender isolation, desktop and 390×844 containment,
  zero diagnostics, zero unexpected mutations, and zero external calls. The
  shared stacking fix keeps editor hitboxes from covering signature actions.
- The release gate passed 762 backend tests with 75 expected skips, all 500
  frontend tests, a 609-module build, exact e8/f9 migration round trip, and
  independent SHIP reviews. Production is healthy at f9 with zero signature
  rows. Full evidence is in
  `ACCOUNT_SIGNATURES_RELEASE_2026-08-31.md`.

## Recent Inline Snippet Expansion Release

- Compose, reader reply, and Flow now share a keyboard-first `;shortcut`
  suggestion menu. It activates only at a block start or after whitespace,
  ignores selections, composition, links, and code, and never auto-expands an
  async result.
- Every selection revalidates the live editor range and authenticated session,
  sanitizes rich content or uses the stored plain fallback, and enters one Undo
  transaction. Escape, caret movement, and empty/error states preserve the
  literal trigger; modifier chords cannot leak into Send or Send & Archive.
- Generated `.example.test` QA proved rich/plain insertion, hostile-markup
  sanitization, draft reopen continuity, A→B held-response rejection, zero
  sends/external calls, desktop placement, and 390×844 clamping. Independent
  P0/P1 review and user acceptance passed after the two P1 findings were fixed.
- The single consolidated post-freeze gate passed 734 backend tests with 66
  expected skips, all 470 frontend tests, and a 601-module production build.
  Full evidence is in
  `INLINE_SNIPPET_EXPANSION_RELEASE_2026-08-31.md`. Production built the same
  601 modules without restarting a service; all seven services and health are
  healthy, and Alembic remains `d7e8f9a0b1c2`.

## Recent Recipient Autocomplete Release

- One reusable accessible recipient field replaces delimiter-fragile Compose
  text boxes with canonical To/Cc/Bcc chips, quoted-comma-safe paste/manual
  parsing, cross-field duplicate protection, keyboard-first suggestions,
  removable 44-pixel targets, and responsive overflow containment.
- Suggestions use only a single 4,000-row recent metadata corpus from the
  selected active owned account, exclude all of the user's own addresses, and
  return no subject/body content. There is no Contacts scope, provider request,
  migration, or new dependency.
- Unfinished text remains local and blocks sender changes, draft save,
  navigation, and button/shortcut Send. Only committed chips enter durable
  autosave and outbound admission.
- Focused backend/frontend checks, generated `.example.test` audit, desktop and
  390×844 browser QA, one independent P0/P1 review, and independent user
  acceptance passed. The review's two P1 findings were fixed. The single
  consolidated post-freeze gate passed 734 backend tests with 66 expected
  skips, all 462 frontend tests, and a 598-module production build.
- Full behavior, validation, production, and rollback evidence is recorded in
  `RECIPIENT_AUTOCOMPLETE_RELEASE_2026-08-30.md`. Production built
  the same 598 modules; all seven services and public health are healthy,
  Alembic remains d7, and anonymous recipient lookup is 401.

## Recent Personal Snippets Release

- Every signed-in user can search and manage a private reusable writing library
  under Settings → Writing, then insert a rich or plain snapshot from Compose,
  reader, or Flow with `Cmd/Ctrl+;`.
- Stable client UUID creates, revision-checked full updates, non-disclosing
  deletes, owner/shortcut uniqueness, bounded content, and sanitized editor
  insertion keep retries, concurrent edits, and hostile markup safe.
- Final verification passed 727 backend tests with 66 expected skips, all 448
  frontend tests, a 595-module build, exact `c6 → d7 → c6 → d7` disposable
  migration coverage, generated-provider lifecycle/audit checks, desktop and
  narrow browser QA, and independent P0/P1 review. Full evidence is in
  `PERSONAL_SNIPPETS_RELEASE_2026-08-30.md`.

## Recent Universal Send & Archive Release

- Compose and reader replies now share one accessible Send options modal with
  immediate Send & Archive, scheduled archive-after-delivery, and
  `Cmd/Ctrl+Shift+Enter`; ordinary Send and new-message behavior are unchanged.
- The exact source and full reply provenance are validated at admission. One
  durable outbound stages one idempotent conversation-scoped mail action only
  after provider delivery confirmation. Undo/cancel/failure never archive.
- Final verification passed 715 backend tests with 56 expected skips, all 422
  frontend tests, a 588-module production build, generated `.example.test`
  provider/self-test and browser QA, and independent release review. Full
  evidence is in `UNIVERSAL_SEND_ARCHIVE_RELEASE_2026-08-30.md`. Production
  built the same 588 modules; all seven services and public health are healthy,
  Alembic remains `c6d7e8f9a0b1`, and anonymous outbound history is 401.

## Recent At a Glance Same-Port Browser Provisioning Release

- The first-class installer now retains the one selected port and exclusive Web
  Lock from exact four-segment flash/readback through reset, RET1 encrypted
  configuration/result, and activation polling. Raw Wi-Fi and device credential
  values remain browser-to-device; the API receives only hashes.
- Owner/same-origin pre-write cancellation supersedes only the exact attempt and
  candidate. A fresh old-generation handshake may safely retry; an observed
  target generation can reconcile one unique lost-result lineage without
  treating cable evidence as activation or replaying an uncertain write.
- Candidate.8 and its 31-case schema-2 HIL harness are exact on private firmware
  `main`; CI run `33349001516` passed. Application validation passed 716 backend
  tests with 65 expected skips, all 440 frontend tests, 29 disposable-PostgreSQL
  enrollment tests, and a 590-module build. Production remains locked with all
  enrollment/OTA tables empty and no serial chooser or device mutation. Full
  evidence is in
  `AT_A_GLANCE_RET1_BROWSER_PROVISIONING_RELEASE_2026-08-30.md`.

## Recent Focused/Split Inbox Release

- One PostgreSQL statement applies deterministic Focused/Other placement after
  exact conversation anchoring and before both section counts and pagination,
  preventing duplicate, missing, or drifting placement truth.
- The literal Inbox exposes visible Focused and Other sections, exact totals,
  stable reasons, responsive list/table presentation, persistent preference,
  and J/K, Shift+J/K, O, and Escape behavior. Generated Undo restores the exact
  row, selection, totals, and DOM focus.
- Final validation passed 696 backend tests with 56 expected skips, all 404
  frontend tests, fresh-c6 PostgreSQL placement/pagination checks, a 546-module
  build, independent review with no actionable P0–P2 findings, generated
  desktop/mobile browser QA, and authenticated aggregate-only production QA.
  Full evidence is in `FOCUSED_SPLIT_INBOX_RELEASE_2026-08-30.md`.

## Recent At a Glance Browser Transport & Owner Controls Release

- The browser installer now owns one user-selected Web Serial port under one
  exclusive Web Lock, probes exact ESP32-S3/flash/MAC identity, writes only the
  four signed preserve-config segments with erase-all disabled, reads every
  byte back, resets, and requires exact RET1 status-v2 identity on the same
  port. Existing signature, catalog, enrollment, revision, and HIL gates remain
  independent and default closed.
- Terminal Settings exposes read-only OTA capability blockers and per-device
  attempt history/detail plus owner-confirmed printed revision and cancellation
  only while an offer is still unstarted. It cannot create an offer, change
  rollout, fetch OTA artifacts, or write a device.
- Exact design/palette registries now validate every catalog declaration across
  Pillow, device, and browser rendering at import time. Existing output is
  pinned by exact pixel hashes; unknown values fail closed.
- Consolidated validation passed 101 focused backend checks, all 412 frontend
  tests, npm audit with zero vulnerabilities, and a 587-module build. Production
  remains at Alembic `c6d7e8f9a0b1`, with all seven services healthy, both OTA
  tables empty, and browser/OTA rollout gates false/empty. Full evidence is in
  `AT_A_GLANCE_BROWSER_TRANSPORT_RELEASE_2026-08-30.md`.

## Recent At a Glance OTA Control Plane Release

- Owner-idempotent attempts snapshot exact signed release, device, active
  credential, printed revision, source/target build and slot, fresh measured
  reserve, and deterministic cohort truth. Device lifecycle events append and
  project atomically; exact replay is safe and gaps remain non-promotion-quality.
- Candidate.7 adds the independently gated HTTPS/NVS coordinator, bounded
  content-addressed artifact verification, inactive-slot streaming, durable
  event replay, pending validation, and rollback/recovery reporting. All generic
  builds remain unkeyed and transport-disabled.
- Post-rebase validation passed 273 terminal/migration-head tests with 16
  expected skips; disposable PostgreSQL and `b5 → c6 → b5 → c6` passed. The
  protected production backup, deployment, empty-table/default-lock postflight,
  and remaining HIL gates are recorded in
  `AT_A_GLANCE_OTA_CONTROL_PLANE_RELEASE_2026-08-30.md`.

## Recent Conversation-First Inbox Release

- PostgreSQL now returns one exact owned-account conversation row after grouping
  and counting, with truthful totals, aggregate unread/star/attachment/label
  state, and active-Snooze exclusion in the ordinary Inbox query.
- The reader expands the full chronological account-scoped thread. List, table,
  bulk, reader, and keyboard actions use server-expanded durable conversation
  scope with Undo/retry/replay and later-intent-safe rollback.
- Final checks passed 684 backend tests with 51 intentional skips, all 392
  frontend tests, an eight-test disposable PostgreSQL gate, a 545-module build,
  and generated desktop/mobile browser QA with zero provider calls, rejected
  mutations, unknown routes, or console warnings/errors. Production built the
  same 545 modules; all services, health, authentication, and read-only row
  semantics passed with no post-start warning entries. Full evidence is in
  `CONVERSATION_FIRST_INBOX_RELEASE_2026-08-30.md`.

## Recent At a Glance Firmware Protocol & Installer Foundation Release

- Candidate.6 exposes a reset-only bounded RET1 status-v2 recovery window,
  recognizes a strict OTA1 offer without acting on it, and ships an executable
  E1001/E1002 qualification plan that requires bounded hashed evidence for all
  18 physical cases.
- The first-class At a Glance page now presents exact signed package/model/
  printed-revision gates, hashes all four preserve-config artifacts before any
  future connection, re-hashes prepared bytes at the write boundary, and
  distinguishes safe pre-write cancellation from recovery-required state.
- That foundation preceded the now-deployed gated Web Serial adapter; device
  access still cannot begin without signed, server-qualified, physically
  qualified release evidence. Consolidated terminal checks passed 261 backend
  tests with 12 expected skips, 59 frontend tests, a 541-module local build,
  and the exact firmware release gate. Full evidence is in
  `AT_A_GLANCE_FIRMWARE_PROTOCOL_INSTALLER_RELEASE_2026-08-30.md`.

## Recent Gmail Labels & Move Release

- Existing synchronized Gmail user labels are first-class across list, table,
  bulk, reader, `L`, and commands. Color chips use the owned account catalog;
  mixed-account and system-label mutations fail closed.
- Label actions expand across existing synchronized conversation messages.
  Literal-Inbox-only Move applies the destination and archives, active custom
  label removal drops the row, and accepted count, Undo, retry, focus, and lost
  response recovery stay durable.
- Consolidated validation passed 623 backend and 354 frontend tests, a
  539-module build, disposable PostgreSQL and migration gates, and generated
  desktop/mobile browser QA with zero provider calls. Full evidence is in
  `LABELS_AND_MOVE_RELEASE_2026-08-30.md`.

## Recent Universal Snooze Release

- Email exposes first-class **Snoozed** with one accessible picker across
  Inbox, reader, Flow, keyboard `H`, and commands. Explicit zoned quick/custom
  times, DST gap/fold handling, always/if-no-reply conditions, Undo,
  reschedule, Return now, Cancel, narrow layout, and focus recovery are live.
- Snooze is conversation-scoped and PostgreSQL-authoritative. Current Inbox
  siblings archive together, a later manual placement wins every return race,
  Cancel restores original placement, scheduled/explicit return adds Inbox,
  fresh sync gates the no-reply decision, and terminal provider failures
  release the active-conversation guard.
- Consolidated validation passed 603 backend and 335 frontend tests, a
  534-module build, 8 disposable-PostgreSQL lifecycle/race tests, the exact
  migration roundtrip, and generated desktop/mobile browser QA with zero
  provider calls. Full evidence and rollback boundaries are in
  `UNIVERSAL_SNOOZE_RELEASE_2026-08-30.md`.

## Recent First-Class At a Glance Release

- The primary `?page=at-a-glance` destination is live with catalog-driven
  view/design/profile selection, canonical previews, direct navigation, and
  terminal connection/battery/charge summaries.
- The everyday route consumes a credential-free, owner-scoped read API. Scoped
  HTML links and all terminal/firmware mutations remain in Settings.
- Consolidated checks passed 561 backend and 307 frontend tests; production
  built 526 modules. Full behavior, production, and rollback evidence is in
  `AT_A_GLANCE_FIRST_CLASS_RELEASE_2026-08-30.md`.

## Recent At a Glance Terminal Recovery-Evidence Release

- Firmware candidate.5 measures a bounded seven-sample battery burst, proves
  the complete runtime A/B table and source build identity, and validates or
  rolls back a pending image before enrollment, display, network, restart, or
  sleep work.
- The application rejects explicitly invalid battery bursts and parses strict
  RET1 status v2 identity. Candidate.4 status v1 stays compatible but cannot be
  treated as recovery-success evidence.
- Generic artifacts and every browser/OTA write path remain disabled and
  unkeyed pending physical E1001/E1002 qualification. Full evidence and
  rollback boundaries are in
  `AT_A_GLANCE_TERMINAL_RECOVERY_EVIDENCE_RELEASE_2026-08-30.md`.

## Recent Durable Replies Release

- Reader and Flow replies now commit locally before remote debounce, recover
  across close/reload/offline/cross-device use, and hand the same stable reply
  identity to full Compose.
- Drafts exposes a responsive metadata-only **Continue writing** surface.
  Navigation, mail actions, send, discard, and authentication transitions fail
  closed while reply durability or ownership is unresolved.
- The release was migration-free. Full checks, disposable PostgreSQL,
  generated-provider failure scenarios, and desktop/mobile browser QA passed;
  real production mail remained read-only.
- Complete behavior, code, verification, production, and rollback evidence is
  in `DURABLE_INLINE_REPLIES_RELEASE_2026-08-30.md`.

## Recent Scheduled Send Release

- Compose, reader replies, and Flow now share an accessible split Send control
  with explicit zoned quick choices and DST-safe custom times.
- Scheduled mail survives reload and device changes in a persistent manager
  with **Send now** and **Cancel & edit**. Cancel atomically restores the exact
  durable draft; Flow's archive-after-send intent is also server-durable.
- The release added no migration. Consolidated checks passed 563 backend and
  313 frontend tests; 13 disposable-PostgreSQL lifecycle tests and generated
  desktop/narrow browser QA also passed without real provider operations.
- Complete behavior, API, safety, verification, production, and rollback
  evidence is in `SCHEDULED_SEND_RELEASE_2026-08-30.md`.

## Recent Calendar Reliability Fix

- The recurring post-reauthorization Calendar failure was caused by Gmail
  narrowing the access token shared with Calendar during refresh.
- Runtime scopes are now centralized and derived from the account's recorded
  grant. Legacy Gmail-only accounts remain supported without inventing a
  Calendar grant.
- Remaining OAuth hardening is to validate a retained refresh grant explicitly
  and add compare-and-swap protection against stale token persistence; neither
  weakens the direct deployed recurrence fix.

## Historical Secure Terminal Enrollment Release

- The default-locked secure terminal enrollment foundation was introduced at
  runtime `8ff01848a2be2818dfd9eb88b84be9aab4befb0a`, with terminal revision
  `f3a4b5c6d7e8`.
- Full application checks, the exact migration cycle, deterministic PostgreSQL
  contention/lifecycle tests, Caddy validation, secret/diff review, and
  authenticated read-only production QA passed. The locked browser exposed no
  serial or write operation and left all enrollment state untouched.
- Full evidence and rollback boundaries are in
  `SECURE_TERMINAL_ENROLLMENT_FOUNDATION_RELEASE_2026-08-30.md`.

## Paused Terminal Queue

- Retain the candidate.9 E1002 DIO record and the bounded E1001/E1002 legacy
  candidate.16 OTA evidence. During the pause, do not widen either into a
  browser or generic rollout claim. A later coherent HIL batch must still cover
  RET1, trusted TLS, A/B partition migration, interruption, pending-image
  validation, rollback, preserve-config, and ROM recovery. E1004 remains
  blocked and single-slot.
- After complete HIL, use the offline promotion tool with a protected signing
  key, pin only its public key and positive catalog generation, and qualify the
  exact printed revisions before changing the browser gate.
- Keep RET1 provisioning and OTA rollout separately locked until their own
  interruption/recovery evidence is complete; browser-flash qualification must
  not imply OTA eligibility.

## Safety Constraints

- Production enrollment and OTA defaults are false/empty. Do not generate or
  stage the online P-256 private key, signed schema-2 release, positive catalog
  generation, browser trust key, or either HIL allowlist before qualification.
- Firmware release signing stays offline and independent from the future online
  enrollment key. Neither private key belongs in Git, browser code, artifacts,
  application logs, or progress documents.
- The shipped browser may request a port and fetch/hash firmware bytes only
  after exact
  signature, schema, model, printed-revision, preservation, and server-side
  qualification gates all pass. The current catalog cannot pass those gates,
  and production renders no Wi-Fi inputs or enabled Connect action. The build
  contains no erase-all path, trusted release key, or qualified catalog.
- Physical cable observation is not hardware attestation. MAC, model, chip
  revision, and firmware version are self-reported inventory fields.
- Real production mail and calendars remain read-only during terminal QA.
