# Auth Email Rollout

This repo now includes a prefetch-safe auth email flow:

- `apps/morpheus-studio` sends auth redirects to `/auth/confirm`
- auth emails should send users to `/auth/action` first
- `/auth/action` only opens the real Supabase verification URL after an explicit click
- `/auth/confirm` consumes the token and normalizes the browser back to `/` or `/update-password`

## Redirect URLs to allow in Supabase

Production:

- `https://app.morpheuswire.io/auth/confirm`
- `https://app.morpheuswire.io/update-password`
- `https://app.morpheuswire.io/**` only if you intentionally want wildcard coverage

Preview / fallback:

- `https://web-production-8fa2c.up.railway.app/auth/confirm`
- `https://web-production-8fa2c.up.railway.app/update-password`

Local:

- `http://127.0.0.1:5173/auth/confirm`
- `http://127.0.0.1:5173/update-password`
- `http://localhost:5173/auth/confirm`
- `http://localhost:5173/update-password`

## Enable the send-email hook

1. Set secrets in Supabase:
   - `RESEND_API_KEY`
   - `SEND_EMAIL_HOOK_SECRET`
   - `SUPABASE_URL`
   - `SUPPORT_EMAIL`
   - optional: `AUTH_FROM_EMAIL`
2. Deploy the hook:

```bash
supabase functions deploy send-email --no-verify-jwt
```

3. In Supabase Auth Hooks, enable `Send Email` and point it to the deployed `send-email` function.
4. Disable link tracking in the email provider if it rewrites links.

## Notes

- The hook sends both `html` and `text` bodies through Resend.
- The HTML email does not depend on external images.
- The text body includes the same handoff URL plus the OTP code for support-assisted recovery.
