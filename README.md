# Daily DevOps (4+ Years) Job Matcher, Recruiter Emailer & 10 AM IST Digest

Automated Python + GitHub Actions workflow that runs every morning before **10:00 AM IST**, collects **DevOps / SRE / Cloud / Platform (4+ years experience)** jobs from your **LinkedIn & Naukri.com job alert emails** (plus optional public DevOps JSON feeds), scores them against your resume, sends direct application emails where valid HR/recruiter emails exist, and delivers a clean **10:00 AM IST HTML summary email** with 1-click apply links and tailored cover letters.

## Project Structure

- `config.json` — IMAP, public feeds, recruiter emailer safety caps/dry-run, and 10 AM digest settings
- `profile/candidate_profile.json` — Your name, experience (`4.5` yrs), CTC, notice period, skills, and target locations
- `profile/resume.pdf` — Put your PDF resume here so recruiter emails attach it automatically
- `src/parsers/email_alerts.py` — Gmail IMAP parser for LinkedIn & Naukri.com job alert emails
- `src/parsers/public_feeds.py` — Optional Remotive & Arbeitnow DevOps JSON feed parsers
- `src/matcher.py` — Filters for DevOps + 4+ years experience, blocks `noreply`/platform emails, scores skill match, drafts tailored cover letters
- `src/emailer.py` — Sends recruiter emails (with PDF resume) and the daily 10 AM IST HTML digest
- `src/state.py` — Deduplicates jobs in `data/processed_jobs.json` so you don't get repeat listings or email the same HR twice
- `.github/workflows/daily_job_apply.yml` — Runs daily at `03:15 UTC` (**08:45 AM IST**) so your email arrives before **10:00 AM IST**

## Setup Steps

1. **Add your Resume & Details**
   - Put your PDF resume at `profile/resume.pdf`.
   - Fill in `profile/candidate_profile.json` with your details (name, email, phone, CTC, notice period, skills, locations).

2. **Turn On LinkedIn & Naukri Job Alerts (to your Gmail)**
   - On **LinkedIn**: Search `DevOps Engineer` (Experience: `Mid-Senior level`, Location: India/Remote) -> toggle **Job Alert: Daily**.
   - On **Naukri.com**: Search `DevOps` (Experience: `4` to `8` years) -> click **Create Job Alert (Daily)**.

3. **Create a Gmail App Password**
   - Enable 2-Step Verification on your Google Account.
   - Go to Google Account -> Security -> **App passwords** -> generate a 16-character App Password.

4. **Push to a Private GitHub Repo & Add Secrets**
   - Add these Repository Secrets under **Settings -> Secrets and variables -> Actions**:
     - `GMAIL_USER` — your Gmail address (e.g. `you@gmail.com`)
     - `GMAIL_APP_PASSWORD` — the 16-character Gmail App Password
     - `DIGEST_RECIPIENT_EMAIL` — (optional) email address where you want the 10 AM IST digest delivered
   - Note: Keep your repo **Private** if you commit `profile/resume.pdf` and `profile/candidate_profile.json`!

5. **Test First, Then Enable Live Recruiter Emails**
   - By default, `recruiter_emailer.dry_run` is `true` in `config.json` so it previews recruiter emails in your daily digest without emailing strangers while you test.
   - Trigger **Actions -> Daily DevOps 4+ Yrs Job Digest & Recruiter Emailer -> Run workflow** to test immediately.
   - Once happy with your profile and resume attachment, set `"dry_run": false` in `config.json` under `recruiter_emailer`.
