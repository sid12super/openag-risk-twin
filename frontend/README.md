# OpenAg Risk Twin — dashboard

Next.js dashboard for the corn risk twin. Three views: forecast cone, scenario note, and model card.

## Local development

```bash
# from the repo root, with the API already running on :8000
cd frontend
npm ci
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev
```

Open [http://localhost:3000](http://localhost:3000). If `NEXT_PUBLIC_API_URL` is unset, the app calls the deployed API at `https://openag-risk-twin.onrender.com`.

## Checks

```bash
npm run typecheck
npm run lint
npm run build
```
