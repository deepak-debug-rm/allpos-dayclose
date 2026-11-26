# AllPOS – Day Close (PHP → Django)

Python 3.11+, Django, Django REST Framework. SQLite by default; MySQL works with no code changes.

## Setup
```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
```

## Load the sample data and run the S01 close
```bash
python manage.py load_sample_data            # wipes tables, loads sample_data/*.csv
python manage.py load_sample_data --close    # also closes S01 / 2026-11-10 / card machine 44797.00 and prints results
```
`load_sample_data` deletes all existing data first – use it on a scratch database.

## Run the tests
```bash
python manage.py test
```

## Call the API
```bash
python manage.py createsuperuser           # or any user
python manage.py load_sample_data          # (not --close)
python manage.py runserver
```
```bash
curl -u manager:PASSWORD -X POST http://127.0.0.1:8000/api/day-close/ \
  -H "Content-Type: application/json" \
  -d '{"store_code":"S01","business_date":"2026-11-10","machine_card_total":"44797.00"}'
```
Login is required; the user recorded in `day_close.closed_by` is the logged-in user.

| Status | Meaning |
|---|---|
| 200 | Day closed (totals, loyalty and finance rows in the JSON) |
| 400 | Invalid input |
| 404 | Unknown store |
| 409 | Day already closed |
| 422 | Held bills / card variance too high / bad bill data |

## MySQL
```bash
pip install mysqlclient
export DB_ENGINE=mysql DB_NAME=allpos DB_USER=root DB_PASSWORD=... DB_HOST=127.0.0.1
python manage.py migrate && python manage.py test
```

## Layout
- `dayclose/models.py` – tables from `schema.sql`
- `dayclose/rules.py` – pure rule helpers (GST, loyalty, date range, card tolerance)
- `dayclose/services.py` – `close_day(store_code, business_date, machine_card_total, user)`
- `dayclose/views.py` – `POST /api/day-close/`
- `dayclose/management/commands/load_sample_data.py` – CSV loader
- `dayclose/tests/` – tests for the rules and for each bug fixed
- `NOTES.md` – business rules, bugs fixed, questions for the business, sample results
