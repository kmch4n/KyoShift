# Installing and Updating

Status: carried out on 2026-12-23 for `kyoshift.kmchan.jp`, with the user's approval. Ask again before publishing a change. Why it looks like this: [public hosting](../specs/hosting.md).

Replace `kyoshift.example` with the real name. Steps 2 to 4 need `sudo`.

## 1. Build on the development checkout

```bash
git switch main && git pull --ff-only && uv sync --locked && uv run --locked --no-env-file python scripts/check.py
```

This also builds `web/dist`.

## 2. Copy

```bash
sudo groupadd --system kyoshift
sudo install -d -o root -g kyoshift -m 0750 /srv/kyoshift /srv/kyoshift/app /srv/kyoshift/app/web /srv/kyoshift/app/scripts
sudo install -d -o root -g kyoshift -m 2770 /srv/kyoshift/live
sudo rsync -a --delete --chown=root:kyoshift --chmod=D750,F640 src pyproject.toml uv.lock README.md .python-version /srv/kyoshift/app/
sudo rsync -a --delete --chown=root:kyoshift --chmod=D750,F640 web/dist /srv/kyoshift/app/web/
sudo rsync -a --chown=root:kyoshift --chmod=D750,F640 scripts/update_live.py /srv/kyoshift/app/scripts/
sudo rsync -a --delete --chown=root:kyoshift --chmod=D750,F640 .run/gtfs/ /srv/kyoshift/gtfs/
sudo env -C /srv/kyoshift/app "$(command -v uv)" sync --locked --no-dev --compile-bytecode --python /usr/bin/python3.14
```

Only the group may enter the live folder. Its set-group bit gives every new file to that group.

Never copy `.env`: it holds the feed token. Only the address shown to users is taken from it; the service does not start without this file:

```bash
sudo grep -qs '^KYOSHIFT_CONTACT=.' /srv/kyoshift/site.env || grep '^KYOSHIFT_CONTACT=.' .env | sudo tee -a /srv/kyoshift/site.env
sudo chmod 600 /srv/kyoshift/site.env
```

The first command shows the line it wrote. If it shows nothing, the address is already there, or `.env` has none. Repeating it changes nothing, so the key below survives an update.

The description of the API, `/docs`, needs a key of its own. Without this line the page is off. The key is made once, on the server, and is not shown:

```bash
sudo sh -c 'umask 077; grep -q "^KYOSHIFT_DOCS_KEY=." /srv/kyoshift/site.env || { key=$(openssl rand -hex 24) && printf "\nKYOSHIFT_DOCS_KEY=%s\n" "$key" >> /srv/kyoshift/site.env; }'
```

To read it: `sudo grep ^KYOSHIFT_DOCS_KEY= /srv/kyoshift/site.env`. The browser asks for a user name, which may be anything, and the key is the password. To change it, delete the line, repeat the command and restart.

## 3. Service

```bash
sudo install -m 0644 docs/hosting/kyoshift.service docs/hosting/kyoshift-live.service docs/hosting/kyoshift-live.timer /etc/systemd/system/
sudo install -m 0644 docs/hosting/journald@kyoshift.conf /etc/systemd/
sudo systemctl daemon-reload && sudo systemctl start kyoshift-live.service
sudo systemctl enable --now kyoshift-live.timer kyoshift
uv run --locked --no-env-file python scripts/check_site.py http://127.0.0.1:8094
```

Its log is read with `journalctl --namespace=kyoshift`. The live data is fetched once before the application starts, and `systemctl list-timers kyoshift-live.timer` shows the next time. If one provider fails, that start reports an error and the others are still updated; the journal names it. If the application does not start, stop here: nothing is public yet.

## 4. Apache

Fill in the name and the certificate paths in a copy of `apache-site.conf`, place it in `/etc/apache2/sites-available/kyoshift.conf`, and then:

```bash
sudo install -d -o root -g adm -m 0750 /var/log/apache2/kyoshift
sudo install -m 0644 docs/hosting/logrotate.conf /etc/logrotate.d/kyoshift
sudo a2ensite kyoshift && sudo apache2ctl configtest && sudo systemctl reload apache2
```

A reload keeps the other sites running. All modules used are already enabled. The two log files are kept 14 days.

## 5. Watch from outside

```bash
uv run --locked --no-env-file python scripts/check_site.py https://kyoshift.example
gh variable set KYOSHIFT_URL --body https://kyoshift.example
gh workflow run watch.yml
```

A failed hourly run is mailed by GitHub to the person who last changed its schedule. GitHub stops schedules after 60 days without activity in the repository.

## Updating, and going back

Repeat steps 1 and 2 (without `groupadd`). When a unit file changed, repeat step 3 up to and including `enable --now`, which does not restart a running application. Then:

```bash
sudo systemctl restart kyoshift && uv run --locked --no-env-file python scripts/check_site.py http://127.0.0.1:8094
```

The site is away for about ten seconds.

To go back, check out the earlier commit and follow its own version of this page, without the `git switch main && git pull` in its step 1. Before going back to a version without live data (before 2026-12-24), run `sudo systemctl disable --now kyoshift-live.timer`; the hourly check then fails until the newer version returns.

To take the site down: `sudo a2dissite kyoshift && sudo systemctl reload apache2 && sudo systemctl disable --now kyoshift kyoshift-live.timer`, and remove the variable `KYOSHIFT_URL`.
