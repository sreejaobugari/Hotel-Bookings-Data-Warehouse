# Hotel Bookings Data Warehouse: fully offline AWS-style demo

**No AWS account, cloud access, keys, AWS CLI or cloud charges required.** This is a simulated architecture, not a real deployment of S3, Glue, Athena or IAM.

## Run in VS Code PowerShell

Open **this folder** in VS Code (File > Open Folder). Use Python 3.12 or 3.13 for best package compatibility.

```powershell
py -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python src/demo.py
python -m pytest -q
```

If your terminal is already in a different folder, open this folder first. If you have an existing virtual environment outside the folder, you can use it.

## AWS service mapping

| Real AWS service | Offline simulation |
|---|---|
| S3 | `demo_s3/hotel-warehouse/raw,bronze,silver,gold` |
| Glue ETL | `src/demo.py` transformation |
| Glue crawler/catalog | `reports/glue_catalog_demo.json` inferred from Parquet |
| Athena | SQLite SQL execution with `sql/athena_demo.sql` |
| IAM | `config/iam_demo.json` role permission check |
| CloudWatch | `reports/run.log` |

## Data and KPIs

90 **synthetic** booking rows across CSV, newline-delimited JSON, and Parquet; 3 hotels with 10 rooms each, November 2026 inventory. All rates in INR.

- **Occupancy rate** = unique booked hotel-room-date nights / available room-nights from inventory. Unlike a booking-count proxy, this uses actual simulated room capacity.
- **Average room rate** = simulated occupied room-night revenue / occupied room-nights.
- **Cancellation rate** = canceled bookings / valid unique bookings.

For simplicity, generated bookings may overlap the same room/date; room-nights are deduplicated for occupancy. This is a synthetic learning demo, not a reservation conflict resolver. Inventory represents all 30 days of November. Out-of-range nights are excluded. Running the demo regenerates the synthetic raw inputs.

## Outputs

- `demo_s3/hotel-warehouse/raw/`: mixed source files plus room inventory
- `demo_s3/hotel-warehouse/bronze/bronze.parquet`: unified input
- `demo_s3/hotel-warehouse/silver/silver.parquet`: cleaned bookings
- `demo_s3/hotel-warehouse/gold/gold.parquet`: hotel KPIs
- `demo_s3/hotel-warehouse/quarantine/quarantine.parquet`: invalid rows
- `reports/reconciliation.json`: record-count checks
- `reports/glue_catalog_demo.json`: schema metadata
- `reports/hotel_kpis.csv`: presentation-friendly KPI export
- `reports/athena_query_results.csv`: simulated SQL output
- `reports/athena_demo.sqlite`: local SQL database
- `reports/run.log`: run log

To demonstrate permissions: `python src/demo.py --role analyst` prints access denied; `data_engineer` is allowed. This is a local demo permission check, **not a security boundary**.
