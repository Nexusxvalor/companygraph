# CompanyGraph — private web MVP

A private, single-user-ready company website research workspace:
- Next.js frontend with Supabase email/password authentication
- React Flow company graph
- FastAPI crawler service
- Supabase Postgres projects with Row Level Security
- Evidence links from extracted activity categories back to crawled pages

## Architecture

- `web/`: Next.js App Router, Supabase Auth, React Flow graph.
- `api/`: FastAPI crawler. Requires a valid Supabase access token.
- `supabase/schema.sql`: projects table and owner-only RLS policies.

## Local setup

### 1) Create a Supabase project
Create a project at https://supabase.com. In Project Settings → API, copy:
- Project URL
- anon/public key

Run `supabase/schema.sql` in the Supabase SQL Editor.

### 2) Start the crawler API
```bash
cd api
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Fill SUPABASE_URL and SUPABASE_ANON_KEY
uvicorn app:app --reload --port 8000
```

### 3) Start the web app
```bash
cd web
npm install
cp .env.example .env.local
# Fill the Supabase URL/key and API URL
npm run dev
```
Open http://localhost:3000 and create your account.

## Deploy privately

1. Push this folder to a private GitHub repository.
2. Deploy `web/` to Vercel. Set:
   - `NEXT_PUBLIC_SUPABASE_URL`
   - `NEXT_PUBLIC_SUPABASE_ANON_KEY`
   - `NEXT_PUBLIC_CRAWLER_API_URL` (your deployed API URL)
3. Deploy `api/` as a Python web service on Render or Railway. Set:
   - `SUPABASE_URL`
   - `SUPABASE_ANON_KEY`
   - `ALLOWED_ORIGINS` to your exact Vercel domain
   - `MAX_CRAWL_PAGES=40`
4. In Supabase Auth settings, enable email/password and configure the site URL and redirect URLs for your deployed domain.
5. Keep the GitHub repository private. Require email confirmation if desired.

## Important deployment note

This source package is ready for configuration and deployment, but it is not already hosted. You must create/connect your own Supabase, Vercel and API-hosting accounts and supply their environment variables. Never commit `.env` or `.env.local`.

## MVP limitations

- HTML pages only; PDFs and annual reports are not yet parsed.
- Activity matches are research leads, not final functional classifications.
- The crawler stays on the submitted hostname, limits page count/depth and checks robots.txt.
- Add stronger egress/network protections and rate limiting before exposing the crawler to untrusted users.
