# Deploy to PythonAnywhere (free plan)

This guide puts the app online at `https://YOUR-USERNAME.pythonanywhere.com` with a SQLite database and demo data. Replace `YOUR-USERNAME` with your PythonAnywhere username everywhere you see it.

You need a free [PythonAnywhere](https://www.pythonanywhere.com/) account, and the code you want to deploy has to be pushed to GitHub.

## 1. Clone the project

On PythonAnywhere, open the **Consoles** tab, start a **Bash** console and run:

```bash
cd ~
git clone https://github.com/IRBGit/CareerExposureNetwork.git
cd CareerExposureNetwork
```

## 2. Create the virtualenv

```bash
mkvirtualenv --python=/usr/bin/python3.13 career-exposure
pip install -r requirements.txt
```

The prompt now starts with `(career-exposure)`. In a new console, turn it back on with `workon career-exposure`.

## 3. Create the .env file

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
nano .env
```

- `SECRET_KEY`: paste the value the second command printed. Login does not work without it.
- `ADMIN_REGISTRATION_CODE`: anyone who knows this code can register as an admin. Use a long random value, or leave it empty to turn off admin sign-up on the site.
- Leave `DATABASE_URL` out. The app then uses SQLite at `instance/career_exposure_network.db`.
- Leave the SMTP settings commented out. PythonAnywhere lists free accounts as having outbound access to specific sites over HTTP(S) only, so expect email not to work. The rest of the app runs fine, but nobody gets password reset links.

Save with Ctrl+O and Enter, then exit with Ctrl+X.

## 4. Create the database and demo data

Run these from the project folder:

```bash
flask --app Python.app db upgrade
python -m scripts.seed_demo_data
```

The demo logins are listed in the [README](../README.md#live-demo).

To make your own admin account, run `flask --app Python.app create-admin` and answer the prompts.

## 5. Create the web app

1. Open the **Web** tab and click **Add a new web app**.
2. Accept the `YOUR-USERNAME.pythonanywhere.com` address.
3. Choose **Manual configuration**, not the Flask option.
4. Choose **Python 3.13**. It has to match the virtualenv.

The next steps are all on the Web tab.

## 6. Set the virtualenv

In the **Virtualenv** section, enter:

```
/home/YOUR-USERNAME/.virtualenvs/career-exposure
```

## 7. Map the static files

In the **Static files** section, add:

| URL | Directory |
| --- | --- |
| `/static/` | `/home/YOUR-USERNAME/CareerExposureNetwork/Python/static` |

## 8. Edit the WSGI file

1. Click the link to the WSGI configuration file near the top of the Web tab.
2. Delete everything in it and paste in [deploy/pythonanywhere_wsgi.py](../deploy/pythonanywhere_wsgi.py).
3. Change `YOUR-USERNAME` in the `project_home` line.
4. Save.

## 9. Turn on HTTPS and reload

1. Switch on **Force HTTPS**. Logins need it, because the cookies are only sent over HTTPS.
2. Click the **Reload** button at the top of the Web tab.
3. Open `https://YOUR-USERNAME.pythonanywhere.com`, log in with a demo account and check that Search shows five services.

If you get an error page, open the **error log** linked on the Web tab. The newest error is at the bottom.

## Renew it every month

A web app on the free plan expires after one month. Before then, log in, open the **Web** tab and click the button that extends the expiry date. A monthly calendar reminder helps.

## Deploy an update

```bash
cd ~/CareerExposureNetwork
workon career-exposure
git pull
pip install -r requirements.txt
flask --app Python.app db upgrade
```

Then click **Reload** on the Web tab.

## Reset the demo

**This deletes every account, request, report and log entry, including your own admin account.** The tables stay, and the demo data is created again.

```bash
cd ~/CareerExposureNetwork
workon career-exposure
python -m scripts.seed_demo_data --reset
```

Then:

1. Put a new `SECRET_KEY` in `.env` and click **Reload** on the Web tab. User IDs start over after a reset, so without a new key an old login cookie could open someone else's new account.
2. If you had an admin account, make it again with `flask --app Python.app create-admin`.

Without `--reset`, the script only adds demo accounts that are missing and does not touch anything else.
