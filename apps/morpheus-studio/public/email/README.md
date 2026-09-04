logo-icon.png is a copy of ../favicon-512.png. Transactional email
(core/email_shell.py, supabase/functions/send-email, supabase/templates)
loads it by URL because mail clients do not render SVG. Re-copy after a
favicon change.
