"""尖石天空小木屋 第一區（12/26 包區 1 區）scene, estimated from Roy's drone photo (IMG_5599) + the 聖誕露營規劃 map.
Photo crop px (crop = full image x-1250, y-850) -> cm: X=(px-150)*S, Y=py*S, S=4.2 cm/px (cars ~4.6 m as ruler).
Usage: python3 -I tools/jianshi_site.py data/seed.json   (adds gear + layout l_jianshi1, bumps seedVersion)"""
import json, sys, math
S=4.2; X0=150
T=lambda px,py:(round((px-X0)*S), round(py*S))
W,D=round((860-X0)*S), round(700*S)
gear={}; items=[]; n=[0]
def add(gid,x,y,rot=0,lock=True,**kw):
    n[0]+=1; it={"gearId":gid,"x":round(x),"y":round(y),"rot":rot,"uid":f"j{n[0]}"}
    if lock: it["locked"]=True
    it.update(kw); items.append(it)
def patch(gid,name,tex,layer,px_pts,notes,feather=40):
    P=[T(*p) for p in px_pts]; xs=[p[0] for p in P]; ys=[p[1] for p in P]
    cx,cy=round((min(xs)+max(xs))/2), round((min(ys)+max(ys))/2)
    gear[gid]={"name":name,"cat":"環境","shape":"patch","tex":tex,"layer":layer,"feather":feather,"w":max(xs)-min(xs),"d":max(ys)-min(ys),"h":1,
               "pts":[[x-cx,y-cy] for x,y in P],"notes":notes}
    add(gid,cx,cy)
E="（依空拍照估計）"
# ---- ground ----
patch("g_jsk_road","營區車道（水泥）","concrete",1,[(150,0),(520,6),(600,22),(650,48),(688,80),(700,140),(706,205),(692,228),(655,210),(610,178),(560,142),(500,110),(430,90),(330,80),(240,73),(150,70)],"上方水泥車道，往右下接聯外道路"+E)
patch("g_jsk_road2","聯外道路（右側）","concrete",1,[(682,0),(760,0),(776,150),(792,300),(804,450),(818,600),(830,700),(772,700),(762,600),(748,450),(728,300),(708,150)],"1區右側往下的道路"+E)
patch("g_jsk_slab_shelter","雨棚水泥地","concrete",2,[(218,288),(332,288),(332,442),(218,442)],"一號專用雨棚下的水泥地"+E,feather=8)
patch("g_jsk_slab_walk","木屋旁水泥走道","concrete",2,[(296,442),(326,442),(326,616),(296,616)],"一號木屋右側的水泥走道"+E,feather=8)
patch("g_jsk_slab_a6","A6 雨棚水泥地","concrete",2,[(448,556),(531,556),(531,641),(448,641)],"A6 雨棚營位的水泥地約 3.5×3.6 m"+E,feather=8)
# ---- 1 區 boundary + pitches ----
zone=[(188,76),(330,82),(430,92),(500,112),(560,144),(610,181),(655,213),(700,236),(724,300),(744,450),(758,600),(762,650),(188,650)]
Z=[T(*p) for p in zone]; xs=[p[0] for p in Z]; ys=[p[1] for p in Z]; zc=(round((min(xs)+max(xs))/2),round((min(ys)+max(ys))/2))
gear["g_jsk_zone1"]={"name":"1區（12/26 包區）範圍","cat":"環境","shape":"plot","color":"#E86A6A","line":"#E04848","op":.08,"w":max(xs)-min(xs),"d":max(ys)-min(ys),"h":1,
  "pts":[[x-zc[0],y-zc[1]] for x,y in Z],"notes":"包區 1 區範圍：左邊石頭線、上方車道、右側道路、下方邊坡"+E}
add("g_jsk_zone1",*zc)
for gid,nm,w,d,c,note in [("g_jsk_b5","B5 草地營位",550,550,(600,300),"尺寸估計 5.5×5.5 m"),
                          ("g_jsk_b6","B6 草地營位",550,550,(600,437),"尺寸估計 5.5×5.5 m"),
                          ("g_jsk_b13","B13 草地營位",660,550,(616,592),"規劃圖標示 6.6×5.5 m")]:
    gear[gid]={"name":nm,"cat":"環境","shape":"plot","color":"#F4E9B8","w":w,"d":d,"h":1,"notes":note+"，位置依空拍照估計"}
    add(gid,*T(*c))
# ---- buildings ----
gear["g_jsk_shelter1"]={"name":"一號專用雨棚","cat":"環境","shape":"pavilion","roofType":"gable","color":"#3A3A3A","roof":"#8C9196","w":500,"d":670,"h":360,"wall":270,"overhang":25,
  "notes":"木屋北側的灰色鐵皮大雨棚，約 5×6.7 m，高度估計"+E}
add("g_jsk_shelter1",*T(275,365))
gear["g_jsk_cabin1"]={"name":"一號木屋（四人小木屋）","cat":"環境","shape":"cabin","color":"#3B3D3F","roof":"#2B2D30","w":270,"d":720,"h":380,"wall":260,"deck":150,
  "notes":"深色長條小木屋，南端有木平台；寬約 2.7 m、長約 7.2 m（含平台 1.5 m），高度估計"+E}
add("g_jsk_cabin1",*T(262,527))
gear["g_jsk_a6"]={"name":"A6 雨棚","cat":"環境","shape":"pavilion","roofType":"hip","color":"#2A2A2A","roof":"#2E3135","w":330,"d":330,"h":300,"wall":220,"overhang":25,"table":True,
  "notes":"黑色四角攢尖雨棚＋野餐桌，約 3.3×3.3 m"+E}
add("g_jsk_a6",*T(489,592))
gear["g_jsk_fridge"]={"name":"共用冰箱","cat":"環境","shape":"box","color":"#E9E9E6","w":70,"d":70,"h":175,"notes":"規劃圖標示在一號木屋旁，位置與尺寸估計"}
add("g_jsk_fridge",*T(230,300))
gear["g_jsk_recycle"]={"name":"回收桶","cat":"環境","shape":"box","color":"#3E4A55","w":180,"d":60,"h":100,"notes":"車道旁的回收桶，位置依規劃圖與空拍照估計"}
add("g_jsk_recycle",*T(562,42),rot=8)
# ---- trees, shrubs, stones ----
gear["g_jsk_tree_s"]={"name":"庭園小樹","cat":"環境","shape":"bush","color":"#4D7A36","w":300,"d":300,"h":420,"notes":"營位間的小喬木，冠幅約 3 m"+E}
gear["g_jsk_tree_m"]={"name":"庭園樹","cat":"環境","shape":"bush","color":"#3E6B2F","w":420,"d":400,"h":550,"notes":"冠幅約 4 m 的樹"+E}
gear["g_jsk_rock"]={"name":"石頭","cat":"環境","shape":"cylinder","color":"#8C8A84","w":45,"d":35,"h":25,"notes":"營位邊界的石頭"+E}
for px,py,g in [(210,100,"g_jsk_tree_s"),(205,415,"g_jsk_tree_s"),(455,505,"g_jsk_tree_m"),(722,245,"g_jsk_tree_m")]: add(g,*T(px,py))
for px,py in [(752,452),(690,445),(805,40),(840,180),(848,330),(855,480),(860,620),(420,690),(250,685),(620,690),(170,680),(330,692),(520,695),(720,690)]: add("g_shrub",*T(px,py),rot=(px*7)%180)
for k,(px,py) in enumerate([(188,195),(186,215),(187,236),(189,256),(188,276),(190,296),(191,316),(440,642),(465,646),(490,649),(515,652),(537,655),(615,664),(672,656)]): add("g_jsk_rock",*T(px,py),rot=(k*37)%180)
layout={"kind":"site","name":"尖石天空小木屋 第一區（空拍估計）","siteW":W,"siteD":D,"ground":"grass","sky":"day","items":items,"updatedAt":"2026-12-07T06:00:00.000Z"}
sp=sys.argv[1]; sd=json.load(open(sp,encoding='utf8'))
sd["gear"].update(gear); sd["layouts"]["l_jianshi1"]=layout; sd["seedVersion"]=max(sd.get("seedVersion",1),8)+1 if sd.get("seedVersion",1)<9 else sd["seedVersion"]
json.dump(sd,open(sp,"w",encoding='utf8'),ensure_ascii=False,indent=1)
print(len(items),"items; site",W,"x",D,"cm; seedVersion",sd["seedVersion"])
