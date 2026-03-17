# TS-Courser Alpha Notes

## Current Branch
- Active rebuild branch: `alpha/0.1.1`
- `main` stays as the stable pre-rebuild branch.

## Product Repositioning
- The project is being rebuilt from a course-learning MVP into a campus knowledge-sharing and note-sharing platform.
- Alpha scope focuses on reusable notebook publishing instead of teacher-managed courses.

## Alpha V1 Scope
- Unified account system for all users.
- Admins manage platform taxonomy and moderation from Django admin.
- Any authenticated user can create and manage their own notebooks.
- Public users can browse published notebooks and read note content.
- A creator center replaces the previous teacher dashboard.

## Reuse Strategy
- Reuse Django monolith structure, auth, uploads, profile system, and the existing 3-level content hierarchy.
- Prefer adapting `Course -> Section -> Episode` into notebook semantics before introducing brand new subsystems.
- Remove teacher-only product language and object visibility rules.

## Security Baseline
- Keep Django autoescaping on by default.
- Do not render raw user HTML directly.
- Escape user-authored markdown before rendering it into HTML.
- Enforce object-level ownership checks in creator views.
- Keep CSRF protection on all mutating requests.
- Validate uploaded files by type and size.

## Delivery Rules
- Make incremental commits on `alpha/0.1.1` after each completed part.
- Stop this implementation round only after tests are written and passing.
- Use `uv` for Python commands. Prefer a workspace-local cache directory if needed.
