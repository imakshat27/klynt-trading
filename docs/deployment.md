# Deploying Klynt to a server

This guide puts Klynt on an Oracle Cloud Ampere A1 server (ARM64, Ubuntu) at a public HTTPS
address, with automatic deploys whenever a pull request is merged into `main`. Other Linux
servers work the same way; only the firewall step differs.

## How it fits together

```
your laptop ── git push branch ──► GitHub ── pull request ──► CI (GitHub's machines)
                                                                 │ lint, tests, Postgres
                                                                 │ migrations, Docker start-up
                                              merge into main ◄──┘ (only if CI is green)
                                                     │
                                       CI runs again on main, then triggers Deploy
                                                     │
your server: GitHub Actions runner ◄── picks up the Deploy job (outbound connection only)
   scripts/deploy.sh: build images ─► back up DB ─► migrate ─► start ─► health checks
                                                                    └─ failed? restart previous version
```

Choices behind this design:

- **Images are built on the server.** The A1 machine is ARM; GitHub's standard runners are
  x86 and would have to emulate ARM, which is slow. Building natively on 4 cores and 24 GB is
  quicker and needs no image registry. Every build is tagged with its commit SHA, and the last
  five versions are kept for rollback.
- **The runner connects out to GitHub.** GitHub never needs an SSH key for your server, and no
  port besides 80/443 has to be open. This is only safe because the repository is private:
  on a public repository, a stranger's pull request could run code on the server.
- **Secrets live only on the server**, in `/opt/klynt/.env`. GitHub never sees them.
- **Every deploy starts with a database backup**, because migrations change the schema.

## 1. Point the domain at the server

In the Oracle Cloud console, open your instance and copy its **Public IP address**. At your
DNS provider, create:

| Type | Name | Value | TTL |
| --- | --- | --- | --- |
| A | `klynt` | your public IP | 300 |

That makes `klynt.imakshat.com` (or `klynt.aksht.site`) resolve to the server. Check it from
your laptop; it should print the IP:

```bash
dig +short klynt.imakshat.com
```

If your DNS provider is Cloudflare, set the record to **DNS only** (grey cloud) for now, so
Caddy can obtain its own certificate.

## 2. Open ports 80 and 443

Oracle Cloud blocks traffic in two places, and both must allow it.

**a. The cloud firewall (Security List).** Console → Networking → Virtual Cloud Networks →
your VCN → Security → the security list attached to your instance's subnet → *Add Ingress
Rules*. Add three rules with source CIDR `0.0.0.0/0`:

| Protocol | Destination port | Why |
| --- | --- | --- |
| TCP | 80 | Let's Encrypt validation and HTTP→HTTPS redirect |
| TCP | 443 | HTTPS |
| UDP | 443 | HTTP/3 (optional, faster on mobile) |

**b. The server's own firewall.** Oracle's Ubuntu images ship with strict `iptables` rules.
SSH into the server and run:

```bash
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
```

```bash
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
```

```bash
sudo iptables -I INPUT 6 -p udp --dport 443 -j ACCEPT
```

```bash
sudo netfilter-persistent save
```

The last command keeps the rules after a reboot. On Oracle Linux, use
`sudo firewall-cmd --permanent --add-service=http --add-service=https && sudo firewall-cmd --reload`
instead.

## 3. Install Docker

These are Docker's official Ubuntu steps. They add Docker's package repository so updates
arrive through `apt`.

```bash
sudo apt-get update && sudo apt-get install -y ca-certificates curl
```

```bash
sudo install -m 0755 -d /etc/apt/keyrings && sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
```

```bash
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list
```

```bash
sudo apt-get update && sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

Check it works:

```bash
sudo docker run --rm hello-world
```

## 4. Create the deploy user and the server config

A dedicated user runs deployments, so a mistake can't touch your own account's files. It
joins the `docker` group to control containers. Be aware that membership of that group is
effectively root access, which is one more reason to keep the repository private.

```bash
sudo useradd --create-home --shell /bin/bash klynt-runner && sudo usermod -aG docker klynt-runner
```

```bash
sudo mkdir -p /opt/klynt/backups && sudo chown -R klynt-runner:klynt-runner /opt/klynt
```

Now write the config file. It generates strong random secrets on the spot. Replace the domain
if you chose the other one.

```bash
sudo -u klynt-runner bash -c 'umask 077; cat > /opt/klynt/.env <<EOF
KLYNT_SITE_ADDRESS=klynt.imakshat.com
POSTGRES_DB=klynt
POSTGRES_USER=klynt
POSTGRES_PASSWORD=$(openssl rand -hex 24)
KLYNT_SECRET_KEY=$(openssl rand -base64 48 | tr -d "\n")
KLYNT_SETUP_TOKEN=$(openssl rand -hex 16)
COOKIE_SECURE=true
SIMULATED_MARKET=true
EOF'
```

What each value does:

| Setting | Purpose |
| --- | --- |
| `KLYNT_SITE_ADDRESS` | The domain Caddy serves and gets a certificate for |
| `POSTGRES_PASSWORD` | Database password. The database is never exposed outside Docker |
| `KLYNT_SECRET_KEY` | Encrypts broker and AI keys stored in the database. **Back this up somewhere safe.** If you lose it, the stored credentials can't be decrypted |
| `KLYNT_SETUP_TOKEN` | One-time secret needed to create the admin account |
| `COOKIE_SECURE` | Login cookie only travels over HTTPS |

`umask 077` makes the file readable only by `klynt-runner`.

## 5. Install the GitHub Actions runner

The runner is a small program from GitHub that waits for deploy jobs. It has two parts:
**download** it, then **register** it with the repository. Do both as the deploy user:

```bash
sudo -iu klynt-runner
```

**Download and unpack.** Take the current version from GitHub's *New self-hosted runner*
page (repository → **Settings → Actions → Runners**, choose **Linux** and **ARM64**), or use
these commands for v2.339.1. The `sha256sum` line checks the download against the checksum
GitHub published and must print `OK`:

```bash
mkdir -p ~/actions-runner && cd ~/actions-runner
```

```bash
curl -fL -o runner.tar.gz https://github.com/actions/runner/releases/download/v2.339.1/actions-runner-linux-arm64-2.339.1.tar.gz
```

```bash
echo "e281e58381a03c67a5f4387b0323ac57c879e24872a46e14570b1ef0690f49d0  runner.tar.gz" | sha256sum -c
```

```bash
tar xzf runner.tar.gz && rm runner.tar.gz
```

**Register.** On the same GitHub page, copy only the token value that follows `--token` in
the *Configure* section. It expires after about an hour. Replace `PASTE_TOKEN_HERE` with it.
Don't add angle brackets: in a shell, `<` means "read from a file".

```bash
./config.sh --url https://github.com/imakshat27/klynt-trading --token PASTE_TOKEN_HERE --labels klynt-production --name oracle-klynt --unattended
```

It should finish with `Runner successfully added` and `Settings Saved`. The label
`klynt-production` is what the Deploy workflow looks for.

**Run it as a service**, so it starts on boot and keeps running after you log out. Leave the
deploy user's shell first (`exit`); the `ubuntu` user can't `cd` into another user's home
folder, so run the whole command under `sudo`:

```bash
sudo bash -c 'cd /home/klynt-runner/actions-runner && ./svc.sh install klynt-runner && ./svc.sh start'
```

```bash
sudo systemctl status 'actions.runner.*' --no-pager
```

It should say `active (running)`, and the runner should show as **Idle** under Settings →
Actions → Runners.

## 6. First deploy

Merge the pull request that adds these files. CI runs on `main`, then **Deploy** starts on
your server. Follow it in the repository's **Actions** tab. The first build takes several
minutes; later ones reuse cached layers.

To redeploy without a new merge: Actions → **Deploy** → *Run workflow* (branch `main`).

When it finishes, `https://klynt.imakshat.com/api/health` should return `{"status":"ok"}`.

## 7. Create your admin account

Read the setup token on the server:

```bash
sudo grep KLYNT_SETUP_TOKEN /opt/klynt/.env
```

Then, from your laptop, create the account. Use a long, unique password, because this page
is on the public internet.

```bash
curl -X POST https://klynt.imakshat.com/api/v1/setup -H 'content-type: application/json' -d '{"email":"you@example.com","password":"<a long unique password>","setup_token":"<token>"}'
```

You can also do this from the interactive docs at `https://klynt.imakshat.com/api/docs`.
Setup works only once; after that, `/api/v1/auth/login` is the way in.

## 8. Nightly backups

Every deploy already takes a backup. Add a nightly one too (02:30 server time):

```bash
echo '30 2 * * * klynt-runner /home/klynt-runner/actions-runner/_work/klynt-trading/klynt-trading/scripts/backup.sh >> /opt/klynt/backups/backup.log 2>&1' | sudo tee /etc/cron.d/klynt-backup
```

These backups sit on the same disk as the database, so they protect against bad migrations
and mistakes, but not against losing the server itself. Copy `/opt/klynt/backups` off the
machine regularly (for example to Oracle Object Storage with `rclone`). Keep a copy of
`KLYNT_SECRET_KEY` with them.

## Day-to-day

**Shipping a change:** create a branch, push it, open a pull request, wait for CI to go green,
merge. The server updates itself within a few minutes.

**Looking at the running system** (on the server):

```bash
sudo -iu klynt-runner docker compose -p klynt ps
```

```bash
sudo -iu klynt-runner docker logs --tail 100 -f klynt-api-1
```

**Rolling back.** The simplest way is to revert the bad pull request on GitHub and merge the
revert; it deploys like any other change. If a deploy's health checks fail, `deploy.sh`
already restarts the previous version on its own.

**Restoring a backup** (for example after a bad migration). Stop the app, restore, then start
it again:

```bash
sudo -iu klynt-runner docker stop klynt-api-1 klynt-worker-1
```

```bash
sudo -iu klynt-runner sh -c 'docker exec -i klynt-postgres-1 sh -c "pg_restore -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" --clean --if-exists" < /opt/klynt/backups/<file>.dump'
```

```bash
sudo -iu klynt-runner docker start klynt-api-1 klynt-worker-1
```

## Troubleshooting

| Symptom | Likely cause |
| --- | --- |
| Browser shows a certificate error, Caddy logs mention ACME | DNS doesn't point at the server yet, or port 80/443 is still blocked (step 1 or 2). `docker logs klynt-caddy-1` shows the details |
| Deploy job stays *Queued* | No runner is registered or it is offline: check Settings → Actions → Runners, then `sudo systemctl status 'actions.runner.*'`. A job queued for 24 hours is cancelled; rerun it from Actions → Deploy → *Run workflow* |
| `config.sh`: `No such file or directory` | The runner wasn't downloaded yet (`~/actions-runner` is empty), or `<` from a placeholder was typed into the command |
| Deploy fails with `Missing env file` | Step 4 was skipped, or the file isn't readable by `klynt-runner` |
| `429 Too Many Requests` on login | Five wrong passwords within fifteen minutes; wait, or restart the API to clear the counter |
| Instance stopped by Oracle | Oracle may reclaim *Always Free* instances that stay mostly idle for a week. Upgrading the account to Pay As You Go removes that risk, and Always Free resources stay free |
