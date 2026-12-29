import pandas as pd, yfinance as yf
names=["CBUX.DE","IQQI.DE","INFR.L","INFR.MI","CBUX.F","CBUX.AS","CBUG.L","IGF","EURUSD=X"]
d={}
for n in names:
    try:
        t=yf.Ticker(n); h=t.history(start="2023-01-01",auto_adjust=False)
        print(n,len(h),h.index[0].date() if len(h) else None,h.index[-1].date() if len(h) else None,t.history_metadata.get("currency"),t.history_metadata.get("longName"))
        h.index=h.index.tz_localize(None).normalize(); d[n]=h["Adj Close"]; 
    except Exception as e: print(n,"FEHLER",repr(e)[:150])
f=pd.DataFrame(d).ffill()
m=f.resample("ME").last().pct_change()
if "IGF" in m and "EURUSD=X" in m: m["IGF_EUR"]=(1+m["IGF"])/(1+m["EURUSD=X"])-1
pd.set_option("display.width",250); pd.set_option("display.max_rows",200)
print((m*100).round(1)); print(m.corr().round(3))
c=d["CBUX.DE"]; r=c.pct_change(); print("Sprünge",(r[r.abs()>0.03]*100).round(1).to_dict())
print(c["2024-03-01":"2024-04-10"].round(3).to_dict()); print(c["2025-05-25":"2025-07-05"].round(3).to_dict())
