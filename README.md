# Career Exposure Network

![Tests](https://github.com/IRBGit/CareerExposureNetwork/actions/workflows/tests.yml/badge.svg)

A web app that connects K-12 students with professors and industry professionals for career talks, mock interviews and "day in the life" sessions. Parents and schools request a session, professionals offer their time, and an admin team keeps everything safe.

I built this with a team for a software engineering course (IT 391 at Illinois State University) and kept improving it afterward. The idea came from a simple question: how does a middle schooler who likes computers ever get to talk to a real engineer?

<!-- Add 2 or 3 screenshots or a short GIF here: home page, search results, a session request. -->

## Live demo

**https://YOUR-USERNAME.pythonanywhere.com**

Every demo account uses the password `DemoPass123!`.

| Account | Email | Try this |
| --- | --- | --- |
| Parent | `parent.demo@example.com` | Search for a professional and request a session |
| School | `school.demo@example.com` | The same, as an organization |
| Professional (software) | `maya.chen@example.com` | Manage listings and answer requests |
| Professional (nursing) | `andre.williams@example.com` | Manage listings and answer requests |
| Professional (aerospace) | `sofia.ramirez@example.com` | Manage listings and answer requests |

The people and companies are made up. Anyone can use these accounts, so please don't enter real personal information. The data gets reset from time to time.

## What it does

- **Accounts for three kinds of users:** professionals, parents and schools or organizations, plus admin accounts created from the command line.
- **Identity verification:** new users go through a verification step before they can offer or request sessions. The provider is behind an interface, so the classroom mock can be swapped for a real service later.
- **Service listings and search:** professionals list what they offer (guest lecture, career Q&A, mock interview), and families and schools search by field, location, audience age, format and alma mater. Only verified, active professionals show up.
- **Session requests:** request a session, then accept, decline, request changes or schedule it.
- **Safety tools:** users can report each other, admins can suspend or reinstate accounts, review verifications and hide listings, and every safety-related action goes into an audit log.
- **Email notifications** for verification changes, requests, schedule updates and password resets, with failures handled so the app keeps working without an email server.

## Tech stack

Python, Flask, Flask-Login, SQLAlchemy, Flask-Migrate (Alembic), SQLite, Argon2 password hashing, PythonAnywhere, pytest and GitHub Actions.

## My part

<!-- Edit this to match what you did. From the commit history: -->
I set up the database layer (the models, the SQLAlchemy and Flask-Migrate setup and the first Alembic migration) and set up the PythonAnywhere deployment with environment-based configuration. I also added the automated test suite and CI.

Thanks to my teammates on the original project for the rest of the features.

## Run it locally

You need Python 3.10 or newer.

```bash
git clone https://github.com/YOUR-USERNAME/YOUR-REPO.git
cd YOUR-REPO
python -m venv venv
source venv/bin/activate        # on Windows: venv\Scripts\activate
pip install -r requirements.txt
flask --app Python.app db upgrade
flask --app Python.app run
```

Then open http://127.0.0.1:5000. It uses a local SQLite file by default, so there is nothing else to set up.

To add the demo accounts and listings, run `python -m scripts.seed_demo_data`.

To make an admin account, run `flask --app Python.app create-admin` and answer the prompts.

## Run the tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests cover sign-up, Argon2 password hashing, login, suspended accounts, the verification step, admin-only pages, the demo data script and the rule that search only shows verified, active professionals.

## Project layout

```
Python/
  app.py            routes and app factory
  models.py         database tables
  config.py         environment-based settings
  verification.py   identity verification interface and mock provider
  notifications.py  email notifications
  templates/        HTML pages
migrations/         Alembic migration files
scripts/            demo data script
tests/              pytest suite
deploy/             PythonAnywhere WSGI template
docs/               deployment guide
wsgi.py             production entry point
```

## Deployment

The app runs on PythonAnywhere's free plan with a SQLite database. [docs/DEPLOY_PYTHONANYWHERE.md](docs/DEPLOY_PYTHONANYWHERE.md) walks through the setup, the monthly renewal and resetting the demo. Secrets such as `SECRET_KEY` live in a `.env` file that is never stored in the repo; [.env.example](.env.example) lists the settings.
