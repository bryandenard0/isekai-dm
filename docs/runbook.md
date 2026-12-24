# Runbook: isekai-dm on AWS

How the bot runs on AWS, how to set it up the first time, and what to do when something goes wrong. Every command
is for Windows 11 PowerShell, run from the repository folder unless it says otherwise.

## The picture

```mermaid
flowchart LR
  dev[Push to main] --> gha[GitHub Actions<br/>tests, then build]
  gha -- OIDC, no keys --> ecr[(ECR<br/>bot images)]
  gha -- SSM Run Command --> ec2
  subgraph ec2[EC2 t4g.small, no inbound ports]
    bot[bot container] --> db[(Postgres container<br/>on its own encrypted disk)]
  end
  ssm[(SSM Parameter Store<br/>token, key, password)] --> bot
  ec2 -- pulls --> ecr
  bot -- logs --> cw[CloudWatch Logs<br/>and alarms] --> mail[Email]
  bot -- nightly backup --> s3[(S3 backups<br/>kept 30 days)]
  db -. daily snapshot, kept 7 .-> snap[(EBS snapshots)]
  discord[Discord] <--> bot
  anthropic[Anthropic API] <--> bot
```

- **The server** has no open ports. You reach it with SSM Session Manager, not SSH.
- **Secrets** are only in SSM Parameter Store. Terraform creates each one with the placeholder `set-me` and never touches it again; you put the real values in.
- **A deploy** builds the image for ARM, pushes it to ECR with the commit's short hash as its tag, and runs `isekai-deploy <tag>` on the server. The server waits up to 3 minutes for the bot to report healthy and goes back to the previous tag if it doesn't.

## What it costs

| Item | About, per month |
| --- | --- |
| EC2 `t4g.small`, on all month | $12.30 |
| Disks: 20 GB root and 10 GB database (gp3) | $2.40 |
| Snapshots of the database disk (7 daily) | $0.50–1 |
| The public IPv4 address | $3.65 |
| CloudWatch logs and alarms | $1 |
| S3 backups, ECR images, SSM, KMS | under $1 |
| **Total** | **about $22** |

On top of that comes the Anthropic bill, which the bot's own monthly cap limits (`MONTHLY_AI_CAP_USD`, default $20). The AWS budget alarm emails you at 80% and 100% of $30.

## First-time setup

You need an AWS account and about an hour. Nothing costs money until step 5.

1. **Install the tools.**

   ```powershell
   winget install --id Amazon.AWSCLI -e
   ```

   ```powershell
   winget install --id Hashicorp.Terraform -e
   ```

   Open a new PowerShell window afterwards so both are on the PATH.

2. **Secure the account.** In the AWS console: turn on MFA for the root user, then never use root again. In **IAM Identity Center**, enable it, create a user for yourself with the `AdministratorAccess` permission set, and turn on MFA for it.

3. **Sign in from PowerShell** with that user (it opens your browser):

   ```powershell
   aws configure sso --profile isekai
   ```

   ```powershell
   $env:AWS_PROFILE = "isekai"
   ```

   Check it worked; this shows your account number:

   ```powershell
   aws sts get-caller-identity
   ```

4. **Make the bucket for Terraform's state** (once, ever):

   ```powershell
   terraform -chdir=infra/bootstrap init
   ```

   ```powershell
   terraform -chdir=infra/bootstrap apply
   ```

   Note the `state_bucket` it prints. Keep `infra/bootstrap/terraform.tfstate` (it's git-ignored); without it, Terraform forgets it made the bucket. The bucket itself is safe either way.

5. **Create everything else.** Use the bucket name from step 4 and your own email:

   ```powershell
   terraform -chdir=infra init -backend-config="bucket=isekai-dm-tfstate-123456789012" -backend-config="region=us-east-1"
   ```

   ```powershell
   terraform -chdir=infra apply -var="alert_email=you@example.com"
   ```

   Read the plan before typing `yes`. Note the outputs: `instance_id`, `deploy_role_arn`, `ecr_repository_url`, `backup_bucket` and `ssm_prefix` (where the secrets go: `/isekai-dm/prod`).

6. **Confirm the alarm email.** AWS sends a "Subscription Confirmation" email to the address you gave. Click the link, or no alarm will reach you.

7. **Put in the secrets.** Make up a database password (this prints a random one), then store it and the Discord token. `Read-Host -AsSecureString` keeps the values out of your PowerShell history.

   ```powershell
   $pw = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 32 | ForEach-Object { [char]$_ }); aws ssm put-parameter --name /isekai-dm/prod/DB_PASSWORD --type SecureString --overwrite --value $pw; Remove-Variable pw
   ```

   ```powershell
   $t = Read-Host "Discord bot token" -AsSecureString; aws ssm put-parameter --name /isekai-dm/prod/DISCORD_TOKEN --type SecureString --overwrite --value ([System.Net.NetworkCredential]::new("", $t).Password); Remove-Variable t
   ```

   Leave `ANTHROPIC_API_KEY` as `set-me` until you turn on the AI (see "Turning on the AI DM"); until then the bot runs with the offline DM. Other settings from `.env.example` (such as `ADVENTURES_CHANNEL`) can be added as plain `String` parameters under the same path, if you need to change a default.

8. **Let GitHub deploy.** On GitHub: the repository's **Settings → Secrets and variables → Actions → Variables**, add `AWS_DEPLOY_ROLE` with the `deploy_role_arn` output (and `AWS_REGION` if you didn't use `us-east-1`). It is not a secret: the role can only be taken by this repository's `main` branch.

9. **The first deploy.** On GitHub: **Actions → Deploy → Run workflow** on `main`. It runs the tests, builds the image, and starts the bot. The last step prints the server's output, ending with "Deployed <tag>: healthy."

10. **Check it.** The bot shows as online in Discord. Its logs:

    ```powershell
    aws logs tail /isekai-dm/bot --since 10m
    ```

11. **Run the restore drill** (see "Restoring") once, so you know the backups work before you need them.

## Day to day

- **Deploying:** merge to `main`. The Deploy workflow does the rest.
- **Rolling back:** **Actions → Deploy → Run workflow**, with the older tag (the 12-character commit hash; every deploy's log names its tag). ECR keeps the last 20 images.
- **Reading the logs:**

  ```powershell
  aws logs tail /isekai-dm/bot --follow
  ```

  Only the errors from the last day:

  ```powershell
  aws logs tail /isekai-dm/bot --since 1d --filter-pattern ERROR
  ```

- **A shell on the server** (needs the Session Manager plugin: `winget install --id Amazon.SessionManagerPlugin -e`):

  ```powershell
  aws ssm start-session --target (terraform -chdir=infra output -raw instance_id)
  ```

  The shell starts as an ordinary user; every server command in this runbook runs as root, so start with `sudo -i`. Then, for example, `docker ps` or `docker compose -f /srv/isekai/deploy/compose.prod.yml logs --tail 100 bot`.

- **A new channel:** when an update adds one (`#patch-notes` and `#the-tavern` are the latest), run `/admin setup` again. It makes only what's missing, and needs **Manage Channels** for that one run. The bot's role also needs **Manage Threads**, for good, since tickets came. Until then quests open in `#adventures`, and `/quest board` shows the board.
- **Outsiders in an adventure:** the bot removes what people outside a party or quest type in its thread. For that its role needs **Manage Messages**, for good. Without it their messages stay, the log says "Couldn't remove an outsider's message", and `/admin setup` warns you. Messages sent while the bot is down aren't removed. Admins are never blocked, so test it with an ordinary account.
- **Changing the welcome or the FAQ:** edit `lore/welcome.md` or `lore/faq.md`, merge it into `main` and let it deploy. Then run `/admin setup` in Discord: it edits the posts that changed. Use the channels' usual names (`#faq`, `#tickets`) in the text, and they become links. The raids update (Plan 18) changed both files and some of `/quest`'s descriptions, so run it once after that deploy. A new player command joins the list in `#commands` the same way, at the next `/admin setup`.
- **Roles:** the bot needs **Manage Roles** for good, and its role must stand above `Adventurer`, the class roles and `isekai-admin` (Server Settings → Roles).
- **Newcomers:** each one's first press posts a request in `#isekai-admin`. **Approve** lets them in; **Decline** can be changed later, there or in `/admin newcomers`. To take back an approval, remove their `Adventurer` role and ban them: someone approved once can walk back in, even after a kick. If the ping doesn't reach other admins, let everyone mention `isekai-admin` (its role settings); the owner is always pinged.
- **The door:** `/admin door close` hides everything but the welcome from people without a role, on the whole server. First turn on **View Channels** for the bot's own role, and for any other bot's. Check it as a newcomer would see it: Server Settings → Roles → @everyone → View Server As Role. `/admin door open` undoes it. If the bot is down, turn on View Channels for @everyone in the same place.
- **Patch notes:** add a `## ` heading at the top of `lore/patch-notes.md` with the change. The bot posts it after the deploy. It never edits a posted note.
- **Players' names:** a new character's name becomes the player's nickname. For that the bot's role needs **Manage Nicknames**, and must stand above the players' roles (Server Settings → Roles). It can never rename the server's owner.
- **A post or channel someone deleted:** `/admin setup` puts it back.
- **Changing a setting:** put the new value in SSM, then restart the bot from a shell on the server:

  ```bash
  docker restart isekai-bot-1
  ```

## When an alarm emails you

| Alarm | What it means | What to do |
| --- | --- | --- |
| `isekai-dm-errors` | The bot logged an error. | Read it (`--filter-pattern ERROR` above). One error that doesn't repeat is often a Discord or network hiccup. If it repeats, roll back to the last good tag and look at the change. |
| `isekai-dm-quiet` | No heartbeat for 15 minutes: the bot is down or stuck. | Open a shell (`sudo -i`). `docker ps`: if the bot isn't running or is unhealthy, look at its logs and `docker restart isekai-bot-1`. If a deploy just failed, it went back to the previous tag already; read the deploy's log in GitHub. If the database is down, `docker compose -f /srv/isekai/deploy/compose.prod.yml logs db`. |
| `isekai-dm-backup-failed` | Last night's backup failed. | Read the bot's log around 04:00 UTC. Run one by hand, as root: `/srv/isekai/deploy/backup.sh`. The disk snapshots are still there in the meantime. |
| `isekai-dm-system-check` | AWS's hardware under the server failed. | Nothing: the server is moved to healthy hardware by itself (same disks, same address). Check the bot comes back. |
| `isekai-dm-instance-check` | The server stopped answering. | Nothing at first: it is rebooted by itself. If it repeats, open a shell and look at `journalctl -b -1` (as root). |
| Budget 80% / 100% | The month's AWS bill passed $24 / $30. | Look at **Billing → Cost Explorer** by service. The usual cause is something left running by hand. |

## Restoring

**From a nightly backup** (the bot's tables as they were at 04:00 UTC). In a shell on the server, as root (`sudo -i`):

1. List the backups:

   ```bash
   aws s3 ls s3://<backup_bucket>/nightly/
   ```

2. Stop the bot (Postgres keeps running): `docker stop isekai-bot-1`.
3. Restore, replacing what is in the database now:

   ```bash
   . /srv/isekai/deploy.env; export SSM_PREFIX AWS_REGION; IMAGE="$ECR_REPO:$(cat /srv/isekai/current_tag)" docker compose -f /srv/isekai/deploy/compose.prod.yml run --rm --no-deps bot isekai-dm restore s3://<backup_bucket>/nightly/<file> --replace
   ```

4. Start the bot: `docker start isekai-bot-1`.

**From a disk snapshot** (the whole database disk, up to 7 days back): in the EC2 console, **Snapshots**, find the one tagged `isekai-dm-data`, create a volume from it in the same availability zone, stop the server, detach the current data volume, attach the new one as `/dev/sdf`, and start the server. Then update Terraform's record of the volume with `terraform -chdir=infra import` (or ask for help: this one is rare).

**The drill** (once after going live, then every few months): take the latest backup, restore it into a scratch SQLite file on your own machine, and look at it:

```powershell
aws s3 cp s3://<backup_bucket>/nightly/<file> backup.json.gz
```

```powershell
$env:DATABASE_URL = "sqlite:///drill.db"; .\.venv\Scripts\isekai-dm.exe restore backup.json.gz; Remove-Item Env:DATABASE_URL
```

It prints how many rows it restored. Delete `drill.db` and `backup.json.gz` afterwards: they hold your players' data.

## Rotating a key

1. Make the new key or token (Discord developer portal → Bot → Reset Token; or the Claude Console).
2. Put it in SSM with `aws ssm put-parameter --overwrite` as in setup step 7.
3. Restart the bot (see "Changing a setting").
4. Revoke the old one where you made it.

To rotate `DB_PASSWORD` too, change it inside Postgres first (`ALTER USER isekai PASSWORD '…'` from `docker exec -it isekai-db-1 psql -U isekai`), then in SSM, then run a deploy of the current tag so the server picks it up.

## Turning on portraits

Do these in order. **The Terraform comes first:** before it, the backup bucket deletes everything after 30 days, portraits included.

1. Apply the Terraform (as in step 5). The plan should change the bucket's lifecycle rules and the server's permissions, and add `OPENAI_API_KEY` and `ART_URL`. It must not replace the server.
2. In the OpenAI account, set a monthly budget. The bot has its own limit (`MONTHLY_IMAGE_CAP_USD`, $5); this one is the backstop. If painting later fails with a verification error, complete OpenAI's organization verification.
3. Put the OpenAI key in SSM:

   ```powershell
   $t = Read-Host "OpenAI API key" -AsSecureString; aws ssm put-parameter --name /isekai-dm/prod/OPENAI_API_KEY --type SecureString --overwrite --value ([System.Net.NetworkCredential]::new("", $t).Password); Remove-Variable t
   ```

4. Restart the bot. `/portrait` now offers a painting, about 2 cents each. `/admin spend` shows the month so far.

If the OpenAI account runs out of credit, `#isekai-admin` hears of it, at most once a day. Add credit under **Billing** on platform.openai.com (a ChatGPT plan doesn't count); no restart is needed.

A portrait nobody has used for 90 days is deleted, after a note in the admin channel a week before. For 30 days after that, its old version is still in the bucket under `portraits/`.

## Turning on the AI DM

Put the Anthropic key in SSM (as in step 7, with `/isekai-dm/prod/ANTHROPIC_API_KEY`), restart the bot, then from a shell on the server, as root, run the live check (it makes a few real calls, about 8 cents):

```bash
. /srv/isekai/deploy.env; export SSM_PREFIX AWS_REGION; IMAGE="$ECR_REPO:$(cat /srv/isekai/current_tag)" docker compose -f /srv/isekai/deploy/compose.prod.yml run --rm --no-deps bot isekai-dm bot --live-check
```

## Tearing it down

The database disk and the state bucket are protected on purpose (`prevent_destroy`), so `terraform destroy` stops with an error naming them instead of deleting your players' data. To tear it all down: take a final backup and copy it somewhere safe, remove the `prevent_destroy` blocks from `infra/instance.tf` (and `infra/bootstrap/main.tf` for the state bucket), then run `terraform -chdir=infra destroy -var="alert_email=you@example.com"` (and the same for `infra/bootstrap` last).
