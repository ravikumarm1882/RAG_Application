# Account navigation and sign-out

## Sign out of this browser

Select **Sign out** in the top bar of the workspace or admin portal. The same control appears for users, admins and super admins. On small screens, look beside your initials. Save unsent messages first. Signing out ends the DocGems session shared by tabs in that browser profile.

## Sign out on all devices

1. Select your name or initials. Confirm the displayed name and role.
2. Choose **Sign out on all devices** and confirm. Cancel to keep working.
3. Wait for the signed-out message. Sign in again to start a new session.

This ends all current DocGems browser sessions for your account on this deployment. It does not sign you out of Google, revoke API keys or erase saved chats. On shared computers, also sign out of your Google account. Closing a tab or stopping the desktop launcher is not a substitute for signing out.

Google users can also choose **Privacy and security** to review devices and revoke a single other session. Browser labels are approximate. If a device is missing or uncertain, use the all-device option.

## Navigate the menu

| Control | What it opens |
| --- | --- |
| My profile | Display name and account settings for Google users |
| Preferences | Saved Private AI choices for signed-in Google users |
| Privacy and security | Google account session controls, history and retention |
| Admin portal | Administration for admins and super admins in the workspace |
| Appearance | Theme, text size and accessibility controls |
| Sign-in history | Recent account events, session durations and alerts |
| Session help | A quick guide to sign-out and expiry |

Password users see their username, appearance and session controls. Signing out everywhere affects that username, including when other users share its document index. Development and API-key access have no browser account menu.

Use Tab to reach your initials. Enter or Space toggles the menu. Down Arrow opens it and focuses the first available link or button. Use Tab and Shift + Tab to move. Escape closes the menu and restores focus to the account button.

## Expiry and troubleshooting

DocGems warns you when two minutes or less remain in your session. Dismissing the warning does not extend the session. Save drafts before expiry. Work already sent to the server may finish. The signed-out page asks you to sign in again.

Other tabs on the same site receive a sign-out signal. Visible tabs also check every minute and when they regain visibility. Offline or suspended tabs may display stale information until the browser resumes or reconnects. The server rejects revoked sessions on the next authenticated request.

If sign-out fails, reconnect and try again. A changed-session message means the browser session is different from the one the page loaded. Check the displayed account before trying again.

## Deployment

Apply [migration 012](migrations/012_session_audit.sql) after 011 for Supabase. See [sign-in history and audit controls](SIGN_IN_AUDIT.md) for optional retention and IP masking. Restart the application to serve the updated pages. Restarting the password deployment clears its in-memory sessions. Supabase deployments use the existing PostgreSQL sessions table.

The account menu uses a public session identifier to detect stale pages. The authentication cookie remains HttpOnly. For API integration details, see [Accounts](ACCOUNTS.md).
