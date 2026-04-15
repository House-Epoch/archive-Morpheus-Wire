import { Webhook } from "https://esm.sh/standardwebhooks@1.0.0";

type EmailActionType =
  | "signup"
  | "recovery"
  | "invite"
  | "magiclink"
  | "magic_link"
  | "email_change"
  | "reauthentication";

interface HookUser {
  email: string;
  new_email?: string;
}

interface EmailData {
  token: string;
  token_hash: string;
  redirect_to: string;
  email_action_type: EmailActionType | string;
  site_url: string;
  token_new?: string;
  token_hash_new?: string;
}

interface HookPayload {
  user: HookUser;
  email_data: EmailData;
}

interface RenderedEmail {
  to: string;
  subject: string;
  html: string;
  text: string;
}

const resendApiKey = Deno.env.get("RESEND_API_KEY") ?? "";
const hookSecret = (Deno.env.get("SEND_EMAIL_HOOK_SECRET") ?? "").replace("v1,whsec_", "");
const supabaseUrl = (Deno.env.get("SUPABASE_URL") ?? "").replace(/\/+$/, "");
const supportEmail = Deno.env.get("SUPPORT_EMAIL") ?? "info@houseepoch.com";
const fromAddress = Deno.env.get("AUTH_FROM_EMAIL") ?? "Morpheus Wire <io@morpheuswire.io>";

function escapeHtml(value: string) {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function normalizeAction(action: string): EmailActionType | "unknown" {
  if (
    action === "signup" ||
    action === "recovery" ||
    action === "invite" ||
    action === "magiclink" ||
    action === "magic_link" ||
    action === "email_change" ||
    action === "reauthentication"
  ) {
    return action;
  }
  return "unknown";
}

function actionLabel(action: EmailActionType | "unknown") {
  switch (action) {
    case "signup":
      return "Confirm your account";
    case "recovery":
      return "Reset your password";
    case "invite":
      return "Accept your invite";
    case "magiclink":
    case "magic_link":
      return "Sign in to Morpheus Wire";
    case "email_change":
      return "Confirm your email change";
    case "reauthentication":
      return "Confirm sensitive account change";
    default:
      return "Continue your Morpheus Wire access flow";
  }
}

function actionBody(action: EmailActionType | "unknown") {
  switch (action) {
    case "signup":
      return "Finish confirming your approved account before entering the studio.";
    case "recovery":
      return "Start a controlled password reset. The verification token is only consumed after you continue from the handoff page.";
    case "invite":
      return "Accept the invite and finish creating your account.";
    case "magiclink":
    case "magic_link":
      return "Continue the sign-in flow from a prefetch-safe handoff page.";
    case "email_change":
      return "Confirm the requested email change from a protected handoff page.";
    case "reauthentication":
      return "Complete the required reauthentication step to continue.";
    default:
      return "Continue the current authentication step from a protected handoff page.";
  }
}

function buildVerifyUrl(tokenHash: string, action: string, redirectTo: string) {
  const verifyUrl = new URL("/auth/v1/verify", `${supabaseUrl}/`);
  verifyUrl.searchParams.set("token", tokenHash);
  verifyUrl.searchParams.set("type", action);
  verifyUrl.searchParams.set("redirect_to", redirectTo);
  return verifyUrl.toString();
}

function buildHandoffUrl(verifyUrl: string, action: string, redirectTo: string) {
  const origin = new URL(redirectTo).origin;
  const handoffUrl = new URL("/auth/action", origin);
  handoffUrl.searchParams.set("type", action);
  handoffUrl.searchParams.set("confirmation_url", verifyUrl);
  return handoffUrl.toString();
}

function renderEmail(to: string, action: EmailActionType | "unknown", handoffUrl: string, otpCode: string): RenderedEmail {
  const subject = actionLabel(action);
  const summary = actionBody(action);
  const safeSupportEmail = escapeHtml(supportEmail);
  const safeHandoffUrl = escapeHtml(handoffUrl);
  const safeOtpCode = escapeHtml(otpCode);
  const safeTo = escapeHtml(to);

  const html = `<!doctype html>
<html lang="en">
  <body style="margin:0;padding:0;background:#07111b;color:#f4f8fb;font-family:Inter,Arial,sans-serif;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#07111b;padding:32px 16px;">
      <tr>
        <td align="center">
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:640px;background:#0d1824;border:1px solid #193042;border-radius:20px;overflow:hidden;">
            <tr>
              <td style="padding:32px 32px 20px;background:linear-gradient(135deg,#0d1824 0%,#13293c 100%);border-bottom:1px solid #193042;">
                <div style="display:inline-block;padding:10px 14px;border:1px solid rgba(255,255,255,0.12);border-radius:999px;font-size:11px;letter-spacing:0.18em;text-transform:uppercase;color:#d8eef7;">
                  Morpheus Wire
                </div>
                <h1 style="margin:20px 0 10px;font-size:30px;line-height:1.05;color:#ffffff;">${escapeHtml(subject)}</h1>
                <p style="margin:0;font-size:15px;line-height:1.6;color:#c7d7e5;">${escapeHtml(summary)}</p>
              </td>
            </tr>
            <tr>
              <td style="padding:28px 32px 12px;">
                <p style="margin:0 0 14px;font-size:14px;line-height:1.6;color:#c7d7e5;">This email was requested for <strong style="color:#ffffff;">${safeTo}</strong>.</p>
                <p style="margin:0 0 22px;font-size:14px;line-height:1.6;color:#c7d7e5;">Use the button below to continue. It opens a handoff page first, so security scanners do not consume the verification token before you do.</p>
                <table role="presentation" cellspacing="0" cellpadding="0" style="margin:0 0 22px;">
                  <tr>
                    <td align="center" bgcolor="#65d3ff" style="border-radius:999px;">
                      <a href="${safeHandoffUrl}" style="display:inline-block;padding:14px 22px;font-size:14px;font-weight:700;color:#031018;text-decoration:none;">Open secure handoff</a>
                    </td>
                  </tr>
                </table>
                <div style="margin:0 0 22px;padding:16px 18px;border-radius:16px;background:#09131d;border:1px solid #193042;">
                  <p style="margin:0 0 8px;font-size:11px;letter-spacing:0.14em;text-transform:uppercase;color:#8db9d0;">Fallback</p>
                  <p style="margin:0 0 10px;font-size:14px;line-height:1.6;color:#c7d7e5;">If your email client blocks rich formatting, copy this URL into the browser:</p>
                  <p style="margin:0;font-size:13px;line-height:1.7;word-break:break-all;color:#ffffff;">${safeHandoffUrl}</p>
                </div>
                <div style="margin:0 0 22px;padding:16px 18px;border-radius:16px;background:#09131d;border:1px solid #193042;">
                  <p style="margin:0 0 8px;font-size:11px;letter-spacing:0.14em;text-transform:uppercase;color:#8db9d0;">One-time code</p>
                  <p style="margin:0 0 10px;font-size:14px;line-height:1.6;color:#c7d7e5;">For support-assisted recovery, keep this code available:</p>
                  <p style="margin:0;font-size:22px;letter-spacing:0.18em;font-weight:700;color:#ffffff;">${safeOtpCode}</p>
                </div>
                <p style="margin:0;font-size:13px;line-height:1.7;color:#8db9d0;">Need help now? Contact <a href="mailto:${safeSupportEmail}" style="color:#d8eef7;">${safeSupportEmail}</a>.</p>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>`;

  const text = [
    `MORPHEUS WIRE`,
    ``,
    subject,
    summary,
    ``,
    `Requested for: ${to}`,
    `Open secure handoff: ${handoffUrl}`,
    `Support-assisted code: ${otpCode}`,
    `Need help? ${supportEmail}`,
  ].join("\n");

  return { to, subject, html, text };
}

async function sendEmail(message: RenderedEmail) {
  const response = await fetch("https://api.resend.com/emails", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${resendApiKey}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      from: fromAddress,
      to: [message.to],
      subject: message.subject,
      html: message.html,
      text: message.text,
    }),
  });

  if (!response.ok) {
    const payload = await response.text();
    throw new Error(payload || `Resend request failed with status ${response.status}`);
  }
}

function buildMessages(payload: HookPayload): RenderedEmail[] {
  const action = normalizeAction(payload.email_data.email_action_type);
  const redirectTo = payload.email_data.redirect_to || payload.email_data.site_url;
  const messages: RenderedEmail[] = [];

  if (action === "email_change" && payload.user.new_email && payload.email_data.token_hash_new) {
    const currentVerifyUrl = buildVerifyUrl(payload.email_data.token_hash_new, "email_change", redirectTo);
    const currentHandoffUrl = buildHandoffUrl(currentVerifyUrl, "email_change", redirectTo);
    messages.push(renderEmail(payload.user.email, action, currentHandoffUrl, payload.email_data.token));

    const newToken = payload.email_data.token_new || payload.email_data.token;
    const nextVerifyUrl = buildVerifyUrl(payload.email_data.token_hash, "email_change", redirectTo);
    const nextHandoffUrl = buildHandoffUrl(nextVerifyUrl, "email_change", redirectTo);
    messages.push(renderEmail(payload.user.new_email, action, nextHandoffUrl, newToken));
    return messages;
  }

  const verifyUrl = buildVerifyUrl(payload.email_data.token_hash, payload.email_data.email_action_type, redirectTo);
  const handoffUrl = buildHandoffUrl(verifyUrl, payload.email_data.email_action_type, redirectTo);
  messages.push(renderEmail(payload.user.email, action, handoffUrl, payload.email_data.token));
  return messages;
}

Deno.serve(async (request) => {
  if (request.method !== "POST") {
    return new Response("not allowed", { status: 400 });
  }

  if (!resendApiKey || !hookSecret || !supabaseUrl) {
    return new Response(
      JSON.stringify({ error: { http_code: 500, message: "Missing RESEND_API_KEY, SEND_EMAIL_HOOK_SECRET, or SUPABASE_URL." } }),
      { status: 500, headers: { "Content-Type": "application/json" } },
    );
  }

  try {
    const payloadText = await request.text();
    const headers = Object.fromEntries(request.headers);
    const webhook = new Webhook(hookSecret);
    const verified = webhook.verify(payloadText, headers) as HookPayload;
    const messages = buildMessages(verified);

    for (const message of messages) {
      await sendEmail(message);
    }

    return new Response(JSON.stringify({}), {
      status: 200,
      headers: { "Content-Type": "application/json" },
    });
  } catch (error) {
    const message = error instanceof Error ? error.message : "Email hook failed.";
    return new Response(
      JSON.stringify({ error: { http_code: 401, message } }),
      {
        status: 401,
        headers: { "Content-Type": "application/json" },
      },
    );
  }
});
