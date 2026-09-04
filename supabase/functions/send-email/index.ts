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
const supportEmail = Deno.env.get("SUPPORT_EMAIL") ?? "info@morpheuswire.io";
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

const appUrl = (Deno.env.get("APP_URL") ?? "https://app.morpheuswire.io").replace(/\/+$/, "");

const BRAND = {
  purple: "#6f5cff",
  cyan: "#4dc9ff",
  ink: "#111827",
  inkSoft: "#4b5563",
  inkMuted: "#6b7280",
  line: "#e4e8ef",
  pageBg: "#f3f5f9",
  cardBg: "#ffffff",
  panelBg: "#f7f8fb",
};

interface ActionCopy {
  kicker: string;
  subject: string;
  intro: string;
  cta: string;
  why: string;
}

function actionCopy(action: EmailActionType | "unknown"): ActionCopy {
  const scanner = " The link opens a short handoff page first, so mail scanners cannot use it before you do.";
  switch (action) {
    case "signup":
      return {
        kicker: "Welcome",
        subject: "Confirm your account",
        intro: "Thanks for joining Morpheus Wire. Confirm your email address to open the studio." + scanner,
        cta: "Confirm my email",
        why: "If you did not create a Morpheus Wire account, you can ignore this email.",
      };
    case "recovery":
      return {
        kicker: "Password reset",
        subject: "Reset your password",
        intro: "Use the button below to choose a new password for your Morpheus Wire account." + scanner,
        cta: "Choose a new password",
        why: "If you did not ask for a reset, ignore this email. Your password stays the same.",
      };
    case "invite":
      return {
        kicker: "Invitation",
        subject: "You are invited to Morpheus Wire",
        intro: "Someone has invited you to create projects in the Morpheus Wire studio. Accept the invitation to set up your account." + scanner,
        cta: "Accept invitation",
        why: "If you were not expecting an invitation, you can ignore this email.",
      };
    case "magiclink":
    case "magic_link":
      return {
        kicker: "Sign in",
        subject: "Your sign-in link",
        intro: "Here is the link you asked for to sign in to Morpheus Wire without a password." + scanner,
        cta: "Sign in to Morpheus Wire",
        why: "If you did not request this link, you can ignore this email.",
      };
    case "email_change":
      return {
        kicker: "Email change",
        subject: "Confirm your new email address",
        intro: "You asked to change the email address on your Morpheus Wire account. Confirm to finish." + scanner,
        cta: "Confirm email change",
        why: "If you did not request this change, contact support right away.",
      };
    case "reauthentication":
      return {
        kicker: "Security check",
        subject: "Confirm it is you",
        intro: "Confirm this sensitive account change from the link below, or enter the one-time code in the studio." + scanner,
        cta: "Confirm it is me",
        why: "If you did not request this, you can ignore this email.",
      };
    default:
      return {
        kicker: "Account",
        subject: "Continue with Morpheus Wire",
        intro: "Use the button below to continue the step you started in the studio." + scanner,
        cta: "Continue",
        why: "If you did not start this, you can ignore this email.",
      };
  }
}

function actionLabel(action: EmailActionType | "unknown") {
  return actionCopy(action).subject;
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

// Same shell as core/email_shell.py: tables, inline styles, hosted PNG logo
// with alt text, solid colour fallbacks beside gradients, hidden preheader.
function renderEmail(to: string, action: EmailActionType | "unknown", handoffUrl: string, otpCode: string): RenderedEmail {
  const copy = actionCopy(action);
  const subject = copy.subject;
  const support = escapeHtml(supportEmail);
  const href = escapeHtml(handoffUrl);
  const code = escapeHtml(otpCode);
  const safeTo = escapeHtml(to);
  const iconUrl = `${appUrl}/email/logo-icon.png`;
  const year = new Date().getUTCFullYear();

  const html = `<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta name="color-scheme" content="light">
    <title>${escapeHtml(subject)}</title>
  </head>
  <body style="margin:0;padding:0;background:${BRAND.pageBg};font-family:-apple-system,'Segoe UI',Helvetica,Arial,sans-serif;">
    <div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent;">${escapeHtml(copy.intro)}</div>
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" bgcolor="${BRAND.pageBg}" style="background:${BRAND.pageBg};">
      <tr>
        <td align="center" style="padding:32px 16px;">
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:600px;">
            <tr>
              <td bgcolor="${BRAND.purple}" style="height:6px;line-height:6px;font-size:6px;border-radius:18px 18px 0 0;background:${BRAND.purple};background-image:linear-gradient(90deg,${BRAND.purple},${BRAND.cyan});">&nbsp;</td>
            </tr>
            <tr>
              <td bgcolor="${BRAND.cardBg}" style="background:${BRAND.cardBg};border:1px solid ${BRAND.line};border-top:0;border-radius:0 0 18px 18px;">
                <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                  <tr>
                    <td style="padding:28px 36px 4px;">
                      <table role="presentation" cellspacing="0" cellpadding="0">
                        <tr>
                          <td style="padding-right:12px;vertical-align:middle;"><a href="${appUrl}" style="text-decoration:none;"><img src="${iconUrl}" width="44" height="44" alt="Morpheus Wire" style="display:block;width:44px;height:44px;border:0;outline:none;"></a></td>
                          <td style="vertical-align:middle;"><a href="${appUrl}" style="text-decoration:none;font-size:20px;font-weight:700;letter-spacing:-0.01em;color:${BRAND.ink};">Morpheus Wire</a><br><span style="font-size:11px;letter-spacing:0.18em;text-transform:uppercase;color:${BRAND.purple};">Dream. Connect. Build.</span></td>
                        </tr>
                      </table>
                    </td>
                  </tr>
                  <tr>
                    <td style="padding:20px 36px 8px;">
                      <p style="margin:0 0 10px;font-size:11px;letter-spacing:0.16em;text-transform:uppercase;font-weight:700;color:${BRAND.purple};">${escapeHtml(copy.kicker)}</p>
                      <h1 style="margin:0 0 12px;font-size:26px;line-height:1.25;font-weight:700;color:${BRAND.ink};">${escapeHtml(subject)}</h1>
                      <p style="margin:0 0 24px;font-size:16px;line-height:1.65;color:${BRAND.inkSoft};">${escapeHtml(copy.intro)}</p>
                      <table role="presentation" cellspacing="0" cellpadding="0" style="margin:0 0 18px;">
                        <tr>
                          <td align="center" bgcolor="${BRAND.purple}" style="border-radius:999px;background:${BRAND.purple};background-image:linear-gradient(90deg,${BRAND.purple},${BRAND.cyan});">
                            <a href="${href}" style="display:inline-block;padding:14px 28px;font-size:15px;font-weight:700;color:#ffffff;text-decoration:none;border-radius:999px;">${escapeHtml(copy.cta)}</a>
                          </td>
                        </tr>
                      </table>
                      <p style="margin:0 0 24px;font-size:13px;line-height:1.7;color:${BRAND.inkMuted};">If the button does not open, copy this link into your browser:<br><a href="${href}" style="color:${BRAND.purple};word-break:break-all;">${href}</a></p>
                      <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="margin:0 0 24px;">
                        <tr>
                          <td bgcolor="${BRAND.panelBg}" align="center" style="padding:18px;border:1px solid ${BRAND.line};border-radius:12px;background:${BRAND.panelBg};">
                            <p style="margin:0 0 6px;font-size:12px;letter-spacing:0.08em;text-transform:uppercase;color:${BRAND.inkMuted};">One-time code for support-assisted recovery</p>
                            <p style="margin:0;font-size:28px;letter-spacing:0.22em;font-weight:700;color:${BRAND.ink};font-family:Menlo,Consolas,monospace;">${code}</p>
                          </td>
                        </tr>
                      </table>
                      <p style="margin:0 0 18px;font-size:13px;line-height:1.7;color:${BRAND.inkMuted};">Sent to ${safeTo}.</p>
                    </td>
                  </tr>
                  <tr>
                    <td style="padding:0 36px;"><div style="height:1px;line-height:1px;font-size:1px;background:${BRAND.line};">&nbsp;</div></td>
                  </tr>
                  <tr>
                    <td style="padding:20px 36px 28px;">
                      <p style="margin:0 0 10px;font-size:13px;line-height:1.7;color:${BRAND.inkMuted};">Questions? Reply to this email or write to <a href="mailto:${support}" style="color:${BRAND.purple};">${support}</a>.</p>
                      <p style="margin:0 0 10px;font-size:12px;line-height:1.7;color:${BRAND.inkMuted};">${escapeHtml(copy.why)}</p>
                      <table role="presentation" cellspacing="0" cellpadding="0" style="margin-top:6px;">
                        <tr>
                          <td style="padding-right:8px;vertical-align:middle;"><img src="${iconUrl}" width="20" height="20" alt="" style="display:block;width:20px;height:20px;border:0;"></td>
                          <td style="font-size:12px;line-height:1.6;color:${BRAND.inkMuted};vertical-align:middle;">Morpheus Wire · <a href="https://morpheuswire.io" style="color:${BRAND.inkMuted};">morpheuswire.io</a> · © ${year}</td>
                        </tr>
                      </table>
                    </td>
                  </tr>
                </table>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>`;

  const text = [
    "MORPHEUS WIRE",
    copy.kicker,
    "",
    subject,
    "",
    copy.intro,
    "",
    `${copy.cta}: ${handoffUrl}`,
    "",
    `One-time code for support-assisted recovery: ${otpCode}`,
    "",
    `Sent to ${to}.`,
    `Questions? Write to ${supportEmail}.`,
    copy.why,
    "",
    "Morpheus Wire · https://morpheuswire.io",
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
