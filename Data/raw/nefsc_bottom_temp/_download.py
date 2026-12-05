import urllib.request, urllib.parse, os, sys, time
out=sys.argv[1]; H={"User-Agent":"Mozilla/5.0"}
for y in range(2003,2021):
    f=f"{out}/duPontavice_bottom_temp_{y}.nc"
    if os.path.exists(f) and os.path.getsize(f)>1e6: continue
    u=("https://comet.nefsc.noaa.gov/erddap/griddap/duPontavice_bottom_temp.nc?sea_water_temperature_at_sea_floor"
       f"[({y}-01-01T00:00:00Z):1:({y}-12-31T00:00:00Z)][(35.9166666666667):1:(44.4166666666667)][(-75.9166666666667):1:(-65.75)]")
    for a in range(3):
        try:
            b=urllib.request.urlopen(urllib.request.Request(urllib.parse.quote(u,safe=":/?=&"),headers=H),timeout=600).read(); open(f+".part","wb").write(b); os.replace(f+".part",f); print(y,len(b),flush=True); break
        except Exception as e: print(y,"retry",e,flush=True); time.sleep(5)
print("done",flush=True)
