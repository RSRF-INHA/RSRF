from __future__ import annotations
import io
import json
import re
import zipfile
from pathlib import Path
import numpy as np
import pandas as pd

AIR_COLUMNS = ['지역','망','측정소코드','측정소명','측정일시','SO2','CO','O3','NO2','PM10','PM25','주소']
STATIONS = {'신흥':112,'길상':500,'청라':511,'송도':512,'영종':543,'검단':570,'구월동':649,'영흥':664}
POLLUTANTS = ['PM25','PM10','SO2','CO','O3','NO2']


def read_table(path):
    if isinstance(path,pd.DataFrame):
        return path.copy()
    p = Path(path)
    if p.is_dir():
        files = sorted(x for x in p.glob('*.xlsx') if not x.name.startswith('~$'))
        if not files:
            raise ValueError('No XLSX in directory; select the 8-station folder.')
        return pd.concat([read_table(x) for x in files], ignore_index=True)
    ext = p.suffix.lower()
    if ext == '.zip':
        with zipfile.ZipFile(p) as z:
            names = [n for n in z.namelist() if n.lower().endswith('.xlsx') and '8개 측정소/' in n]
            if not names:
                raise ValueError('ZIP does not contain the 8-station XLSX folder; extract the intended files first.')
            return pd.concat([pd.read_excel(io.BytesIO(z.read(n)), dtype={'측정소코드':str,'측정일시':str}, engine='openpyxl') for n in sorted(names)], ignore_index=True)
    if ext == '.xlsx':
        return pd.read_excel(p,dtype={'측정소코드':str,'측정일시':str},engine='openpyxl')
    if ext == '.parquet':
        return pd.read_parquet(p)
    if ext != '.csv':
        raise ValueError('Expected CSV, XLSX, Parquet, ZIP or directory of XLSX')
    for encoding in ('utf-8-sig','cp949'):
        try:
            return pd.read_csv(p,encoding=encoding,dtype={'측정소코드':str,'측정일시':str})
        except UnicodeDecodeError:
            pass
    raise ValueError('Unsupported CSV encoding')


def parse_time(values):
    s = values.astype('string').str.strip().str.replace(r'\.0$', '', regex=True)
    if s.isna().any():
        raise ValueError('Missing timestamp')
    compact = s.str.fullmatch(r'\d{10}')
    if compact.all():
        h = s.str[-2:].astype(int)
        if not h.between(0,24).all():
            raise ValueError('Invalid hour in YYYYMMDDHH')
        t = pd.to_datetime(s.str[:8],format='%Y%m%d',errors='raise')+pd.to_timedelta(h,unit='h')
        t = t.dt.tz_localize('Asia/Seoul')
    elif compact.any():
        raise ValueError('Mixed timestamp formats; normalize first')
    else:
        t = pd.to_datetime(s,errors='raise',format='mixed')
        if t.dt.tz is None:t=t.dt.tz_localize('Asia/Seoul')
        else:t=t.dt.tz_convert('Asia/Seoul')
    if not t.eq(t.dt.floor('h')).all():
        raise ValueError('Expected hourly observation timestamps')
    return t


def numeric(s):
    return pd.to_numeric(s.astype('string').str.strip().replace({'':pd.NA,'-':pd.NA,'NA':pd.NA,'N/A':pd.NA}),errors='raise').astype(float).replace([np.inf,-np.inf],np.nan)


def observed_flag(s):
    f=s.astype('string').str.lower().str.strip().map({'true':True,'false':False,'1':True,'0':False,'1.0':True,'0.0':False})
    if f.isna().any():raise ValueError('pm25_observed must be 0/1 or true/false')
    return f.astype(bool)


def basic(raw, c):
    col=c.get('air_columns',{'timestamp':'측정일시','station_id':'측정소코드','station_name':'측정소명'})
    required=[col['timestamp'],col['station_id'],col['station_name'],*POLLUTANTS]
    absent=set(required)-set(raw)
    if absent:raise ValueError(f'Missing AirKorea columns: {sorted(absent)}')
    d=raw.copy();d['_name']=d[col['station_name']].astype('string').str.strip()
    wanted=c.get('stations',list(STATIONS))
    d=d[d['_name'].isin(wanted)].copy()
    if d.empty:raise ValueError('No requested AirKorea stations')
    out=pd.DataFrame({'timestamp':parse_time(d[col['timestamp']]),'station_id':d[col['station_id']].astype('string').str.strip().str.replace(r'\.0$','',regex=True),'station_name':d['_name']},index=d.index)
    if out.station_id.isna().any() or out.station_id.eq('').any() or out.duplicated(['station_id','timestamp']).any():raise ValueError('Missing station code or duplicate station/time rows')
    for p in POLLUTANTS:
        v=numeric(d[p]);out[p.lower()]=v.where(v>=0)
    return d,out


def alias(raw, aliases, field, required=False):
    hits=[k for k in aliases if k in raw]
    if len(hits)>1:raise ValueError(f'Ambiguous {field}: {hits}; set exact column in aws_columns')
    if not hits:
        if required:raise ValueError(f'Missing AWS field {field}; expected one of {aliases}. Actual columns: {list(raw.columns)}')
        return None
    return hits[0]


def adapt(path,c,truth=None):
    raw=read_table(path);d,out=basic(raw,c)
    flag_name=c.get('observed_column','pm25_observed')
    flag=observed_flag(d[flag_name]) if flag_name in d else None
    if truth is not None:
        _,ref=basic(read_table(truth),c)
        key=['station_id','timestamp'];ref=ref[key+['pm25']].rename(columns={'pm25':'pm25_truth'})
        out=out.join(ref.set_index(key),on=key,validate='one_to_one')
        observed=out.pm25_truth.notna()
        if flag is not None:observed &= flag
        out['pm25_observed']=observed
        out['pm25_truth']=out.pm25_truth.where(observed)
        # A measured current PM2.5 and its label must have the same reference.
        out['pm25']=out.pm25_truth.where(observed,out.pm25)
    else:
        if c.get('input_mode')=='merged' and flag is None:
            raise ValueError('Merged data may contain filled targets: provide --truth raw data or a valid pm25_observed column. Raw AirKorea schema itself need not change.')
        out['pm25_observed']=out.pm25.notna() if flag is None else flag
        if (out.pm25_observed & out.pm25.isna()).any():raise ValueError('Measured PM2.5 missing')
        out['pm25_truth']=out.pm25.where(out.pm25_observed)
    if c.get('input_mode')=='merged':
        w=c['aws_columns'];required=set(c['required_weather'])
        for key,aliases in w.items():
            name=alias(d,aliases if isinstance(aliases,list) else [aliases],key,key in required)
            if name is None:continue
            v=numeric(d[name]).replace(c.get('weather_sentinels',[-99,-99.9,-999,-999.9,-9999]),np.nan)
            qc=c.get('aws_qc_columns',{}).get(key)
            if qc:
                if qc not in d:raise ValueError(f'Missing configured QC column {qc}')
                v=v.where(numeric(d[qc]).eq(0))
            if key=='humidity':v=v.where(v.between(0,100))
            if key=='wind_speed':v=v.where(v>=0)
            if key=='wind_direction':
                unit=c.get('aws_wind_direction_unit','degrees')
                if unit=='16point':
                    v=v.where(v.between(0,16) & v.eq(v.round()))*22.5
                elif unit!='degrees':raise ValueError('aws_wind_direction_unit must be degrees or 16point')
                v=v.where(v.between(0,360))
            if key=='precipitation':v=v.where(v>=0)
            if key=='pressure':v=v.where(v>0)
            if key.endswith('_std'):v=v.where(v>=0)
            if key in required and not v.notna().any():raise ValueError(f'Required AWS field {key} entirely missing')
            out[key]=v
        if {'wind_u','wind_v'}<=set(out):
            if not (out.wind_u.notna() & out.wind_v.notna()).any():
                raise ValueError('Wind U/V entirely missing')
        elif {'wind_speed','wind_direction'}<=set(out):
            a=np.deg2rad(out.wind_direction);s=out.wind_speed
            out['wind_u']=(-s*np.sin(a)).where(s.ne(0),0)
            out['wind_v']=(-s*np.cos(a)).where(s.ne(0),0)
        else:
            raise ValueError('Wind needs both speed/direction or both U/V components')
        if not (out.wind_u.notna() & out.wind_v.notna()).any():
            raise ValueError('No usable wind observations')
    return out.sort_values(['station_id','timestamp']).reset_index(drop=True)


def inspect(path,c,truth=None):
    raw=read_table(path);d=adapt(path,c,truth)
    expected=len(pd.date_range(d.timestamp.min(),d.timestamp.max(),freq='h'))
    report={'raw_columns':list(raw.columns),'rows':int(len(d)),'start':str(d.timestamp.min()),'end':str(d.timestamp.max()),'expected_hours_per_station':expected,'stations':[],'missing_by_feature':{k:int(d[k].isna().sum()) for k in d if k not in ('station_id','timestamp','station_name','pm25_observed')}}
    for (sid,name),z in d.groupby(['station_id','station_name']):
        report['stations'].append({'station_id':str(sid),'station_name':str(name),'aws_code':STATIONS.get(str(name)),'rows':len(z),'observed_pm25':int(z.pm25_observed.sum()),'first':str(z.timestamp.min()),'last':str(z.timestamp.max())})
    return report
