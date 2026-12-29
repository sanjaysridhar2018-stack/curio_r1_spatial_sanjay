"""Compare the model's greedy matching with optimal (Hungarian) matching.

Run from round1/track3_spatial:   python tests/compare_matching.py
Needs numpy and scipy (python -m pip install numpy scipy). world_model.py itself does not.

An ID counts as wrong when a plant does not get the ID it was given in the first frame.
"""
import sys,json,math,random,statistics as st
sys.path.insert(0,"starter")
import numpy as np
from scipy.optimize import linear_sum_assignment
import world_model as M
from world_model import WorldModel
class Rec(WorldModel):
    def _see_objects(s,*a): s.log=[]; super()._see_objects(*a)
    def _add_sighting(s,o,d,rel,step): s.log+= [(i,o["id"]) for i in d["det_ids"]]; super()._add_sighting(o,d,rel,step)
class Opt(Rec):
    def _match(s,dets,room):
        objs=[o for o in s.objects.values() if o["location"]==room]
        if not dets or not objs: return {}
        C=np.full((len(dets),len(objs)+len(dets)),100.0)   # 100 = leave unmatched
        for i,d in enumerate(dets):
            for j,o in enumerate(objs):
                C[i,j]=1e6
                if M.same_kind(d["label"],o["label"]) and not s._colours_clash(d,o["state"]):
                    x=math.dist(d["xy"],o["xy"])
                    if x<=M.MATCH_LIMIT_M: C[i,j]=x+(10 if d["label"]!=o["label"] else 0)
        return {i:objs[j]["id"] for i,j in zip(*linear_sum_assignment(C)) if j<len(objs) and C[i,j]<100}
obs=[json.loads(l) for l in open("observations.jsonl")]
g,o=Rec(),Opt(); diff=0;n=0
for x in obs:
    g.update_world_model(x);o.update_world_model(x); n+=len(g.log); diff+=sum(a!=b for a,b in zip(sorted(g.log),sorted(o.log)))
print(f"supplied: {n} detections, {diff} assigned differently")
P={}
for x in obs: P.setdefault(x["location_id"],[]).append(x["pose"])
dev=[p[k]-st.mean(q[k] for q in v) for v in P.values() for p in v for k in"xy"]; dof=sum(2*(len(v)-1) for v in P.values()); sig=math.sqrt(sum(d*d for d in dev)/dof); print("pose noise sd per axis, m:",round(sig,3))
def frame(t,pts,shift,miss,rng):
    ds=[]
    for i,(x,y) in enumerate(pts):
        if t and rng.random()<miss: continue
        ds.append({"det_id":f"g{i}","label":"plant","confidence":.9,"bearing_deg":math.degrees(math.atan2(y,x))-90,"distance_m":math.hypot(x,y),"partially_visible":False,"attributes":{"color":"green"},"relations":[]})
    rng.shuffle(ds)
    return {"t":t,"location_id":"A","pose":{"x":shift[0],"y":shift[1],"heading":"N"},"exits":["N"],"last_action":None,"last_outcome":None,"detections":ds}
def place(k,s,rng):
    # chain: every neighbour exactly s apart, random directions, none closer than s
    pts=[(rng.uniform(-.5,.5),rng.uniform(-.5,.5))]
    while len(pts)<k:
        b=rng.choice(pts);a=rng.uniform(0,2*math.pi);p=(b[0]+s*math.cos(a),b[1]+s*math.sin(a))
        if all(math.dist(p,q)>=s-1e-9 for q in pts): pts.append(p)
    return pts
def sim(k,s,sd,miss,rooms,frames,seed):
    err={"g":0,"o":0};tot=0;bad={"g":0,"o":0}
    for r in range(rooms):
        rng=random.Random(seed*100000+r); pts=place(k,s,rng)
        fs=[frame(t,pts,(rng.gauss(0,sd),rng.gauss(0,sd)),miss,rng) for t in range(frames)]
        for key,cls in(("g",Rec),("o",Opt)):
            w=cls();own={};used={};e=0
            for x in fs:
                w.update_world_model(x)
                for d,i in w.log:
                    if x["t"]==0: own[d]=i
                    else: e+= own[d]!=i
            err[key]+=e; bad[key]+=e>0
        tot+=sum(len(x["detections"]) for x in fs[1:])
    return tot,err,bad
for miss in(0,.1):
    print(f"\nmissed-detection rate {miss}: 400 rooms x 8 frames; wrong IDs % (rooms with any error %)")
    for k in(2,4):
        for s in(.4,.6,.8,1.0,1.5,2.0):
            t,e,b=sim(k,s,sig,miss,400,8,k)
            print(f"{k} identical, {s} m apart: greedy {100*e['g']/t:5.1f} ({100*b['g']/400:4.1f})  optimal {100*e['o']/t:5.1f} ({100*b['o']/400:4.1f})  n={t}")
print("\ncounterexample")
for cls in(Rec,Opt):
    w=cls(); rng=random.Random(0)
    w.update_world_model(frame(0,[(0,1),(.9,1)],(0,0),0,rng)); w.update_world_model(frame(1,[(0,1),(.9,1)],(.5,0),0,rng)); print(cls.__name__,sorted(w.log),len(w.objects),"objects")
