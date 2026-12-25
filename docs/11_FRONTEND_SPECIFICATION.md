# 11 — Frontend Specification

## 1. Stack

React, TypeScript, Vite, Tailwind CSS, and a typed API client generated from or validated against FastAPI OpenAPI.

## 2. Main screens

### Dashboard
- recent repositories
- recent tasks
- indexing status
- task status summaries

### Repository detail
- repository metadata
- file tree
- indexing status
- ask-repository input
- recent investigations

### Task detail
- task description
- workflow timeline
- plan and evidence
- tool activity summaries
- generated patch
- test results
- approval controls

### Settings
- local model configuration
- repository exclusions
- approved test profiles
- GitHub connection status
- data retention settings

## 3. UX principles

- Clearly distinguish model-generated claims from tool-verified evidence.
- Show source paths and line references.
- Show when the system is waiting for approval.
- Make destructive or remote actions visually explicit.
- Provide cancel and retry controls where safe.
- Never display secrets or raw credentials.
- Make errors actionable and avoid exposing stack traces.

## 4. State management

Keep server state in a query/cache layer and local UI state in component or feature state. Do not store authentication secrets in localStorage. Prefer secure, appropriately configured cookies for browser sessions.

## 5. Accessibility

Use semantic HTML, keyboard navigation, visible focus, accessible labels, sufficient contrast, and clear status announcements.

## 6. Initial UI milestone

Build a functional dashboard, repository registration form, task submission form, task timeline, approval view, and diff display before adding advanced visualisations.
