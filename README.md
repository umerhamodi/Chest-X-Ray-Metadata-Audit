# Chest X-Ray Metadata Audit

A data-engineering dashboard for inspecting the quality and split integrity of synthetic chest X-ray metadata before a research workflow consumes it. It uses Python, SQLite and a responsive browser UI; it does not train a model or make medical predictions.

![Live synthetic dashboard after replay: patient splits, labels, quarantine, and run log](docs/dashboard.png)

[Mobile screenshot](docs/dashboard-mobile.png) · [Technical design and validation](docs/design.md)

## Run it

Requires Python 3.10+; no package installation, database service, or API key is needed.

```sh
python app.py --port 8000
python -m unittest discover -v
```

Open http://localhost:8000 in a browser. In GitHub Codespaces run the same launch command from this project's folder, then open the forwarded port in the **Ports** tab. Keep the port private: the dashboard is a single shared sandbox per server, with no multi-user authentication. GitHub's repository file view is not a backend runtime.

## Try the workflow

1. The app starts with a reproducible synthetic cohort, including four deliberately invalid rows.
2. Select **Replay batch**. Compare the new run to the initial load: zero inserts, no more warehouse rows, and the same bad rows detected. Rejects are deduplicated in quarantine but appear in each run's diagnostic counts.
3. Switch the **Finding distribution** split filter. Export the full split/label table as CSV.
4. Select **Reset**, then **Load sample** to repeat the ingestion from an empty warehouse. State is temporary and is deleted when the server exits.

The CLI also works independently with the checked-in mini fixture:

```sh
python pipeline.py sample.csv --db warehouse.sqlite
```

## Why build this?

Messy IDs, missing labels, and accidental overlap between train and test can undermine an imaging experiment before the model is trained. A repeatable warehouse gives a research team a place to validate metadata, reconcile counts and investigate rejections. This demo illustrates how those controls can be reviewed visually and tested automatically.

## Data scope

The dashboard generates synthetic metadata only. No scans, real patient identities, cloud services, or uploads are used. The data quality checks do not establish clinical validity, fairness, privacy compliance, or split quality across institutions.

## Run and test directly on GitHub

- Open **Code → Codespaces → Create codespace**. The dashboard starts on forwarded port **8000** when the editor attaches. Open **Ports → 8000** if the dashboard doesn't open automatically. Keep forwarded ports private. If startup fails, run `python app.py --host 0.0.0.0 --port 8000` in the Codespace terminal.
- Open **Actions → Project tests → Run workflow** to run Python/HTTP tests and JavaScript syntax checks on GitHub. Manual runs require write access and the workflow file on the default branch. Pushes and pull requests trigger tests automatically.
- This repo can run independently. If it is private, visitors need collaborator access before they can open the code or start a Codespace. GitHub Codespaces usage is subject to the account's allowance and settings.
