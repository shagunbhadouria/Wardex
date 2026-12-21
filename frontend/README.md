# Wardex Frontend

React 18 + TypeScript + Vite dashboard for the Wardex backend.

## Prerequisites

- Node.js 18+
- Backend running at http://localhost:8000 (see root README)

## Setup

```bash
cd frontend
cp .env.example .env
# edit .env if needed (VITE_API_URL, VITE_GOOGLE_CLIENT_ID)
npm install
```

## Run

```bash
npm run dev
```

Serves on http://localhost:3000.

## Build

```bash
npm run build
```

## Type check

```bash
npx tsc --noEmit
```

## Tests

```bash
npm run test
```

## Notes

- Tokens are kept in memory and sessionStorage, never localStorage.
- Access token refresh happens automatically on 401.