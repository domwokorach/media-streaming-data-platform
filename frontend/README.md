# Frontend

React + TypeScript + Tailwind v4 + shadcn/ui + ReUI. Built into `../dashboard/web/react` (committed). See [../docs/FRONTEND.md](../docs/FRONTEND.md).

```bash
pnpm install && pnpm dev     # needs the FastAPI app on 127.0.0.1:8051
pnpm typecheck && pnpm test && pnpm build
```
Add more ReUI blocks with `pnpm dlx shadcn@latest add @reui/<block>` (registry configured in `components.json`).
