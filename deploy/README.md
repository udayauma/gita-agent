# Deploying the daily job

One Cloud Run Job, one Cloud Scheduler trigger, one secret. Run these from the
repository root with `gcloud` signed in as the project owner. Nothing here is run
automatically. The first-time setup in steps 1 to 5, any change to the schedule, and
anything touching secrets or permissions are the owner's to approve. Redeploying the
job after a merge is routine and needs no approval (`docs/mvp_spec.md` section 9.4);
it has its own section below.

```
PROJECT=gita-agent-prod
REGION=us-central1
BUCKET=gita-agent-prod-private
SA=gita-daily@$PROJECT.iam.gserviceaccount.com
```

## 1. The mail password (owner only)

Lessons are sent from a Gmail account made only for this purpose, not from the
owner's personal mailbox, so that the stored password can reach nothing else. Create
that account, turn on 2-Step Verification for it, and, signed in as that account,
create an app password at https://myaccount.google.com/apppasswords. Then store it.
Type or paste it at the prompt; it is never put on a command line or in a file.

```
gcloud secrets create gita-smtp-password --project=$PROJECT --replication-policy=automatic
read -s PW && printf '%s' "$PW" | gcloud secrets versions add gita-smtp-password --project=$PROJECT --data-file=- ; unset PW
```

## 2. A service account that can do only this job

```
gcloud iam service-accounts create gita-daily --project=$PROJECT --display-name="Gita daily lesson"
gcloud storage buckets add-iam-policy-binding gs://$BUCKET --member=serviceAccount:$SA --role=roles/storage.objectUser
gcloud projects add-iam-policy-binding $PROJECT --member=serviceAccount:$SA --role=roles/aiplatform.user
gcloud secrets add-iam-policy-binding gita-smtp-password --project=$PROJECT --member=serviceAccount:$SA --role=roles/secretmanager.secretAccessor
```

Building from source in step 3 is done by the project's default compute service
account. If the build fails with a permission error naming that account, give it the
builder role and deploy again:

```
gcloud projects add-iam-policy-binding $PROJECT --member=serviceAccount:$(gcloud projects describe $PROJECT --format='value(projectNumber)')-compute@developer.gserviceaccount.com --role=roles/run.builder
```

## 3. Build and create the job

```
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com cloudscheduler.googleapis.com --project=$PROJECT
gcloud run jobs deploy gita-daily --project=$PROJECT --region=$REGION --source=. \
  --service-account=$SA --max-retries=1 --task-timeout=15m --memory=1Gi \
  --set-env-vars=GCP_PROJECT_ID=$PROJECT,GITA_BUCKET=$BUCKET,GITA_TIMEZONE=America/New_York,GITA_SENDER_EMAIL=SENDING_ACCOUNT@gmail.com,GITA_LEARNER_EMAIL=YOU@gmail.com \
  --set-secrets=GITA_SMTP_PASSWORD=gita-smtp-password:latest
```

`GITA_SENDER_EMAIL` is the dedicated sending account from step 1; `GITA_LEARNER_EMAIL`
is where the lesson arrives.

## 4. Try it

A dry run composes today's lesson and prints it to the job's log; it sends and saves
nothing.

```
gcloud run jobs execute gita-daily --project=$PROJECT --region=$REGION --args=--dry-run --wait
```

Some versions of `gcloud` reject `--args` here with an error naming `priorityTier`
(seen 2026-12-31). Update `gcloud`, or start the run through the API instead. Be sure
the override is present: the same call without it sends a real lesson.

```
curl -s -X POST -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "Content-Type: application/json" \
  "https://run.googleapis.com/v2/projects/$PROJECT/locations/$REGION/jobs/gita-daily:run" \
  -d '{"overrides":{"containerOverrides":[{"args":["--dry-run"]}]}}'
```

The welcome is sent once, with the argument `--welcome` in place of `--dry-run`
(or both together, to print it without sending). A second run sends nothing.

To look at a lesson again after the prompts or layout have changed, use the
argument pair `--resend`, `N` (as two entries in `args`). It composes lesson N afresh
and emails it with "(sent again)" in the subject. Nothing is recorded and the position
does not move.

The welcome is claimed in the bucket (`welcome.json`) before it is sent, so it can
never go twice. If a send fails part-way, later runs report `unconfirmed` and send
nothing: check the inbox, and delete `welcome.json` only if the message did not arrive.

A real run sends one email and records it. Running it again the same day sends nothing.

```
gcloud run jobs execute gita-daily --project=$PROJECT --region=$REGION --wait
```

## 5. The schedule

07:00 Eastern every day. If the first attempt fails, `--max-retries=1` on the job tries
once more; a second failure emails the operator.

```
gcloud scheduler jobs create http gita-daily-7am --project=$PROJECT --location=$REGION \
  --schedule="0 7 * * *" --time-zone="America/New_York" \
  --uri="https://run.googleapis.com/v2/projects/$PROJECT/locations/$REGION/jobs/gita-daily:run" \
  --http-method=POST --oauth-service-account-email=$SA
gcloud run jobs add-iam-policy-binding gita-daily --project=$PROJECT --region=$REGION --member=serviceAccount:$SA --role=roles/run.invoker
```

To pause the lessons: `gcloud scheduler jobs pause gita-daily-7am --location=$REGION`.

### Reading replies every hour

A second schedule starts the same job with `--collect`, which only reads the sending
mailbox and files replies (M-23). It sends no lesson, composes nothing and calls no
model. It runs at half past each hour so that it does not overlap the 07:00 lesson run,
which reads the mailbox too.

```
gcloud scheduler jobs create http gita-feedback-hourly --project=$PROJECT --location=$REGION \
  --schedule="30 * * * *" --time-zone="America/New_York" \
  --uri="https://run.googleapis.com/v2/projects/$PROJECT/locations/$REGION/jobs/gita-daily:run" \
  --http-method=POST --oauth-service-account-email=$SA \
  --headers="Content-Type=application/json" \
  --message-body='{"overrides":{"containerOverrides":[{"args":["--collect"]}]}}'
```

Starting a job with different arguments needs one more permission than starting it
plainly. Grant it on this job only (a permission change: owner's yes first):

```
gcloud run jobs add-iam-policy-binding gita-daily --project=$PROJECT --region=$REGION \
  --member=serviceAccount:$SA --role=roles/run.jobsExecutorWithOverrides
```

A run that cannot read the mailbox ends as failed and the next hour tries again; no
email is sent about it. To stop it: `gcloud scheduler jobs pause gita-feedback-hourly
--location=$REGION`.

To read what has arrived, and to mark a reply as dealt with:

```
gita feedback list
gita feedback done NAME --note "what was done"
```

## Redeploying after a merge

Run the deploy command from step 3 again, unchanged, from an up-to-date `main`. It
rebuilds the image and replaces the job; the schedule, the secret and the service
account are untouched.

Then check it with a dry run that composes a lesson. A plain dry run composes nothing
once today's lesson has been sent, so give it tomorrow's date:

```
curl -s -X POST -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "Content-Type: application/json" \
  "https://run.googleapis.com/v2/projects/$PROJECT/locations/$REGION/jobs/gita-daily:run" \
  -d '{"overrides":{"containerOverrides":[{"args":["--dry-run","--date","YYYY-MM-DD"]}]}}'
```

Read the run's log: it should end with `dry_run, lesson N` and the lesson's text. If it
does not, deploy the previous commit again and tell the owner.

## Reviewers

Other people who receive each lesson are registered from the operator's machine, with
`GITA_BUCKET` set. The list is kept in the bucket (`recipients.json`), never in the
repository, and addresses are printed masked.

```
gita recipients add someone@example.com --name "Akka"
gita recipients list
gita recipients remove someone@example.com
```

From the next daily run a new reviewer receives the welcome and then the day's lesson.
Their written replies to a lesson are collected from the sending mailbox each morning,
and stored under `feedback/` in the bucket. Nothing is sent to the owner about each
one; read them with `gita feedback list`.

On Sundays the job also emails the learner's address a short summary of who replied
that week. Nothing needs to be run for it.

A reminder goes to a reviewer only when the owner asks for one. Run the job with the
argument pair `--remind`, `WHO` (as two entries in `args`), where `WHO` is the
reviewer's registered name or their address. It first reads the sending mailbox, as
the morning run does, so that a reply which has just arrived is counted. Then it sends
that person one short note and no lesson. Add `--dry-run` as a third entry to print the
note and see whether it would be allowed, without sending anything; a dry run does not
read the mailbox, so it cannot know of a reply that has not been collected yet.

```
curl -s -X POST -H "Authorization: Bearer $(gcloud auth print-access-token)" \
  -H "Content-Type: application/json" \
  "https://run.googleapis.com/v2/projects/$PROJECT/locations/$REGION/jobs/gita-daily:run" \
  -d '{"overrides":{"containerOverrides":[{"args":["--remind","Akka"]}]}}'
```

The job refuses, and says why, if that person replied or was reminded in the last
fourteen days, or if two reminders have already gone since their last reply. It also
refuses if it cannot be sure: the mailbox could not be read through, or a stored reply
or reminder record could not be read.

Each reminder is recorded in the bucket before it is sent
(`reminders/<person code>/<date>.json`), so it cannot go twice. If the send fails
part-way, the job says the note may or may not have gone, and sends that person nothing
more for fourteen days. Ask them, or look in the sending account's sent mail. Only if
it did not arrive, and you want to try again sooner, delete that one record.

## Where things are kept

| What | Where |
|---|---|
| Position | `gs://$BUCKET/state.json` |
| What was sent each day | `gs://$BUCKET/lessons/<date>.json`, written once |
| Canon, transcripts, embeddings | `gs://$BUCKET/canon/`, `segments/`, `embeddings/` |
