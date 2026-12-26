"""Fully offline demonstration of an AWS-style hotel booking warehouse."""
import argparse, json, logging, sqlite3
from datetime import date, timedelta, datetime
from pathlib import Path
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'demo_s3'/'hotel-warehouse'
FIELDS=['booking_id','hotel_id','room_id','check_in','check_out','booking_date','status','room_rate','currency']

def generate():
    raw=BASE/'raw';raw.mkdir(parents=True,exist_ok=True)
    start=date(2026,11,1); rows=[]
    for i in range(90):
        checkin=start+timedelta(days=i%27)
        rows.append(dict(booking_id=f'BK{i+1:04}',hotel_id=f'H{(i%3)+1:02}',room_id=f'R{(i%10)+1:02}',check_in=str(checkin),check_out=str(checkin+timedelta(days=1+(i%3))),booking_date=str(checkin-timedelta(days=5)),status='cancelled' if i%9==0 else 'confirmed',room_rate=2000+(i%5)*400,currency='INR'))
    df=pd.DataFrame(rows)
    df.iloc[:30].to_csv(raw/'booking_site_a.csv',index=False)
    df.iloc[30:60].to_json(raw/'booking_site_b.json',orient='records',lines=True)
    df.iloc[60:].to_parquet(raw/'booking_site_c.parquet',index=False)
    # 10 rooms per hotel for all 30 November dates; makes actual occupancy computable.
    inventory=pd.DataFrame([{'hotel_id':f'H{h:02}','date':str(start+timedelta(days=d)),'available_rooms':10} for h in range(1,4) for d in range(30)])
    inventory.to_csv(raw/'room_inventory.csv',index=False)
    return raw

def read_sources(raw):
    frames=[];counts={}
    for f in sorted(raw.glob('booking_site_*')):
        if f.suffix=='.csv': df=pd.read_csv(f)
        elif f.suffix=='.json':df=pd.read_json(f,lines=True)
        elif f.suffix=='.parquet':df=pd.read_parquet(f)
        else:continue
        df.columns=df.columns.str.strip().str.lower()
        missing=set(FIELDS)-set(df.columns)
        if missing:raise ValueError(f'{f.name}: missing {sorted(missing)}')
        df=df[FIELDS].copy();df['source_file']=f.name
        counts[f.name]=len(df);frames.append(df)
    if not frames:raise ValueError('No booking files in raw/')
    return pd.concat(frames,ignore_index=True),counts

def build():
    raw=BASE/'raw'
    if not list(raw.glob('booking_site_*')):generate()
    bronze,source_counts=read_sources(raw)
    silver=bronze.copy()
    for col in ['check_in','check_out','booking_date']:silver[col]=pd.to_datetime(silver[col],errors='coerce')
    silver['room_rate']=pd.to_numeric(silver.room_rate,errors='coerce')
    silver['status']=silver.status.astype(str).str.strip().str.lower().replace({'confirmed':'booked','cancelled':'canceled'})
    valid=silver.booking_id.notna() & silver.hotel_id.notna() & silver.room_id.notna() & silver.check_in.notna() & silver.check_out.notna() & (silver.check_out>silver.check_in) & silver.room_rate.ge(0) & silver.status.isin(['booked','canceled']) & silver.currency.eq('INR')
    rejected=silver[~valid].copy()
    silver=silver[valid].sort_values(['booking_date','source_file']).drop_duplicates('booking_id',keep='last').copy()
    # Occupied nights are expanded per date and deduplicated by hotel, room, date.
    occupied=[]
    for r in silver.itertuples(index=False):
        if r.status!='booked':continue
        for day in pd.date_range(r.check_in,r.check_out-timedelta(days=1)):
            occupied.append({'hotel_id':r.hotel_id,'room_id':r.room_id,'date':day,'room_rate':r.room_rate})
    nights=pd.DataFrame(occupied,columns=['hotel_id','room_id','date','room_rate']).drop_duplicates(['hotel_id','room_id','date'])
    inventory=pd.read_csv(raw/'room_inventory.csv');inventory['date']=pd.to_datetime(inventory['date'])
    inventory['available_rooms']=pd.to_numeric(inventory.available_rooms,errors='coerce')
    if inventory.duplicated(['hotel_id','date']).any() or inventory.available_rooms.isna().any() or (inventory.available_rooms<=0).any():raise ValueError('Invalid inventory')
    # Only count nights inside inventory period, ensuring a consistent denominator.
    nights=nights.merge(inventory[['hotel_id','date']],on=['hotel_id','date'],how='inner')
    room_metrics=nights.groupby('hotel_id').agg(occupied_room_nights=('room_id','size'),room_revenue=('room_rate','sum')).reset_index()
    capacity=inventory.groupby('hotel_id',as_index=False).agg(available_room_nights=('available_rooms','sum'))
    bookings=silver.groupby('hotel_id').agg(total_bookings=('booking_id','size'),cancellations=('status',lambda s:(s=='canceled').sum())).reset_index()
    gold=capacity.merge(bookings,on='hotel_id',how='left').merge(room_metrics,on='hotel_id',how='left').fillna(0)
    gold['occupancy_rate_pct']=(100*gold.occupied_room_nights/gold.available_room_nights).round(2)
    gold['average_room_rate']=(gold.room_revenue/gold.occupied_room_nights.replace(0,float('nan'))).round(2)
    gold['cancellation_rate_pct']=(100*gold.cancellations/gold.total_bookings.replace(0,float('nan'))).round(2)
    for name,df in [('bronze',bronze),('silver',silver),('gold',gold),('quarantine',rejected)]:
        folder=BASE/name;folder.mkdir(parents=True,exist_ok=True);df.to_parquet(folder/f'{name}.parquet',index=False)
    counts={'source_files':source_counts,'bronze_records':len(bronze),'silver_records':len(silver),'invalid_records':len(rejected),'duplicates_removed':int(valid.sum()-len(silver)),'gold_hotels':len(gold),'balanced':len(bronze)==len(silver)+len(rejected)+int(valid.sum()-len(silver))}
    (ROOT/'reports').mkdir(exist_ok=True)
    (ROOT/'reports'/'reconciliation.json').write_text(json.dumps(counts,indent=2))
    gold.to_csv(ROOT/'reports'/'hotel_kpis.csv',index=False)
    return gold,counts

def crawl():
    catalog={'database':'hotel_dw','tables':{}}
    for layer in ['bronze','silver','gold']:
        file=BASE/layer/f'{layer}.parquet'
        df=pd.read_parquet(file)
        catalog['tables'][layer]={'location':str(file.relative_to(ROOT)),'rows':len(df),'columns':{c:str(t) for c,t in df.dtypes.items()}}
    (ROOT/'reports'/'glue_catalog_demo.json').write_text(json.dumps(catalog,indent=2))
    return catalog

def query():
    gold=pd.read_parquet(BASE/'gold'/'gold.parquet')
    db=ROOT/'reports'/'athena_demo.sqlite'
    with sqlite3.connect(db) as conn:
        gold.to_sql('hotel_gold',conn,if_exists='replace',index=False)
        sql=(ROOT/'sql'/'athena_demo.sql').read_text()
        result=pd.read_sql_query(sql,conn)
    result.to_csv(ROOT/'reports'/'athena_query_results.csv',index=False)
    return result

def access_check(role,action):
    policy=json.loads((ROOT/'config'/'iam_demo.json').read_text())
    return action in policy['roles'].get(role,[])

def main():
    p=argparse.ArgumentParser();p.add_argument('--role',default='data_engineer');a=p.parse_args()
    (ROOT/'reports').mkdir(exist_ok=True)
    logging.basicConfig(filename=ROOT/'reports'/'run.log',level=logging.INFO,format='%(asctime)s %(levelname)s %(message)s',filemode='a')
    if not access_check(a.role,'run_pipeline'):
        print(f'ACCESS DENIED: role {a.role} cannot run pipeline');return 1
    try:
        generate();gold,counts=build();catalog=crawl();results=query()
        logging.info('SUCCESS reconciliation=%s',counts)
        print('SUCCESS: local AWS-style warehouse demo (no AWS account)')
        print('Reconciliation:',json.dumps(counts,indent=2))
        print('\nHotel KPIs:\n',results.to_string(index=False))
        print('\nReports: reports/; Parquet layers: demo_s3/hotel-warehouse/')
        return 0
    except Exception:
        logging.exception('Pipeline failed');raise
if __name__=='__main__':raise SystemExit(main())
