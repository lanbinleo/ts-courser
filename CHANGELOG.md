# Changelog

All notable changes to this project will be documented in this file.

The format is based on Keep a Changelog and the project currently tracks alpha releases.

## [0.1.2-alpha] - Unreleased

- Start of the next alpha iteration.

## [0.1.1-alpha] - 2026-03-17

### Added
- Added Microsoft 365 authentication support, including Microsoft sign-in, organization-domain checks, and the account completion flow for first-time Microsoft users.
- Added Outlook mailbox verification and mock verification as selectable registration verification modes.
- Added in-site notifications with admin broadcast support, unread tracking, and a dropdown entry in the global navigation.
- Added public auth-entry toggles so admins can independently expose email-code registration, password login, and Microsoft login.
- Added a public user page alongside a richer personal center with published notebooks, learning list, preferred tracks, and language preference.
- Added localized welcome notifications for newly created accounts.
- Added persistent preferred UI language on the user model.

### Changed
- Refined auth behavior so the system verification mode controls registration requirements, while login methods remain independently configurable.
- Moved online user count into the footer and updated footer branding copy.
- Reworked the notebook and profile UI to better match the campus notebook-sharing positioning.
- Updated notebook creator links to point to public user pages.
- Replaced the notebook icon in navigation and notebook cards with the correct bookmark-style icon.
- Expanded lightweight i18n coverage across auth pages, profile pages, notifications, and admin configuration labels.
- Improved the note editor preview experience by capping preview height and enabling internal scrolling for long notes.

### Fixed
- Fixed dark-mode styling on notebook overview cards that previously rendered light backgrounds incorrectly.
- Fixed profile-language persistence so authenticated users now see their preferred language consistently across the site.
- Fixed admin configuration saving for the newly introduced auth-entry toggles.

### Tests
- Added and updated coverage for registration flows, Microsoft login behavior, welcome notifications, public profile pages, profile editing, configuration persistence, and notebook UI regressions.
- Full Django test suite passes for this release.

### Internal
- Started the `0.1.1` alpha iteration and synced the lockfile for the branch.

## [0.1.0-alpha] - 2026-03-17

### Added
- Rebuilt the app around notebook creators instead of the original course-learning MVP framing.
- Added creator-center workflows for notebook management, note editing, and creator applications.
- Added lightweight UI internationalization for core reader and creator pages.
- Added announcements to the notebook library homepage.
- Added upgraded quiz and note rendering with inline answers, cloze reveals, and richer markdown preview tooling.
- Added creator review workflows, moderation controls, rate limits, and upload safeguards for notebook publishing.

### Changed
- Refined publication flow and creator UX, including notebook overview presentation, creator dashboard flows, and improved editing affordances.
- Improved note rendering, quiz editing, and markdown helper tooling to better support reusable study content.

### Fixed
- Restored editor styling and corrected announcement rendering regressions introduced during the rebuild.

### Tests
- Added test coverage for creator access, markdown safety, creator review workflows, and upload safeguards.

### Internal
- Added alpha rebuild notes and supporting project documentation for the rebuilt product direction.
